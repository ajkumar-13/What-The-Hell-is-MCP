"""The four answers a user can give, and what the tool makes of each.

A client calls `terminate_process` four times. Each time a small function plays
the user: it submits the form with the box ticked, submits it with the box
empty, declines, or closes the form. Look at the second line of the output:
the form was accepted, and the answer in it is no.

The last part counts how often the question is shown during one call.

The process id is 999999, which does not exist, so even the first answer finds
nothing to terminate.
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
from mcp_types import ElicitResult  # noqa: E402

from system_info import mcp  # noqa: E402


def user(action: str, content: dict | None = None, seen: list | None = None):
    """An elicitation callback that always answers the same way."""

    async def callback(context, params):
        if seen is not None:
            seen.append(params.message)
        return ElicitResult(action=action, content=content)

    return callback


async def main() -> None:
    print("== terminate_process(pid=999999), one call per answer ==")
    for action, content in (
        ("accept", {"confirm": True}),
        ("accept", {"confirm": False}),
        ("decline", None),
        ("cancel", None),
    ):
        async with Client(mcp, elicitation_callback=user(action, content)) as client:
            # The client sees the question, collects the answer and retries by itself.
            result = await client.call_tool("terminate_process", {"pid": 999999})
        label = f"{action} {json.dumps(content)}" if content else action
        print(f"{label:<28} isError={json.dumps(result.is_error)}  {result.content[0].text}")

    print("\n== the questions shown for one call, terminate_process(pid=999999) ==")
    seen: list[str] = []
    async with Client(mcp, elicitation_callback=user("decline", seen=seen)) as client:
        await client.call_tool("terminate_process", {"pid": 999999})
    print(f"asked {len(seen)} time(s)")
    for text in seen:
        print(f"text: {text}")


asyncio.run(main())
