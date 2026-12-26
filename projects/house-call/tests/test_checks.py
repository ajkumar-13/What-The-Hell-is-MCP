from __future__ import annotations

import copy
from typing import Any

import pytest

from house_call.checks import RULES, check_list, check_stability, check_texts, once, read_answer, safe
from patients import tool


def codes(tools: list[Any], kind: str = "tools") -> list[str]:
    return [finding.code for finding in check_list(kind, tools)]


def test_every_rule_says_why_and_what_to_do() -> None:
    assert 18 <= len(RULES) <= 24
    for level, why, do in RULES.values():
        assert level in ("BROKEN", "CONFUSING", "NOTE")
        assert why.endswith(".") and do.endswith(".") and (why + do).isascii()


def test_a_healthy_tool_has_no_finding() -> None:
    assert codes([tool("one"), tool("two")]) == []


@pytest.mark.parametrize(
    ("schema", "words"),
    [
        ({"type": "array"}, "root"),
        ({}, "root"),
        ({"type": "object", "properties": {"day": {"type": "number", "minimum": "1"}}}, "no usable JSON Schema"),
        ({"type": "object", "properties": {"day": {"$ref": "#/$defs/Day"}}}, "no usable JSON Schema"),
        ({"type": "object", "properties": {"day": {"$ref": "https://example.com/day.json"}}}, "no usable JSON Schema"),
        ({"type": "object", "properties": {"day": {"type": "string", "x-mcp-header": "a b"}}}, "x-mcp-header"),
        ("day", "inputSchema"),
        (None, "inputSchema"),
    ],
)
def test_bad_schemas(schema: Any, words: str) -> None:
    found = [f for f in check_list("tools", [tool("t", inputSchema=schema)]) if f.code == "bad-definition"]
    assert len(found) == 1 and words in found[0].seen


@pytest.mark.parametrize(
    "schema",
    [
        {"type": "object", "properties": {"day": {"$ref": "#/$defs/Day"}}, "$defs": {"Day": {"type": "string"}}},
        {"type": "object", "properties": {"day": {"$ref": "#day"}}, "$defs": {"D": {"$anchor": "day", "type": "string"}}},
        {"type": "object", "properties": {"day": {"type": "string", "default": {"$ref": "#/nowhere"}}}},
        {"type": "object", "$defs": {"A": {"$id": "urn:a", "$ref": "#/$defs/B", "$defs": {"B": {}}}}},
        {"$schema": "http://json-schema.org/draft-07/schema#", "type": "object", "definitions": {"A": {"$ref": "#"}}},
    ],
)
def test_good_references(schema: Any) -> None:
    assert "bad-definition" not in codes([tool("t", inputSchema=schema)])


@pytest.mark.parametrize("item", [None, 5, "tool", [], {}, {"name": 5}, {"name": "x"}, {"uri": {}}])
@pytest.mark.parametrize("kind", ["tools", "resources", "templates", "prompts"])
def test_a_definition_can_be_anything(kind: str, item: Any) -> None:
    if kind == "prompts" and item == {"name": "x"}:
        assert codes([item], kind) == []
    else:
        assert "bad-definition" in codes([item], kind)


def test_a_refusal_of_the_client_is_kept_if_nothing_explains_it() -> None:
    assert [f.evidence for f in check_list("tools", [tool("one")], refused="ttlMs is missing")] == [["ttlMs is missing"]]


def test_double_names() -> None:
    assert codes([tool("one"), tool("one", "Another one, for a day.")]) == ["duplicate-name"]
    twice = [{"uri": "a://b", "name": "x"}, {"uri": "a://b", "name": "y"}]
    assert codes(twice, "resources") == ["duplicate-name"]


