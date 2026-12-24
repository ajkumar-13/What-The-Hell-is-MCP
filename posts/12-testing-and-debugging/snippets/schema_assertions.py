"""Two tests of what a server publishes, tried on one good server and three bad ones.

The first test asks whether every tool has an output schema. It runs against
the server of post 05, and then against three small servers built below: one
without any tools, one whose return class hides its attributes from the SDK,
and one whose tool returns a content block. Look at the message of each
failure. The last one is a deliberate choice of the SDK and not a bug.

The second test compares the published parameters of `terminate_process` with
the exact set that we expect, so that nothing else can slip in.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # write no cache files into the server's folder
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "posts" / "05-first-server" / "snippets" / "project" / "first-server" / "src"))

from mcp import Client  # noqa: E402
from mcp.server.mcpserver import MCPServer  # noqa: E402
from mcp_types import TextContent  # noqa: E402

from system_info import mcp  # noqa: E402


async def every_tool_publishes_an_output_schema(server) -> None:
    """The check from the tests of post 05, for any server."""
    async with Client(server) as c:
        tools = (await c.list_tools()).tools
        assert tools, "server registered no tools"
        for tool in tools:
            assert tool.output_schema is not None, f"{tool.name} has no output schema"


async def check(label: str, server) -> None:
    try:
        await every_tool_publishes_an_output_schema(server)
    except BaseException as exc:  # a failed assert leaves the client block wrapped
        layers = 0
        while getattr(exc, "exceptions", None):
            exc, layers = exc.exceptions[0], layers + 1
        print(f"{label:<36} FAILED  {type(exc).__name__}: {exc}  ({layers} group layers)")
    else:
        print(f"{label:<36} passed")


empty = MCPServer("empty")

silent = MCPServer("silent")


class Snapshot:
    """The attribute is set only in __init__, so the SDK finds no annotation to build a schema from."""

    def __init__(self, cpu_percent: float):
        self.cpu_percent = cpu_percent


@silent.tool()
def snapshot() -> Snapshot:
    """Return a snapshot."""
    return Snapshot(cpu_percent=12.5)


prose = MCPServer("prose")


@prose.tool()
def summary() -> TextContent:
    """Return a sentence for the model to read."""
    return TextContent(type="text", text="All quiet.")


async def main() -> None:
    print("== every tool publishes an output schema ==")
    await check("the post 05 server (system-info)", mcp)
    await check("a server that registered nothing", empty)
    await check("a return class with no annotations", silent)
    await check("a tool returning a content block", prose)

    print("\n== the published input schema of terminate_process ==")
    async with Client(mcp) as c:
        tools = {t.name: t for t in (await c.list_tools()).tools}
    props = tools["terminate_process"].input_schema["properties"]
    print(f"published properties: {sorted(props)}")
    print(f"set(props) == {{'pid'}}: {set(props) == {'pid'}}")


asyncio.run(main())
