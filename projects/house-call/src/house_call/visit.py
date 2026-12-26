"""One visit: ring twice, look around, and call no tool unasked.

The server is visited two times, each time in a new process or a new connection. The second visit exists only to be
compared with the first. If the user names a tool, it is called once, and then there is no second visit.
"""

from __future__ import annotations

import json
import os
import re
import socket
import tempfile
from collections.abc import Callable, Iterator
from contextlib import AbstractAsyncContextManager, contextmanager, suppress
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import anyio
import httpx2
from mcp import Client
from pydantic import ValidationError

from house_call import secret
from house_call.checks import BROKEN, Finding, check_list, check_stability, check_texts, name_of, once, read_answer, safe
from house_call.config import Target, WrongUse
from house_call.proc import Place, small_environment
from house_call.wire import MAX_BYTES, MAX_STRAYS, Tape, over_http, over_stdio

MAX_PAGES = 100
MAX_ITEMS = 10_000  # definitions in one list
# Each kind of list: its method, the key of the answer, the function of the client, the capability that announces it.
LISTS = {
    "tools": ("tools/list", "tools", "list_tools", "tools"),
    "resources": ("resources/list", "resources", "list_resources", "resources"),
    "templates": ("resources/templates/list", "resourceTemplates", "list_resource_templates", "resources"),
    "prompts": ("prompts/list", "prompts", "list_prompts", "prompts"),
}
METHOD_NOT_FOUND = -32601
STRANGER = "http://house-call.invalid"  # .invalid is reserved, so this can be nobody's page


@dataclass
class Seen:
    """What one connection has shown."""

    tape: Tape = field(default_factory=Tape)
    failure: str = ""  # why there was no connection
    server: dict[str, Any] = field(default_factory=dict)
    protocol: str = ""
    capabilities: dict[str, Any] = field(default_factory=dict)
    lists: dict[str, list[Any]] = field(default_factory=dict)
    whole: bool = False  # every declared list was read to its end
    findings: list[Finding] = field(default_factory=list)
    view: list[str] = field(default_factory=list)  # the answer of the one call

    @property
    def answered(self) -> bool:
        return bool(self.protocol)


@dataclass
class Report:
    title: str
    seen: Seen = field(default_factory=Seen)
    findings: list[Finding] = field(default_factory=list)
    remarks: list[str] = field(default_factory=list)


def flatten(exc: BaseException) -> list[BaseException]:
    """What went wrong, without the groups that the task groups of the SDK put around it."""
    return [inner for one in exc.exceptions for inner in flatten(one)] if isinstance(exc, BaseExceptionGroup) else [exc]


def reasons(exc: BaseException) -> str:
    said = []
    for inner in flatten(exc):
        text = str(inner)
        if isinstance(inner, ValidationError):  # its text quotes the input, and cuts it at any place, also inside a secret
            text = "; ".join(f"{'.'.join(map(str, error['loc']))}: {error['msg']}" for error in inner.errors()[:5])
        said.append(f"{type(inner).__name__}: {text}")
    return safe("; ".join(said), 600)


async def _examine(seconds: float, where: str, check: Callable[..., list[Finding]], *args: Any) -> list[Finding]:
    """Run a check in a thread, so that an interrupt is still heard, and give it up if a server has sent too much."""
    with anyio.move_on_after(max(seconds, 2)):
        return await anyio.to_thread.run_sync(check, *args, abandon_on_cancel=True)
    return [Finding("list-fails", where, "This is too much to be examined in the time that --timeout allows.")]


async def look(wire: AbstractAsyncContextManager[Any], tape: Tape, seconds: float, call: Any, check: bool) -> Seen:
    """Connect as a host does, read each list to its end, and make the one call if there is one.

    Without `check`, the lists are only read, to be shown or compared.
    """
    seen = Seen(tape)
    try:
        with anyio.CancelScope(deadline=anyio.current_time() + seconds) as clock:
            async with Client(wire, read_timeout_seconds=seconds, cache=None) as client:  # type: ignore[arg-type]
                clock.deadline = float("inf")  # each step below has a limit of its own
                bodies = tape.answers.get("server/discover", []) + tape.answers.get("initialize", [])
                hello = [body["result"] for body in bodies if "result" in body]
                about = hello[-1] if hello else {}
                info = about.get("serverInfo") or (about.get("_meta") or {}).get("io.modelcontextprotocol/serverInfo") or {}
                seen.server = {"instructions": about.get("instructions"), **(info if isinstance(info, dict) else {})}
                seen.capabilities = about.get("capabilities") or {}
                seen.protocol = client.protocol_version
                complete = [await _list(client, seen, kind, seconds, check) for kind in LISTS if not tape.ended]
                seen.whole = bool(hello) and len(complete) == len(LISTS) and all(complete)
                if call:
                    await _call(client, seen, call, seconds)
        if clock.cancelled_caught:
            seen.failure = f"No answer within {seconds:g} seconds."
    except Exception as exc:
        # An HTTP connection that breaks leaves the client's block as an exception, at whatever step it was.
        if seen.answered:
            seen.whole = False
            seen.findings.append(Finding("list-fails", "connection", "The connection broke off.", [reasons(exc)]))
        seen.failure = "" if seen.answered else reasons(exc)
    return seen


