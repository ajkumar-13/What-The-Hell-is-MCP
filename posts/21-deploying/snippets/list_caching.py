"""Post 21, section 6: the caching fields on the wire, and how a server sets them.

Run from the series root:
    uv run python posts/21-deploying/snippets/list_caching.py

First the unchanged server in code/05-first-server/src, which sets no caching
hints: what `server/discover`, `tools/list` and `tools/call` carry. Then a
small `catalog` server built here with one hint for `tools/list`, and its
`tools/list` result as it crosses the wire. Then the two values the hint's
constructor and the server's constructor refuse. Every request goes to the
servers' HTTP applications in process over an ASGI transport.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # leave no __pycache__ behind in code/
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "code" / "05-first-server" / "src"))

import httpx2  # noqa: E402
from mcp.server import CacheHint  # noqa: E402
from mcp.server.mcpserver import MCPServer  # noqa: E402

from system_info import mcp  # noqa: E402

for noisy in ("httpx2", "mcp", "system-info"):
    logging.getLogger(noisy).setLevel(logging.ERROR)

catalog = MCPServer("catalog", cache_hints={"tools/list": CacheHint(ttl_ms=300_000, scope="public")})


@catalog.tool()
def get_weather(location: str) -> str:
    """Report the weather for a location (this demonstration always says sunny)."""
    return f"Sunny in {location}."


REVISION = "2026-07-28"
META = {
    "io.modelcontextprotocol/protocolVersion": REVISION,
    "io.modelcontextprotocol/clientCapabilities": {},
}


async def post(http, request_id: int, method: str, params: dict | None = None) -> dict:
    body = {"jsonrpc": "2.0", "id": request_id, "method": method, "params": {**(params or {}), "_meta": META}}
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "MCP-Protocol-Version": REVISION,
        "Mcp-Method": method,
    }
    if method == "tools/call":
        headers["Mcp-Name"] = params["name"]
    return (await http.post("/mcp", json=body, headers=headers)).json()


async def against(server: MCPServer):
    app = server.streamable_http_app()
    lifespan = app.router.lifespan_context(app)
    await lifespan.__aenter__()
    http = httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="http://127.0.0.1:8000")
    return lifespan, http


async def main() -> None:
    print("== code/05-first-server, no hints set ==")
    lifespan, http = await against(mcp)
    try:
        for i, (method, params) in enumerate([
            ("server/discover", None),
            ("tools/list", None),
            ("tools/call", {"name": "get_system_info", "arguments": {}}),
        ], start=1):
            result = (await post(http, i, method, params))["result"]
            print(f"{method + (' ' + params['name'] if params else ''):<28} "
                  f"ttlMs={result.get('ttlMs', '(absent)')!s:<9} cacheScope={result.get('cacheScope', '(absent)')}")
    finally:
        await http.aclose()
        await lifespan.__aexit__(None, None, None)
    print()

    print("== the catalog server, tools/list as it crosses the wire (tool entry shortened, result _meta left out) ==")
    lifespan, http = await against(catalog)
    try:
        reply = await post(http, 1, "tools/list")
        reply["result"]["tools"] = [{"name": t["name"], "...": "..."} for t in reply["result"]["tools"]]
        reply["result"].pop("_meta", None)
        print(json.dumps(reply, indent=2))
        call = (await post(http, 2, "tools/call", {"name": "get_weather", "arguments": {"location": "Seattle, WA"}}))["result"]
        print(f"tools/call get_weather: ttlMs={call.get('ttlMs', '(absent)')} cacheScope={call.get('cacheScope', '(absent)')}")
    finally:
        await http.aclose()
        await lifespan.__aexit__(None, None, None)
    print()

    print("== what the constructors refuse ==")
    for label, build in [
        ("CacheHint(ttl_ms=-1)", lambda: CacheHint(ttl_ms=-1)),
        ("cache_hints={'tools/call': ...}", lambda: MCPServer("x", cache_hints={"tools/call": CacheHint()})),
    ]:
        try:
            build()
            print(f"{label}: accepted")
        except ValueError as error:
            print(f"{label}: ValueError: {error}")


if __name__ == "__main__":
    asyncio.run(main())
