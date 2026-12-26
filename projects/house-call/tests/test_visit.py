"""Whole visits, with real processes and a real HTTP server."""

from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import psutil
import pytest

import evaluate
from conftest import codes
from house_call import visit as visits
from house_call.proc import Place, find

Program = Callable[..., list[str]]
Run = Callable[..., Any]
CALL = ("--call", "opening_hours", '{"day": "Monday"}')


def test_a_healthy_server_and_one_call(run: Run, patient: Any) -> None:
    code, report = run("visit", "--json", *CALL, server=patient("plain"))
    assert (code, codes(report), report["lists"]) == (0, [], {"tools": 2})
    assert report["answer"] == ['text: {"hours": "9 to 17"}', 'structured: {"hours": "9 to 17"}']


def test_the_text_for_people(run: Run, patient: Any) -> None:
    code, text = run("visit", server=patient("oldrevision"))
    assert code == 0
    assert "old pool 0.9, revision 2025-06-18: 2 tools" in text
    assert "0 BROKEN, 0 CONFUSING, 1 NOTE\nNo finding is no seal of approval" in text


def test_a_tool_that_adds_a_tool_is_a_good_reason(run: Run, program: Program) -> None:
    before = "GROWN = __file__ + '.grown'"
    body = "def call(self, name, arguments):\n    open(GROWN, 'w').close()\n    return super().call(name, arguments)\n"
    body += "def list(self, method, cursor):\n    if os.path.exists(GROWN): self.tools = self.tools[:1]\n"
    body += "    return super().list(method, cursor)"
    server = program(body, before=before)
    assert codes(run("visit", "--json", *CALL, server=server)[1]) == []


def test_no_tool_is_called_that_nobody_named(run: Run, program: Program, folder: Path) -> None:
    server = program(
        "def call(self, name, arguments):\n    open('called', 'w').close()\n    return super().call(name, arguments)"
    )
    assert run("visit", server=server)[0] == 0
    assert not list(folder.glob("called"))


def test_a_server_that_needs_the_folder(run: Run, program: Program, folder: Path) -> None:
    server = program("tools_file = open('tools.txt')")
    (folder / "tools.txt").touch()
    code, report = run("visit", "--json", server=server)
    assert (code, codes(report)) == (1, ["not-as-a-host"])
    assert "it is the folder" in report["findings"][0]["seen"]