async def _list(client: Client, seen: Seen, kind: str, seconds: float, check: bool) -> bool:
    """Read one list into `seen`. Returns whether it was read to its end, or need not be read."""
    method, key, function, capability = LISTS[kind]
    declared = seen.capabilities.get(capability) is not None
    answers = seen.tape.answers.setdefault(method, [])
    items: list[Any] = []
    refused = trouble = shown = ""
    code = "list-fails"
    cursor, cursors = None, set()
    with anyio.move_on_after(seconds) as clock:
        for _ in range(MAX_PAGES):
            before = len(answers)
            try:
                await getattr(client, function)(cursor=cursor)
                problem = ""
            except Exception as exc:
                problem = reasons(exc)
            if len(answers) == before:
                trouble, shown = "got no answer", problem
                break
            body = answers[-1]
            if "error" in body:
                if not declared or (kind == "templates" and body["error"]["code"] == METHOD_NOT_FOUND):
                    return True  # as it should be. Templates have no capability of their own that could be missing.
                trouble, shown = "was answered with an error", f"{body['error']['code']}: {body['error']['message']}"
                break
            page = body["result"].get(key)
            if not isinstance(page, list):
                trouble, shown = f"was answered without a list named {key}", str(body["result"])
                break
            items += page
            refused = refused or problem
            if len(items) > MAX_ITEMS:
                code, trouble = "endless-list", f"has more than {MAX_ITEMS:,} entries"
                break
            cursor = body["result"].get("nextCursor")
            if cursor is None:  # an empty text is a cursor like any other
                break
            if not isinstance(cursor, str):
                trouble, shown = "has a cursor that is no text", f'"nextCursor": {cursor!r}'
                break
            if cursor in cursors:
                code, trouble, shown = "endless-list", "comes back to a page that was read already", f'"nextCursor": "{cursor}"'
                break
            cursors.add(cursor)
        else:
            code, trouble = "endless-list", f"has no end after {MAX_PAGES} pages"
            shown = f"{len(items)} {kind} so far"
    if clock.cancelled_caught:
        trouble, shown = f"was not complete within {seconds:g} seconds", f"{len(items)} {kind} so far"
    if seen.tape.flood:
        code, trouble, shown = "endless-list", f"grew beyond {MAX_BYTES:,} bytes", ""
    if code == "endless-list":  # a page that came twice does not make each tool on it a double
        items = once(items[:MAX_ITEMS])
    crashed = trouble and seen.tape.ended  # also without a declaration, a question must not end a server
    if crashed or (trouble and declared):
        seen.findings.append(Finding(code, kind, f"The list of {kind} {trouble}.", [safe(shown, 300)] if shown else []))
    if items and not declared:
        names = ", ".join(name_of(kind, item, i) for i, item in enumerate(items[:5]))
        text = f"The server has {kind}, and does not declare the capability {capability!r}."
        seen.findings.append(Finding("not-declared", kind, text, [safe(names, 200)]))
    if check:
        rest = clock.deadline - anyio.current_time()
        seen.findings += await _examine(rest, kind, check_list, kind, items, "" if trouble else refused)
    if items or declared:
        seen.lists[kind] = items
    return not trouble or not (declared or crashed)


