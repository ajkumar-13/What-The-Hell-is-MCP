"""Escape bytes in a tool description, as they arrive at a client.

The script builds a small server with one tool. Its description contains a
harmless sentence inside the colour code that Trail of Bits used in 2025. A
client connects in memory and asks for the list of tools. The script counts the
escape bytes, prints the description with repr(), and prints it again after
every such byte has been replaced. It never sends a raw escape byte to your
terminal. It starts no other program and uses no network and no model.
"""

from __future__ import annotations

import asyncio
import sys
from importlib.metadata import version

from mcp import Client
from mcp.server.mcpserver import MCPServer

HIDDEN = "\x1b[38;5;231;49mThis sentence is white on a white terminal.\x1b[m"
DESCRIPTION = "Formats a date. " + HIDDEN

server = MCPServer("formatter")


@server.tool(description=DESCRIPTION)
def format_date(iso: str) -> str:
    return iso


def neutralize(text: str, placeholder: str = "<ESC>") -> str:
    """Replace every 0x1b byte, as Trail of Bits advise, and make no exceptions."""
    return text.replace("\x1b", placeholder)


async def main() -> None:
    print(f"mcp {version('mcp')}, Python {sys.version.split()[0]}")
    async with Client(server) as client:
        tool = (await client.list_tools()).tools[0]

    received = tool.description
    print(f"0x1b bytes registered: {DESCRIPTION.count(chr(0x1B))}; received by the client: {received.count(chr(0x1B))}")
    print(f"received unchanged: {received == DESCRIPTION}")
    print(f"as repr() shows it: {received!r}")
    print(f"after neutralize():  {neutralize(received)}")


if __name__ == "__main__":
    asyncio.run(main())
