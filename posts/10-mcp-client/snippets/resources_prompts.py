"""How long a list stays fresh, and how to read a resource and a prompt.

For each list of the server of post 05, the script prints the two caching
fields that came with it. Then it asks the SDK which client methods can use the
cache, and which results carry the caching fields at all. Compare the two
lists: tool calls and prompts are in neither.

At the end it reads one resource, fetches one prompt, and asks for a resource
that does not exist, which raises an exception.
"""

from __future__ import annotations

import asyncio
import inspect
import logging
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # leave no compiled files behind
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "posts" / "05-first-server" / "snippets" / "project" / "first-server" / "src"))

import mcp_types  # noqa: E402
from mcp import Client  # noqa: E402

from system_info import mcp  # noqa: E402

logging.disable(logging.INFO)  # hide the server's log line about the unknown resource


async def main() -> None:
    async with Client(mcp) as client:
        print("== cache hints on the list results ==")
        for method, call in [
            ("tools/list", client.list_tools),
            ("resources/list", client.list_resources),
            ("resources/templates/list", client.list_resource_templates),
            ("prompts/list", client.list_prompts),
        ]:
            result = await call()
            print(f"{method:<26} ttlMs={result.ttl_ms} cacheScope={result.cache_scope!r}")

        print("\n== which Client methods take cache_mode ==")
        for name in ["list_tools", "list_resources", "list_resource_templates", "list_prompts",
                     "read_resource", "call_tool", "get_prompt"]:
            takes = "cache_mode" in inspect.signature(getattr(Client, name)).parameters
            print(f"{name:<24} {takes}")

        print("\n== which results extend CacheableResult ==")
        for name in ["ListToolsResult", "ReadResourceResult", "CallToolResult", "GetPromptResult"]:
            print(f"{name:<20} {issubclass(getattr(mcp_types, name), mcp_types.CacheableResult)}")

        print("\n== a resource and a prompt ==")
        read = await client.read_resource("system://processes/top")
        print(f"resources/read system://processes/top: first line {read.contents[0].text.splitlines()[0]!r}")
        prompt = await client.get_prompt("diagnose_performance", {"symptom": "slow"})
        print(f"prompts/get diagnose_performance: {len(prompt.messages)} message(s), "
              f"role {prompt.messages[0].role!r}")

        print("\n== a resource the server does not have ==")
        try:
            await client.read_resource("system://does/not/exist")
        except Exception as exc:  # noqa: BLE001 - the point is to see what arrives
            print(repr(exc))


asyncio.run(main())
