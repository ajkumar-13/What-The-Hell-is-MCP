"""Post 23, sections 4, 5 and 7: the seventh client, over stdio and over Streamable HTTP.

Run from the series root:
    uv run python posts/23-multi-client/snippets/both_transports.py

Imports `probe()`, `stdio_transport()` and `http_transport()` from
code/23-knowledge-base/clients/programmatic_client.py and runs the same probe
twice: once over stdio, where the client spawns the server as a subprocess
exactly as `programmatic_client.py` with no flag does, and once over
Streamable HTTP, against `python -m knowledge_base --http` started here on a
free loopback port. Prints the stdio transcript, whether the HTTP transcript
is identical, and the server's startup log lines; then imports the package in
a child process with `KNOWLEDGE_DIR` naming an empty directory and prints what
it writes to stdout and stderr. Every process it starts has exited before the
script does.
"""

from __future__ import annotations

import asyncio
import contextlib
import io
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True  # leave no __pycache__ behind in code/
ROOT = Path(__file__).resolve().parents[3]
PROJECT = ROOT / "code" / "23-knowledge-base"
sys.path.insert(0, str(PROJECT / "clients"))

from mcp import Client  # noqa: E402
from programmatic_client import http_transport, probe, stdio_transport  # noqa: E402


async def transcript(transport) -> str:
    buffer = io.StringIO()
    async with Client(transport) as client:
        with contextlib.redirect_stdout(buffer):
            await probe(client)
    return buffer.getvalue()


def free_port() -> int:
    with socket.socket() as probe_socket:
        probe_socket.bind(("127.0.0.1", 0))
        return probe_socket.getsockname()[1]


def wait_for(port: int, server: subprocess.Popen, seconds: float = 30.0) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if server.poll() is not None:
            raise RuntimeError(f"the HTTP server exited with status {server.returncode}")
        with contextlib.suppress(OSError), socket.create_connection(("127.0.0.1", port), timeout=0.2):
            return
        time.sleep(0.1)
    raise RuntimeError("the HTTP server did not start listening")


async def main() -> None:
    over_stdio = await transcript(stdio_transport())
    print("== over stdio (the client spawns the server) ==")
    print(over_stdio, end="")
    print()

    port = free_port()
    env = dict(os.environ, PYTHONPATH=str(PROJECT / "src"), PYTHONDONTWRITEBYTECODE="1")
    server = subprocess.Popen(
        [sys.executable, "-m", "knowledge_base", "--http", "--port", str(port)],
        cwd=PROJECT,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        wait_for(port, server)
        over_http = await transcript(http_transport(f"http://127.0.0.1:{port}/mcp"))
    finally:
        server.terminate()
        try:
            _, log = server.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
            _, log = server.communicate()
    print("== over Streamable HTTP (python -m knowledge_base --http --port <a free port>) ==")
    print(f"transcript identical to the stdio one: {over_http == over_stdio}")
    for line in log.splitlines():
        if "knowledge-base:" in line:
            print("server log: " + line.split("knowledge-base: ", 1)[1].replace(str(port), "<port>"))
    print()

    # The failure section 10 lists first among the quiet ones: a KNOWLEDGE_DIR
    # that names a directory with no Markdown in it. Import the package in a
    # child process with that setting and keep what it writes to stderr.
    with tempfile.TemporaryDirectory() as empty:
        env = dict(os.environ, PYTHONPATH=str(PROJECT / "src"), PYTHONDONTWRITEBYTECODE="1",
                   KNOWLEDGE_DIR=empty)
        child = subprocess.run([sys.executable, "-c", "import knowledge_base"], cwd=PROJECT,
                               env=env, capture_output=True, text=True, timeout=60)
    print("== KNOWLEDGE_DIR set to an empty directory ==")
    print(f"standard output: {child.stdout!r}")
    for line in child.stderr.splitlines():
        if "knowledge-base:" in line:
            level = line.split()[2]
            print(f"stderr {level}: " + line.split("knowledge-base: ", 1)[1])


if __name__ == "__main__":
    asyncio.run(main())
