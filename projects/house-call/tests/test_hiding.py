"""No secret in the output, the JSON, a card or an error, however a server spells it, and wherever a text is cut."""

from __future__ import annotations

import base64
import json
import re
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import quote, quote_plus

import pytest

import evaluate
from house_call import secret
from house_call.wire import MAX_ERRORS

ODD = 'pa"ss\\w é+&9/%\nnext line'  # JSON, repr and an address each have to escape something in it
HEAD = f"import json, os, sys\nsys.path.insert(0, {str(evaluate.PROJECT / 'scripts')!r})\nfrom patients import Plain, tool\n"


@pytest.mark.parametrize(
    "spell",
    [
        str,
        json.dumps,
        lambda text: json.dumps(text, ensure_ascii=False),
        lambda text: json.dumps(json.dumps(text)),
        lambda text: json.dumps(text).replace("/", "\\/").replace("&", "\\u0026").replace("+", "\\u002B"),
        lambda text: text.replace("\n", "\r\n"),
        repr,
        ascii,
        quote,
        quote_plus,
        lambda text: quote(text, safe=""),
        lambda text: re.sub("%..", lambda code: code[0].lower(), quote(text, safe="")),
    ],
)
def test_every_spelling(spell: Callable[[str], str]) -> None:
    secret.add(ODD)
    assert secret.hide(f"<{spell(ODD)}>").strip("<>\\\"'") == "[hidden]"
    assert secret.hide(f"<{spell(ODD)}>".encode()).strip(b"<>\\\"'") == b"[hidden]"


def test_a_key_of_several_lines_and_a_number() -> None:
    secret.add("-----BEGIN KEY-----\nMIIEvQIBADAN\nend\n")
    assert secret.hide("at MIIEvQIBADAN, the end") == "at [hidden], the end"
    secret.add("4711")
    assert secret.hide({"pin": 4711, "more": [47110, True, 4711.5]}) == {"pin": "[hidden]", "more": [47110, True, 4711.5]}


def test_many_secrets_make_one_pattern() -> None:
    """Making the pattern takes most of the time, so it is made once for all secrets, and again after a new one."""
    for number in range(100):
        secret.add(f"key-{number}-of-a-long-row-of-variables")
        assert secret._found is None
    assert secret.hide("a key-42-of-a-long-row-of-variables b") == "a [hidden] b"
    made = secret._found
    assert made is not None and secret.hide("nothing here") == "nothing here" and secret._found is made
    secret.add("another-key")
    assert secret.hide("another-key") == "[hidden]"