async def _call(client: Client, seen: Seen, call: tuple[str, dict[str, Any]], seconds: float) -> None:
    name, arguments = call
    problem = f"It did not come within {seconds:g} seconds."
    with anyio.move_on_after(seconds):
        try:
            await client.session.call_tool(name, arguments, allow_input_required=True)
            problem = ""
        except Exception as exc:
            problem = reasons(exc)
    body = next(iter(seen.tape.answers.get("tools/call", [])), None)
    tool = next((tool for tool in seen.lists.get("tools", []) if isinstance(tool, dict) and tool.get("name") == name), None)
    if tool is None and any(f.where == "tools" and f.level == BROKEN and f.code != "bad-definition" for f in seen.findings):
        tool = {}  # the list was not read to its end, so nobody knows whether the tool is on it

    def check() -> list[Finding]:
        # Without a list, the client may refuse the answer because of the list.
        findings, seen.view = read_answer(name, body, tool, "" if body and tool == {} else problem)
        return findings

    seen.findings += await _examine(seconds, f"call of {name}", check)


# ---- a server that is started here


async def _start(target: Target, place: Place, seconds: float, call: Any = None, check: bool = False) -> Seen:
    tape = Tape()
    seen = await look(over_stdio(target.argv, place, tape), tape, seconds, call, check)
    if tape.ended and (last := _last_lines(seen)):  # the server went away in the middle, and may have said why
        for finding in seen.findings:
            finding.evidence.extend(last if finding.code in ("list-fails", "call-failed") else [])
    return seen


@contextmanager
def _foreign(target: Target) -> Iterator[Place]:
    """The place that a host gives to a server: nobody's folder, and a small environment."""
    with tempfile.TemporaryDirectory(prefix="house-call-", ignore_cleanup_errors=True) as folder:
        yield Place(target.folder or Path(folder), small_environment(target.env))


def _home(target: Target, host: Place, named: list[str]) -> Place:
    """The folder and the whole environment of the user.

    So the server gets what no host would give it. From here on, it must not repeat a variable that looks like a secret, or
    that its own error has named.
    """
    for name, value in os.environ.items():
        if name in named or (name not in host.env and secret.LOOKS_SECRET.search(name)):
            secret.add(value)
        elif name not in host.env and "@" in value:
            secret.add_address(value)
    return Place(target.folder or Path.cwd(), {**os.environ, **target.env})


def _named(seen: Seen, host: Place) -> list[str]:
    """The variables of the user that the error of a server mentions, and that it did not get."""
    shown = " ".join(_last_lines(seen))
    return [name for name in os.environ if name not in host.env and re.search(rf"\b{re.escape(name)}\b", shown)]


async def _visit_program(target: Target, report: Report, seconds: float, call: Any) -> None:
    with _foreign(target) as host:
        seen = await _start(target, host, seconds, call, check=True)
        place = host
        if not seen.answered:
            named = _named(seen, host)
            home = _home(target, host, named)
            again = await _start(target, home, seconds, call, check=True)
            if not again.answered:
                report.seen = seen
                report.findings += [_failure(seen), *_strays(seen.tape)]
                return
            # It is one of the two, or both. Trying one alone tells which, and that is what the user has to repair.
            if (await _start(target, Place(home.folder, host.env), seconds)).answered:
                reason = "in your folder, also with the small environment. So it is the folder"
            elif (await _start(target, Place(host.folder, home.env), seconds)).answered:
                reason = "with your environment, also in an empty folder. So it is the environment"
            else:
                reason = "only with your folder and your environment together"
            shown = _last_lines(seen) or [seen.failure]
            advice = f"The error names {', '.join(named)}: put it under env in the entry." if named else ""
            text = f"The server did not start as a host starts it. It works {reason}."
            report.findings.append(Finding("not-as-a-host", "start", text, shown, advice))
            seen, place = again, home
        report.seen = seen
        report.findings += [*_strays(seen.tape), *_misfits(seen), *seen.findings]
        # A server that was cut off in the middle of an answer is busy, and says nothing about its manners.
        if seen.tape.lingers and seen.whole and all(finding.code != "call-failed" for finding in seen.findings):
            text = "The server, or a program that it had started, was still running after the end of its input."
            report.findings.append(Finding("stays-running", "end", text, ["It was ended by house-call after 3 seconds."]))
        if seen.whole and not call:  # a tool may change the lists, and that would be a good reason
            report.findings += _compare(seen, await _start(target, place, seconds))


def _failure(seen: Seen) -> Finding:
    tape, shown = seen.tape, _last_lines(seen)
    if tape.exit_code is not None or not tape.methods:
        text = f"The program ended with exit code {tape.exit_code}, before it had answered."
        text = text if tape.methods else "The program could not be started."
        return Finding("does-not-start", "start", text, shown or [seen.failure])
    if rejected := [body["result"] for body in tape.answers.get("server/discover", []) if "result" in body]:
        text = "The client of the SDK did not accept the answer to server/discover."
        return Finding("no-answer", "start", text, [safe(json.dumps(rejected[0], ensure_ascii=False), 400)])
    text = f"The program runs, and does not answer as an MCP server. {seen.failure}"
    return Finding("no-answer", "start", text, shown)


