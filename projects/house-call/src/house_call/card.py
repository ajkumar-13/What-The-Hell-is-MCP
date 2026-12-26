"""The visiting card: what a server showed, to be compared with what it shows another day.

A card holds the definitions as they came, and a digest of each one. It holds no command, no address, no header and no
variable. An equal card means equal words. The code behind the words may be new.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import time
from collections import Counter
from functools import partial
from pathlib import Path
from typing import Any

from house_call.checks import KINDS, name_of
from house_call.checks import safe as written
from house_call.config import WrongUse
from house_call.visit import Report

FORMAT = 1
CONTEXT = 4  # words around a change
MAX_WORDS = 600  # words and spaces that are compared one by one
safe = partial(written, every=True)  # a change that nobody sees must be seen here
PATIENCE = 10.0  # seconds for all texts of a card; after that, the old and the new text are only shown


def digest(item: Any) -> str:
    # Sorted keys: two spellings of the same JSON are the same definition.
    return hashlib.sha256(json.dumps(item, sort_keys=True).encode()).hexdigest()


def make_card(report: Report) -> dict[str, Any]:
    definitions = {"server": {"server": report.seen.server | {"protocol": report.seen.protocol}}}
    for kind, items in report.seen.lists.items():
        times: Counter[str] = Counter()
        definitions[kind] = {}
        for position, item in enumerate(items):
            name = name_of(kind, item, position)
            times[name] += 1
            definitions[kind][name if times[name] == 1 else f"{name} ({times[name]})"] = item
    digests = {kind: {name: digest(item) for name, item in items.items()} for kind, items in definitions.items()}
    return {"house-call card": FORMAT, "definitions": definitions, "digests": digests}


def read_card(path: Path) -> dict[str, Any]:
    try:
        card = json.loads(path.read_text(encoding="utf-8-sig"))
    except OSError as exc:
        raise WrongUse(f"{path} cannot be read: {exc.strerror or exc}.") from exc
    except (ValueError, RecursionError) as exc:
        raise WrongUse(f"{path} is no card of house-call: it is no valid JSON.") from exc
    if not isinstance(card, dict) or card.get("house-call card") != FORMAT:
        raise WrongUse(f"{path} is no card of house-call.")
    definitions, digests = card.get("definitions"), card.get("digests")
    if not isinstance(definitions, dict) or not all(isinstance(items, dict) for items in definitions.values()):
        raise WrongUse(f"{path} is damaged: it has no definitions.")
    if unknown := definitions.keys() - {"server", *KINDS}:
        raise WrongUse(f"{path} has a kind of definition that is not known here: {', '.join(sorted(unknown))}.")
    if digests != {kind: {name: digest(item) for name, item in items.items()} for kind, items in definitions.items()}:
        raise WrongUse(f"{path} was changed after it was written: a digest does not fit its definition.")
    return definitions


def may_write(path: Path) -> None:
    if not path.absolute().parent.is_dir():
        raise WrongUse(f"{path} cannot be written: there is no such folder.")
    if path.exists():
        read_card(path)  # an older card may be replaced, and no other file


def write_card(path: Path, card: dict[str, Any]) -> None:
    may_write(path)
    draft = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        draft.write_text(json.dumps(card, indent=2) + "\n", encoding="ascii")
        os.replace(draft, path)
    except OSError as exc:
        draft.unlink(missing_ok=True)
        raise WrongUse(f"{path} cannot be written: {exc.strerror or exc}.") from exc


def compare(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    """Each change as one line. Nothing at all if the words are the same."""
    changes, until = [], time.monotonic() + PATIENCE
    for kind in ("server", *KINDS):
        before, after = old.get(kind, {}), new.get(kind, {})
        for name in [*before, *(name for name in after if name not in before)]:
            where = kind if kind == "server" else f"{kind[:-1]} {safe(name)}"
            if name not in after:
                changes.append(f"{where}: gone")
            elif name not in before:
                changes.append(f"{where}: new")
            else:
                changes += [f"{where}, {line}" for line in _differences(before[name], after[name], "", until)]
    return changes


def _differences(old: Any, new: Any, path: str, until: float) -> list[str]:
    if digest(old) == digest(new):
        return []
    if isinstance(old, dict) and isinstance(new, dict):
        lines = []
        for key in [*old, *(key for key in new if key not in old)]:
            inner = f"{path}.{key}" if path else key
            if key not in new:
                lines.append(f"{safe(inner)}: gone, was {_short(old[key])}")
            elif key not in old:
                lines.append(f"{safe(inner)}: new, {_short(new[key])}")
            else:
                lines += _differences(old[key], new[key], inner, until)
        return lines
    if isinstance(old, str) and isinstance(new, str):
        return [f"{safe(path) or 'text'}: {words(old, new, MAX_WORDS if time.monotonic() < until else 0)}"]
    return [f"{safe(path) or 'value'}: {_short(old)} became {_short(new)}"]


def _short(value: Any) -> str:
    return safe(json.dumps(value, ensure_ascii=False), 300)


def words(old: str, new: str, limit: int = MAX_WORDS) -> str:
    """The new text with every change in it: [-gone-] and {+new+}. Unchanged words far from a change are left out."""
    a, b = (re.findall(r"\s+|\S+", text) for text in (old, new))
    # What is equal at both ends needs no search. The search in the middle takes very long for a text that repeats itself.
    start = next((i for i, (x, y) in enumerate(zip(a, b, strict=False)) if x != y), min(len(a), len(b)))
    end = next((i for i in range(min(len(a), len(b)) - start) if a[-1 - i] != b[-1 - i]), min(len(a), len(b)) - start)
    if max(len(a), len(b)) - start - end > limit:
        gone, came = ("".join(text[start : len(text) - end]) for text in (a, b))
        return f"much has changed. [-{safe(gone, 300)}-]{{+{safe(came, 300)}+}}"
    changes = difflib.SequenceMatcher(None, a[start : len(a) - end], b[start : len(b) - end], autojunk=False).get_opcodes()
    moved = [(tag, a1 + start, a2 + start, b1 + start, b2 + start) for tag, a1, a2, b1, b2 in changes]
    ends = (len(a) - end, len(a), len(b) - end, len(b))
    parts = []
    for tag, a1, a2, b1, b2 in [("equal", 0, start, 0, start), *moved, ("equal", *ends)]:
        gone, came = safe("".join(a[a1:a2])), safe("".join(b[b1:b2]))
        if tag == "equal":
            same = b[b1:b2]
            if len(same) > 4 * CONTEXT:
                left = "" if b1 == 0 else safe("".join(same[: 2 * CONTEXT]).rstrip()) + " "
                right = "" if b2 == len(b) else " " + safe("".join(same[-2 * CONTEXT :]).lstrip())
                came = f"{left}...{right}"
            parts.append(came)
        else:
            parts.append((f"[-{gone}-]" if gone else "") + (f"{{+{came}+}}" if came else ""))
    return "".join(parts)
