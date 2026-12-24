"""Test a tool that asks its user, with a function in the user's place.

The tool is `terminate_process` from the server of post 05. Process 999999 does
not exist, so even a yes ends nothing. There are three parts:

1. The four possible answers. Look at `isError`: it is false every time, so only
   the text tells them apart.
2. A client without a callback. The server refuses before it asks anything.
3. The number of questions in one call. One question means that the answer was
   accepted, and a question that changed between rounds would be asked again.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # write no cache files into the server's folder
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "posts" / "05-first-server" / "snippets" / "project" / "first-server" / "src"))

from mcp import Client, MCPError  # noqa: E402
from mcp_types import ElicitResult  # noqa: E402

from system_info import mcp  # noqa: E402


def answering(action: str, content: dict | None = None, seen: list | None = None):
    """A client whose "user" gives the same answer to every question."""

    async def callback(context, params):
        if seen is not None:
            seen.append(params.message)
        return ElicitResult(action=action, content=content)

    return Client(mcp, elicitation_callback=callback)


async def main() -> None:
    print("== one call per answer, terminate_process(pid=999999) ==")
    for action, content in (
        ("accept", {"confirm": True}),
        ("accept", {"confirm": False}),
        ("decline", None),
        ("cancel", None),
    ):
        async with answering(action, content) as c:
            result = await c.call_tool("terminate_process", {"pid": 999999})
        label = f"{action} {json.dumps(content)}" if content else action
        print(f"{label:<26} {result.result_type}  isError={json.dumps(result.is_error)}  {result.content[0].text}")

    print("\n== the same call from a client with no elicitation_callback ==")
    try:
        async with Client(mcp) as c:
            await c.call_tool("terminate_process", {"pid": 999999})
    except BaseException as exc:  # the error may arrive wrapped in groups
        layers = 0
        while getattr(exc, "exceptions", None):
            exc, layers = exc.exceptions[0], layers + 1
        print(f"arrived inside {layers} ExceptionGroup layer(s)")
        print(f"{type(exc).__name__}: {exc}")
        if isinstance(exc, MCPError):
            print(f"code {exc.error.code}, data {json.dumps(exc.error.data)}")

    print("\n== how many questions one call asks, terminate_process(pid=999999) ==")
    seen: list[str] = []
    async with answering("decline", seen=seen) as c:
        await c.call_tool("terminate_process", {"pid": 999999})
    print(f"questions: {len(seen)}")
    print(f"text: {seen[0]}")
    print(f"the client's round cap, input_required_max_rounds: {Client(mcp).input_required_max_rounds}")


asyncio.run(main())