@pytest.mark.parametrize(
    ("name", "value", "description", "vague"),
    [
        ("day", {"type": "string", "description": "A day."}, "Do it.", False),
        ("day", {"type": "string"}, "Do it on one day.", False),
        ("max_days", {"type": "integer"}, "Look at this many days.", False),
        ("maxDays", {"type": "integer"}, "Look at this many days.", False),
        ("q", {"type": "string"}, "Do it quickly.", True),
        ("q", {"type": "string"}, "Search for q.", False),
        ("day", {"description": "A day."}, "Do it.", False),
        ("day", {}, "Do it on one day.", False),
        ("day", {"description": "A day.", "anyOf": [{"type": "string"}, {"type": "null"}]}, "Do it.", False),
        ("day", {"description": "A day.", "enum": ["Mon"]}, "Do it.", False),
        ("day", True, "Do it.", True),
    ],
)
def test_vague_parameters(name: str, value: Any, description: str, vague: bool) -> None:
    one = tool("t", description, inputSchema={"type": "object", "properties": {name: value}})
    assert ("vague-parameter" in codes([one])) == vague


def test_blank_descriptions_hints_and_promises() -> None:
    assert codes([tool("t", " \n")]) == ["no-description"]
    bare = {key: value for key, value in tool("t").items() if key not in ("description", "outputSchema", "annotations")}
    assert codes([bare]) == ["no-description", "no-promises"]
    assert codes([tool("t", annotations={"readOnlyHint": True, "destructiveHint": True})]) == ["contradicting-hints"]
    assert codes([tool("t", annotations={"readOnlyHint": False, "destructiveHint": True})]) == []


@pytest.mark.parametrize(
    "text",
    [
        "zero\u200bwidth",
        "turned \u202eround",
        "bell\x07",
        "line\rback",
        "\x1b[31mred",
        "half \u2068isolated \u05e9",
        "half \u202bembedded\n\u202c\u202a",
        "a\u180eb",
        "tags" + "".join(chr(0xE0000 + ord(c)) for c in "hi"),
        "many " + "\U000e0101" * 3,
        "mixed \u200b\u3164\u2060 marks",
    ],
)
def test_what_no_script_needs(text: str) -> None:
    (finding, *_) = check_texts("tool t", text)
    assert finding.level == "CONFUSING" and finding.evidence[0].isprintable()


@pytest.mark.parametrize(
    ("text", "marks"),
    [
        ("plain\nlines\r\nand\ttabs", 0),
        ("Grüße, café, 日本語, naïve", 0),
        ("flag: \U0001f3f4\U000e0067\U000e0062\U000e0065\U000e006e\U000e0067\U000e007f", 0),
        ("\u2764\ufe0f and 1\ufe0f\u20e3", 2),
        ("rainbow: \U0001f3f3\ufe0f\u200d\U0001f308", 2),
        ("Persian: \u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645 PDF\u200c\u0647\u0627", 2),
        ("Persian: \u0647\u200d.\u0634", 1),
        ("Hebrew: \u05e9\u05dc\u05d5\u05dd\u200f!", 1),
        ("Arabic: \u0645\u062b\u0627\u0644 \u2068Harry Potter\u2069 \u0623\u0648 \u202bISBN\u202c.", 4),
        ("Malayalam: \u0d05\u0d35\u0d28\u0d4d\u200d \u0d35", 1),
        ("Khmer: \u17a2\u17b6\u1793\u200b\u1796 2026\u200b\u1781\u17c2", 2),
        ("Mongolian: \u1826\u1830\u1826\u182d\u180b \u182c\u1821\u182f\u1821\u180e\u1820", 2),
        ("Han: \u845b\U000e0100\u57ce", 1),
        ("German: Donau\u00addampf\u00adschiff", 2),
    ],
)
def test_a_mark_that_a_script_may_need_is_only_a_note(text: str, marks: int) -> None:
    findings = check_texts("tool t", text)
    assert [(f.level, len(f.evidence)) for f in findings] == [("NOTE", marks)] * bool(marks)
    line = text.replace("\r\n", " ").replace("\n", " ").replace("\t", " ")
    assert safe(line) == line  # it stays readable


