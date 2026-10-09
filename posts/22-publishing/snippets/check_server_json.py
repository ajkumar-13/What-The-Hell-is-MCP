"""Post 22, sections 3 and 4: check the first server's server.json by hand, offline.

Run from the series root:
    uv run python posts/22-publishing/snippets/check_server_json.py

Nothing is fetched and nothing is published. The published schema lives at
https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json and
is not cached in this repository, so SUBSET below transcribes, by hand, the
constraints of that schema which section 3's table lists. It is not the schema
file: passing it is necessary, not sufficient, and `mcp-publisher validate` is
the real check. The script then makes the cross-checks no schema can make (the
entry against pyproject.toml and the README), and finally shows the error a
too-long description and a name without its slash produce.
"""

from __future__ import annotations

import copy
import json
import re
import tomllib
from pathlib import Path

from jsonschema import Draft7Validator

ROOT = Path(__file__).resolve().parents[3]
PROJECT = ROOT / "code" / "05-first-server"

# Constraints of server.schema.json (2025-12-11) as section 3 tabulates them.
SUBSET = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "type": "object",
    "required": ["name", "description", "version"],
    "properties": {
        "name": {
            "type": "string",
            "minLength": 3,
            "maxLength": 200,
            "pattern": r"^[a-zA-Z0-9.-]+/[a-zA-Z0-9._-]+$",
        },
        "description": {"type": "string", "minLength": 1, "maxLength": 100},
        "version": {"type": "string", "maxLength": 255},
        "title": {"type": "string", "maxLength": 100},
        "repository": {"type": "object", "required": ["url", "source"]},
        "packages": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["registryType", "identifier", "transport"],
                "properties": {
                    "version": {"type": "string", "not": {"const": "latest"}},
                    "fileSha256": {"type": "string", "pattern": "^[a-f0-9]{64}$"},
                    "transport": {
                        "type": "object",
                        "required": ["type"],
                        "properties": {"type": {"enum": ["stdio", "streamable-http", "sse"]}},
                    },
                },
            },
        },
    },
}


def errors(document: dict) -> list[str]:
    """One line per failure: where, which keyword, and the validator's message."""
    lines = []
    for e in Draft7Validator(SUBSET).iter_errors(document):
        message = e.message
        if isinstance(e.instance, str) and len(e.instance) > 40:
            message = message.replace(repr(e.instance), f"<{len(e.instance)} characters>")
        where = ".".join(map(str, e.path)) or "(top level)"
        keyword = e.validator if e.validator == "pattern" else f"{e.validator} {e.validator_value}"
        lines.append(f"{where} ({keyword}): {message}")
    return lines


def main() -> None:
    entry = json.loads((PROJECT / "server.json").read_text(encoding="utf-8"))
    project = tomllib.loads((PROJECT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    readme = (PROJECT / "README.md").read_text(encoding="utf-8")
    package = entry["packages"][0]

    print("== code/05-first-server/server.json against the transcribed constraints ==")
    print(f"$schema: {entry['$schema']}")
    print(f"name: {entry['name']} ({len(entry['name'])} characters)")
    print(f"description: {len(entry['description'])} of at most 100 characters")
    print(f"errors: {errors(entry) or 'none'}")

    print("\n== the entry against the package it points at ==")
    marker = re.search(r"<!--\s*mcp-name:\s*(\S+)\s*-->", readme)
    checks = [
        ("identifier equals the pyproject name", package["identifier"], project["name"]),
        ("top-level version equals the pyproject version", entry["version"], project["version"]),
        ("package version equals the pyproject version", package["version"], project["version"]),
        ("README is the package description on PyPI", project["readme"], "README.md"),
        ("mcp-name marker in the README equals name", marker.group(1) if marker else None, entry["name"]),
    ]
    for label, have, want in checks:
        print(f"{'ok  ' if have == want else 'FAIL'} {label}: {have!r}")

    print("\n== two broken copies ==")
    long_description = copy.deepcopy(entry)
    long_description["description"] = entry["description"] + " and much more besides, in detail"
    print(f"description of {len(long_description['description'])} characters:")
    for line in errors(long_description):
        print(f"  {line}")
    no_slash = copy.deepcopy(entry)
    no_slash["name"] = "system-info"
    print("name 'system-info':")
    for line in errors(no_slash):
        print(f"  {line}")


main()
