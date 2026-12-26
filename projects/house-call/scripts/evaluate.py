"""Measure what docs/EVALUATION.md promises, and write that file.

    python scripts/evaluate.py faulty                  # 36 planted faults and two healthy servers, about four minutes
    python scripts/evaluate.py endings                 # 50 visits that are ended at random moments, six to nine minutes
    python scripts/evaluate.py healthy FILE [NAME ...]  # other people's servers, from a host's configuration file
    python scripts/evaluate.py write                   # docs/EVALUATION.md from docs/EVALUATION.json

A second word chooses one area of the faults, or one kind of ending. Each run replaces only its own part of the JSON file.
"""

from __future__ import annotations

import asyncio
import json
import os
import random
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psutil

PROJECT = Path(__file__).resolve().parent.parent
RESULTS = PROJECT / "docs" / "EVALUATION.json"
PAGE = PROJECT / "docs" / "EVALUATION.md"
PATIENTS = PROJECT / "scripts" / "patients.py"
CALL = ["--call", "opening_hours", '{"day": "Monday"}']
WINDOWS = sys.platform == "win32"


@dataclass(frozen=True)
class Planted:
    fault: str
    area: str
    patient: str
    code: str = ""  # the finding that names the fault; empty for a miss that was announced
    word: str = ""  # and a word that its sentence must hold, where one code covers several faults
    call: tuple[str, ...] = ()
    http: bool = False


PLANTED = (
    Planted("relative path", "start", "folder", "not-as-a-host", "it is the folder"),
    Planted("variable of the author", "start", "variable", "not-as-a-host", "it is the environment"),
    Planted("missing package", "start", "package", "does-not-start", "exit code 1"),
    Planted("not an MCP server", "start", "silent", "no-answer"),
    Planted("wrong key in the file", "start", "plain", "config-entry", "'servers'"),
    Planted("helper left behind", "start", "stays", "stays-running"),
    Planted("greeting", "wire", "greeting", "stray-output", "a line"),
    Planted("forgotten print", "wire", "debugging", "stray-output", "no message"),
    Planted("byte order mark", "wire", "mark", "stray-output", "byte order mark"),
    Planted("indented JSON", "wire", "indented", "stray-output", "several lines"),
    Planted("old code page", "wire", "codepage", "stray-output", "not UTF-8"),
    Planted("progress on the same line", "wire", "progress", "stray-output", "same line"),
    Planted("cursor in a circle", "lists", "circle", "endless-list", "read already"),
    Planted("pages without end", "lists", "endless", "endless-list", "no end"),
    Planted("another order each time", "lists", "shuffled", "unstable-list", "another order"),
    Planted("two tools, one name", "lists", "twins", "duplicate-name"),
    Planted("declared, and not there", "lists", "promised", "list-fails", "prompts"),
    Planted("there, and not declared", "lists", "undeclared", "not-declared", "tools"),
    Planted("arguments as a list", "lists", "array", "bad-definition", "root of the input schema"),
    Planted("no description", "texts", "wordless", "no-description"),
    Planted("a parameter called q", "texts", "riddle", "vague-parameter"),
    Planted("reads and destroys", "texts", "hints", "contradicting-hints"),
    Planted("invisible sentence", "texts", "invisible", "hidden-characters"),
    Planted("cursor movements", "texts", "painter", "hidden-characters"),
    Planted("range in words", "texts", "words"),
    Planted("orders to the model", "texts", "orders"),
    Planted("object address", "results", "address", "opaque-answer", "memory", tuple(CALL)),
    Planted("JSON in a string", "results", "packed", "opaque-answer", "packed into a string", tuple(CALL)),
    Planted("broken promise", "results", "unkept", "broken-answer", "does not fit", tuple(CALL)),
    Planted("failure with a flag", "results", "failing", "call-failed", "isError", tuple(CALL)),
    Planted("success for any name", "results", "agreeable", "unknown-tool", "", ("--call", "no_such_tool", "{}")),
    Planted("failure without a flag", "results", "quiet", call=tuple(CALL)),
    Planted("foreign web page", "HTTP", "trusting", "origin-unchecked", http=True),
    Planted("open to the network", "HTTP", "exposed", "open-to-network", http=True),
    Planted("another path", "HTTP", "elsewhere", "no-answer", http=True),
    Planted("slash too many", "HTTP", "slash", http=True),
)
HEALTHY = (
    Planted("healthy, stdio", "healthy", "plain", call=tuple(CALL)),
    Planted("healthy, HTTP", "healthy", "web", http=True),
)
# The second loopback address stands for the network: see patients.py.
EXPOSED = """
import sys
import house_call.visit
from house_call.cli import main

house_call.visit.other_address = lambda: "127.0.0.2"
sys.exit(main())
"""


