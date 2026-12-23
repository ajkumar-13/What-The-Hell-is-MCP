"""Who closes a connection, and what stays behind.

Each part but the last starts the server of post 05 as a child process, closes
the connection, and then looks in the list of processes. Watch the lines that
end in True or False.

1. A class that opens two contexts by hand and closes them from another task.
2. The Client of the SDK alone, closed from another task in the same way.
3. The project's open_connection, with an exception inside the block.
4. A timeout given as a timedelta, where the SDK wants seconds as a float.

Whatever the first two parts leave behind is stopped by the script itself.
"""

from __future__ import annotations

import asyncio
import logging
import sys
from datetime import timedelta
from pathlib import Path

sys.dont_write_bytecode = True  # leave no compiled files behind
ROOT = Path(__file__).resolve().parents[3]
SRC = ROOT / "posts" / "05-first-server" / "snippets" / "project" / "first-server" / "src"
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(ROOT / "posts" / "10-mcp-client" / "snippets" / "project" / "mcp-client" / "src"))

import psutil  # noqa: E402
from mcp import Client, ClientSession, StdioServerParameters  # noqa: E402
from mcp.client.stdio import stdio_client  # noqa: E402

from mcp_host.connection import ServerSpec, open_connection  # noqa: E402
from system_info import mcp  # noqa: E402

logging.disable(logging.CRITICAL)  # asyncio would report the failed close a second time
QUIET = {"PYTHONDONTWRITEBYTECODE": "1"}
params = StdioServerParameters(command=sys.executable, args=["-m", "system_info"], cwd=str(SRC), env=QUIET)


def started() -> list[psutil.Process]:
    # A process can exit while the tree is being walked; walk again if so.
    for _ in range(5):
        try:
            return psutil.Process().children(recursive=True)
        except psutil.Error:
            continue
    return []


def alive(p: psutil.Process) -> bool:
    try:
        return p.is_running() and p.status() != psutil.STATUS_ZOMBIE
    except psutil.Error:
        return False


def running(processes: list[psutil.Process]) -> int:
    return sum(1 for p in processes if alive(p))


def reap(processes: list[psutil.Process]) -> None:
    for p in processes:
        try:
            p.kill()
        except psutil.Error:
            pass


def flatten(exc: BaseException) -> list[BaseException]:
    nested = getattr(exc, "exceptions", None)
    if nested is None:
        return [exc]
    return [inner for e in nested for inner in flatten(e)]


def depth(exc: BaseException) -> int:
    nested = getattr(exc, "exceptions", None)
    return 0 if nested is None else 1 + max(depth(e) for e in nested)


class HandRolled:
    """How code for version 1 of the SDK often opened and closed a connection."""

    async def open(self):
        # Do not do this.
        self._transport_cm = stdio_client(params)
        self._read, self._write = await self._transport_cm.__aenter__()
        self.session = ClientSession(self._read, self._write)
        await self.session.__aenter__()

    async def close(self):
        await self.session.__aexit__(None, None, None)
        await self._transport_cm.__aexit__(None, None, None)


async def hand_rolled() -> None:
    print("== hand-rolled: entered in one task, closed from another ==")
    conn = HandRolled()
    await asyncio.create_task(conn.open())
    children = started()
    print(f"server process running after open(): {running(children) > 0}")
    try:
        await conn.close()
    except BaseException as exc:  # noqa: BLE001 - the point is to see what arrives
        print(f"close() raised {type(exc).__name__}: {exc}")
    await asyncio.sleep(1.0)
    print(f"server process still running after close(): {running(children) > 0}")
    reap(children)


async def client_alone() -> None:
    print("\n== the 2.x Client, entered in one task, exited from another ==")
    client = Client(params)
    await asyncio.create_task(client.__aenter__())
    children = started()
    try:
        await client.__aexit__(None, None, None)
    except BaseException as exc:  # noqa: BLE001
        print(f"__aexit__ raised {type(exc).__name__}: {exc}")
    await asyncio.sleep(1.0)
    print(f"server process still running after __aexit__: {running(children) > 0}")
    reap(children)


async def exit_stack() -> None:
    print("\n== open_connection, with a body that raises ==")
    spec = ServerSpec.stdio("system-info", sys.executable, "-m", "system_info", cwd=str(SRC), env=QUIET)
    children: list[psutil.Process] = []
    try:
        async with open_connection(spec) as conn:
            await conn.list_tools()
            children = started()
            raise ZeroDivisionError("boom")
    except ZeroDivisionError:
        print("except ZeroDivisionError fired")
    except BaseException as exc:  # noqa: BLE001
        leaves = flatten(exc)
        print(f"escaped as {type(exc).__name__}, nested {depth(exc)} deep; "
              f"members: {[type(e).__name__ for e in leaves]}")
    await asyncio.sleep(1.0)
    print(f"server process running inside the block: {len(children) > 0}; after it: {running(children) > 0}")
    reap(children)


async def timedelta_timeout() -> None:
    print("\n== read_timeout_seconds as a timedelta ==")
    try:
        async with Client(mcp, read_timeout_seconds=timedelta(seconds=5)) as client:
            await client.call_tool("get_system_info", {})
    except BaseException as exc:  # noqa: BLE001
        inner = flatten(exc)[0]
        print(f"escaped as {type(exc).__name__}; inside it: {type(inner).__name__}: {inner}")


async def main() -> None:
    await hand_rolled()
    await client_alone()
    await exit_stack()
    await timedelta_timeout()
    reap(started())


asyncio.run(main())