def _last_lines(seen: Seen) -> list[str]:
    lines = [line for line in seen.tape.errors.decode("utf-8", "replace").splitlines() if line.strip()]
    return [f"stderr: {safe(line, 300)}" for line in lines[-6:]]


STRAYS = {
    "line": "The server wrote {} to stdout that {} no message.",
    "mark": "The server put a byte order mark in front of a message.",
    "encoding": "The server wrote a message that is not UTF-8.",
    "split": "The server wrote one message over several lines.",
    "around": "The server wrote something else on the same line as a message.",
    "deep": "The server wrote a correct message that is nested too deeply for the client of the SDK.",
    "unended": "The server wrote text to stdout that has no end of line, so it is no message yet.",
}


def _strays(tape: Tape) -> list[Finding]:
    findings = []
    for kind, text in STRAYS.items():
        if found := [stray.raw for stray in tape.strays if stray.kind == kind]:
            many = f"{len(found)}{' or more' * (len(tape.strays) == MAX_STRAYS)} lines"
            text = text.format("a line", "is") if len(found) == 1 else text.format(many, "are")
            # backslashreplace: the bytes themselves are the evidence if they are no UTF-8
            shown = [safe(raw.decode("utf-8", "backslashreplace").rstrip("\r"), 160) for raw in found[:3]]
            findings.append(Finding("stray-output", "stdout", text, shown))
    return findings


def _misfits(seen: Seen) -> list[Finding]:
    tape, modern = seen.tape, not seen.tape.answers.get("initialize")
    if not (shown := tape.misfits + (tape.requests if modern else [])):  # an older revision lets a server ask
        return []
    text = "The server sent a message that no client expects."
    advice = "Answer each request once, with its id in the same type, and send no requests: 2026-07-28 allows a server none."
    return [Finding("stray-output", "the wire", text, [safe(line, 160) for line in shown[:3]], advice)]


def _compare(first: Seen, second: Seen) -> list[Finding]:
    if not second.answered:
        text = "The server answered at the first visit, and a moment later not any more."
        return [Finding("no-answer", "second visit", text, _last_lines(second) or [second.failure])]
    kinds = [kind for kind in LISTS if kind in first.lists or kind in second.lists]
    return [f for kind in kinds for f in check_stability(kind, first.lists.get(kind, []), second.lists.get(kind, []))]


# ---- a server that runs already


async def _connect(target: Target, seconds: float, call: Any = None, check: bool = False) -> Seen:
    tape = Tape()
    return await look(over_http(target.url or "", target.headers, tape, seconds), tape, seconds, call, check)


async def _visit_address(target: Target, report: Report, seconds: float, call: Any) -> None:
    seen = report.seen = await _connect(target, seconds, call, check=True)
    statuses = seen.tape.statuses
    moved = next((kind for status, kind in statuses if 300 <= status < 400), None)
    if moved:
        text = f"The address leads on to {safe(moved, 200)}. A client may refuse to follow, so give the last address."
        report.remarks.append(text)
    if not seen.answered:
        if statuses and statuses[-1][0] in (401, 403):
            how = "refused the login that was given" if target.headers else "wants a login. Give it with --header-env"
            raise WrongUse(f"The server {how} (HTTP status {statuses[-1][0]}).")
        shown = [f"HTTP status {status}, {safe(kind, 100)}" for status, kind in dict.fromkeys(statuses[-3:])]
        text = "Nothing at this address answers as an MCP server."
        report.findings.append(Finding("no-answer", "start", text, shown or [seen.failure]))
        return
    report.findings += [*_misfits(seen), *seen.findings]
    if seen.whole and not call:
        report.findings += _compare(seen, await _connect(target, seconds))
    address = urlsplit(target.url or "")
    if address.hostname in ("127.0.0.1", "localhost", "::1") and seen.tape.good_request:
        port = address.port or (443 if address.scheme == "https" else 80)
        report.findings += await _strangers(seen.tape.good_request, port, seconds)


