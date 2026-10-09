"""Post 21, section 3: two replicas of the first server behind a round robin.

Run from the series root:
    uv run python posts/21-deploying/snippets/round_robin.py

Starts the server in code/05-first-server twice, as
`python -m system_info --http --port <free port>` on 127.0.0.1, which is the
container's command with a loopback bind. A round-robin choice in this script
stands in for the load balancer: each request goes to the next replica in turn.

Runs the pair twice. First without SYSTEM_INFO_REQUEST_STATE_KEY_FILE, so each
replica generates its own requestState key: four ordinary requests spread
across the two replicas, then the confirmation round of `terminate_process`,
its retry sent to the other replica, and the same retry sent back to the
replica that asked. Then with both replicas pointed at one key file, written
to a temporary directory as compose.yaml mounts its secret: the same round,
with the retry sent to the other replica. The answer sent is "decline", so
nothing is terminated. Every replica is stopped, and the key file deleted,
before the script exits.
"""

from __future__ import annotations

import contextlib
import itertools
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[3]
SRC = ROOT / "code" / "05-first-server" / "src"
REVISION = "2026-07-28"
KEY_FILE_VARIABLE = "SYSTEM_INFO_REQUEST_STATE_KEY_FILE"


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def wait_for(port: int, server: subprocess.Popen, seconds: float = 30.0) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if server.poll() is not None:
            raise SystemExit(f"replica exited early with code {server.returncode}")
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            return
        except OSError:
            time.sleep(0.1)
    raise SystemExit("replica did not start listening in time")


def request(request_id: int, method: str, params: dict | None = None, elicitation: bool = False) -> dict:
    capabilities = {"elicitation": {"form": {}}} if elicitation else {}
    body = dict(params or {})
    body["_meta"] = {
        "io.modelcontextprotocol/protocolVersion": REVISION,
        "io.modelcontextprotocol/clientCapabilities": capabilities,
    }
    return {"jsonrpc": "2.0", "id": request_id, "method": method, "params": body}


def headers(body: dict) -> dict[str, str]:
    out = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "MCP-Protocol-Version": REVISION,
        "Mcp-Method": body["method"],
    }
    if body["method"] == "tools/call":
        out["Mcp-Name"] = body["params"]["name"]
    return out


def summary(reply: httpx.Response) -> str:
    data = reply.json()
    if "error" in data:
        return f"error {data['error']['code']} {data['error']['message']!r}"
    result = data["result"]
    kind = result.get("resultType", "complete")
    if kind == "input_required":
        return f"input_required, asks {list(result['inputRequests'])}, requestState {result['requestState'][:3]}..."
    if "tools" in result:
        return f"complete, {len(result['tools'])} tools"
    if "supportedVersions" in result:
        return f"complete, revisions {result['supportedVersions']}"
    if isinstance(result.get("structuredContent"), dict) and list(result["structuredContent"]) != ["result"]:
        return f"complete, fields {list(result['structuredContent'])[:3]}"
    text = result["content"][0]["text"] if result.get("content") else ""
    return f"complete: {text!r}"


@contextlib.contextmanager
def two_replicas(key_file: Path | None):
    """Replicas A and B on free loopback ports; stopped on the way out."""
    env = dict(os.environ, PYTHONPATH=str(SRC), PYTHONDONTWRITEBYTECODE="1")
    env.pop(KEY_FILE_VARIABLE, None)
    if key_file is not None:
        env[KEY_FILE_VARIABLE] = str(key_file)
    replicas: dict[str, tuple[str, subprocess.Popen]] = {}
    try:
        for label in ("A", "B"):
            port = free_port()
            process = subprocess.Popen(
                [sys.executable, "-m", "system_info", "--http", "--port", str(port)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=env,
            )
            replicas[label] = (f"http://127.0.0.1:{port}/mcp", process)
        for url, process in replicas.values():
            wait_for(int(url.split(":")[2].split("/")[0]), process)
        yield {label: url for label, (url, _) in replicas.items()}
    finally:
        for _, process in replicas.values():
            process.terminate()
        for _, process in replicas.values():
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def sender(http: httpx.Client, urls: dict[str, str]):
    balancer = itertools.cycle(urls)

    def send(body: dict, to: str | None = None) -> httpx.Response:
        label = to or next(balancer)
        reply = http.post(urls[label], json=body, headers=headers(body))
        print(f"{body['method'] + ' ' + body['params'].get('name', ''):<34} -> {label}  "
              f"HTTP {reply.status_code}  {summary(reply).replace(str(os.getpid()), '<pid>')}")
        if "mcp-session-id" in reply.headers:
            print("  the reply carried an Mcp-Session-Id header")
        return reply

    return send


def confirmation_round(send, back_to_a: bool) -> None:
    """Ask A, send the declining retry to B, and optionally replay it on A."""
    call = {"name": "terminate_process", "arguments": {"pid": os.getpid()}}
    first = send(request(5, "tools/call", call, elicitation=True), to="A")
    result = first.json()["result"]
    (key,) = result["inputRequests"]
    retry = request(6, "tools/call", {
        **call,
        "inputResponses": {key: {"action": "decline"}},
        "requestState": result["requestState"],
    }, elicitation=True)
    send(retry, to="B")
    if back_to_a:
        send(retry, to="A")


def main() -> None:
    print("two replicas of code/05-first-server, each started as: python -m system_info --http --port <free port>")
    print()
    with httpx.Client(timeout=30.0) as http:
        print(f"== run 1: {KEY_FILE_VARIABLE} unset, so each replica generates its own key ==")
        with two_replicas(None) as urls:
            send = sender(http, urls)
            print("-- four requests, round robin --")
            send(request(1, "server/discover"))
            send(request(2, "tools/list"))
            send(request(3, "tools/call", {"name": "get_system_info", "arguments": {}}))
            send(request(4, "tools/call", {"name": "find_process", "arguments": {"name": "python", "limit": 1}}))
            print("-- terminate_process: the confirmation round, then the retry --")
            confirmation_round(send, back_to_a=True)
        print("both replicas stopped")
        print()

        with tempfile.TemporaryDirectory() as tmp:
            key_file = Path(tmp) / "request_state.key"
            key_file.write_text(secrets.token_hex(32) + "\n", encoding="ascii")
            print(f"== run 2: {KEY_FILE_VARIABLE} names one key file for both replicas ==")
            with two_replicas(key_file) as urls:
                send = sender(http, urls)
                print("-- terminate_process: the confirmation round, then the retry --")
                confirmation_round(send, back_to_a=False)
        print("both replicas stopped, key file deleted")


if __name__ == "__main__":
    main()
