"""List what a server publishes, as Markdown that you can commit and compare.

The script opens an in-memory client on the server of post 05. It prints one
table row for each tool: its input properties, whether it has an output schema,
and two of its annotations. The resources, resource templates and prompts
follow.

Look for the word "null" in the output-schema column, which would be a missing
schema, and at the row of `terminate_process`, which should publish `pid` and
nothing else. Nothing here depends on what the machine is doing, so unchanged
code gives unchanged output.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # write no cache files into the server's folder
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "posts" / "05-first-server" / "snippets" / "project" / "first-server" / "src"))

from mcp import Client  # noqa: E402

from system_info import mcp  # noqa: E402


def hint(value: bool | None) -> str:
    return "unset" if value is None else str(value).lower()


async def main() -> None:
    print("| Tool | Input properties | Output schema | readOnlyHint | destructiveHint |")
    print("|---|---|---|---|---|")
    async with Client(mcp) as c:
        for t in (await c.list_tools()).tools:
            props = ", ".join((t.input_schema or {}).get("properties", {})) or "none"
            out = "yes" if t.output_schema else "**null**"
            ann = t.annotations
            read_only = hint(ann.read_only_hint if ann else None)
            destructive = hint(ann.destructive_hint if ann else None)
            print(f"| `{t.name}` | {props} | {out} | {read_only} | {destructive} |")

        resources = [str(r.uri) for r in (await c.list_resources()).resources]
        templates = [t.uri_template for t in (await c.list_resource_templates()).resource_templates]
        prompts = [p.name for p in (await c.list_prompts()).prompts]
    print()
    print(f"Resources: {', '.join(f'`{u}`' for u in resources) or 'none'}")
    print(f"Resource templates: {', '.join(f'`{u}`' for u in templates) or 'none'}")
    print(f"Prompts: {', '.join(f'`{p}`' for p in prompts) or 'none'}")


asyncio.run(main())
