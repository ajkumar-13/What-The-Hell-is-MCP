"""Post 21, sections 3, 4, 9 and 12: the two edge cases, measured on the first server.

Run from the series root:
    uv run python posts/21-deploying/snippets/edge_cases.py

Imports the unchanged server in code/05-first-server/src and builds its
Streamable HTTP application with `streamable_http_app()`, the call that
`mcp.run("streamable-http", host=...)` makes before handing the application to
uvicorn. Every request goes to that application in process over an ASGI
transport, so no socket is opened and nothing listens on any interface. A
small wrapper stands in for a proxy that ends TLS in front of the server.

Prints the trailing-slash redirect and what following it costs, what the SDK's
own client does with a slashed URL over plain HTTP and behind that proxy, the
same `Origin: https://evil.example` request against the loopback bind and
against 0.0.0.0, the hardened settings of section 4 with the 421 a wrong
`Host` earns, the 405 an old-style GET earns, the 413 a body over the size
limit earns, the headers of a response stream that carries progress, and the
error a hand-written probe without `_meta` gets.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # leave no __pycache__ behind in code/
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "code" / "05-first-server" / "src"))

import httpx2  # noqa: E402
from mcp import Client  # noqa: E402
from mcp.client.streamable_http import streamable_http_client  # noqa: E402
from mcp.server.transport_security import TransportSecuritySettings  # noqa: E402

from system_info import mcp  # noqa: E402

for noisy in ("httpx2", "mcp", "system-info"):
    logging.getLogger(noisy).setLevel(logging.ERROR)

HARDENED = TransportSecuritySettings(
    enable_dns_rebinding_protection=True,
    allowed_hosts=["mcp.example.com"],
    allowed_origins=["https://mcp.example.com"],
)

REVISION = "2026-07-28"
META = {
    "io.modelcontextprotocol/protocolVersion": REVISION,
    "io.modelcontextprotocol/clientCapabilities": {},
}
BODY = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {"_meta": META}}
HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json, text/event-stream",
    "MCP-Protocol-Version": REVISION,
    "Mcp-Method": "tools/list",
}


def tls_terminated(app):
    """What the server sees behind a proxy that ends TLS: every request arrives as plain http."""

    async def behind_proxy(scope, receive, send):
        await app(dict(scope, scheme="http") if scope["type"] == "http" else scope, receive, send)

    return behind_proxy


@contextlib.asynccontextmanager
async def serve(base_url: str = "http://127.0.0.1:8000", behind_tls_proxy: bool = False, **app_options):
    """The first server's HTTP application, its lifespan running, and a client wired to it."""
    app = mcp.streamable_http_app(**app_options)
    async with app.router.lifespan_context(app):
        transport = httpx2.ASGITransport(app=tls_terminated(app) if behind_tls_proxy else app)
        async with httpx2.AsyncClient(transport=transport, base_url=base_url) as client:
            yield client


async def sdk_client(http, url: str) -> None:
    """Point the SDK's own client at a URL and report what happened."""
    try:
        async with Client(streamable_http_client(url, http_client=http)) as client:
            tools = (await client.list_tools()).tools
        print(f"{'SDK Client(' + url + ')':<52} connected, {len(tools)} tools")
    except Exception as error:  # the transport's error arrives inside task groups
        while isinstance(error, BaseExceptionGroup):
            error = error.exceptions[0]
        print(f"{'SDK Client(' + url + ')':<52} {type(error).__name__}:")
        for text in str(error).splitlines():
            print(f"    {text}")


def line(label: str, response) -> None:
    body = response.text.strip()
    if response.headers.get("content-type", "").startswith("application/json"):
        body = "(JSON-RPC result)" if "result" in response.json() else body
    print(f"{label:<52} {response.status_code} {response.reason_phrase:<22} {body[:60]}")


