"""Three requests, as the client sends them.

A client in this process talks to the server of post 05. The script prints the
method and the params of three requests: completion/complete for the disk
template, prompts/get for diagnose_performance, and subscriptions/listen.

Look at how little each request holds. The `_meta` object, which every request
carries (post 03), is shown only as a list of its keys. The transport adds
`jsonrpc` and `id` around what you see here.

To see the params, the script wraps `send_raw_request`, a private method inside
mcp 2.3.0. It only watches, and a later release may move that method.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # leave no __pycache__ folder behind
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "posts" / "05-first-server" / "snippets" / "project" / "first-server" / "src"))

from mcp import Client  # noqa: E402
from mcp_types import ResourceTemplateReference  # noqa: E402

from system_info import mcp  # noqa: E402


def show(method: str, params: dict) -> None:
    params = dict(params)
    meta = params.pop("_meta", {})
    print(f"\n== {method} ==")
    print(f"params._meta keys: {sorted(meta)}")
    print(json.dumps({"method": method, "params": params}, indent=2))


async def main() -> None:
    async with Client(mcp) as client:
        # Put our own function in front of the one that sends, print, then send as usual.
        dispatcher = client.session._dispatcher
        send = dispatcher.send_raw_request

        async def observe(method, params, opts=None):
            show(method, params)
            return await send(method, params, opts)

        dispatcher.send_raw_request = observe

        await client.complete(
            ref=ResourceTemplateReference(uri="system://disk/{disk}"),
            argument={"name": "disk", "value": "r"},
        )
        await client.get_prompt("diagnose_performance", {"symptom": "high fan noise"})
        async with client.listen(
            resources_list_changed=True,
            resource_subscriptions=["system://processes/top"],
        ) as sub:
            print(f"\nacknowledged; subscription id {sub.subscription_id!r}")


asyncio.run(main())
