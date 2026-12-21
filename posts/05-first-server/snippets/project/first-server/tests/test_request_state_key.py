"""The shared requestState key that lets replicas answer each other's retries.

Post 21. `terminate_process` confirms through MRTR, and the SDK seals the
state of that round trip. These tests build two separate server instances from
the same key file, ask one and send the retry to the other, over the Streamable
HTTP application in process (no socket), the way a round-robin balancer would.
"""

from __future__ import annotations

import contextlib
import os
import secrets

import httpx2
import pytest
from mcp.server.mcpserver import MCPServer

from system_info.request_state import KEY_FILE_VARIABLE, request_state_security
from system_info.interactive import terminate_process

REVISION = "2026-07-28"


def replica(environ: dict[str, str]) -> MCPServer:
    """A separate server instance carrying the project's terminate_process."""
    server = MCPServer("system-info", request_state_security=request_state_security(environ))
    server.tool()(terminate_process)
    return server


@contextlib.asynccontextmanager
async def http(server: MCPServer):
    app = server.streamable_http_app()
    async with app.router.lifespan_context(app):
        transport = httpx2.ASGITransport(app=app)
        async with httpx2.AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as client:
            yield client


async def call(client, request_id: int, params: dict) -> dict:
    body = {
        "jsonrpc": "2.0",
        "id": request_id,
        "method": "tools/call",
        "params": {
            **params,
            "_meta": {
                "io.modelcontextprotocol/protocolVersion": REVISION,
                "io.modelcontextprotocol/clientCapabilities": {"elicitation": {"form": {}}},
            },
        },
    }
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "MCP-Protocol-Version": REVISION,
        "Mcp-Method": "tools/call",
        "Mcp-Name": params["name"],
    }
    return (await client.post("/mcp", json=body, headers=headers)).json()


async def test_a_replica_with_the_same_key_file_opens_the_request_state(tmp_path):
    key = secrets.token_hex(32).encode()
    # Two files with the same key, one with a trailing newline as `print` writes it.
    (tmp_path / "a.key").write_bytes(key + b"\n")
    (tmp_path / "b.key").write_bytes(key)
    a = replica({KEY_FILE_VARIABLE: str(tmp_path / "a.key")})
    b = replica({KEY_FILE_VARIABLE: str(tmp_path / "b.key")})
    own_key = replica({})

    tool = {"name": "terminate_process", "arguments": {"pid": os.getpid()}}
    async with http(a) as on_a, http(b) as on_b, http(own_key) as on_own_key:
        first = (await call(on_a, 1, tool))["result"]
        assert first["resultType"] == "input_required"
        (question,) = first["inputRequests"]
        retry = {**tool, "inputResponses": {question: {"action": "decline"}}, "requestState": first["requestState"]}

        answer = (await call(on_b, 2, retry))["result"]
        assert answer["content"][0]["text"].startswith("Not terminated. The user declined")

        refused = await call(on_own_key, 3, retry)
        assert refused["error"]["code"] == -32602


def test_an_empty_key_file_is_refused_at_startup(tmp_path):
    (tmp_path / "empty.key").write_bytes(b"\n")
    with pytest.raises(RuntimeError, match="empty"):
        request_state_security({KEY_FILE_VARIABLE: str(tmp_path / "empty.key")})


def test_a_missing_key_file_is_refused_at_startup(tmp_path):
    with pytest.raises(RuntimeError, match="cannot be read"):
        request_state_security({KEY_FILE_VARIABLE: str(tmp_path / "absent.key")})