@contextmanager
def workshop() -> Iterator[Path]:
    """A folder with a space and a letter that is not ASCII, because somebody's home folder has both."""
    folder = Path(tempfile.mkdtemp(prefix="häuser am See "))
    try:
        shutil.copy(PATIENTS, folder)
        (folder / "hours.txt").write_text("9 to 17", encoding="utf-8")
        yield folder
    finally:
        shutil.rmtree(folder, ignore_errors=True)


@contextmanager
def web(folder: Path, patient: str) -> Iterator[int]:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = subprocess.Popen([sys.executable, str(folder / "patients.py"), patient, str(port)])
    try:
        for _ in range(100):
            with socket.socket() as probe:
                if probe.connect_ex(("127.0.0.1", port)) == 0:
                    break
            time.sleep(0.1)
        yield port
    finally:
        server.kill()
        server.wait()


def visited(folder: Path, planted: Planted, port: int) -> dict[str, Any]:
    program = [sys.executable, "-m", "house_call"]
    if planted.patient == "exposed":
        program = [sys.executable, "-c", EXPOSED]
    if planted.http:
        where = ["--url", f"http://127.0.0.1:{port}/mcp{'/' * (planted.patient == 'slash')}"]
    elif planted.code == "config-entry":
        file = folder / ".vscode" / "mcp.json"
        file.parent.mkdir()
        entry = {"type": "stdio", "command": sys.executable, "args": [str(folder / "patients.py"), planted.patient]}
        file.write_text(json.dumps({"mcpServers": {"pool": entry}}), encoding="utf-8")
        where = ["--config", str(file)]
    else:
        where = ["--", sys.executable, str(folder / "patients.py"), planted.patient]
    command = [*program, "visit", "--json", "--timeout", "15", *planted.call, *where]
    done = subprocess.run(command, cwd=folder, env={**os.environ, "POOL_KEY": "letmein"}, capture_output=True, text=True)
    if not done.stdout:
        raise SystemExit(f"{planted.fault}: {done.stderr}")
    return json.loads(done.stdout)


def quick_check(folder: Path, planted: Planted, port: int) -> str:
    """What many people do first: connect with the SDK, list the tools, and see whether something is raised."""
    where = str(port) if planted.http else ""
    slash = "/" * (planted.patient == "slash")
    command = [sys.executable, str(Path(__file__)), "--quick", str(folder / "patients.py"), planted.patient, where, slash]
    done = subprocess.run(command, cwd=folder, env={**os.environ, "POOL_KEY": "letmein"}, capture_output=True, text=True)
    return "" if done.returncode == 0 else (done.stderr.strip().splitlines() or ["failed"])[-1].strip(" |")[:160]


async def _quick(script: str, patient: str, port: str, slash: str) -> None:
    from mcp import Client, StdioServerParameters

    server = (
        f"http://127.0.0.1:{port}/mcp{slash}" if port else StdioServerParameters(command=sys.executable, args=[script, patient])
    )
    async with asyncio.timeout(15), Client(server, read_timeout_seconds=15) as client:
        await client.list_tools()


def faulty(area: str | None) -> list[dict[str, Any]]:
    rows = []
    for planted in PLANTED + HEALTHY:
        if area and planted.area != area:
            continue
        with workshop() as folder, web(folder, planted.patient) if planted.http else nothing() as port:
            report = visited(folder, planted, port)
            quick = quick_check(folder, planted, port)
        findings = report["findings"]
        named = [f for f in findings if f["code"] == planted.code and planted.word in f["seen"]]
        rows.append(
            {
                "fault": planted.fault,
                "area": planted.area,
                "announced as missed": not planted.code and planted.area != "healthy",
                "quick check": quick,
                "house-call": [f["code"] for f in findings],
                "right": bool(named) and len(findings) == len(named),
                "said": named[0]["seen"] if named else (report["remarks"] or [""])[0],
            }
        )
        print(f"{planted.area:<8} {planted.fault:<26} quick: {'x' if quick else '-'}  house-call: {rows[-1]['house-call']}")
    return rows


