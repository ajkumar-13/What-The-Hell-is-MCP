"""Post 22, Sections 6 and 9: a dry run of the workflow that publishes the first server.

The script reads publish.yml, the workflow from post 05, and prints its steps
in order, job by job. Then it pretends that somebody has pushed the tag v0.2.1 while
pyproject.toml still says 0.2.0. It shows what the check in step 6 does, and
what step 7 would write into server.json if there were no check: once with the
workflow's own filter, and once with the shorter one from the registry's guide.

Look at the two lines under each stamp. Do the two fields agree with each
other, and do they name the package that is really built?

At the end, a client asks the running server for its name and version. Nothing
is uploaded or published, and the filters, which the workflow runs with jq, are
repeated here in Python on a copy in memory.
"""

from __future__ import annotations

import asyncio
import copy
import json
import sys
import tomllib
from pathlib import Path

import yaml

sys.dont_write_bytecode = True  # write no cache files into the project
ROOT = Path(__file__).resolve().parents[3]
PROJECT = ROOT / "posts" / "05-first-server" / "snippets" / "project" / "first-server"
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
    print("== publish.yml, steps in order ==")
    number = 0
    for name, job in workflow["jobs"].items():
        print(f"{name}, permissions {job['permissions']}")
        for step in job["steps"]:
            number += 1
            print(f"{number:4}. {step['name']}")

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
