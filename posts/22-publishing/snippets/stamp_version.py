"""Post 22, section 6: a dry run of the first server's publish workflow.

Run from the series root:
    uv run python posts/22-publishing/snippets/stamp_version.py

Nothing is uploaded, nothing is published, and no GitHub runner is involved.
The script reads code/05-first-server/.github/workflows/publish.yml and prints
its steps in order. For a pretend tag v0.2.1 on a commit whose pyproject.toml
still says 0.2.0, it evaluates the "Check that the tag matches pyproject.toml"
step, then shows what the "Stamp the version from the tag" step would do to a
copy of server.json held in memory if that check were skipped. The step runs jq
on the runner; here its filter is reproduced in Python. The copy is stamped
twice: with the project's filter, which moves both version fields, and with the
filter the registry's GitHub Actions page shows as optional, which moves only
the top-level one. Each result is compared with the version `uv build` would
put on the package, which comes from pyproject.toml and not from the tag.
Last, it connects an in-memory client to the server itself and prints the
version the server reports about itself.
"""

from __future__ import annotations

import asyncio
import copy
import json
import sys
import tomllib
from pathlib import Path

import yaml

sys.dont_write_bytecode = True  # leave no __pycache__ behind in code/
ROOT = Path(__file__).resolve().parents[3]
PROJECT = ROOT / "code" / "05-first-server"
sys.path.insert(0, str(PROJECT / "src"))

from mcp import Client  # noqa: E402

from system_info import mcp  # noqa: E402


def stamp_both(entry: dict, v: str) -> dict:
    """jq: .version = $v | .packages[0].version = $v"""
    out = copy.deepcopy(entry)
    out["version"] = v
    out["packages"][0]["version"] = v
    return out


def stamp_top_level(entry: dict, v: str) -> dict:
    """jq: .version = $v"""
    out = copy.deepcopy(entry)
    out["version"] = v
    return out


def report(label: str, entry: dict, built: str) -> None:
    top, pkg = entry["version"], entry["packages"][0]["version"]
    print(f"{label}: version {top}, packages[0].version {pkg}, package uv build makes {built}")
    print(f"    the two fields agree: {top == pkg}; the entry names the package that is built: {pkg == built}")


async def main() -> None:
    workflow = yaml.safe_load((PROJECT / ".github" / "workflows" / "publish.yml").read_text(encoding="utf-8"))
    steps = workflow["jobs"]["publish"]["steps"]
    print("== publish.yml, steps in order ==")
    for number, step in enumerate(steps, start=1):
        print(f"{number}. {step['name']}")
    print(f"permissions: {workflow['jobs']['publish']['permissions']}")

    entry = json.loads((PROJECT / "server.json").read_text(encoding="utf-8"))
    built = tomllib.loads((PROJECT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    ref = "refs/tags/v0.2.1"
    tag_version = ref.removeprefix("refs/tags/v")  # VERSION="${GITHUB_REF#refs/tags/v}"
    print("\n== the check step ==")
    # test "${GITHUB_REF#refs/tags/v}" = "<version in pyproject.toml>"
    for candidate in (ref, "refs/tags/v0.2.0"):
        v = candidate.removeprefix("refs/tags/v")
        verdict = "passes" if v == built else "fails, the job stops here"
        print(f"{candidate} against pyproject.toml {built}: test {verdict}")

    print(f"\n== stamping for {ref}, if the check were skipped ==")
    report("both fields", stamp_both(entry, tag_version), built)
    report("top level only", stamp_top_level(entry, tag_version), built)

    print("\n== what the running server says about itself ==")
    async with Client(mcp) as client:
        info = client.server_info
        print(f"serverInfo: name={info.name!r} version={info.version!r}")
    print(f"server.json: name={entry['name']!r} version={entry['version']!r}")


asyncio.run(main())
