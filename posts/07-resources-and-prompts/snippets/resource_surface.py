"""What the server offers besides its tools.

A client in this process talks to the server of post 05. The script prints the
capabilities that the server declares, its three lists, and the first line of
two resource reads.

Look at the caching fields under each list, which are zero and private unless a
server says otherwise. And look at the list that was asked for with the cursor
`page-2`: the server never issued that cursor, and it changes nothing.
"""

from __future__ import annotations

import asyncio
import json
import sys
from importlib.metadata import version
from pathlib import Path

sys.dont_write_bytecode = True  # leave no __pycache__ folder behind
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "posts" / "05-first-server" / "snippets" / "project" / "first-server" / "src"))

from mcp import Client  # noqa: E402

from system_info import mcp  # noqa: E402


def wire(model) -> dict:
    """The object as it travels, with camelCase names and without the fields that are not set."""
    return model.model_dump(mode="json", by_alias=True, exclude_none=True)


def caching(result) -> str:
    return f"ttlMs={result.ttl_ms} cacheScope={result.cache_scope!r} nextCursor={result.next_cursor!r}"


async def main() -> None:
    print(f"mcp {version('mcp')}, mcp-types {version('mcp-types')}, Python {sys.version.split()[0]}")

    async with Client(mcp) as client:
        caps = wire(client.server_capabilities)
        print("\n== capabilities in the server/discover result ==")
        for key in ("resources", "prompts", "completions"):
            print(f"{key}: {json.dumps(caps.get(key))}")

        resources = await client.list_resources()
        print("\n== resources/list ==")
        for item in resources.resources:
            print(json.dumps(wire(item)))
        print(caching(resources))

        templates = await client.list_resource_templates()
        print("\n== resources/templates/list ==")
        for item in templates.resource_templates:
            print(json.dumps(wire(item)))
        print(caching(templates))

        prompts = await client.list_prompts()
        print("\n== prompts/list ==")
        for item in prompts.prompts:
            print(json.dumps(wire(item)))
        print(caching(prompts))

        print("\n== resources/list with cursor 'page-2' ==")
        paged = await client.list_resources(cursor="page-2")
        print(f"{len(paged.resources)} resource(s); {caching(paged)}")

        print("\n== resources/read ==")
        for uri in ("system://processes/top", "system://disk/root"):
            read = await client.read_resource(uri)
            first = read.contents[0]
            print(f"{uri}: {len(read.contents)} content entry, mimeType {first.mime_type!r}, "
                  f"first line {first.text.splitlines()[0]!r}; ttlMs={read.ttl_ms} "
                  f"cacheScope={read.cache_scope!r}")


asyncio.run(main())