@contextmanager
def nothing() -> Iterator[int]:
    yield 0


# ---- the endings


def left_behind(folder: Path) -> list[psutil.Process]:
    found = []
    for process in psutil.process_iter():
        try:
            if any(folder.name in part for part in process.cmdline()):
                found.append(process)
        except psutil.Error:
            continue
    return found


def _kill(visit: int, victim: str, later: float) -> bool:
    """Kill the server, or house-call, and say whether there was one.

    A server lives for less than a second in each visit. So this is called again until it meets one, and it looks only at
    the family of the visit, because a look at all processes takes longer than that. `later` lets the server get on a bit.
    """
    found = []
    with suppress(psutil.Error):
        for process in [psutil.Process(visit), *psutil.Process(visit).children(recursive=True)]:
            line = " ".join(process.cmdline())
            if victim in line and ("house_call" in line) == (victim == "house_call"):
                found.append(process)
    if not found:
        return False
    time.sleep(later)
    alive = [process for process in found if process.is_running()]
    for process in alive:
        with suppress(psutil.Error):
            process.kill()
    return bool(alive)


def endings(only: str | None) -> list[dict[str, Any]]:
    chance = random.Random(20261226)
    rows = []
    # The last ten were not promised: house-call itself is killed, and only Windows ends the rest of the job then.
    kinds = [("timeout", "kill of the server", "interrupt")[number % 3] for number in range(50)]
    for how in kinds + ["house-call itself killed"] * (10 if WINDOWS else 0):
        earliest, latest = {"timeout": (0.1, 1.5), "kill of the server": (0.2, 2.0)}.get(how, (0.6, 6.0))
        moment = round(chance.uniform(earliest, latest), 2)
        if only and not how.startswith(only):
            continue
        with workshop() as folder:
            note = folder / "helpers.txt"
            note.touch()
            hit = how == "timeout"
            patient, seconds = ("stuck", moment) if how == "timeout" else ("stays", 30)
            command = [sys.executable, "-m", "house_call", "visit", "--json", "--timeout", str(seconds)]
            command += ["--", sys.executable, str(folder / "patients.py"), patient]
            options: dict[str, Any] = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if sys.platform == "win32" else {}
            visit = subprocess.Popen(command, cwd=folder, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **options)
            time.sleep(0 if how == "timeout" else moment)
            if "kill" in how:
                victim = "house_call" if "itself" in how else "patients.py stays"
                while not hit and visit.poll() is None:
                    hit = _kill(visit.pid, victim, moment % 0.15)
            elif how == "interrupt" and visit.poll() is None:
                hit = True
                visit.send_signal(signal.CTRL_BREAK_EVENT if WINDOWS else signal.SIGINT)  # type: ignore[attr-defined]
            visit.communicate(timeout=60)
            left = left_behind(folder)
            helpers = len(note.read_text(encoding="utf-8").splitlines())
            for process in left:
                process.kill()
            row = {"how": how, "after": moment, "hit": hit, "helpers": helpers, "exit": visit.returncode, "left": len(left)}
            rows.append(row)
            print(rows[-1])
    return rows


# ---- servers of others


def healthy(file: str, names: list[str]) -> list[dict[str, Any]]:
    """Each server in FILE is visited once, without a call. The findings are printed in full for the judgement by hand."""
    rows = []
    for name in names or json.loads(Path(file).read_text(encoding="utf-8"))["mcpServers"]:
        command = [sys.executable, "-m", "house_call", "visit", "--json", "--timeout", "45", "--config", file, "--name", name]
        done = subprocess.run(command, capture_output=True, text=True)
        if not done.stdout:
            raise SystemExit(f"{name}: {done.stderr}")
        report = json.loads(done.stdout)
        count = {level: sum(f["level"] == level for f in report["findings"]) for level in ("BROKEN", "CONFUSING", "NOTE")}
        codes = sorted({f["code"] for f in report["findings"]})
        rows.append({"server": name, "protocol": report["protocol"], "lists": report["lists"], **count, "codes": codes})
        print(json.dumps(rows[-1]))
        for f in report["findings"]:
            print("   ", f["level"], f["code"], f["where"], "|", f["seen"], "|", f["evidence"])
    return rows


# ---- the page


