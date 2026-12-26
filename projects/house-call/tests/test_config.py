from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import pytest

from house_call import secret
from house_call.config import HOSTS, Target, WrongUse, from_file, from_url, without_comments


def entry(folder: Path, name: str, data: Any, server: str | None = None, mark: bytes = b"") -> Target:
    path = folder / name
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_bytes(mark + json.dumps(data).encode())
    return from_file(path, server)


@pytest.mark.parametrize("host", HOSTS, ids=lambda host: host.ending)
def test_each_host_is_read_under_its_own_key(tmp_path: Path, host: Any) -> None:
    target = entry(tmp_path, host.ending, {host.key: {"pool": {"command": "uv", "args": ["run"], "env": {"A": "b"}}}})
    assert (target.argv, target.env, target.findings) == (["uv", "run"], {"A": "b"}, [])


def test_a_wrong_key_is_found_and_the_visit_goes_on(tmp_path: Path) -> None:
    target = entry(tmp_path, ".vscode/mcp.json", {"mcpServers": {"pool": {"command": "uv"}}})
    assert target.argv == ["uv"] and "reads 'servers'" in target.findings[0].seen
    assert entry(tmp_path, "any.json", {"context_servers": {"pool": {"command": "uv"}}}).findings == []


def test_a_url_without_a_type_and_a_url_in_the_wrong_file(tmp_path: Path) -> None:
    remote = {"mcpServers": {"pool": {"url": "http://127.0.0.1:1/mcp"}}}
    assert "no type" in entry(tmp_path, ".mcp.json", remote).findings[0].seen
    assert entry(tmp_path, ".cursor/mcp.json", remote).findings == []
    assert "only programs" in entry(tmp_path, "claude_desktop_config.json", remote).findings[0].seen
    remote["mcpServers"]["pool"]["type"] = "http"
    assert entry(tmp_path, ".mcp.json", remote).findings == []


def test_a_mark_in_front_of_the_file(tmp_path: Path) -> None:
    target = entry(tmp_path, "x.json", {"mcpServers": {"pool": {"command": "uv"}}}, mark=b"\xef\xbb\xbf")
    assert "byte order mark" in target.findings[0].seen


@pytest.mark.parametrize(
    ("name", "written", "filled"),
    [
        (".mcp.json", "${POOL}/${NONE:-default}", "water/default"),
        (".mcp.json", "${env:POOL}", "${env:POOL}"),
        (".mcp.json", "Bearer ${NONE}", "Bearer ${NONE}"),
        (".cursor/mcp.json", "${env:POOL}", "water"),
        (".cursor/mcp.json", "${POOL}", "${POOL}"),
        (".gemini/settings.json", "$POOL and ${POOL}", "water and water"),
        ("claude_desktop_config.json", "${POOL}", "${POOL}"),
        ("other.json", "${POOL} ${env:POOL}", "water water"),
    ],
)
def test_variables(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, written: str, filled: str) -> None:
    monkeypatch.setenv("POOL", "water")
    monkeypatch.delenv("NONE", raising=False)
    target = entry(tmp_path, name, {"mcpServers": {"pool": {"command": "x", "env": {"A": written}}}})
    assert target.env == {"A": filled}
    assert bool(target.remarks) == ("${" in filled)


@pytest.mark.parametrize(
    ("data", "words"),
    [
        ([], "no servers"),
        ({"mcpServers": {}}, "no servers"),
        ({"mcpServers": {"a": {"command": "x"}, "b": {}}}, "--name: a, b"),
        ({"mcpServers": {"a": 5}}, "no JSON object"),
        ({"mcpServers": {"a": {}}}, "needs a command"),
        ({"mcpServers": {"a": {"command": "x", "args": "y"}}}, "list of args"),
        ({"mcpServers": {"a": {"command": "x", "args": [5]}}}, "no text"),
        ({"mcpServers": {"a": {"command": ["x"]}}}, "no text"),
        ({"mcpServers": {"a": {"command": "x", "env": ["y"]}}}, "no JSON object"),
    ],
)
def test_files_that_cannot_be_used(tmp_path: Path, data: Any, words: str) -> None:
    with pytest.raises(WrongUse, match=words):
        entry(tmp_path, "x.json", data)