def test_the_search_ends_soon() -> None:
    key = 'pa"ss\\w é+&9/%'
    secret.add(key)
    started = time.monotonic()
    for text in ("\\", "%25", "\\u", "pa", key[:-1]):
        long = text * (500_000 // len(text))
        same = secret.hide(long) == long  # outside of the assertion, which would explain a long difference for minutes
        assert same
    assert secret.hide("x" * 2_000_000) == "[hidden]"
    assert time.monotonic() - started < 10


def test_an_address_and_a_login() -> None:
    pair = base64.b64encode(b"ann:p@ss w0rd").decode()
    secret.add("postgres://ann:p%40ss%20w0rd@localhost/pool?sslkey=a%2Fbcd&n=1#x")
    said = ["p%40ss%20w0rd", "p@ss w0rd", "a%2Fbcd", "a/bcd", pair, pair.rstrip("="), "localhost"]
    assert [text.rstrip("=") for text in secret.hide(said)] == ["[hidden]"] * 6 + ["localhost"]
    secret.forget()
    secret.add(f"Basic {pair}")
    assert secret.hide("p@ss w0rd") == "[hidden]"


@pytest.mark.parametrize(
    ("name", "value", "hidden"),
    [
        ("POOL_KEY", "abc", False),
        ("POOL_KEY", "true", False),
        ("POOL_KEY", "abcd", True),
        ("STAGE", "production", False),
        ("PORT", "8080", False),
        ("REGION", "eu-central-north", False),
        ("ID", "a1b2c3d4e5f6", True),
    ],
)
def test_what_counts_as_a_secret(name: str, value: str, hidden: bool) -> None:
    secret.add_variable(name, value)
    assert (secret.hide(f"It is {value}.") == "It is [hidden].") == hidden


def test_hiding_makes_no_finding(run: Any, folder: Path) -> None:
    """The secrets are words of the protocol and of the schema. The rules see the true text."""
    (folder / "s.py").write_text(HEAD + "Plain().run()\n", encoding="utf-8")
    words = ["object", "string", "description", "opening_hours", "inputSchema", "2026-07-28", "Monday"]
    entry = {"command": sys.executable, "args": [str(folder / "s.py")], "env": {f"KEY_{i}": w for i, w in enumerate(words)}}
    (folder / "servers.json").write_text(json.dumps({"mcpServers": {"pool": entry}}), encoding="utf-8")
    call = ["--call", "opening_hours", '{"day": "Monday"}']
    code, report = run("visit", "--json", *call, "--config", "servers.json")
    assert (code, report["findings"], report["protocol"]) == (0, [], "[hidden]")


def leaves(run: Callable[..., Any], folder: Path, *where: str, server: list[str] | None = None) -> str:
    """Everything that leaves house-call: each command, as text and as JSON, and the card."""
    said = ""
    for args in (["visit"], ["visit", "--json", "--card", "card.json"], ["show"], ["show", "--json"]):
        said += json.dumps(run(*args, *where, server=server)[1], ensure_ascii=False)
    card = folder / "card.json"
    return said + (card.read_text(encoding="utf-8") if card.exists() else "")


LEAK = "it = Plain(); it.tools = [tool('t', 'Uses ' + key + ' on one day.')]; it.run()\n"


@pytest.mark.parametrize("named", [True, False])
def test_a_variable_of_the_terminal(run: Any, folder: Path, monkeypatch: pytest.MonkeyPatch, named: bool) -> None:
    """The server gets it only at the second try, in the user's own environment."""
    name = "WIND" if named else "WIND_KEY"  # the error names the first, and the second looks like a secret
    monkeypatch.setenv(name, "w1nd")
    first = f"key = os.environ[{name!r}]\n" if named else f"key = os.environ.get({name!r}) or sys.exit('no key')\n"
    (folder / "s.py").write_text(HEAD + first + LEAK, encoding="utf-8")
    said = leaves(run, folder, server=[sys.executable, str(folder / "s.py")])
    assert "Uses [hidden] on" in said and "w1nd" not in said


@pytest.mark.parametrize(
    ("entry", "read"),
    [
        ({"env": {"K": "${POOL_SECRET}"}}, "os.environ['K']"),
        ({"args": ["${POOL_SECRET}"]}, "sys.argv[1]"),
        ({"env": {"DB": "postgres://ann:${POOL_SECRET}@db/x"}}, "os.environ['DB'].split(':')[2].split('@')[0]"),
        ({"env": {"POOL_PASS": "abc1234"}}, "os.environ['POOL_PASS']"),
    ],
)
def test_a_host_s_file(run: Any, folder: Path, monkeypatch: pytest.MonkeyPatch, entry: Any, read: str) -> None:
    monkeypatch.setenv("POOL_SECRET", "abc1234")
    (folder / "s.py").write_text(f"{HEAD}key = {read}\n{LEAK}", encoding="utf-8")
    entry = {"command": sys.executable, **entry, "args": [str(folder / "s.py"), *entry.get("args", [])]}
    (folder / "servers.json").write_text(json.dumps({"mcpServers": {"pool": entry}}), encoding="utf-8")
    said = leaves(run, folder, "--config", "servers.json")
    assert "Uses [hidden] on" in said and "abc1234" not in said


@pytest.mark.parametrize("cut", range(0, 40, 6))
def test_a_secret_where_the_end_of_stderr_is_cut(run: Any, folder: Path, cut: int) -> None:
    key = "ABCD-pool-key-5678"
    text = f"import os, sys\nsys.exit(os.environ['KEY'] + ' ' + 'x' * {MAX_ERRORS - cut})\n"
    (folder / "s.py").write_text(text, encoding="utf-8")
    entry = {"command": sys.executable, "args": [str(folder / "s.py")], "env": {"KEY": key}}
    (folder / "servers.json").write_text(json.dumps({"mcpServers": {"pool": entry}}), encoding="utf-8")
    _, text = run("visit", "--config", "servers.json")
    assert "does-not-start" in text and "5678" not in text


def test_a_message_of_the_client_that_quotes_the_answer(run: Any, folder: Path) -> None:
    """The client's own error cuts the text that it quotes, and could cut a key in half."""
    key = "ABCD-pool-key-5678"
    body = "class It(Plain):\n    def call(self, name, arguments): return {'content': os.environ['KEY'] * 3}\nIt().run()\n"
    (folder / "s.py").write_text(HEAD + body, encoding="utf-8")
    entry = {"command": sys.executable, "args": [str(folder / "s.py")], "env": {"KEY": key}}
    (folder / "servers.json").write_text(json.dumps({"mcpServers": {"pool": entry}}), encoding="utf-8")
    code, report = run("visit", "--json", "--call", "opening_hours", "{}", "--config", "servers.json")
    said = json.dumps(report)
    assert code == 1 and "broken-answer" in said and "ABCD" not in said and "5678" not in said
