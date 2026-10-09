"""Post 23, section 4: the knowledge base over Streamable HTTP, in process.

Run from the series root:
    uv run python posts/23-multi-client/snippets/http_paths.py

Builds the knowledge base's Starlette application with the SDK's
`streamable_http_app()` (what `python -m knowledge_base --http` serves) and
speaks to it over `httpx2.ASGITransport`, so no socket is opened and no port is
bound. Prints what a hand-composed `tools/list` POST gets at `/mcp` and at
`/mcp/`, what the `Host` and `Origin` checks do for a loopback
bind and for a 0.0.0.0 bind, and what `transport_security=` changes; then has
the SDK's own client connect to both paths and lists every request it sent.
"""

from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # leave no __pycache__ behind in code/
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "code" / "23-knowledge-base" / "src"))

logging.disable(logging.WARNING)  # the package and the SDK log at INFO on stderr

import httpx2  # noqa: E402
from mcp import Client  # noqa: E402
from mcp.client.streamable_http import streamable_http_client  # noqa: E402
from mcp.server.transport_security import TransportSecuritySettings  # noqa: E402

from knowledge_base import mcp  # noqa: E402

BASE = "http://127.0.0.1:8000"
META = {
    "io.modelcontextprotocol/protocolVersion": "2026-07-28",
    "io.modelcontextprotocol/clientCapabilities": {},
}
BODY = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {"_meta": META}}
HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json, text/event-stream",
    "MCP-Protocol-Version": "2026-07-28",
    "Mcp-Method": "tools/list",
}


def outcome(response: httpx2.Response) -> str:
    if response.status_code == 200:
        names = [tool["name"] for tool in response.json()["result"]["tools"]]
        return f"200  tools: {names}"
    location = response.headers.get("location")
    text = response.text.strip()
    return f"{response.status_code}  " + (f"Location: {location}" if location else text or "(empty body)")


async def send(app, path: str = "/mcp", **extra: str) -> str:
    async with app.router.lifespan_context(app):
        transport = httpx2.ASGITransport(app=app)
        async with httpx2.AsyncClient(transport=transport, base_url=BASE) as http:
            response = await http.post(path, json=BODY, headers=HEADERS | extra)
            return outcome(response)


async def sdk_client(path: str) -> None:
    app = mcp.streamable_http_app()
    sent: list[str] = []

    async def record(request: httpx2.Request) -> None:
        sent.append(f"{request.method} {request.url.path}")

    async with app.router.lifespan_context(app):
        http = httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), event_hooks={"request": [record]})
        async with http:
            async with Client(streamable_http_client(BASE + path, http_client=http)) as client:
                names = [tool.name for tool in (await client.list_tools()).tools]
    print(f"SDK Client at {path:<5} tools={names}")
    print(f"  {len(sent)} requests: {', '.join(sent)}")


async def main() -> None:
    loopback = mcp.streamable_http_app  # host defaults to 127.0.0.1, as `--http` does

    print("bound to 127.0.0.1 (the default):")
    print(f"  POST /mcp                          -> {await send(loopback())}")
    print(f"  POST /mcp/                         -> {await send(loopback(), path='/mcp/')}")
    print(f"  POST /mcp, Host: kb.example.com    -> {await send(loopback(), Host='kb.example.com')}")
    print(f"  POST /mcp, Origin: evil.example    -> {await send(loopback(), Origin='https://evil.example')}")
    print()
    print("bound to 0.0.0.0, no transport_security:")
    wide = lambda: mcp.streamable_http_app(host="0.0.0.0")  # noqa: E731
    print(f"  POST /mcp, Host: kb.example.com    -> {await send(wide(), Host='kb.example.com')}")
    print(f"  POST /mcp, Origin: evil.example    -> {await send(wide(), Origin='https://evil.example')}")
    print()
    print("bound to 127.0.0.1, transport_security allows kb.example.com:")
    named = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=["kb.example.com"],
        allowed_origins=["https://kb.example.com"],
    )
    allowed = lambda: mcp.streamable_http_app(transport_security=named)  # noqa: E731
    print(f"  POST /mcp, Host: kb.example.com    -> {await send(allowed(), Host='kb.example.com')}")
    print(f"  POST /mcp, Host: 127.0.0.1:8000    -> {await send(allowed())}")
    print()
    await sdk_client("/mcp")
    await sdk_client("/mcp/")


if __name__ == "__main__":
    asyncio.run(main())
