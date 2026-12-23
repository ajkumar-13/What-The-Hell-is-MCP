"""Two ways not to protect a dangerous tool, and what each one tells the model.

The first tool ends a process without asking anybody. The second adds an
`approved` flag. The script prints the input schema that each one publishes,
which is what the model reads before it fills in the arguments. Look for
`approved` in the second schema: the model is asked to supply its own approval.

Neither tool is ever called, so nothing is terminated.
"""

import asyncio
import json
import signal

import psutil
from mcp import Client
from mcp.server.mcpserver import MCPServer

# Version 1: the model picks a process id, and the process gets a signal to stop.
mcp = MCPServer("ungated")


@mcp.tool()
def terminate_process(pid: int) -> str:
    psutil.Process(pid).send_signal(signal.SIGTERM)
    return f"Sent SIGTERM to {pid}."


ungated = mcp
# Version 2: the flag looks like a gate, but it is an ordinary argument.
mcp = MCPServer("flagged")


@mcp.tool()
def terminate_process(pid: int, approved: bool) -> str:
    if not approved:
        return "Not approved."
    psutil.Process(pid).send_signal(signal.SIGTERM)
    return f"Sent SIGTERM to {pid}."


flagged = mcp


async def main() -> None:
    for server in (ungated, flagged):
        async with Client(server) as client:
            (tool,) = (await client.list_tools()).tools  # each server has exactly one tool
        schema = tool.input_schema
        print(f"== {server.name}: terminate_process publishes ==")
        print(f"properties: {json.dumps(schema['properties'])}")
        print(f"required:   {json.dumps(schema['required'])}\n")


asyncio.run(main())
