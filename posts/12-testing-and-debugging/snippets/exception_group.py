"""What happens to an error that leaves an `async with Client(...)` block.

The script connects an in-memory client to the server of post 05 and raises a
ZeroDivisionError inside the block. An `except ZeroDivisionError` stands ready
outside.

Look at which `except` catches it (line A), how many groups are wrapped around
the error (line B), and what is left after unpacking them all (line C). Line D
does the same with `except*`, which can look into a group.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # write no cache files into the server's folder
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "posts" / "05-first-server" / "snippets" / "project" / "first-server" / "src"))

from mcp import Client  # noqa: E402

from system_info import mcp  # noqa: E402


def flatten(exc: BaseException) -> list[BaseException]:
    """Unpack groups inside groups until only plain errors are left. Post 10's tests use the same helper."""
    nested = getattr(exc, "exceptions", None)
    if nested is None:
        return [exc]
    return [inner for e in nested for inner in flatten(e)]


def depth(exc: BaseException) -> int:
    """Count the groups around the first plain error."""
    nested = getattr(exc, "exceptions", None)
    return 0 if nested is None else 1 + depth(nested[0])


async def main() -> None:
    try:
        async with Client(mcp) as c:
            await c.list_tools()
            raise ZeroDivisionError("boom")
    except ZeroDivisionError:
        print("A: caught as ZeroDivisionError")
    except BaseException as exc:
        print(f"A: caught as {type(exc).__name__}: {exc}")
        print(f"A: .exceptions -> {getattr(exc, 'exceptions', None)}")
        print(f"B: group layers above the error: {depth(exc)}")
        print(f"C: flatten(exc) -> {flatten(exc)!r}")

    try:
        async with Client(mcp) as c:
            await c.list_tools()
            raise ZeroDivisionError("boom")
    except* ZeroDivisionError as group:  # Python 3.11 and later
        print(f"D: except* ZeroDivisionError matched; leaves: {flatten(group)!r}")


asyncio.run(main())
