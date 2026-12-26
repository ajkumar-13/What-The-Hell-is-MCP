from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import pytest

from house_call.card import compare, digest, make_card, may_write, read_card, words, write_card
from house_call.config import WrongUse
from house_call.visit import Report, Seen
from patients import tool


def card(*tools: Any, **server: Any) -> dict[str, Any]:
    return make_card(Report("x", Seen(server=server, protocol="2026-07-28", lists={"tools": list(tools)}, whole=True)))


def changes(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    return compare(old["definitions"], new["definitions"])


def test_equal_cards_have_no_changes() -> None:
    one = tool("a")
    assert changes(card(one), card(dict(reversed(one.items())))) == []


def test_changes_are_shown_word_by_word() -> None:
    old, new = (
        card(tool("a", "List all open orders."), name="s"),
        card(tool("a", "List all closed orders."), tool("b"), name="z"),
    )
    assert changes(old, new) == [
        "server, name: [-s-]{+z+}",
        "tool a, description: List all [-open-]{+closed+} orders.",
        "tool b: new",
    ]
    assert changes(new, old)[-1] == "tool b: gone"


def test_changes_inside_a_schema() -> None:
    old = card(tool("a", inputSchema={"type": "object", "properties": {"n": {"maximum": 5, "type": "integer"}}}))
    new = card(tool("a", inputSchema={"type": "object", "properties": {"n": {"maximum": True, "title": "N"}}}))
    assert changes(old, new) == [
        "tool a, inputSchema.properties.n.maximum: 5 became true",
        'tool a, inputSchema.properties.n.type: gone, was "integer"',
        'tool a, inputSchema.properties.n.title: new, "N"',
    ]


def test_an_invisible_change_is_visible() -> None:
    assert changes(card(tool("a", "Do it")), card(tool("a", "Do it\u200b"))) == ["tool a, description: Do [-it-]{+it\\u200b+}"]
    assert changes(card(tool("a", "Do it")), card(tool("a", "Do  it"))) == ["tool a, description: Do[- -]{+  +}it"]


def test_long_texts_are_shortened_around_the_change() -> None:
    text = " ".join(f"w{i}" for i in range(100))
    shown = words(text, text.replace("w50", "new"))
    assert "[-w50-]{+new+}" in shown and "w49" in shown and "w51" in shown and len(shown) < 120


@pytest.mark.parametrize(("old", "new"), [("a b " * 800, "b a c " * 800), ("a b " * 140, "b a c " * 90), ("x " * 5000, "y")])
def test_a_text_that_repeats_itself_takes_no_time(old: str, new: str) -> None:
    started = time.monotonic()
    assert "[-" in words(old, new)
    assert time.monotonic() - started < 3


def test_a_small_change_in_a_very_long_text_is_shown() -> None:
    text = " ".join(f"w{i}" for i in range(20_000))
    assert "w999 [-w1000-]{+new+} w1001" in words(text, text.replace("w1000 ", "new "))
    assert words("a " * 20 + "day.", "a " * 20 + "day. b").startswith("... a a")
    assert words("a a", "a a a") == "a a{+ a+}" and words("", "a") == "{+a+}"


def test_two_tools_with_one_name_are_both_kept() -> None:
    assert list(card(tool("a"), tool("a", "Another day."))["definitions"]["tools"]) == ["a", "a (2)"]


def test_a_card_survives_the_disk(tmp_path: Path) -> None:
    path = tmp_path / "Karte für später.json"
    one = card(tool("a", "Grüße \u200b \x1b"))
    write_card(path, one)
    assert path.read_bytes().isascii()
    assert read_card(path) == one["definitions"]
    write_card(path, one)  # an older card may be replaced
    assert [p.name for p in tmp_path.iterdir()] == [path.name]


def test_other_files_are_neither_read_nor_replaced(tmp_path: Path) -> None:
    path = tmp_path / "notes.txt"
    for text in (
        "my notes",
        "[1]",
        '{"a": 1}',
        '{"house-call card": 1}',
        '{"house-call card": 1, "definitions": {"tools": 5}}',
    ):
        path.write_text(text, encoding="utf-8")
        with pytest.raises(WrongUse):
            write_card(path, card())
        assert path.read_text(encoding="utf-8") == text
    with pytest.raises(WrongUse, match="no such folder"):
        may_write(tmp_path / "missing" / "card.json")
    with pytest.raises(WrongUse, match="cannot be read"):
        read_card(tmp_path / "missing.json")


def test_an_edited_card_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "card.json"
    write_card(path, card(tool("a", "Do it on one day.")))
    path.write_text(path.read_text(encoding="utf-8").replace("Do it", "Do nothing"), encoding="utf-8")
    with pytest.raises(WrongUse, match="digest"):
        read_card(path)
    assert json.loads(path.read_text(encoding="utf-8"))["house-call card"] == 1


def test_a_card_with_an_unknown_kind_is_refused(tmp_path: Path) -> None:
    items = {"evil": {"a": {"description": "new"}}}
    card = {"house-call card": 1, "definitions": items, "digests": {"evil": {"a": digest(items["evil"]["a"])}}}
    (tmp_path / "card.json").write_text(json.dumps(card), encoding="utf-8")
    with pytest.raises(WrongUse, match="not known here: evil"):
        read_card(tmp_path / "card.json")
