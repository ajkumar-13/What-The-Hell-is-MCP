"""Post 21, section 7: trace context in `_meta`, measured on the first server.

Run from the series root:
    uv run python posts/21-deploying/snippets/trace_meta.py

`mcp==2.3.0` ships OpenTelemetry instrumentation: its server opens a span for
every message it receives, parented on the `traceparent` in that message's
`_meta`, and its client writes `traceparent` into the requests it sends over a
transport. With no tracer provider installed both are silent. The root
environment carries the OpenTelemetry API but not an exporter, so this script
installs the smallest tracer provider the API allows: it records each span's
name, kind, trace id, span id, and parent, exports nothing, and draws its ids
from a seeded generator so every run prints the same values.

It also appends one middleware to the server in this process that prints the
tracing keys each request's `_meta` arrived with and, for `tools/call`, opens
one span standing in for the backend call a tool body would make. Nothing in
code/05-first-server is changed on disk.

Four cases: a hand-written HTTP request carrying the Base protocol page's
example trace keys; the same request with none; the SDK's own client over
HTTP, called inside a span that stands for the host's turn, with one baggage
entry; and the same call through the in-memory `Client(mcp)`.
"""

from __future__ import annotations

import asyncio
import logging
import random
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # leave no __pycache__ behind in code/
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "code" / "05-first-server" / "src"))

import httpx2  # noqa: E402
from opentelemetry import baggage, context, trace  # noqa: E402
from opentelemetry.trace import NonRecordingSpan, SpanContext, TraceFlags  # noqa: E402

from mcp import Client  # noqa: E402
from mcp.client.streamable_http import streamable_http_client  # noqa: E402

from system_info import mcp  # noqa: E402

for noisy in ("httpx2", "mcp", "system-info"):
    logging.getLogger(noisy).setLevel(logging.ERROR)

IDS = random.Random(21)  # fixed ids, so every run prints the same values
SPANS: list[tuple[str, str, str, str, str | None]] = []


class RecordingTracer(trace.NoOpTracer):
    """Gives every span a fresh span id under its parent's trace id, and records it."""

    def start_span(self, name, context=None, kind=trace.SpanKind.INTERNAL, *args, **kwargs):
        parent = trace.get_current_span(context).get_span_context()
        trace_id = parent.trace_id if parent.is_valid else IDS.getrandbits(128)
        span_id = IDS.getrandbits(64)
        SPANS.append((name, kind.name, f"{trace_id:032x}", f"{span_id:016x}",
                      f"{parent.span_id:016x}" if parent.is_valid else None))
        return NonRecordingSpan(SpanContext(trace_id, span_id, is_remote=False, trace_flags=TraceFlags(1)))


class RecordingProvider(trace.TracerProvider):
    def get_tracer(self, *args, **kwargs):
        return RecordingTracer()


trace.set_tracer_provider(RecordingProvider())
host_tracer = trace.get_tracer("host")
backend_tracer = trace.get_tracer("backend")


class ShowTraceKeys:
    """Prints the trace keys a request's `_meta` carried when it reached the server."""

    async def __call__(self, ctx, call_next):
        keys = {k: v for k, v in (ctx.meta or {}).items() if k in ("traceparent", "tracestate", "baggage")}
        print(f"  server received {ctx.method}, trace keys in _meta: {keys or 'none'}")
        if ctx.method != "tools/call":
            return await call_next(ctx)
        # A stand-in for the backend call a tool body makes: any span opened while
        # the server handles the request is a child of the server's span.
        with backend_tracer.start_as_current_span("backend query (stand-in)", kind=trace.SpanKind.CLIENT):
            return await call_next(ctx)


mcp._lowlevel_server.middleware.append(ShowTraceKeys())

REVISION = "2026-07-28"
EXAMPLE = {  # the Base protocol page's example values
    "traceparent": "00-0af7651916cd43dd8448eb211c80319c-00f067aa0ba902b7-01",
    "tracestate": "congo=t61rcWkgMzE",
    "baggage": "userId=alice,serverNode=DF%2028",
}


def body(trace_keys: dict) -> dict:
    meta = {
        "io.modelcontextprotocol/protocolVersion": REVISION,
        "io.modelcontextprotocol/clientCapabilities": {},
        **trace_keys,
    }
    return {"jsonrpc": "2.0", "id": 7, "method": "tools/call",
            "params": {"name": "get_system_info", "arguments": {}, "_meta": meta}}


HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json, text/event-stream",
    "MCP-Protocol-Version": REVISION,
    "Mcp-Method": "tools/call",
    "Mcp-Name": "get_system_info",
}


def show_spans(title: str) -> None:
    print(f"  spans recorded ({title}):")
    for name, kind, trace_id, span_id, parent in SPANS:
        print(f"    {kind:<8} {name:<37} trace {trace_id}  span {span_id}  parent {parent or '(none: a root)'}")
    SPANS.clear()
    print()


async def main() -> None:
    app = mcp.streamable_http_app()
    async with app.router.lifespan_context(app):
        transport = httpx2.ASGITransport(app=app)
        async with httpx2.AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as http:
            print("== 1. a hand-written POST whose _meta carries the three trace keys ==")
            r = await http.post("/mcp", json=body(EXAMPLE), headers=HEADERS)
            print(f"  HTTP {r.status_code}")
            show_spans("server side")

            print("== 2. the same POST with no trace keys ==")
            r = await http.post("/mcp", json=body({}), headers=HEADERS)
            print(f"  HTTP {r.status_code}")
            show_spans("server side")

            print("== 3. the SDK's client over HTTP, inside a span for the host's turn, with one baggage entry ==")
            token = context.attach(baggage.set_baggage("tenant", "acme"))
            try:
                async with Client(streamable_http_client("http://127.0.0.1:8000/mcp", http_client=http)) as client:
                    SPANS.clear()  # drop the spans of the client's own server/discover
                    with host_tracer.start_as_current_span("host turn"):
                        result = await client.call_tool("get_system_info", {})
                    print(f"  isError={result.is_error}")
            finally:
                context.detach(token)
            show_spans("host, client, and server")

    print("== 4. the SDK's client in memory, Client(mcp), the same call ==")
    async with Client(mcp) as client:
        SPANS.clear()
        with host_tracer.start_as_current_span("host turn"):
            await client.call_tool("get_system_info", {})
    show_spans("in memory")


if __name__ == "__main__":
    asyncio.run(main())
