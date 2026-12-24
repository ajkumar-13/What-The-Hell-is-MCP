"""Does a custom route ask for a login? (Post 21, Section 5)

The script takes the protected server of post 20, which wants a bearer token,
and adds one route to it. Then it calls the MCP endpoint and the new route,
without a token and with an unknown one. Everything happens inside this
process, so nothing listens on a port.

Compare the status codes of the two addresses.
"""

from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # leave no __pycache__ behind in the projects
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "posts" / "20-authorization" / "snippets" / "project" / "auth" / "src"))

import httpx2  # noqa: E402
from starlette.requests import Request  # noqa: E402
from starlette.responses import JSONResponse, Response  # noqa: E402

from auth_demo.app import build_static_server  # noqa: E402

for noisy in ("httpx2", "mcp"):
    logging.getLogger(noisy).setLevel(logging.ERROR)

mcp = build_static_server()


@mcp.custom_route("/healthz", methods=["GET"])
async def healthz(request: Request) -> Response:
    return JSONResponse({"status": "ok"})


MCP_BODY = {
    "jsonrpc": "2.0", "id": 1, "method": "tools/list",
    "params": {"_meta": {
        "io.modelcontextprotocol/protocolVersion": "2026-07-28",
        "io.modelcontextprotocol/clientCapabilities": {},
    }},
}
MCP_HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json, text/event-stream",
    "MCP-Protocol-Version": "2026-07-28",
    "Mcp-Method": "tools/list",
}


async def main() -> None:
    app = mcp.streamable_http_app()
    async with app.router.lifespan_context(app):
        transport = httpx2.ASGITransport(app=app)
        async with httpx2.AsyncClient(transport=transport, base_url="http://127.0.0.1:8123") as http:
            for label, auth in [("no Authorization header", {}), ("Bearer not-a-token", {"Authorization": "Bearer not-a-token"})]:
                r = await http.post("/mcp", json=MCP_BODY, headers=MCP_HEADERS | auth)
                print(f"POST /mcp     {label:<26} {r.status_code}  {r.headers.get('www-authenticate', '').split(',')[0]}")
                r = await http.get("/healthz", headers=auth)
                print(f"GET /healthz  {label:<26} {r.status_code}  {r.text}")


if __name__ == "__main__":
    asyncio.run(main())
