"""The first server's tool traffic, read directly from its standard output.

The script starts the server of post 05 as a child process, as a desktop host does, and writes
one JSON-RPC request per line. There is no SDK on this side. It asks for the list of tools twice
and compares the raw bytes. Then it prints one full result of find_process. At the end come four
bad requests. Look at which of them get an `error`, and which get a result with `isError: true`.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SRC = ROOT / "posts" / "05-first-server" / "snippets" / "project" / "first-server" / "src"

META = {
    "io.modelcontextprotocol/protocolVersion": "2026-07-28",
    "io.modelcontextprotocol/clientInfo": {"name": "hand", "version": "1.0.0"},
    "io.modelcontextprotocol/clientCapabilities": {},
}


def request(rid: int, method: str, **params) -> dict:
    return {"jsonrpc": "2.0", "id": rid, "method": method, "params": {**params, "_meta": META}}


def call(rid: int, name: str, arguments) -> dict:
    return request(rid, "tools/call", name=name, arguments=arguments)


def main() -> None:
    env = dict(os.environ, PYTHONPATH=str(SRC), PYTHONDONTWRITEBYTECODE="1")
    server = subprocess.Popen(
        [sys.executable, "-m", "system_info"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env=env,
        text=True,
        encoding="utf-8",
    )

    def exchange(message: dict) -> str:
        server.stdin.write(json.dumps(message) + "\n")
        server.stdin.flush()
        return server.stdout.readline().rstrip("\n")

    try:
        first = exchange(request(1, "tools/list"))
        second = exchange(request(2, "tools/list"))
        body = lambda line: line.split('"result":', 1)[1]  # noqa: E731 - the ids differ, so compare what follows them
        listing = json.loads(first)["result"]
        print("== tools/list, twice ==")
        print(f"results byte-identical after the id: {body(first) == body(second)}")
        print(f"order: {[t['name'] for t in listing['tools']]}")
        print(f"ttlMs: {listing['ttlMs']}   cacheScope: {listing['cacheScope']}")

        found = json.loads(exchange(call(3, "find_process", {"name": "python", "limit": 1})))["result"]
        text = found["content"][0]["text"]
        found["content"][0]["text"] = text[:40] + "..."
        print("\n== tools/call find_process {\"name\": \"python\", \"limit\": 1}, text block shortened ==")
        print(json.dumps(found, indent=2))
        print(f"text block equals the serialized structuredContent: "
              f"{json.loads(text) == found['structuredContent']}")
        print(f"result carries ttlMs or cacheScope: {'ttlMs' in found or 'cacheScope' in found}")

        cases = [
            ("a misspelled tool name", call(4, "find_procss", {"name": "python"})),
            ("a method the server does not implement", request(5, "tools/nonexistent")),
            ("an argument of the wrong JSON type", call(6, "find_process", {"name": "python", "limit": "many"})),
            ("arguments that are not an object", call(7, "find_process", ["python"])),
        ]
        for label, message in cases:
            print(f"\n== {label} ==")
            print(exchange(message))

        server.stdin.close()
        print(f"\nserver exit code: {server.wait(timeout=30)}")
    finally:
        if server.poll() is None:
            server.kill()
            server.wait()


main()