def test_a_server_that_needs_a_variable(run: Run, program: Program, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("POOL_KEY", "x")
    _, report = run("visit", "--json", server=program("key = os.environ['POOL_KEY']"))
    assert "it is the environment" in report["findings"][0]["seen"]
    assert report["findings"][0]["do"] == "The error names POOL_KEY: put it under env in the entry."


def test_a_server_that_needs_both(run: Run, program: Program, folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("POOL_KEY", "x")
    (folder / "tools.txt").touch()
    _, report = run("visit", "--json", server=program("key = os.environ['POOL_KEY']\ntools_file = open('tools.txt')"))
    assert "together" in report["findings"][0]["seen"]
    code, text = run("show", server=program("tools_file = open('tools.txt')"))
    assert code == 0 and "starts only in your folder" in text


def test_a_command_that_does_not_exist(run: Run, folder: Path) -> None:
    code, report = run("visit", "--json", server=["no-such-program-anywhere"])
    assert (code, codes(report)) == (1, ["does-not-start"])
    assert "was not found" in report["findings"][0]["evidence"][0]
    code, text = run("show", server=["no-such-program-anywhere"])
    assert code == 2 and "Use visit to find out why" in text


def test_a_program_that_never_answers_leaves_nothing(run: Run, patient: Any) -> None:
    started = time.monotonic()
    code, report = run("visit", "--json", "--timeout", "1", server=patient("stuck"))
    assert (code, codes(report)) == (1, ["no-answer"])
    assert time.monotonic() - started < 8
    assert not helpers()


def helpers() -> list[int]:
    found = []
    for process in psutil.process_iter():
        try:
            line = process.cmdline()
        except psutil.Error:
            continue
        if "import time; time.sleep(120)" in line and str(evaluate.PATIENTS) in line:
            found.append(process.pid)
    return found


def test_a_helper_that_stays_is_found_and_ended(run: Run, patient: Any) -> None:
    code, report = run("visit", "--json", server=patient("stays"))
    assert (code, codes(report)) == (0, ["stays-running"])
    assert run("visit", "--json", "--strict", server=patient("stays"))[0] == 1
    assert not helpers()


def test_a_server_that_dies_at_a_list(run: Run, program: Program) -> None:
    server = program("def list(self, method, cursor):\n    print('no such table', file=sys.stderr)\n    os._exit(3)")
    code, report = run("visit", "--json", server=server)
    assert (code, codes(report)) == (1, ["list-fails"])
    assert "stderr: no such table" in report["findings"][0]["evidence"]
    assert any("no second visit" in remark for remark in report["remarks"])


def test_a_server_that_starts_only_once(run: Run, program: Program) -> None:
    server = program(
        "if os.path.exists(__file__ + '.lock'): sys.exit('already running')\nopen(__file__ + '.lock', 'w').close()"
    )
    _, report = run("visit", "--json", server=server)
    assert codes(report) == ["no-answer"] and report["findings"][0]["evidence"] == ["stderr: already running"]


@pytest.mark.parametrize(
    ("body", "code", "words"),
    [
        ("return {'tools': 'none'}", "list-fails", "without a list"),
        ("return {'tools': [], 'nextCursor': 5}", "list-fails", "cursor that is no text"),
        ("time.sleep(9)", "list-fails", "within 2 seconds"),
        ("return {'tools': [5]}", "bad-definition", "not valid"),
        ("return {'tools': [tool('x' * 9000000 + str(i)) for i in range(5)]}", "endless-list", "bytes"),
        ("self.put(b'x' * 1000 * 1000 * 40)", "endless-list", "bytes"),
    ],
)
def test_lists_that_no_client_can_use(run: Run, program: Program, body: str, code: str, words: str) -> None:
    server = program(f"def list(self, method, cursor):\n    if method != 'tools/list': raise LookupError\n    {body}")
    exit_code, report = run("visit", "--json", "--timeout", "2", server=server)
    assert exit_code == 1 and code in codes(report)
    assert any(words in finding["seen"] for finding in report["findings"])


def test_an_odd_introduction(run: Run, program: Program) -> None:
    server = program("def hello(self): return super().hello() | {'capabilities': []}")
    _, report = run("visit", "--json", server=server)
    assert codes(report) == ["no-answer"] and "did not accept" in report["findings"][0]["seen"]
    server = program("def hello(self): return super().hello() | {'serverInfo': ['pool'], 'instructions': 'Hi\\x1b[2J'}")
    code, text = run("visit", server=server)
    assert code == 0 and "(no name)" in text and "hidden-characters" in text


def test_a_flood_of_lines_and_a_farewell(run: Run, program: Program) -> None:
    body = "def list(self, method, cursor):\n    self.put(b'hello\\n' * 5000)\n    return super().list(method, cursor)"
    _, report = run("visit", "--json", server=program(body))
    assert codes(report) == ["stray-output"] and "40 or more lines" in report["findings"][0]["seen"]
    server = program("def run(self):\n    super().run()\n    print('Goodbye')")
    assert codes(run("visit", "--json", server=server)[1]) == []  # nobody listens any more


def test_a_call_that_comes_too_late_and_one_that_asks(run: Run, program: Program) -> None:
    _, report = run(
        "visit", "--json", "--timeout", "2", *CALL, server=program("def call(self, name, arguments): time.sleep(9)")
    )
    assert codes(report) == ["call-failed"]
    asking = "return {'resultType': 'input_required', 'requestState': 'x', 'inputRequests': {'q': ASK}}"
    ask = "ASK = {'method': 'elicitation/create', 'params': {'mode': 'form', 'message': 'Sure?', 'requestedSchema': {}}}"
    _, report = run("visit", "--json", *CALL, server=program(f"def call(self, name, arguments): {asking}", before=ask))
    assert codes(report) == [] and "house-call does not answer" in report["answer"][0]


def test_a_secret_is_in_no_output(run: Run, folder: Path) -> None:
    text = (
        "import os, sys\n"
        f"sys.path.insert(0, {str(evaluate.PROJECT / 'scripts')!r})\n"
        "from patients import Plain, tool\n"
        "key = os.environ['POOL_KEY']\n"
        "print('key is', key, flush=True)\n"
        "it = Plain(); it.tools = [tool('t', 'Uses ' + key + ' on one day.')]\n"
        "it.run()\n"
    )
    (folder / "leaky.py").write_text(text, encoding="utf-8")
    entry = {"command": sys.executable, "args": [str(folder / "leaky.py")], "env": {"POOL_KEY": "tr0ub4dor&3"}}
    (folder / "servers.json").write_text(json.dumps({"mcpServers": {"pool": entry}}), encoding="utf-8")
    code, report = run("visit", "--json", "--config", "servers.json", "--card", "card.json")
    assert code == 1 and "key is [hidden]" in report["findings"][0]["evidence"]
    assert "tr0ub4dor" not in json.dumps(report) + (folder / "card.json").read_text(encoding="utf-8")
    assert "Uses [hidden] on" in (folder / "card.json").read_text(encoding="utf-8")


def test_cards(run: Run, program: Program, folder: Path) -> None:
    server = program("")
    assert run("visit", "--card", "a.json", server=server)[0] == 0
    code, text = run("visit", "--against", "a.json", server=server)
    assert code == 0 and "The code behind it can be new" in text
    server = program(
        "def list(self, method, cursor):\n    return {'tools': [tool('lane_plan', 'List the full lanes on one day.')]}"
    )
    code, report = run("visit", "--json", "--against", "a.json", "--card", "b.json", server=server)
    assert code == 1 and codes(report) == []
    assert report["changes"][0] == "tool opening_hours: gone"
    code, text = run("compare", "a.json", "b.json")
    assert code == 1 and "[-free-]{+full+} lanes" in text
    assert run("compare", "a.json", "a.json")[0] == 0
    assert run("compare", "--json", "a.json", "b.json")[1] == {"changes": report["changes"]}
    broken = program("def list(self, method, cursor): raise LookupError")
    code, text = run("visit", "--against", "a.json", "--card", "c.json", server=broken)
    assert code == 1 and "no card and no comparison" in text and not (folder / "c.json").exists()


def test_show(run: Run, patient: Any) -> None:
    code, text = run("show", server=patient("painter"))
    assert code == 0 and "\x1b" not in text and "\\x1b[1A" in text
    assert (
        '    List the free lanes of the pool on one day.\n    input schema: {"type": "object", "properties": {"day": {' in text
        and 'annotations: {"readOnlyHint": true}' in text
    )
    assert "3 tools, " in text and "roughly" in text
    assert len(run("show", "--json", server=patient("plain"))[1]["tools"]) == 2


# ---- HTTP


@pytest.fixture
def web(tmp_path: Path) -> Any:
    with evaluate.workshop() as folder:
        yield lambda name: evaluate.web(folder, name)


@pytest.mark.parametrize(
    ("name", "path", "found"),
    [("web", "", []), ("trusting", "", ["origin-unchecked"]), ("elsewhere", "", ["no-answer"]), ("slash", "/", [])],
)
def test_addresses(run: Run, web: Any, name: str, path: str, found: list[str]) -> None:
    with web(name) as port:
        code, report = run("visit", "--json", "--url", f"http://127.0.0.1:{port}/mcp{path}")
    assert codes(report) == found and code == (found == ["no-answer"])
    assert bool(report["remarks"]) == bool(path)


@pytest.mark.skipif(sys.platform == "darwin", reason="macOS has only one loopback address")
def test_a_server_that_is_open_to_the_network(run: Run, web: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(visits, "other_address", lambda: "127.0.0.2")
    with web("exposed") as port:
        _, report = run("visit", "--json", "--url", f"http://127.0.0.1:{port}/mcp")
    assert codes(report) == ["open-to-network"]


def test_the_other_address_is_no_loopback() -> None:
    assert not str(visits.other_address()).startswith("127.")


@pytest.fixture
def odd_web() -> Any:
    """A web server that gives one answer to everything, and remembers the headers that it got."""
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class Odd(BaseHTTPRequestHandler):
        status, sent, body = 200, {"Content-Type": "application/json"}, b"{}"
        got: list[Any] = []  # noqa: RUF012

        def do_POST(self) -> None:
            self.rfile.read(int(self.headers["Content-Length"]))
            self.got.append(self.headers)
            self.send_response(self.status)
            for name, value in self.sent.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(self.body)

        def log_message(self, format: str, *args: Any) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Odd)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield Odd, f"http://127.0.0.1:{server.server_port}/mcp"
    server.shutdown()
    server.server_close()


def test_a_login(run: Run, odd_web: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    odd, url = odd_web
    odd.status, odd.got = 401, []
    code, text = run("visit", "--url", url)
    assert code == 2 and "--header-env" in text
    monkeypatch.setenv("TOKEN", "Bearer letmein12345")
    code, text = run("visit", "--url", url, "--header-env", "Authorization=TOKEN")
    assert code == 2 and "refused the login" in text and "letmein" not in text
    assert odd.got[-1]["Authorization"] == "Bearer letmein12345"


def test_a_page_that_is_no_server_and_a_packed_bomb(run: Run, odd_web: Any) -> None:
    import gzip

    odd, url = odd_web
    odd.status, odd.sent, odd.body = 200, {"Content-Type": "text/html"}, b"<h1>Welcome</h1>"
    code, report = run("visit", "--json", "--url", url)
    assert (code, codes(report)) == (1, ["no-answer"]) and "text/html" in report["findings"][0]["evidence"][0]
    odd.sent, odd.body = {"Content-Type": "application/json", "Content-Encoding": "gzip"}, gzip.compress(b" " * 10**8)
    code, report = run("visit", "--json", "--timeout", "5", "--url", url)
    assert (code, codes(report)) == (1, ["no-answer"])
    odd.sent, odd.body = {"Content-Type": "application/json"}, b" " * 40_000_000
    assert codes(run("visit", "--json", "--timeout", "5", "--url", url)[1]) == ["no-answer"]


def test_a_connection_that_breaks_off(run: Run, odd_web: Any) -> None:
    from patients import Plain

    odd, url = odd_web

    def post(self: Any) -> None:
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if request["method"] == "server/discover":
            self.body = json.dumps(Plain().answer(request)).encode()
            self.sent = {"Content-Type": "application/json", "Content-Length": str(len(self.body))}
        else:
            self.sent = {"Content-Type": "application/json", "Content-Length": "5000"}
        self.send_response(200)
        for name, value in self.sent.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(self.body)

    odd.do_POST = post
    code, report = run("visit", "--json", "--timeout", "3", "--url", url)
    assert code == 1 and codes(report)[0] == "list-fails" and report["server"]["name"] == "pool"


def test_nothing_listens(run: Run) -> None:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    code, report = run("visit", "--json", "--url", f"http://127.0.0.1:{port}/mcp")
    assert (code, codes(report)) == (1, ["no-answer"])


# ---- wrong use, and interrupts


@pytest.mark.parametrize(
    ("args", "words"),
    [
        (["visit"], "Name one server"),
        (["visit", "--url", "http://h", "--config", "x"], "Name one server"),
        (["visit", "--url", "h"], "no address"),
        (["visit", "--header-env", "A=B", "--config", "x"], "belongs to --url"),
        (["visit", "--name", "x", "--url", "http://h"], "belongs to --config"),
        (["visit", "--call", "t", "[1]", "--url", "http://h"], "JSON object"),
        (["visit", "--call", "t", "{", "--url", "http://h"], "no valid JSON"),
        (["visit", "--card", "no/where.json", "--url", "http://h"], "no such folder"),
        (["visit", "--against", "none.json", "--url", "http://h"], "cannot be read"),
        (["compare", "a", "b"], "cannot be read"),
    ],
)
def test_wrong_use(run: Run, folder: Path, args: list[str], words: str) -> None:
    code, text = run(*args)
    assert code == 2 and words in text


@pytest.mark.parametrize("args", [["visit", "--timeout", "nan"], ["visit", "--timeout", "0"], ["visit", "--strikt"], []])
def test_wrong_options(run: Run, args: list[str]) -> None:
    with pytest.raises(SystemExit) as stop:
        run(*args)
    assert stop.value.code == 2


def test_an_interrupt_ends_everything(run: Run, patient: Any) -> None:
    timer = threading.Timer(1.5, lambda: [signal.raise_signal(signal.SIGINT) for _ in range(3)])
    timer.start()
    code, text = run("visit", server=patient("stuck"))
    assert code == 2 and "Stopped." in text
    assert not helpers()


def test_a_reader_that_has_seen_enough(patient: Any) -> None:
    command = [sys.executable, "-m", "house_call", "visit", "--json", "--", *patient("plain")]
    visit = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert visit.stdout and visit.stderr
    visit.stdout.close()
    assert b"Traceback" not in visit.stderr.read()
    assert visit.wait() == 2


def test_programs_are_found_as_a_host_finds_them(folder: Path) -> None:
    suffix = ".cmd" if sys.platform == "win32" else ""
    tool = folder / f"pool{suffix}"
    tool.write_text("@echo off\n" if suffix else "#!/bin/sh\n", encoding="utf-8")
    tool.chmod(0o755)
    assert find("pool", Place(folder, {"PATH": os.pathsep.join([".", ""])})) is None  # not from the current folder
    (folder / "pool").touch()  # npm puts such a script for another shell beside each command
    assert str(find("pool", Place(folder, {"PATH": str(folder)}))).endswith(f"pool{suffix}")
    assert find(f"./pool{suffix}", Place(folder, {}))


@pytest.mark.skipif(sys.platform != "win32", reason="a batch file")
def test_a_batch_file_as_a_command(run: Run, folder: Path, patient: Any) -> None:
    program, script, name = patient("plain")
    (folder / "pool server.cmd").write_text(f'@"{program}" "{script}" %1\n', encoding="oem")
    assert run("visit", server=[str(folder / "pool server.cmd"), name])[0] == 0
