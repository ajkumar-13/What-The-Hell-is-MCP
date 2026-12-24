"""Post 13, Section 3: a missing DATABASE_URL, and a wrong one.

The script starts the server twice, with a client connected in memory.

1. Without an address. The server starts and logs a warning. A tool call and the
   schema resource both answer with a sentence that says what to repair.
2. With an address where nothing listens. The server does not start at all, and the
   client gets the error of the failed connection.

The second address is set after the project has been imported. The project still sees
it, because it reads its settings only when it needs them. No PostgreSQL is needed.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # leave no cache files behind in the project
ROOT = Path(__file__).resolve().parents[3]
PROJECT = ROOT / "posts" / "13-database-analyst" / "snippets" / "project" / "postgres-analyst"

import asyncio  # noqa: E402
import json  # noqa: E402
import logging  # noqa: E402
import socket  # noqa: E402
import traceback  # noqa: E402

# An empty value is "not set" to the project, and load_dotenv() never overrides
# a variable that already exists, so a .env on this machine changes nothing.
os.environ.update(DATABASE_URL="", DATABASE_WRITE_URL="", ENABLE_WRITES="false")
sys.path.insert(0, str(PROJECT / "src"))

from mcp import Client  # noqa: E402

from pg_analyst import mcp  # noqa: E402


class Collect(logging.Handler):
    """Keep the project's log lines, without the timestamp, so that we can print them."""

    def __init__(self) -> None:
        super().__init__(level=logging.INFO)
        self.setFormatter(logging.Formatter("%(levelname)-8s %(name)s: %(message)s"))
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(self.format(record))


def free_port() -> int:
    """A port that was free a moment ago, so nothing should be listening on it."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


async def main() -> None:
    collect = Collect()
    logging.getLogger("postgres-analyst").addHandler(collect)

    print("== 1. DATABASE_URL is not set ==")
    async with Client(mcp) as client:
        print("startup log:")
        for line in collect.lines:
            print(f"  {line}")
        result = await client.call_tool("query_database", {"sql": "SELECT email FROM users LIMIT 5"})
        print(f"\nquery_database: resultType {result.result_type!r}, isError {json.dumps(result.is_error)}")
        print(json.dumps(result.structured_content, indent=2))
        schema = (await client.read_resource("postgres://schema")).contents[0].text
        print(f"\npostgres://schema reads: {schema}")

    collect.lines.clear()
    os.environ["DATABASE_URL"] = f"postgresql://mcp_readonly@127.0.0.1:{free_port()}/analytics"
    print("\n== 2. DATABASE_URL names a port nothing listens on ==")
    try:
        async with Client(mcp):
            print("the client opened, which was not expected")
    except OSError as exc:
        # Which of the project's own functions did the error pass through?
        frames = traceback.extract_tb(exc.__traceback__)
        ours = [f"{Path(f.filename).name}:{f.name}" for f in frames if "pg_analyst" in f.filename]
        print(f"opening the client raised {type(exc).__name__}, raised through {' -> '.join(ours)}")
    print(f"log lines from the project before it failed: {len(collect.lines)}")


asyncio.run(main())
