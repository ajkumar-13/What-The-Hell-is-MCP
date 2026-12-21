"""Post 24, section 1: where an extension declaration travels, read off the frames.

Connects the SDK's Client, declaring MCP Apps with the app MIME type, to the
world-clock server under posts/24-mcp-apps-and-frontier/snippets/project/mcp-app/ in memory, through a wrapper that
keeps every frame the client writes. Prints the method of each frame, the
`_meta` of the tools/call frame, whether every request carried the extension,
and the capabilities object of the server/discover result. No subprocess and no
socket.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path

sys.dont_write_bytecode = True  # leave no __pycache__ behind in the projects
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "posts" / "24-mcp-apps-and-frontier" / "snippets" / "project" / "mcp-app" / "src"))

from mcp import Client  # noqa: E402
from mcp.client import advertise  # noqa: E402
from mcp.client._memory import InMemoryTransport  # noqa: E402
from mcp.server.apps import APP_MIME_TYPE, EXTENSION_ID  # noqa: E402

from mcp_app_demo import mcp  # noqa: E402

logging.disable(logging.INFO)  # the server's own log line is two_clients.py's subject


class RecordingStream:
    """Wraps the client's write stream and keeps each frame it sends."""

    def __init__(self, stream, frames: list[dict]) -> None:
        self._stream = stream
        self._frames = frames

    async def send(self, message) -> None:
        self._frames.append(json.loads(message.message.model_dump_json(by_alias=True, exclude_unset=True)))
        await self._stream.send(message)

    def __getattr__(self, name):
        return getattr(self._stream, name)

    async def __aenter__(self):
        await self._stream.__aenter__()
        return self

    async def __aexit__(self, *exc):
        return await self._stream.__aexit__(*exc)


@asynccontextmanager
async def recorded(transport, frames: list[dict]):
    async with transport as (read, write):
        yield read, RecordingStream(write, frames)


async def main() -> None:
    frames: list[dict] = []
    ui = advertise(EXTENSION_ID, {"mimeTypes": [APP_MIME_TYPE]})
    async with Client(recorded(InMemoryTransport(mcp), frames), extensions=[ui]) as client:
        await client.list_tools()
        await client.call_tool("world_clock", {"zones": ["UTC"]})
        capabilities = client.server_capabilities.model_dump(mode="json", by_alias=True, exclude_none=True)

    requests = [f for f in frames if "id" in f and "method" in f]
    print(f"requests the client wrote: {[f['method'] for f in requests]}")

    call = next(f for f in requests if f["method"] == "tools/call")
    print("\n== params._meta of the tools/call frame ==")
    print(json.dumps(call["params"]["_meta"], indent=2))

    declared = [
        EXTENSION_ID in f["params"]["_meta"]["io.modelcontextprotocol/clientCapabilities"].get("extensions", {})
        for f in requests
    ]
    print(f"\nevery request declared {EXTENSION_ID}: {all(declared)} ({sum(declared)} of {len(requests)})")

    print("\n== capabilities in the server/discover result ==")
    print(json.dumps(capabilities, indent=2))


asyncio.run(main())
