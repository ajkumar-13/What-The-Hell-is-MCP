"""The command line.

Post 10 gives it `list`, `call` and `inspect`; post 11 adds `chat` and `demo`.

Two rules run through the whole file.

**Our own text is ASCII, and foreign text is made harmless.** On Windows, output
that goes to a pipe or a file is often encoded as cp1252. A checkmark or an arrow
then raises `UnicodeEncodeError` from inside `print`, so the traceback points at
your output code rather than at the character. `[ok]` and `->` work there too. But
a tool may answer with any character. So `main` tells the output to escape what
it cannot write, and `safe` escapes what would steer the terminal.

**Never `input()` in a coroutine.** Every prompt goes through `ask`. See
terminal.py for why.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import pathlib
import signal
import sys
from typing import Any, Sequence

import httpx2

from .catalog import ToolCatalog, open_pool
from .connection import ServerSpec, ServerUnavailable, flatten, load_config, reasons
from .interactive import ConsoleResponder
from .loop import ToolLoop
from .permissions import (
    PermissionGate,
    PermissionPolicy,
    always_allow,
    console_prompter,
    request_for,
)
from .providers import (
    AnthropicProvider,
    ProviderUnavailable,
    RequestFailed,
    ScriptedProvider,
    UnusableReply,
    get_provider,
)
from .terminal import ask, first_line, safe, safe_lines

DEFAULT_CONFIG = "servers.json"
# How long one answer of a server may take. `watch_cpu` measures for up to 30
# seconds, so a shorter limit would cut off a server that works.
READ_TIMEOUT_SECONDS = 60.0
EXAMPLE_CONFIG = pathlib.Path(__file__).resolve().parents[2] / "servers.example.json"


# --------------------------------------------------------------------------
# argument parsing
# --------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mcp-host",
        description="An MCP client and host (posts 10 and 11).",
    )
    parser.add_argument(
        "-c",
        "--config",
        default=None,
        help=f"servers file (default: ./{DEFAULT_CONFIG}, then the bundled example)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("list", help="connect to every server and list the catalog")

    inspect = sub.add_parser("inspect", help="show one server's full surface")
    inspect.add_argument("server", help="server name from the config")

    call = sub.add_parser("call", help="call one tool through the permission gate")
    call.add_argument("tool", help="tool name, or server.tool")
    call.add_argument("--args", default="{}", help="arguments as a JSON object")
    call.add_argument(
        "--yes", action="store_true", help="approve without prompting (careful)"
    )

    chat = sub.add_parser("chat", help="run the tool loop against a provider")
    chat.add_argument(
        "--provider",
        default=os.environ.get("MCP_HOST_PROVIDER", "scripted"),
        help="provider name (env: MCP_HOST_PROVIDER, default: scripted)",
    )
    chat.add_argument("--max-rounds", type=int, default=8)

    sub.add_parser(
        "demo", help="run the tool loop with the scripted provider (no API key)"
    )
    return parser


def resolve_config(path: str | None) -> list[ServerSpec]:
    if path:
        return load_config(path)
    local = pathlib.Path(DEFAULT_CONFIG)
    if local.exists():
        return load_config(local)
    if EXAMPLE_CONFIG.exists():
        print(f"[info] no {DEFAULT_CONFIG}; using {EXAMPLE_CONFIG.name}")
        return load_config(EXAMPLE_CONFIG)
    raise SystemExit(
        f"no server config found. Write a {DEFAULT_CONFIG} or pass --config."
    )


# --------------------------------------------------------------------------
# rendering
# --------------------------------------------------------------------------


def print_catalog(catalog: ToolCatalog) -> None:
    if not len(catalog):
        print("no tools")
        return
    for server in catalog.servers():
        print(f"\n{server}")
        for entry in catalog.for_server(server):
            marks = []
            ann = entry.annotations
            if getattr(ann, "read_only_hint", None):
                marks.append("read-only")
            if getattr(ann, "destructive_hint", None):
                marks.append("DESTRUCTIVE")
            suffix = f"  [{', '.join(marks)}]" if marks else "  [unannotated]"
            print(f"  {entry.name}{suffix}")
            summary = first_line(entry.description)
            if summary:
                print(f"      {summary}")
            if entry.name != entry.tool_name:
                print(f"      (the server itself calls it {entry.tool_name!r})")


def on_event(kind: str, data: dict[str, Any]) -> None:
    """Print what the loop is doing."""
    if kind == "round":
        print(f"  [round {data['index']}] model asked for {data['calls']} tool call(s)")
    elif kind == "gate":
        verdict = "allowed" if data["allowed"] else "DENIED"
        print(f"    [{verdict}] {data['tool']} -- {data['reason']}")
    elif kind == "execute":
        print(f"    running: {', '.join(data['tools'])}")
    elif kind == "unknown":
        print(f"    [unknown tool] {safe(data['tool'])}")


# --------------------------------------------------------------------------
# commands
# --------------------------------------------------------------------------


def _open(specs: Sequence[ServerSpec], separator: str = ".") -> Any:
    """The pool as every command wants it: with a person, and a time limit."""
    return open_pool(
        specs,
        responder=ConsoleResponder(),
        separator=separator,
        read_timeout_seconds=READ_TIMEOUT_SECONDS,
    )


async def cmd_list(specs: Sequence[ServerSpec]) -> int:
    async with _open(specs) as pool:
        for name, conn in pool.connections.items():
            info = conn.server_info
            print(
                f"[ok] {name}: {safe(getattr(info, 'name', '?'))} "
                f"{safe(getattr(info, 'version', '?'))} "
                f"(protocol {conn.protocol_version})"
            )
        print_catalog(pool.catalog)
    return 0


async def cmd_inspect(specs: Sequence[ServerSpec], server: str) -> int:
    chosen = [s for s in specs if s.name == server]
    if not chosen:
        print(f"no server named {server!r} in the config")
        return 1
    async with _open(chosen) as pool:
        conn = pool.connections[server]
        print_catalog(pool.catalog)
        code = 0
        for kind, fetch in (
            ("resources", conn.list_resources),
            ("prompts", conn.list_prompts),
        ):
            if not conn.offers(kind):
                continue
            try:
                items = await fetch()
            except Exception as exc:  # one broken list, and the rest still counts
                print(f"\n[failed] {kind}: {safe_lines(reasons(exc))}")
                code = 1
                continue
            if items:
                print(f"\n{kind}")
            for item in items:
                uri = f"{safe(item.uri)}  " if kind == "resources" else ""
                print(f"  {uri}{safe(item.name)}")
    return code


async def cmd_call(
    specs: Sequence[ServerSpec], tool: str, raw_args: str, auto_yes: bool
) -> int:
    try:
        arguments = json.loads(raw_args)
    except ValueError as exc:
        print(f"--args is not valid JSON: {exc}")
        return 2
    if not isinstance(arguments, dict):
        print("--args must be a JSON object")
        return 2

    gate = _gate(auto_yes)
    async with _open(specs) as pool:
        try:
            entry = pool.catalog.resolve(tool)
        except KeyError:
            print(f"no such tool: {tool}")
            print(f"known: {', '.join(sorted(pool.catalog.names()))}")
            return 1

        verdict = await gate.check(request_for(entry, arguments))
        if not verdict.allowed:
            print(f"[denied] {verdict.reason}")
            return 1

        outcome = await pool.call_entry(entry, arguments)
        if not outcome.ok:
            print(f"[failed] {safe_lines(outcome.for_model())}")
            return 1
        print(f"[ok] {tool}")
        for block in outcome.blocks:
            print(f"  ({block.kind}) {safe_lines(block.text)}")
        if outcome.structured is not None:
            print(f"  structured: {json.dumps(outcome.structured, indent=2)}")
    return 0


async def cmd_chat(
    specs: Sequence[ServerSpec], provider_name: str, max_rounds: int
) -> int:
    try:
        provider = get_provider(provider_name)
    except ProviderUnavailable as exc:
        print(f"[error] provider {provider_name!r} unavailable: {exc}")
        if provider_name != "scripted" and not AnthropicProvider.available():
            print("[info] try 'mcp-host demo' -- it needs no key and no network.")
        return 2

    gate = _gate(False)
    async with _open(specs, provider.separator) as pool:
        loop = ToolLoop(
            pool, gate, provider, max_rounds=max_rounds, on_event=on_event
        )
        print(f"\nconnected: {len(pool.catalog)} tools, provider {provider.name}")
        print("type 'quit' to exit.\n")
        while True:
            try:
                text = (await ask("you> ")).strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if not text:
                continue
            if text.lower() in {"quit", "exit", "q"}:
                break
            try:
                turn = await loop.run(text)
            except (RequestFailed, UnusableReply) as exc:
                # The conversation is still there, so the user can try again.
                print(f"\n[error] {safe_lines(str(exc))}\n")
                continue
            print(f"\nassistant> {safe_lines(turn.text)}\n")
    return 0


async def cmd_demo(specs: Sequence[ServerSpec]) -> int:
    """The tool loop, end to end, with no API key and no network.

    The plan is built from whatever the connected servers actually publish, so
    the demo works against any server rather than only the one in the series.
    """
    gate = _gate(False)
    async with _open(specs) as pool:
        argument_free = [
            entry.name
            for entry in pool.catalog
            if not (entry.tool.input_schema or {}).get("required")
            and getattr(entry.annotations, "read_only_hint", None)
        ][:2]
        if not argument_free:
            print("no read-only, argument-free tool to demonstrate with")
            return 1

        plan = [
            [(name, {}) for name in argument_free],
            "Here is what the tools reported.",
        ]
        provider = ScriptedProvider(plan)
        loop = ToolLoop(pool, gate, provider, on_event=on_event)

        print(f"\ndemo: the model will ask for {', '.join(argument_free)}")
        turn = await loop.run("What can you tell me about this machine?")
        print(f"\nassistant> {turn.text}")
        for result in turn.results:
            status = "failed" if result.is_error else "ok"
            print(f"\n[{status}] {result.call.name}\n{safe_lines(result.text)}")
    return 0


def _gate(auto_yes: bool) -> PermissionGate:
    if auto_yes:
        # Documented escape hatch for scripting, and the reason it is a flag
        # rather than the default: the gate is the point of the host.
        return PermissionGate(always_allow(), PermissionPolicy())
    return PermissionGate(console_prompter(), PermissionPolicy())


async def _until_interrupted(coro: Any) -> int:
    """Run a command. The first Ctrl+C ends it, and later ones change nothing.

    A server that does not react gets two seconds before it is stopped. A second
    Ctrl+C in that time would break off the clean-up, and the host would hang.
    """
    task, loop = asyncio.current_task(), asyncio.get_running_loop()

    def stop(signum: int, frame: Any) -> None:
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        loop.call_soon_threadsafe(task.cancel)

    before = signal.signal(signal.SIGINT, stop)
    try:
        return await coro
    finally:
        signal.signal(signal.SIGINT, before)


def main(argv: Sequence[str] | None = None) -> int:
    # A test or a notebook may have put something simpler in their place.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")

    args = build_parser().parse_args(argv)
    try:
        specs = resolve_config(args.config)
    except (OSError, ValueError) as exc:
        print(f"[error] configuration: {exc}")
        return 2

    if args.command == "list":
        coro = cmd_list(specs)
    elif args.command == "inspect":
        coro = cmd_inspect(specs, args.server)
    elif args.command == "call":
        coro = cmd_call(specs, args.tool, args.args, args.yes)
    elif args.command == "chat":
        coro = cmd_chat(specs, args.provider, args.max_rounds)
    else:
        coro = cmd_demo(specs)

    try:
        return asyncio.run(_until_interrupted(coro))
    except (KeyboardInterrupt, asyncio.CancelledError):
        print("\ninterrupted")
        return 130
    except Exception as exc:
        # A server that is not there gets one line. Everything else is a bug,
        # and a bug keeps its traceback.
        expected = (ServerUnavailable, httpx2.TransportError)
        causes = [e for e in flatten(exc) if isinstance(e, expected)]
        if not causes:
            raise
        for cause in causes:
            print(f"[error] {type(cause).__name__}: {safe_lines(str(cause))}")
        return 1


def run() -> None:
    """The program `mcp-host`: `main`, and then an end without waiting.

    After Ctrl+C a thread may still sit in `input()`. Up to Python 3.12, a normal
    exit then fails if the input is a pipe, as it is in Git Bash. By this point
    `main` has closed every connection.
    """
    code = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)


if __name__ == "__main__":
    run()