async def main() -> None:
    print("== the trailing slash (bind 127.0.0.1) ==")
    async with serve() as client:
        line("POST /mcp", await client.post("/mcp", json=BODY, headers=HEADERS))
        r = await client.post("/mcp/", json=BODY, headers=HEADERS)
        line("POST /mcp/", r)
        print(f"{'':<52} location: {r.headers['location']}")
        r = await client.post("/mcp/", json=BODY, headers=HEADERS, follow_redirects=True)
        hops = " -> ".join(str(h.status_code) for h in r.history)
        print(f"{'POST /mcp/, following redirects':<52} {hops} -> {r.status_code}, {len(r.history) + 1} requests")
    async with serve(base_url="http://mcp.example.com", host="0.0.0.0") as client:
        r = await client.post("/mcp/", json=BODY, headers=HEADERS | {"X-Forwarded-Proto": "https"})
        print(f"{'POST /mcp/, X-Forwarded-Proto: https':<52} {r.status_code} location: {r.headers['location']}")
    print()

    print("== the SDK's own client, given each URL ==")
    async with serve() as http:
        await sdk_client(http, "http://127.0.0.1:8000/mcp/")
    async with serve(base_url="https://mcp.example.com", behind_tls_proxy=True, host="0.0.0.0") as http:
        await sdk_client(http, "https://mcp.example.com/mcp/")
        await sdk_client(http, "https://mcp.example.com/mcp")
    print()

    print("== Origin: https://evil.example, same request, two bind addresses ==")
    evil = HEADERS | {"Origin": "https://evil.example"}
    async with serve(host="127.0.0.1") as client:
        line("streamable_http_app(host='127.0.0.1')", await client.post("/mcp", json=BODY, headers=evil))
    async with serve(host="0.0.0.0") as client:
        line("streamable_http_app(host='0.0.0.0')", await client.post("/mcp", json=BODY, headers=evil))
        line("  and Host: attacker.example as well", await client.post(
            "/mcp", json=BODY, headers=evil | {"Host": "attacker.example"}))
    print()

    print("== host='0.0.0.0', transport_security=HARDENED ==")
    async with serve(base_url="http://mcp.example.com", host="0.0.0.0", transport_security=HARDENED) as client:
        line("Host mcp.example.com, Origin https://mcp.example.com", await client.post(
            "/mcp", json=BODY, headers=HEADERS | {"Origin": "https://mcp.example.com"}))
        line("Host mcp.example.com, no Origin", await client.post("/mcp", json=BODY, headers=HEADERS))
        line("Host mcp.example.com, Origin https://evil.example", await client.post("/mcp", json=BODY, headers=evil))
        line("Host 10.0.0.7:8000, as a balancer might forward it", await client.post(
            "/mcp", json=BODY, headers=HEADERS | {"Host": "10.0.0.7:8000"}))
    print()

    print("== an older client's habits, and an oversized body (bind 127.0.0.1) ==")
    async with serve() as client:
        r = await client.get("/mcp", headers={"MCP-Protocol-Version": REVISION})
        line("GET /mcp", r)
        print(f"{'':<52} allow: {r.headers.get('allow')}")
        padding = "x" * (5 * 1024 * 1024)
        big = {**BODY, "params": {"_meta": META, "padding": padding}}
        line("POST /mcp with a 5 MiB body", await client.post("/mcp", json=big, headers=HEADERS))
        print()

        print("== a tool call that reports progress: the response headers ==")
        meta = META | {"progressToken": "w1"}
        call = {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                "params": {"name": "watch_cpu", "arguments": {"seconds": 1}, "_meta": meta}}
        r = await client.post("/mcp", json=call, headers=HEADERS | {"Mcp-Method": "tools/call", "Mcp-Name": "watch_cpu"})
        for name in ("content-type", "cache-control", "x-accel-buffering"):
            print(f"{name}: {r.headers.get(name)}")
        events = [ln.split('"method":"')[1].split('"')[0] if '"method"' in ln else "the result"
                  for ln in r.text.splitlines() if ln.startswith("data:")]
        print(f"events on the stream: {events}")
        print()

        print("== a hand-written probe that leaves out _meta ==")
        r = await client.post("/mcp", json={**BODY, "params": {}}, headers=HEADERS)
        error = r.json()["error"]
        print(f"HTTP {r.status_code}  code {error['code']}")
        print(f"message: {error['message']}")


if __name__ == "__main__":
    asyncio.run(main())
