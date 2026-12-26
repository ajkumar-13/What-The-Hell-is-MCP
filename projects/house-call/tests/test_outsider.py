"""What a reviewer who had not written the rules found with servers of their own: hidden faults, false alarms, long waits."""

from __future__ import annotations

import subprocess
import sys
import time
from collections.abc import Callable
from typing import Any

import anyio
import anyio.abc
import anyio.from_thread
import httpx2
import pytest

from conftest import codes
from house_call import visit as visits

Program = Callable[..., list[str]]
WRITE = "def write(self, message):\n    "


def seen(report: dict[str, Any], code: str) -> dict[str, Any]:
    (finding,) = [finding for finding in report["findings"] if finding["code"] == code]
    return finding


@pytest.mark.parametrize(
    ("body", "words"),
    [
        ("super().write(message | {'id': str(message['id'])})", "and the request has the id"),
        ("super().write(message | {'id': 999}); super().write(message)", "an answer with the id 999, and no request"),
        ("super().write(message); super().write(message)", "and no request is waiting for it"),
        (
            "super().write({'jsonrpc': '2.0', 'id': 7, 'method': 'sampling/createMessage'}); super().write(message)",
            "a request of its own: sampling/createMessage",
        ),
    ],
    ids=["id as text", "unknown id", "twice", "a request"],
)
def test_messages_that_fit_nothing(run: Any, program: Program, body: str, words: str) -> None:
    code, report = run("visit", "--json", server=program(WRITE + body))
    finding = seen(report, "stray-output")
    assert code == 1 and report["lists"] == {"tools": 2}
    assert words in finding["evidence"][0] and finding["where"] == "the wire"


def test_an_older_server_may_ask(run: Any, program: Program) -> None:
    before = "import patients\nPlain = patients.OldRevision"
    body = WRITE + "super().write({'jsonrpc': '2.0', 'id': 7, 'method': 'roots/list'}); super().write(message)"
    assert codes(run("visit", "--json", server=program(body, before=before))[1]) == ["old-revision"]


def test_a_crash_at_a_list_that_was_not_declared(run: Any, program: Program) -> None:
    body = "def list(self, method, cursor):\n    if method == 'prompts/list': sys.exit('no prompts here')\n"
    code, report = run("visit", "--json", server=program(body + "    return super().list(method, cursor)"))
    assert (code, codes(report)) == (1, ["list-fails"])
    assert "stderr: no prompts here" in seen(report, "list-fails")["evidence"]


def test_nothing_seen_is_not_nothing_wrong(run: Any, patient: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from house_call.wire import Tape

    monkeypatch.setattr(Tape, "heard", lambda *_: None)
    code, report = run("visit", "--json", "--card", "never.json", server=patient("plain"))
    assert code == 1 and codes(report) == ["list-fails"] and "no card" in " ".join(report["remarks"])


def test_a_call_when_the_list_has_failed(run: Any, program: Program) -> None:
    body = (
        "def list(self, method, cursor):\n    return {'tools': 5} if method == 'tools/list' else super().list(method, cursor)"
    )
    server = program(body)
    _, report = run("visit", "--json", "--call", "opening_hours", "{}", server=server)
    assert codes(report) == ["list-fails"]  # and no unknown-tool, because nobody knows


@pytest.mark.parametrize("many", [9_000, 25_000])
def test_a_flood_of_small_tools_ends_in_time(run: Any, program: Program, many: int) -> None:
    before = f"MANY = [{{'name': f't{{i}}', 'inputSchema': {{'type': 'object'}}}} for i in range({many})]"
    body = "def list(self, method, cursor):\n    if method != 'tools/list': raise LookupError\n"
    started = time.monotonic()
    code, report = run(
        "visit",
        "--json",
        "--timeout",
        "5",
        server=program(body + "    return {'tools': MANY, 'nextCursor': 'x'}", before=before),
    )
    assert code == 1 and "endless-list" in codes(report)
    assert time.monotonic() - started < 15


def test_a_check_that_takes_too_long_is_given_up(run: Any, patient: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(visits, "check_list", lambda *_: time.sleep(6))
    started = time.monotonic()
    code, report = run("visit", "--json", "--timeout", "1", server=patient("plain"))
    assert code == 1 and "too much to be examined" in seen(report, "list-fails")["seen"]
    assert time.monotonic() - started < 14


def test_the_command_does_not_wait_for_a_check_that_was_given_up(patient: Any) -> None:
    script = "import time\nfrom house_call import cli, visit\nvisit.check_list = lambda *_: time.sleep(60)\ncli.run()"
    started = time.monotonic()
    command = [sys.executable, "-c", script, "visit", "--timeout", "1", "--", *patient("plain")]
    done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert done.returncode == 1 and "list-fails" in done.stdout and not done.stderr
    assert time.monotonic() - started < 30


def test_an_interrupt_while_the_program_is_loading() -> None:
    script = """
import builtins
from house_call.__main__ import start
real = builtins.__import__
def stop(name, *rest):
    if name == "house_call.cli": raise KeyboardInterrupt
    return real(name, *rest)
builtins.__import__ = stop
start()"""
    done = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True)
    assert (done.returncode, done.stderr, done.stdout) == (2, "house-call: Stopped.\n", "")


def test_the_log_of_the_client_stays_silent(program: Program) -> None:
    command = [sys.executable, "-m", "house_call", "visit", "--call", "hours", "{}", "--"]
    body = "def list(self, method, cursor): return {'tools': 5}\ndef call(self, *_): return self.result({'a': 1})"
    done = subprocess.run([*command, *program(body)], capture_output=True)
    assert done.returncode == 1 and done.stderr == b""


def test_a_refusal_that_drips_does_not_hold_the_visit(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each letter comes in time, and the answer to the foreign page never ends."""

    async def drip(stream: Any) -> None:
        async with stream:
            await stream.send(b"HTTP/1.1 403 No\r\nX: ")
            while True:
                await stream.send(b"a")
                await anyio.sleep(0.1)

    async def ask() -> list[Any]:
        findings: list[Any] = []
        listener = await anyio.create_tcp_listener(local_host="127.0.0.1")
        port = listener.extra(anyio.abc.SocketAttribute.local_port)
        async with anyio.create_task_group() as tasks:
            tasks.start_soon(listener.serve, drip)
            findings += await visits._strangers(httpx2.Request("POST", f"http://127.0.0.1:{port}/", content=b"{}"), port, 1)
            tasks.cancel_scope.cancel()
        return findings

    monkeypatch.setattr(visits, "other_address", lambda: None)
    started = time.monotonic()
    with anyio.from_thread.start_blocking_portal() as portal:
        assert portal.call(ask) == []
    assert time.monotonic() - started < 8


def test_show_says_that_a_list_is_not_complete(run: Any, program: Program) -> None:
    body = "def list(self, method, cursor):\n    if cursor: raise LookupError\n"
    server = program(body + "    return super().list(method, cursor) | {'nextCursor': '2'}")
    code, report = run("show", "--json", server=server)
    assert code == 0 and report["whole"] is False and "not everything" in report["remarks"][0] and len(report["tools"]) == 2
    assert "not everything" in run("show", server=server)[1]