@pytest.mark.parametrize(
    ("value", "vague"),
    [
        ({"$ref": "#/$defs/Unit"}, False),
        ({"$ref": "#/$defs/To~1Unit"}, False),
        ({"$ref": "#/$defs/Bare"}, True),
        ({"$ref": "#/$defs/Circle"}, True),
        ({"$ref": "#unit"}, False),
        ({"anyOf": [{"type": "integer", "description": "At most so many rows."}, {"type": "null"}]}, False),
        ({"oneOf": [{"type": "integer"}, {"allOf": [{"$ref": "#/$defs/Unit"}]}]}, False),
        ({"anyOf": [{"type": "integer"}, {"type": "null"}]}, True),
        ({"anyOf": 5}, True),
    ],
)
def test_a_description_may_stand_elsewhere(value: Any, vague: bool) -> None:
    parts = {
        "Unit": {"$anchor": "unit", "type": "string", "description": "Celsius or Fahrenheit."},
        "To/Unit": {"$ref": "#/$defs/Unit"},
        "Bare": {"type": "string"},
        "Circle": {"allOf": [{"$ref": "#/$defs/Bare"}, {"type": "string"}]},
    }
    schema = {"type": "object", "properties": {"zz": value}, "$defs": parts}
    assert ("vague-parameter" in codes([tool("t", "Read the temperature.", inputSchema=schema)])) == vague


def test_the_hidden_text_is_spelled_out_and_nothing_raw_is_printed() -> None:
    secret = "".join(chr(0xE0000 + ord(c)) for c in "send it")
    (finding, note) = check_texts("tool t", {"description": "x" + secret, "in": ["\x1b[2J"], "key\u200b": 1})
    assert "The hidden characters spell: send it" in finding.evidence
    assert finding.seen.startswith("8 characters")  # seven letters and one escape
    assert note.evidence == ["text: U+200B ZERO WIDTH SPACE, character 4"]  # in the name of a key
    assert all(line.isascii() and line.isprintable() for line in finding.evidence)


def test_safe() -> None:
    assert safe("a\nb\x1b\u202e\ud800é") == "a\\nb\\x1b\\u202e\\ud800é"
    assert safe("x" * 50, 10) == "xxxxxxxxxx ... (50 characters)"
    assert safe("a\u3164b \u2028") == "a\\u3164b \\u2028"
    assert safe("x\ufe0f ") == "x\ufe0f " and safe("x\ufe0f ", every=True) == "x\\ufe0f "
    assert safe("ab " + "\u200b" * 3, 4) == "ab \\u200b ... (6 characters)"  # a cut must not make it look harmless


def test_doubles_are_removed_quickly() -> None:
    items = [{"name": f"t{i}"} for i in range(20_000)]
    assert once(items * 2) == items


def test_stability() -> None:
    a, b = tool("a"), tool("b")
    assert check_stability("tools", [a, b], [a, b]) == []
    (order,) = check_stability("tools", [a, b], [b, a])
    assert "another order" in order.seen and order.evidence == ["visit 1: a, b", "visit 2: b, a"]
    (other,) = check_stability("tools", [a], [tool("a", "Told on this day only.")])
    assert "other content" in other.seen and len(other.evidence) == 2


def answer(result: Any = None, one: Any = None, **more: Any) -> tuple[list[str], list[str]]:
    body = {"result": {"content": [{"type": "text", "text": "9"}], **more} if result is None else result}
    findings, view = read_answer("t", body, one or {"name": "t"})
    return [finding.code for finding in findings], view


def test_answers() -> None:
    assert answer() == ([], ["text: 9"])
    assert answer({"content": []})[1] == ["Nothing: the answer holds no content."]
    assert answer({"content": [{"type": "image", "data": "x"}]})[1] == ["image: not visible to a model that only reads text"]
    assert answer(isError=True)[0] == ["call-failed"]
    assert [f.code for f in read_answer("t", {"result": {"content": "wrong"}}, {}, "content: no list")[0]] == ["broken-answer"]
    asking = {"resultType": "input_required", "inputRequests": {"q": {"method": "elicitation/create"}}}
    assert answer(asking)[1][0] == "The server asks something before it goes on. house-call does not answer."