def test_missing_and_broken_files(tmp_path: Path) -> None:
    with pytest.raises(WrongUse, match="cannot be read"):
        from_file(tmp_path / "x.json", None)
    (tmp_path / "x.json").write_text("{", encoding="utf-8")
    with pytest.raises(WrongUse, match="no valid JSON"):
        from_file(tmp_path / "x.json", None)
    with pytest.raises(WrongUse, match="has no server 'b'"):
        entry(tmp_path, "y.json", {"mcpServers": {"a": {"command": "x"}}}, "b")


def test_a_key_in_place_of_a_name_is_not_repeated(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOOD", "x")
    with pytest.raises(WrongUse) as raised:
        from_url("http://127.0.0.1/mcp", ["A=GOOD", "B=my_key_4815162342"])
    assert "number 2" in str(raised.value) and "my_key" not in str(raised.value)


def test_addresses_and_headers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TOKEN", "Bearer abcdefghij")
    target = from_url("https://ann:hunter2222@host/mcp?key=0123456789", ["Authorization=TOKEN"])
    assert target.title == "https://host/mcp"
    assert secret.hide(["abcdefghij", "hunter2222", "0123456789", "host"]) == ["[hidden]"] * 3 + ["host"]
    for url, header in (("host/mcp", "A=TOKEN"), ("http://h", "A"), ("http://h", "A=Bearer x"), ("http://h", "A=NOT_SET")):
        with pytest.raises(WrongUse):
            from_url(url, [header])


@pytest.mark.parametrize("url", ["http://[::1/mcp", "http://h:99999999/", "htp://bob:hunter2222@h/", "https://", "http://a b/"])
def test_an_address_that_is_none(tmp_path: Path, url: str) -> None:
    with pytest.raises(WrongUse, match="no address") as wrong:
        from_url(url, [])
    assert "hunter" not in str(wrong.value)
    with pytest.raises(WrongUse, match="no address"):
        entry(tmp_path, "x.json", {"mcpServers": {"a": {"url": url}}})


COMMENTS = """// Settings
{
  /* the servers, */ "context_servers": {
    "pool": {"command": "uv", "args": ["// no comment", "a, ]", "\\\", /*"],}, // the last one
  },
}"""


@pytest.mark.parametrize(
    ("text", "strict"),
    [
        ('{"a": "http://x/*", "b": "\\\\"} // ' + "/" * 100_000, {"a": "http://x/*", "b": "\\"}),
        ('{"a": 1,\n' + "/" * 100_000 + "\n}", {"a": 1}),
        ("[1, " + "/* , */ // x\n" * 10_000 + "]", [1]),
        ("[" + "/* " * 50_000 + "*/ 5]", [5]),
        ("[" + "1,\n" * 50_000 + "]", [1] * 50_000),
        ("/* " * 50_000, None),
        ('"' + "\\" * 100_001, None),
        ("[1,,]", None),
    ],
    ids=["address", "slashes", "comments", "stars", "commas", "no end", "backslashes", "two commas"],
)
def test_a_long_file_is_read_at_once(text: str, strict: Any) -> None:
    started = time.monotonic()
    try:
        assert json.loads(without_comments(text)) == strict
    except ValueError:
        assert strict is None
    assert time.monotonic() - started < 1


def test_comments_and_trailing_commas(tmp_path: Path) -> None:
    for name, remarks in (("zed/settings.json", 0), (".mcp.json", 1)):
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(COMMENTS, encoding="utf-8")
        target = from_file(path, None)
        assert target.argv == ["uv", "// no comment", "a, ]", '", /*'] and len(target.remarks) == remarks
