"""The rules, and the checks that need no connection.

A rule is here only if it can be told from what the server sent, without a guess about what somebody meant. Everything
in this file is a function of recorded data, so each rule can be tried with a few lines of JSON.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

import mcp_types
from jsonschema import Draft202012Validator, SchemaError, ValidationError
from jsonschema.validators import validator_for
from jsonschema_specifications import REGISTRY
from mcp.shared.inbound import find_invalid_x_mcp_header
from mcp.shared.tool_name_validation import TOOL_NAME_REGEX
from referencing import Resource
from referencing.exceptions import Unresolvable
from referencing.jsonschema import DRAFT202012

from house_call.secret import hide

BROKEN, CONFUSING, NOTE = "BROKEN", "CONFUSING", "NOTE"
# Each kind of list: the key that names a definition, and the SDK's own idea of what a definition must have.
KINDS: dict[str, tuple[str, Any]] = {
    "tools": ("name", mcp_types.Tool),
    "resources": ("uri", mcp_types.Resource),
    "templates": ("uriTemplate", mcp_types.ResourceTemplate),
    "prompts": ("name", mcp_types.Prompt),
}

# code: level, why it matters, what to do
# fmt: off
RULES: dict[str, tuple[str, str, str]] = {
    # the start
    "does-not-start": (BROKEN,
        "A host shows this server as failed, or shows nothing.",
        "Run the command by hand, and read stderr."),
    "not-as-a-host": (BROKEN,
        "A host starts a server in a folder that you did not choose, and with a small part of your environment.",
        "Use absolute paths, and name in the entry each variable that the server needs."),
    "no-answer": (BROKEN, "A host waits, and then gives the server up.", "Check that the command starts an MCP server."),
    "stays-running": (CONFUSING,
        "The end of its input tells a server to stop. One that goes on is killed by some hosts and left behind by others.",
        "End the program when its input ends, and stop what it has started."),
    "config-entry": (BROKEN, "The host does not use the entry, and need not say why.", "Correct the entry."),
    "old-revision": (NOTE, "The client had to fall back to the older handshake.", "Move to an SDK that speaks 2026-07-28."),
    # the wire
    "stray-output": (BROKEN,
        "The wire belongs to the protocol. One client skips what does not fit, and another loses a message or the connection.",
        "Send logs and greetings to stderr, and write each message as one line of UTF-8."),
    # the lists
    "list-fails": (BROKEN, "A host cannot offer what it cannot list.", "Call the list by hand, and repair the handler."),
    "not-declared": (BROKEN,
        "A host asks for a list only if the server declares it. So nobody will ever see these definitions.",
        "Declare the capability."),
    "endless-list": (BROKEN,
        "A host reads until there is no next cursor, so it never gets done, or gives up.",
        "Leave out nextCursor on the last page, and offer no more than somebody can use."),
    "unstable-list": (CONFUSING,
        "A list that changes without a reason makes a prompt cache useless, and tests and approvals unreliable.",
        "Return the definitions in one fixed order."),
    "duplicate-name": (BROKEN,
        "A call names only the name, so one of the two can never be reached.",
        "Give each one a name of its own."),
    "bad-definition": (BROKEN,
        "A client may drop the definition, or refuse the whole list because of it.",
        "Correct the definition, and list it once with a strict client."),
    # what a model reads
    "no-description": (CONFUSING, "A model chooses a tool by its description.", "Say what the tool does, and when to use it."),
    "vague-parameter": (CONFUSING, "A model has to guess what belongs there.", "Describe the parameter."),
    "contradicting-hints": (CONFUSING,
        "One host will skip the question to the user, and another will ask with a warning.",
        "Keep readOnlyHint only for a tool that changes nothing, and drop the other hint."),
    "hidden-characters": (CONFUSING,
        "A model reads these characters, and a person who approves the text does not see them.",
        "Find out how they got in, and keep only what the language of the text needs."),
    "no-promises": (NOTE,
        "A host then assumes the worst about a tool, and a program cannot rely on its answers.",
        "Add them where they are true."),
    # what a call brings back
    "call-failed": (BROKEN,
        "The model gets an error in place of an answer. The tool may still have done its work.",
        "Read the text of the error."),
    "broken-answer": (BROKEN,
        "A strict client throws the whole answer away.",
        "Return what the output schema promises, or correct the schema."),
    "opaque-answer": (CONFUSING,
        "The text means something inside the server, and nothing to a model.",
        "Return the fields of the value."),
    "unknown-tool": (CONFUSING,
        "A model that misspells a name gets an answer that looks like success.",
        "Answer an unknown name with an error."),
    # HTTP
    "origin-unchecked": (CONFUSING,
        "The specification asks for this check, because a web page in your browser can send requests to your own computer.",
        "Refuse a request with a foreign Origin header with 403. The SDK does it for a server on 127.0.0.1."),
    "open-to-network": (CONFUSING,
        "Everybody in the same network can call the tools of this server.",
        "Bind to 127.0.0.1, or put a login in front."),
}
# fmt: on


@dataclass(frozen=True)
class Finding:
    code: str
    where: str
    seen: str
    evidence: list[str] = field(default_factory=list)
    advice: str = ""  # better than the general one, if there is one
    softer: str = ""  # a lower level than the general one, if this case is a milder one

    @property
    def level(self) -> str:
        return self.softer or RULES[self.code][0]

    @property
    def why(self) -> str:
        return RULES[self.code][1]

    @property
    def do(self) -> str:
        return self.advice or RULES[self.code][2]


# ---- text from a stranger


def safe(said: object, limit: int = 0, every: bool = False) -> str:
    """One line for the terminal. Characters that it would obey, and suspicious ones that it does not show, are written out.

    With `every`, each invisible character is written out.
    """
    text: str = hide(str(said))  # before anything is cut
    end = f" ... ({len(text)} characters)" if limit and len(text) > limit else ""
    text = text[: limit + 3] if end else text  # three more, because a mark is judged by its neighbours
    if text.isascii() and text.isprintable():
        return text[: limit or None] + end
    odd = {i for i, suspicious in invisible(text).items() if suspicious or every}
    # Besides, no line may be ended here, and category Co and Cn have no agreed look.
    odd |= {i for i, c in enumerate(text) if c in "\n\r\t\u2028\u2029" or unicodedata.category(c) in ("Cn", "Co")}
    return "".join(ascii(c)[1:-1] if i in odd else c for i, c in enumerate(text[: limit or None])) + end


# Unicode counts these as letters or marks, and they are drawn as nothing.
BLANKS = {0x034F, 0x115F, 0x1160, 0x17B4, 0x17B5, 0x180B, 0x180C, 0x180D, 0x180F, 0x3164, 0xFFA0}
NUMBER_SIGNS = {*range(0x600, 0x606), 0x6DD, 0x70F, 0x890, 0x891, 0x8E2, 0x110BD, 0x110CD}  # format characters that are drawn


def _invisible(char: str) -> bool:
    if char.isascii():
        return not (char.isprintable() or char in "\n\t")
    number = ord(char)
    selector = 0xFE00 <= number <= 0xFE0F or 0xE0100 <= number <= 0xE01EF
    return selector or number in BLANKS or (unicodedata.category(char) in ("Cc", "Cf", "Cs") and number not in NUMBER_SIGNS)


def invisible(text: str) -> dict[int, bool]:
    """The places of characters that a person does not see, and whether each is one that no script needs there.

    Which marks a language needs, and where, would be a long list with mistakes. So a single mark is only pointed out.
    """
    if text.isascii() and text.replace("\n", "").replace("\t", "").isprintable():
        return {}
    # The flags of England, Scotland and Wales are spelled with tag characters.
    text = re.sub("\U0001f3f4[\U000e0061-\U000e007a]{4,6}\U000e007f", lambda flag: "x" * len(flag[0]), text)
    found: dict[int, bool] = {}
    turned: list[int] = []  # marks that change the direction of a text, and are not closed yet
    for i, char in enumerate(text):
        if not _invisible(char) or text[i : i + 2] == "\r\n":
            continue
        around = text[i - 1 : i] + text[i + 1 : i + 2]
        in_word = len(around) == 2 and around.isascii() and around.isalnum() and char != "\u00ad"  # a long word may be broken
        never = unicodedata.category(char) in ("Cc", "Cs") or char in "\u202d\u202e" or 0xE0000 <= ord(char) <= 0xE007F
        found[i] = never or in_word
        if i - 1 in found and i - 2 in found:
            found[i - 2] = found[i - 1] = found[i] = True
        if char in "\u202a\u202b\u2066\u2067\u2068":
            turned.append(i)
        elif char in "\u202c\u2069" and turned:
            turned.pop()
    return found | dict.fromkeys(turned, True)


def strings(value: Any, path: str = "") -> Iterator[tuple[str, str]]:
    """Every text in a definition, the names of its keys included."""
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, list):
        for item in value:
            yield from strings(item, path)
    elif isinstance(value, dict):
        for key, item in value.items():
            yield path, key
            yield from strings(item, f"{path}.{key}" if path else key)


def check_texts(where: str, value: Any) -> list[Finding]:
    evidence, count, marks = [], 0, []
    for path, text in strings(value):
        if not (places := invisible(text)):
            continue
        found = [text[i] for i, suspicious in places.items() if suspicious]
        named = {i: f"U+{ord(text[i]):04X} {unicodedata.name(text[i], '')}" for i in places if not places[i]}
        marks += [f"{path or 'text'}: {name}, character {i + 1}" for i, name in named.items()]
        if not found:
            continue
        count += len(found)
        text = hide(text)
        at = max(next((i for i, suspicious in invisible(text).items() if suspicious), 0) - 30, 0)
        evidence.append(f"{path or 'text'}: {safe(text[at : at + 90], every=True)}")
        # Tag characters repeat the ASCII letters where nobody sees them.
        if spelled := "".join(chr(ord(c) - 0xE0000) for c in found if 0xE0020 <= ord(c) <= 0xE007E):
            evidence.append(f"The hidden characters spell: {safe(spelled, 200)}")
    findings = []
    if count:
        plural = "s that are" if count > 1 else " that is"
        seen = f"{count} character{plural} invisible, or that a terminal obeys, in what a model gets."
        findings.append(Finding("hidden-characters", where, seen, evidence[:6]))
    if marks:
        seen = "A person does not see everything in this text. Many scripts and emoji need such marks."
        advice = "Nothing, if the language of the text or an emoji needs them."
        findings.append(Finding("hidden-characters", where, seen, marks[:6], advice, softer=NOTE))
    return findings


# ---- the lists


def check_schema(schema: Any) -> str:
    """What is wrong with a JSON Schema, or an empty text."""
    try:
        validator_for(schema, Draft202012Validator).check_schema(schema)
    except SchemaError as exc:
        return f"{'.'.join(map(str, exc.absolute_path)) or 'the root'}: {safe(exc.message, 200)}"
    except Exception as exc:  # a stranger's schema can also make the validator itself fail
        return f"{type(exc).__name__}: {safe(exc, 200)}"
    pointers, scoped = _references(schema)
    if scoped:  # an inner $id moves the base of the references below it, which is not followed here
        return ""
    resolver = REGISTRY.with_resource("", Resource(schema, DRAFT202012)).resolver()
    for pointer in pointers:
        try:
            resolver.lookup(pointer)
        except Unresolvable:
            if re.match(r"https?:", pointer):
                return f'"$ref": "{safe(pointer, 120)}" leads to the network, and a client must not follow it'
            return f'"$ref": "{safe(pointer, 120)}" leads nowhere'
    return ""


def _references(value: Any) -> tuple[list[str], bool]:
    found, scoped = [], False
    todo = [value]
    while todo:
        item = todo.pop()
        if isinstance(item, dict):
            if isinstance(item.get("$ref"), str):
                found.append(item["$ref"])
            scoped = scoped or isinstance(item.get("$id"), str)
            todo += [inner for key, inner in item.items() if key not in ("const", "enum", "default", "examples")]
        elif isinstance(item, list):
            todo += item
    return found, scoped


def name_of(kind: str, item: Any, position: int = 0) -> str:
    name = item.get(KINDS[kind][0]) if isinstance(item, dict) else None
    return name if isinstance(name, str) and name else f"number {position + 1}"


def check_list(kind: str, items: list[Any], refused: str = "") -> list[Finding]:
    """`refused` is what the client of the SDK said to this list, if it did not accept it."""
    findings: list[Finding] = []
    key, model = KINDS[kind]
    one = kind[:-1]
    for position, item in enumerate(items):
        where = f"{one} {name_of(kind, item, position)}"
        if problem := _definition(kind, model, item):
            findings.append(Finding("bad-definition", where, f"The definition is not valid: {problem[0]}.", [problem[1]]))
        if isinstance(item, dict):
            findings += check_texts(where, {k: v for k, v in item.items() if k != "_meta"})
            if kind == "tools":
                findings += _tool(where, item)
    if refused and not any(finding.level == BROKEN for finding in findings):
        seen = f"The client of the SDK does not accept the list of {kind}."
        findings.append(Finding("bad-definition", kind, seen, [safe(refused, 300)]))
    if kind == "tools":
        named = [name_of(kind, item, i) for i, item in enumerate(items)]
        if odd := [name for name in named if not (TOOL_NAME_REGEX.match(name) or name.startswith("number "))]:
            seen = "The specification advises 1 to 128 ASCII letters, digits and _ - . in the name of a tool."
            advice = "Choose such a name, because some hosts and models take no other."
            findings.append(Finding("bad-definition", kind, seen, [safe(", ".join(odd), 200)], advice, softer=NOTE))
    names = Counter(item[key] for item in items if isinstance(item, dict) and isinstance(item.get(key), str))
    for name, times in names.items():
        if times > 1:
            findings.append(Finding("duplicate-name", f"{one} {name}", f"{times} {kind} have the {key} {name!r}."))
    if kind == "tools":
        findings += _promises(items)
    return findings


def _definition(kind: str, model: Any, item: Any) -> tuple[str, str] | None:
    try:
        model.model_validate(item, by_name=False)
    except ValueError as exc:
        first = exc.errors()[0] if hasattr(exc, "errors") else {"loc": (), "msg": str(exc)}  # type: ignore[attr-defined]
        place = ".".join(map(str, first["loc"])) or "the definition"
        return f"{safe(place)}: {safe(first['msg'], 200)}", safe(json.dumps(item, ensure_ascii=False), 200)
    if kind != "tools":
        return None
    root = item["inputSchema"].get("type")
    if root != "object":
        return 'the root of the input schema must have "type": "object"', f'"type": {safe(json.dumps(root), 80)}'
    for name in ("inputSchema", "outputSchema"):
        if item.get(name) is not None and (problem := check_schema(item[name])):
            return f"{name} is no usable JSON Schema", problem
    if problem := find_invalid_x_mcp_header(item["inputSchema"]):
        return "a client drops this tool because of its x-mcp-header", safe(problem, 200)
    return None


def _mentions(text: str, word: str) -> bool:
    """Whether a text has the word, or a longer one that begins with it. A name of one or two letters must stand alone."""
    end = r"(?![^\W_])" if len(word) < 3 else ""
    return bool(re.search(rf"(?<![^\W_]){re.escape(word)}{end}", text, re.IGNORECASE))


def _tool(where: str, tool: dict[str, Any]) -> list[Finding]:
    findings = []
    description = tool.get("description")
    text = description if isinstance(description, str) else ""
    if not text.strip():
        shown = "no description" if description is None else f'"description": {json.dumps(description)}'
        findings.append(Finding("no-description", where, "The tool has no description that a model could read.", [shown]))
    schema = tool.get("inputSchema")
    properties = _parameters(schema)
    vague = []
    for name, value in properties.items():
        # A description of the tool that names the parameter is taken as an explanation. How good it is, nobody checks.
        words = [name, *(w for w in re.split(r"[\W_]+|(?<=[a-z])(?=[A-Z])", name) if len(w) > 2)]
        if not _described(value, schema) and not any(_mentions(text, word) for word in words):
            vague.append(f"{safe(name)}: no description, and the tool's own does not mention it")
    needed = schema.get("required") if isinstance(schema, dict) and not schema.keys() & ELSEWHERE else None
    missing = [n for n in needed if isinstance(n, str) and n not in properties] if isinstance(needed, list) else []
    vague += [f"{safe(name)}: required, and never defined" for name in missing]
    if vague:
        seen = f"{len(vague)} of {len(properties) + len(missing)} parameters leave a model guessing."
        findings.append(Finding("vague-parameter", where, seen, vague[:8]))
    hints = tool.get("annotations")
    if isinstance(hints, dict) and hints.get("readOnlyHint") is True and hints.get("destructiveHint") is True:
        shown = '"readOnlyHint": true, "destructiveHint": true'
        seen = "The tool says that it only reads, and that it destroys."
        findings.append(Finding("contradicting-hints", where, seen, [shown]))
    return findings


def _described(value: Any, root: Any) -> bool:
    """Whether anything explains a parameter: a description or a list of values, itself, behind a reference, or in a part."""
    todo = [value]
    for _ in range(100):
        if not todo:
            return False
        part = todo.pop(0)
        if not isinstance(part, dict):
            continue
        if str(part.get("description") or "").strip() or part.get("enum"):
            return True
        inside = part.get("properties")
        todo += [part.get("items"), part.get("additionalProperties"), *(inside.values() if isinstance(inside, dict) else ())]
        todo += [one for key in ("anyOf", "oneOf", "allOf") if isinstance(part.get(key), list) for one in part[key]]
        if isinstance(pointer := part.get("$ref"), str):
            if not pointer.startswith("#/"):
                return True  # nobody has looked there, so nothing is claimed
            place = root
            for step in pointer[2:].split("/"):
                place = place.get(step.replace("~1", "/").replace("~0", "~")) if isinstance(place, dict) else None
            todo.append(place)
    return True  # too much to look through, so nothing is claimed


def _parameters(schema: Any, depth: int = 0) -> dict[str, Any]:
    """The parameters of a tool, also those that stand in the parts of an allOf."""
    if not isinstance(schema, dict) or depth > 5:
        return {}
    found: dict[str, Any] = {}
    parts = schema.get("allOf")
    for part in parts if isinstance(parts, list) else ():
        found |= _parameters(part, depth + 1)
    own = schema.get("properties")
    return found | (own if isinstance(own, dict) else {})


ELSEWHERE = {"$ref", "$dynamicRef", "anyOf", "oneOf", "if", "patternProperties", "dependentSchemas"}  # may define more


def _promises(tools: list[Any]) -> list[Finding]:
    evidence = []
    for key, name in (("outputSchema", "output schema"), ("annotations", "annotations")):
        without = [name_of("tools", tool, i) for i, tool in enumerate(tools) if not (isinstance(tool, dict) and tool.get(key))]
        if without:
            evidence.append(f"no {name}: {safe(', '.join(without), 200)}")
    seen = "Some tools do not say what they return, or whether they change anything."
    return [Finding("no-promises", "tools", seen, evidence)] if evidence else []


def once(items: list[Any]) -> list[Any]:
    """Without doubles, in the same order. The text of each item is compared, because the items themselves take too long."""
    return list({json.dumps(item, sort_keys=True): item for item in items}.values())


def check_stability(kind: str, first: list[Any], second: list[Any]) -> list[Finding]:
    """Two visits, one after the other. Nothing has happened between them that house-call knows of."""
    if first == second:
        return []
    a, b = ([json.dumps(item, sort_keys=True) for item in items] for items in (first, second))
    names = [[name_of(kind, item, i) for i, item in enumerate(items)] for items in (first, second)]
    if Counter(a) == Counter(b):
        seen = f"The same {kind} came in another order at the second visit."
        shown = [f"visit {i}: {safe(', '.join(row), 200)}" for i, row in enumerate(names, 1)]
    else:
        seen = f"The list of {kind} had other content at the second visit."
        shown = [f"only at visit 1: {safe(item, 200)}" for item in sorted((Counter(a) - Counter(b)).elements())[:2]]
        shown += [f"only at visit 2: {safe(item, 200)}" for item in sorted((Counter(b) - Counter(a)).elements())[:2]]
    return [Finding("unstable-list", kind, seen, shown)]


# ---- the answer of a call

# Only as the whole value: in the middle of a text it can be a line of a log, which a tool returned as it should.
ADDRESS = re.compile(r"\s*(<[^<>\n]{1,200} at 0x[0-9A-Fa-f]{6,16}>|\[object Object\])\s*")


def _loaded(text: str) -> Any:
    try:
        return json.loads(text) if text.lstrip()[:1] in ("{", "[", '"') else None
    except (ValueError, RecursionError):
        return None


def _packed(path: str, text: str) -> bool:
    """Whether a text is JSON where a value was expected. A block of text may hold JSON, but not JSON in a string."""
    value = _loaded(text)
    return isinstance(_loaded(value) if isinstance(value, str) else value if path != "text" else None, dict | list)


def read_answer(name: str, body: dict[str, Any] | None, tool: Any, problem: str = "") -> tuple[list[Finding], list[str]]:
    """What a model would get from a call, and what is wrong with it.

    `tool` is None if the server lists no such tool, and `problem` is what the client of the SDK said, if it said anything.
    """
    where = f"call of {name}"
    if body is None:
        return [Finding("call-failed", where, "No answer came.", [safe(problem, 300)])], []
    error, result = body.get("error"), body.get("result") or {}
    content = result.get("content")
    blocks = [block for block in content if isinstance(block, dict)] if isinstance(content, list) else []
    texts = [str(block.get("text", "")) for block in blocks if block.get("type") == "text"]
    view = [f"text: {text}" for text in texts]
    others = [block.get("type") for block in blocks if block.get("type") != "text"]
    view += [f"{kind}: not visible to a model that only reads text" for kind in others]
    if result.get("resultType") == "input_required":
        asked = result.get("inputRequests")
        questions = asked.items() if isinstance(asked, dict) else ()
        view = ["The server asks something before it goes on. house-call does not answer."]
        view += [f"question {key}: {json.dumps(value, ensure_ascii=False)}" for key, value in questions]
        return check_texts(where, asked), view
    if error or result.get("isError") is True:
        shown = str(error.get("message")) if error else "\n".join(texts)
        if tool is None:
            return [], [f"The server refused a tool that it does not list: {shown}"]
        kind = "refused the call" if error else "says that the tool failed (isError)"
        return [Finding("call-failed", where, f"The server {kind}.", [safe(shown, 300)])], view
    structured = result.get("structuredContent")
    if structured is not None:
        view.append(f"structured: {json.dumps(structured, ensure_ascii=False)}")
    findings = check_texts(where, {"content": blocks, "structuredContent": structured})
    if tool is None:
        seen = "The server lists no such tool, and answered as if it had worked."
        findings.append(Finding("unknown-tool", where, seen, [safe(line, 200) for line in view[:3]]))
    schema = tool.get("outputSchema") if isinstance(tool, dict) else None
    if isinstance(schema, dict):
        findings += _against(where, schema, structured, "structuredContent" in result)
    if not view:
        view.append("Nothing: the answer holds no content.")
    everywhere = [*(("text", text) for text in texts), *strings(structured, "structuredContent")]
    # Without structured content, the values stand in the text, perhaps as JSON.
    inside = [pair for text in texts for pair in strings(_loaded(text), "text")] if structured is None else []
    for path, text in everywhere + inside:
        if match := ADDRESS.fullmatch(text):
            seen = "The answer holds the name of an object in the server's memory, where its value should be."
            findings.append(Finding("opaque-answer", where, seen, [f"{path}: {safe(match[1], 200)}"]))
            break
    for path, text in everywhere:
        if _packed(path, text):
            seen = "The answer holds JSON inside a string. Is it a document, or a value packed into a string by mistake?"
            advice = "Leave a document as it is. If it is a value, return the value itself."
            findings.append(Finding("opaque-answer", where, seen, [f"{path}: {safe(text, 200)}"], advice, softer=NOTE))
            break
    if problem and not any(finding.level == BROKEN for finding in findings):
        seen = "The client of the SDK does not accept the answer."
        findings.append(Finding("broken-answer", where, seen, [safe(problem, 300)]))
    return findings, view


def _against(where: str, schema: dict[str, Any], structured: Any, present: bool) -> list[Finding]:
    if not present:
        seen = "The tool promises an output schema, and the answer has no structured content."
        return [Finding("broken-answer", where, seen, ['no "structuredContent" in the result'])]
    try:
        validator_for(schema, Draft202012Validator)(schema, registry=REGISTRY).validate(structured)
    except ValidationError as exc:
        place = ".".join(map(str, exc.absolute_path)) or "the root"
        seen = "The structured content does not fit the output schema of the tool."
        return [Finding("broken-answer", where, seen, [f"{safe(place)}: {safe(exc.message, 250)}"])]
    except Exception:  # an unusable schema is a finding of the list already
        return []
    return []