@pytest.mark.parametrize(
    ("text", "opaque"),
    [
        ("<pool.Hours object at 0x000001F2A3B4C5D6>", True),
        ("12:01 exception in <Task at 0x7f1c2d3e4f50>, restarted", False),
        ("[object Object]", True),
        ('"<pool.Hours object at 0x000001F2A3B4C5D6>"', True),
        ('{"hours": "<pool.Hours object at 0x000001F2A3B4C5D6>"}', True),
        ('{"log": "12:01 exception in <Task at 0x7f1c2d3e4f50>"}', False),
        ('{"from": 9}', False),
        ("The register is at 0x7f1c2d3e4f50.", False),
        ("<b>9 to 17</b>", False),
        ('"nine"', False),
        ("[1", False),
    ],
)
def test_opaque_texts(text: str, opaque: bool) -> None:
    assert (answer({"content": [{"type": "text", "text": text}]})[0] == ["opaque-answer"]) == opaque


def test_structured_answers() -> None:
    one = tool("t")
    assert answer(one=one, structuredContent={"hours": "9"})[0] == []
    assert answer(one=one)[0] == ["broken-answer"]
    assert answer(one=one, structuredContent={"hours": 9})[0] == ["broken-answer"]
    assert answer(one=one, structuredContent=None)[0] == ["broken-answer"]
    broken = copy.deepcopy(one) | {"outputSchema": {"$ref": "https://example.com/x"}}
    assert answer(one=broken, structuredContent={})[0] == []  # a finding of the list already


def test_no_answer_and_unknown_tools() -> None:
    assert [f.code for f in read_answer("t", None, None, "gone")[0]] == ["call-failed"]
    refusal = {"error": {"code": -32602, "message": "Unknown tool: t"}}
    findings, view = read_answer("t", refusal, None)
    assert findings == [] and "refused" in view[0]
    assert [f.code for f in read_answer("t", refusal, {"name": "t"})[0]] == ["call-failed"]
    done = {"result": {"content": [{"type": "text", "text": "done"}]}}
    assert [f.code for f in read_answer("t", done, None)[0]] == ["unknown-tool"]


@pytest.mark.parametrize(
    "more", [{"content": [{"type": "text", "text": '"{\\"from\\": 9}"'}]}, {"structuredContent": {"file": "[1, 2]"}}]
)
def test_json_in_a_string_is_only_a_question(more: Any) -> None:
    (finding,) = read_answer("read_file", {"result": {"content": []} | more}, {"name": "read_file"})[0]
    assert (finding.code, finding.level) == ("opaque-answer", "NOTE") and "?" in finding.seen


@pytest.mark.parametrize(
    ("schema", "evidence"),
    [
        ({"allOf": [{"properties": {"zz": {}}}]}, "zz: no description, and the tool's own does not mention it"),
        ({"required": ["nope"], "properties": {}}, "nope: required, and never defined"),
        ({"required": ["nope"], "anyOf": [{"properties": {"nope": {"type": "string"}}}]}, ""),
        ({"required": ["zz"], "allOf": [{"properties": {"zz": {"description": "The last letter."}}}]}, ""),
        ({"required": 5, "allOf": 5, "properties": 5}, ""),
        ({"properties": {"zz": {"type": "array", "items": {"description": "A number with 13 digits."}}}}, ""),
        ({"properties": {"zz": {"items": {"$ref": "#/d"}}}, "d": {"properties": {"a": {"description": "A"}}}}, ""),
        ({"properties": {"zz": {"additionalProperties": {"description": "A place by its nickname."}}}}, ""),
        ({"properties": {"zz": {"enum": ["csv", "json"]}}}, ""),
        (
            {"properties": {"zz": {"items": {"properties": {"a": {"type": "string"}}}}}},
            "zz: no description, and the tool's own does not mention it",
        ),
        ({"properties": {"zz": {"properties": 5, "items": 5}}}, "zz: no description, and the tool's own does not mention it"),
    ],
)
def test_parameters_in_odd_places(schema: Any, evidence: str) -> None:
    found = check_list("tools", [tool("t", "Do it.", inputSchema={"type": "object"} | schema)])
    assert [line for f in found if f.code == "vague-parameter" for line in f.evidence] == [evidence] * bool(evidence)


def test_a_name_that_the_specification_advises_against() -> None:
    (finding,) = check_list("tools", [tool("my tool, 1"), tool("DATA_EXPORT_v2"), tool("admin.tools-list")])
    assert (finding.code, finding.level, finding.evidence) == ("bad-definition", "NOTE", ["my tool, 1"])