async def _strangers(request: httpx2.Request, port: int, seconds: float) -> list[Finding]:
    """Send the first request of the visit once more, as a web page would, and from another address of this computer."""
    findings = []

    async def answers(url: Any, headers: dict[str, str]) -> bool:
        # The limit of the client is one for each read, and a server could send one letter at a time.
        # No proxy from the environment: the question is what this computer lets in.
        with anyio.move_on_after(min(seconds, 5)), suppress(httpx2.HTTPError):
            async with (
                httpx2.AsyncClient(timeout=min(seconds, 5), trust_env=False) as web,
                web.stream("POST", url, content=request.content, headers=headers) as reply,
            ):
                return reply.is_success
        return False

    skip = {"host", "content-length", "connection", "accept-encoding"}
    headers = {name: value for name, value in request.headers.items() if name.lower() not in skip}
    if await answers(request.url, headers | {"Origin": STRANGER}):
        text = "The server on this computer answered a request that claims to come from a foreign web page."
        findings.append(Finding("origin-unchecked", "HTTP", text, [f"Origin: {STRANGER} was answered with success"]))
    # Nothing secret goes to the other address, because another program may be listening there.
    plain = {name: value for name, value in headers.items() if name.lower().startswith(("mcp-", "accept", "content-type"))}
    if (other := other_address()) and await answers(request.url.copy_with(host=other, port=port, userinfo=b""), plain):
        text = "The server also answers at the address that this computer has in the network, without a login."
        findings.append(Finding("open-to-network", "HTTP", text, [f"answered at port {port} of {other}"]))
    return findings


def other_address() -> str | None:
    """The address of this computer in its network. Connecting a UDP socket chooses it, and sends nothing."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 9))  # an address that is reserved for documentation
            address = probe.getsockname()[0]
    except OSError:
        return None
    return None if address.startswith(("127.", "0.")) else address


# ---- the whole


async def visit(target: Target, seconds: float, call: tuple[str, dict[str, Any]] | None = None) -> Report:
    report = Report(target.title, findings=list(target.findings), remarks=list(target.remarks))
    await (_visit_address if target.url else _visit_program)(target, report, seconds, call)
    seen = report.seen
    if seen.answered:
        report.findings += await _examine(seconds, "server", check_texts, "server", seen.server)
        if seen.tape.answers.get("initialize"):
            text = f"The server speaks revision {safe(seen.protocol)}, and did not answer in 2026-07-28."
            shown = ["server/discover brought no result, and initialize did"]
            report.findings.append(Finding("old-revision", "start", text, shown))
        if not seen.whole:
            report.remarks.append("Not every list could be read to its end, so there was no second visit to compare with.")
            if not any(finding.level == BROKEN for finding in report.findings):  # nothing seen is not nothing wrong
                text = "Something went wrong while the lists were read, and house-call cannot say what."
                report.findings.append(Finding("list-fails", "connection", text, _last_lines(seen)))
    # One finding can come from two places, such as a list that is read twice.
    report.findings = list({(f.code, f.where, f.seen, *f.evidence): f for f in report.findings}.values())
    return _without_secrets(report)


def _without_secrets(report: Report) -> Report:
    """The rules have worked on the true text. From here on, everything is written somewhere."""
    seen = report.seen
    seen.server, seen.protocol, seen.failure = map(secret.hide, (seen.server, seen.protocol, seen.failure))
    seen.lists = {kind: secret.hide(items) for kind, items in seen.lists.items()}
    report.title, report.remarks, seen.view = map(secret.hide, (report.title, report.remarks, seen.view))
    hidden = [(f, secret.hide([f.where, f.seen, f.advice, *f.evidence])) for f in report.findings]
    report.findings = [replace(f, where=w, seen=s, advice=a, evidence=shown) for f, (w, s, a, *shown) in hidden]
    return report


async def glance(target: Target, seconds: float) -> Report:
    """One connection and no comparison: enough to show what a model gets."""
    report = Report(target.title, remarks=list(target.remarks))
    if target.url:
        report.seen = await _connect(target, seconds)
    else:
        with _foreign(target) as place:
            report.seen = await _start(target, place, seconds)
            home = _home(target, place, _named(report.seen, place)) if not report.seen.answered else None
        if home and (at_home := await _start(target, home, seconds)).answered:
            report.seen = at_home
            report.remarks.append("The server starts only in your folder or with your environment. Use visit to find out why.")
    if report.seen.answered and not report.seen.whole:
        report.remarks.append("This is not everything: a list could not be read to its end. Use visit to find out why.")
    return _without_secrets(report)
