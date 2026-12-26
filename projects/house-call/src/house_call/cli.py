"""The command line: what the user asks for, and what the user gets to read."""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import signal
import sys
from collections.abc import Awaitable, Callable
from contextlib import suppress
from pathlib import Path
from typing import Any

import anyio

from house_call import __version__, secret
from house_call.card import compare, make_card, may_write, read_card, write_card
from house_call.checks import BROKEN, CONFUSING, NOTE, Finding, name_of, safe
from house_call.config import Target, WrongUse, from_command, from_file, from_url
from house_call.proc import end_all
from house_call.visit import Report, glance, visit

FINE, FOUND, WRONG = 0, 1, 2
NO_SEAL = "No finding is no seal of approval: this is what the server shows, and not what its code does."


def _seconds(text: str) -> float:
    value = float(text)
    if not (math.isfinite(value) and 0.1 <= value <= 3600):
        raise ValueError
    return value


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="house-call",
        description="Visits an MCP server as a host would. It starts the program that you name, with your rights.",
        epilog="Exit codes: 0 nothing BROKEN, 1 something BROKEN, 2 the visit could not be made.",
        allow_abbrev=False,
    )
    parser.add_argument("--version", action="version", version=f"house-call {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (("visit", "look for faults"), ("show", "print what a model gets from the server")):
        sub = commands.add_parser(
            name,
            help=text,
            allow_abbrev=False,
            usage=f"house-call {name} [options] (-- COMMAND ... | --url URL | --config FILE)",
        )
        sub.add_argument("--url", help="the address of a server that runs already")
        text = "a header, with its value from the environment"
        sub.add_argument("--header-env", action="append", default=[], metavar="NAME=VARIABLE", help=text)
        sub.add_argument("--config", type=Path, metavar="FILE", help="the configuration file of a host")
        sub.add_argument("--name", help="the server in that file, if there are several")
        text = "for the start, each list and the call (30)"
        sub.add_argument("--timeout", type=_seconds, default=30.0, metavar="SECONDS", help=text)
        sub.add_argument("--json", action="store_true", help="print JSON for a program")
        if name == "visit":
            sub.add_argument("--call", nargs=2, metavar=("TOOL", "JSON"), help="call this one tool, and read its answer")
            sub.add_argument("--card", type=Path, metavar="FILE", help="write down what was seen")
            sub.add_argument("--against", type=Path, metavar="FILE", help="compare with an older card; a change counts as 1")
            sub.add_argument("--strict", action="store_true", help="let CONFUSING count as well")
    sub = commands.add_parser("compare", help="what has changed between two cards; 1 if anything has", allow_abbrev=False)
    sub.add_argument("old", type=Path)
    sub.add_argument("new", type=Path)
    sub.add_argument("--json", action="store_true", help="print JSON for a program")
    return parser


def _target(args: argparse.Namespace, command: list[str]) -> Target:
    if sum(map(bool, (command, args.url, args.config))) != 1:
        raise WrongUse("Name one server: a command after --, or --url, or --config.")
    if args.header_env and not args.url:
        raise WrongUse("--header-env belongs to --url.")
    if args.name is not None and not args.config:
        raise WrongUse("--name belongs to --config.")
    if args.url:
        return from_url(args.url, args.header_env)
    return from_file(args.config, args.name) if args.config else from_command(command)


def _call(pair: list[str] | None) -> tuple[str, dict[str, Any]] | None:
    if pair is None:
        return None
    try:
        arguments = json.loads(pair[1])
        json.dumps(arguments, ensure_ascii=False).encode()  # half a character could not be sent
    except (ValueError, RecursionError) as exc:
        raise WrongUse(f"The arguments of --call are no valid JSON: {exc}.") from exc
    if not isinstance(arguments, dict):
        raise WrongUse('The arguments of --call must be a JSON object, such as {"city": "Oslo"}.')
    return pair[0], arguments


async def _until_stopped(work: Callable[[], Awaitable[Any]]) -> Any:
    """Run `work` until it is done or somebody interrupts it. The cleaning up is never interrupted.

    The usual way, an exception at whatever line happens to run, could hit the cleaning up itself.
    """
    loop = asyncio.get_running_loop()
    result: list[Any] = []
    with anyio.CancelScope() as scope:
        names = [name for name in ("SIGINT", "SIGTERM", "SIGBREAK", "SIGHUP") if hasattr(signal, name)]
        stop = lambda *_: loop.call_soon_threadsafe(scope.cancel)  # noqa: E731
        former = {name: signal.signal(getattr(signal, name), stop) for name in names}
        try:
            result.append(await work())
        finally:
            for name, handler in former.items():
                signal.signal(getattr(signal, name), handler)
    if not result:
        raise WrongUse("Stopped. Everything that was started has been ended.")
    return result[0]


def _run(work: Callable[[], Awaitable[Any]]) -> Any:
    try:
        return anyio.run(_until_stopped, work)
    finally:
        end_all()


# ---- for people


def _finding(finding: Finding) -> list[str]:
    lines = [f"{finding.level:<10} {finding.code}  ({safe(finding.where, 100)})", f"  Seen:  {safe(finding.seen)}"]
    lines += [f"  {'Shown:' if i == 0 else '      '} {line}" for i, line in enumerate(finding.evidence)]
    return [*lines, f"  Why:   {finding.why}", f"  Do:    {safe(finding.do)}", ""]


def _print_visit(report: Report, changes: list[str] | None) -> None:
    seen = report.seen
    print(f"house-call {__version__}: {safe(report.title, 200)}\n")
    if seen.answered:
        name = f"{seen.server.get('name') or '(no name)'} {seen.server.get('version') or '(no version)'}"
        counts = ", ".join(f"{len(items)} {kind}" for kind, items in seen.lists.items()) or "no lists"
        print(f"{safe(name, 120)}, revision {safe(seen.protocol)}: {counts}\n")
    for level in (BROKEN, CONFUSING, NOTE):
        for finding in report.findings:
            if finding.level == level:
                print("\n".join(_finding(finding)))
    if seen.view:
        print("What a model gets from the call:")
        print("\n".join(f"  {safe(line, 2000)}" for line in seen.view) + "\n")
    if changes is not None:
        same = "Nothing has changed since the older card. The code behind it can be new."
        print("Since the older card:" if changes else same)
        print("\n".join(f"  {line}" for line in changes) + "\n" * bool(changes))
    for remark in report.remarks:
        print(f"Remark: {safe(remark)}")
    print(", ".join(f"{sum(f.level == level for f in report.findings)} {level}" for level in (BROKEN, CONFUSING, NOTE)))
    if not any(f.level != NOTE for f in report.findings):
        print(NO_SEAL)


def _print_show(report: Report) -> None:
    seen = report.seen
    tools = [tool for tool in seen.lists.get("tools", []) if isinstance(tool, dict)]
    if text := seen.server.get("instructions"):
        print(f"instructions of the server ({len(str(text))} characters)\n{_indent(str(text))}\n")
    total = len(str(text or ""))
    for position, tool in enumerate(tools):
        schema, promise = (json.dumps(tool.get(key), ensure_ascii=False) for key in ("inputSchema", "outputSchema"))
        description = str(tool.get("description") or "")
        name = name_of("tools", tool, position)
        total += len(name) + len(description) + len(schema)
        hints = tool.get("annotations")
        title = f", with the title {safe(tool['title'])}" if tool.get("title") else ""
        print(f"tool {safe(name)}{title}\n{_indent(description or '(no description)')}")
        print(f"    input schema: {safe(schema)}\n    output schema: {safe(promise) if tool.get('outputSchema') else 'none'}")
        print(f"    annotations: {safe(json.dumps(hints, ensure_ascii=False)) if hints else 'none'}\n")
    # Four characters for a token is a rule of thumb for English. The true number depends on the model.
    print(f"{len(tools)} tools, {total} characters: roughly {total // 4} tokens in each request to a model")


def _indent(text: str) -> str:
    return "\n".join("    " + "\t".join(map(safe, line.split("\t"))) for line in text.replace("\r\n", "\n").split("\n"))


# ---- for programs


def _as_json(report: Report, changes: list[str] | None, code: int) -> dict[str, Any]:
    seen = report.seen
    return {
        "house-call": __version__,
        "target": report.title,
        "answered": seen.answered,
        "server": seen.server,
        "protocol": seen.protocol,
        "lists": {kind: len(items) for kind, items in seen.lists.items()},
        "findings": [
            {key: getattr(f, key) for key in ("level", "code", "where", "seen", "evidence", "why", "do")}
            for f in report.findings
        ],
        "answer": seen.view,
        "changes": changes,
        "remarks": report.remarks,
        "exit": code,
    }


def _visit(args: argparse.Namespace, command: list[str]) -> int:
    target, call = _target(args, command), _call(args.call)
    # Both files are read before the visit, so that a wrong name costs no time, and an older card is not overwritten first.
    older = read_card(args.against) if args.against else None
    if args.card:
        may_write(args.card)
    report = _run(lambda: visit(target, args.timeout, call))
    changes = None
    if (args.card or older is not None) and not report.seen.whole:
        report.remarks.append("There is no card and no comparison, because the lists could not be read to their ends.")
    elif args.card or older is not None:
        card = make_card(report)
        changes = compare(older, card["definitions"]) if older is not None else None
        if args.card:
            write_card(args.card, card)
    counted = (BROKEN, CONFUSING) if args.strict else (BROKEN,)
    code = FOUND if changes or any(f.level in counted for f in report.findings) else FINE
    if args.json:
        print(json.dumps(_as_json(report, changes, code), indent=2))
    else:
        _print_visit(report, changes)
    return code


def _show(args: argparse.Namespace, command: list[str]) -> int:
    target = _target(args, command)
    report = _run(lambda: glance(target, args.timeout))
    if not report.seen.answered:
        raise WrongUse(f"There is nothing to show: {report.seen.failure} Use visit to find out why.")
    if args.json:
        shown = {"server": report.seen.server, "tools": report.seen.lists.get("tools", []), "whole": report.seen.whole}
        print(json.dumps(shown | {"remarks": report.remarks}, indent=2))
    else:
        _print_show(report)
        print("".join(f"Remark: {safe(remark)}\n" for remark in report.remarks), end="")
    return FINE


def _compare(args: argparse.Namespace) -> int:
    changes = compare(read_card(args.old), read_card(args.new))
    if args.json:
        print(json.dumps({"changes": changes}, indent=2))
    else:
        print("\n".join(changes) or "Nothing has changed in what the server shows. The code behind it can be new.")
    return FOUND if changes else FINE


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    secret.forget()
    for stream in (sys.stdout, sys.stderr):
        with suppress(AttributeError):
            stream.reconfigure(errors="backslashreplace")  # type: ignore[union-attr]
    # Everything after the first -- belongs to the server, also what looks like an option of ours.
    at = argv.index("--") if "--" in argv else len(argv)
    args, command = _parser().parse_args(argv[:at]), argv[at + 1 :]
    try:
        if args.command == "compare":
            return _compare(args)
        code = (_visit if args.command == "visit" else _show)(args, command)
        sys.stdout.flush()
        return code
    except (WrongUse, KeyboardInterrupt) as exc:
        print(f"house-call: {safe(str(exc) or 'Stopped.')}", file=sys.stderr)
        return WRONG
    except OSError:  # the reader of our output, such as `head`, has seen enough
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return WRONG


def run() -> None:
    """The command itself. It does not wait for a check that was given up and is still busy in its thread."""
    code = main()
    with suppress(OSError):
        sys.stdout.flush()
    os._exit(code)