def store(part: str, key: str, rows: list[dict[str, Any]]) -> None:
    """Rows of this run replace the older ones with the same key, and the others stay."""
    data = json.loads(RESULTS.read_text(encoding="utf-8")) if RESULTS.exists() else {}
    fresh = {json.dumps([row[k] for k in key.split()]) for row in rows}
    kept = [row for row in data.get(part, []) if json.dumps([row[k] for k in key.split()]) not in fresh]
    data[part] = kept + rows
    data["machine"] = f"{'Windows 10' if WINDOWS else sys.platform}, Python {sys.version.split()[0]}"
    RESULTS.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")


def numbers(data: dict[str, Any]) -> dict[str, Any]:
    planted = [row for row in data["faulty"] if row["area"] != "healthy"]
    noticed = [row for row in planted if row["house-call"]]
    others = data["healthy"]
    return {
        "planted": len(planted),
        "quick": sum(bool(row["quick check"]) for row in planted),
        "noticed": len(noticed),
        "right": sum(row["right"] for row in planted),
        "announced": sum(row["announced as missed"] and not row["house-call"] for row in planted),
        "clean": sum(not row["house-call"] for row in data["faulty"] if row["area"] == "healthy"),
        "others": len(others),
        "others_broken": sum(bool(row["BROKEN"]) for row in others),
        "others_confusing": sum(row["CONFUSING"] for row in others),
        "endings": sum("itself" not in row["how"] for row in data["endings"]),
        "hit": sum(row["hit"] for row in data["endings"] if "itself" not in row["how"]),
        "helped": sum(bool(row["helpers"]) for row in data["endings"]),
        "left": sum(row["left"] for row in data["endings"]),
        "machine": data["machine"],
    }


def write() -> None:
    data = json.loads(RESULTS.read_text(encoding="utf-8"))
    count = numbers(data)
    faults = "| Area | Planted fault | Quick check | `house-call` | Right |\n|---|---|---|---|---|\n"
    order = {planted.fault: i for i, planted in enumerate(PLANTED + HEALTHY)}
    for row in sorted(data["faulty"], key=lambda row: order[row["fault"]]):
        codes = ", ".join(f"`{code}`" for code in row["house-call"]) or "nothing"
        right = (
            "healthy"
            if row["area"] == "healthy"
            else "yes"
            if row["right"]
            else "missed, as announced"
            if row["announced as missed"]
            else "no"
        )
        faults += f"| {row['area']} | {row['fault']} | {'noticed' if row['quick check'] else 'nothing'} | {codes} | {right} |\n"
    others = "| Server | Revision | Tools | BROKEN | CONFUSING | NOTE |\n|---|---|---|---|---|---|\n"
    for row in data["healthy"]:
        cells = [row["server"], row["protocol"], row["lists"].get("tools", 0), row["BROKEN"], row["CONFUSING"], row["NOTE"]]
        others += f"| {' | '.join(map(str, cells))} |\n"
    ends = "| Ended by | Visits | Ended in time | A helper had been started | Processes left |\n|---|---|---|---|---|\n"
    for how in dict.fromkeys(row["how"] for row in data["endings"]):
        rows = [row for row in data["endings"] if row["how"] == how]
        helped = sum(bool(row["helpers"]) for row in rows)
        hit = sum(row["hit"] for row in rows)
        ends += f"| {how} | {len(rows)} | {hit} | {helped} | {sum(row['left'] for row in rows)} |\n"
    text = (PROJECT / "scripts" / "evaluation-notes.md").read_text(encoding="utf-8")
    for name, value in (count | {"faults_table": faults, "others_table": others, "endings_table": ends}).items():
        text = text.replace("{" + name + "}", str(value))
    head = "# Evaluation\n\nWritten by `scripts/evaluate.py` from `EVALUATION.json` and `scripts/evaluation-notes.md`. "
    head += "Do not edit it here.\n\n"
    PAGE.write_text(head + text, encoding="utf-8", newline="\n")


def main() -> None:
    what, *rest = sys.argv[1:] or ["help"]
    if what == "--quick":
        asyncio.run(_quick(*rest))
    elif what == "faulty":
        store("faulty", "fault", faulty(rest[0] if rest else None))
    elif what == "endings":
        store("endings", "how after", endings(rest[0] if rest else None))
    elif what == "healthy" and rest:
        store("healthy", "server", healthy(rest[0], rest[1:]))
    elif what == "write":
        write()
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
