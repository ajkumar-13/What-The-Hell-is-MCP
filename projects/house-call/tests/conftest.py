"""Real processes and a real HTTP server, in a folder whose name has spaces and letters that are not ASCII."""

from __future__ import annotations

import json
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

import evaluate
from house_call import cli, secret
from house_call.proc import OPEN

HEAD = f"""
import sys, time, os, json
sys.path.insert(0, {str(evaluate.PROJECT / "scripts")!r})
from patients import Plain, tool
"""


@pytest.fixture(autouse=True)
def nothing_left() -> Iterator[None]:
    secret.forget()
    yield
    assert not OPEN


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The folder of the user, which is the current one."""
    place = tmp_path / "Käthes Dienste für alle"
    place.mkdir()
    monkeypatch.chdir(place)
    return place


@pytest.fixture
def program(folder: Path) -> Callable[..., list[str]]:
    """Write a server from the lines of a class body, and give its command."""

    def write(body: str, name: str = "server.py", before: str = "") -> list[str]:
        lines = "\n".join(f"    {line}" for line in body.strip("\n").splitlines())
        text = f"{HEAD}\n{before}\nclass It(Plain):\n    pass\n{lines}\nIt().run()\n"
        path = folder / name
        path.write_text(text, encoding="utf-8")
        return [sys.executable, str(path)]

    return write


@pytest.fixture
def patient() -> Callable[[str], list[str]]:
    return lambda name: [sys.executable, str(evaluate.PATIENTS), name]


@pytest.fixture
def run(capsys: pytest.CaptureFixture[str]) -> Callable[..., Any]:
    """Run house-call in this process. Gives the exit code, and the report as JSON or the text."""

    def call(*args: str, server: list[str] | None = None) -> tuple[int, Any]:
        code = cli.main([*args, *(["--", *server] if server else [])])
        out, err = capsys.readouterr()
        return code, json.loads(out) if "--json" in args and out else out + err

    return call


def codes(report: dict[str, Any]) -> list[str]:
    return [finding["code"] for finding in report["findings"]]
