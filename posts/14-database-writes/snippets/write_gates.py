"""What write_database answers before anybody is asked, and where its connections come from.

The script imports the project of post 13 and calls it through a client in the
same process. It prints:

1. the first line of each docstring of the three connection accessors;
2. what the removed fallback gives when only DATABASE_URL is set, beside what
   the project does today;
3. the tool's answer with writes switched off, for statements that the validator
   refuses, and for dry runs.

Look at "questions asked" after each answer: it counts what the user saw.

No PostgreSQL is involved. A stand-in write pool is open whenever writes are on,
because without a pool nobody is asked anyway, and a count of zero would then
say nothing about the validator or the dry run. The stand-in accepts only the
CREATE statements of the start, and raises an error for any other.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # leave no __pycache__ behind in the projects
ROOT = Path(__file__).resolve().parents[3]
PROJECT = ROOT / "posts" / "13-database-analyst" / "snippets" / "project" / "postgres-analyst"

import asyncio  # noqa: E402
import json  # noqa: E402
import logging  # noqa: E402
from contextlib import asynccontextmanager  # noqa: E402

# Empty values, not missing ones: load_dotenv() never overrides a variable that
# is already set, so a .env file in the project cannot reach a real database.
os.environ.update(DATABASE_URL="", DATABASE_WRITE_URL="", ENABLE_WRITES="false")
sys.path.insert(0, str(PROJECT / "src"))

from mcp import Client  # noqa: E402
from mcp_types import ElicitResult  # noqa: E402

from pg_analyst import mcp  # noqa: E402
from pg_analyst.database import Database, db  # noqa: E402


class StartupOnlyConnection:
    async def execute(self, sql: str, *args) -> str:
        if not sql.lstrip().startswith("CREATE"):
            raise AssertionError(f"a statement reached the stand-in pool: {sql!r}")
        return "CREATE"


class StandInPool:
    @asynccontextmanager
    async def acquire(self, *, timeout=None):
        yield StartupOnlyConnection()

    async def close(self) -> None:
        pass

logging.getLogger().handlers[0].setLevel(logging.CRITICAL)  # the server's startup lines are not the point here


def accessors() -> None:
    print("== the three ways to get a connection, database.py ==")
    for name in ("read_connection", "write_connection", "write_transaction"):
        first_line = getattr(Database, name).__doc__.strip().splitlines()[0]
        print(f"{name:<18} {first_line}")


def fallback() -> None:
    print("\n== only DATABASE_URL set ==")
    saved = dict(os.environ)
    os.environ["DATABASE_URL"] = "postgresql://mcp_readonly:readonly_password@localhost:5432/analytics"
    os.environ.pop("DATABASE_WRITE_URL", None)
    write_url = os.getenv("DATABASE_WRITE_URL", os.getenv("DATABASE_URL"))
    print(f"the first edition's write URL: {write_url}")
    print(f"Database().write_url today:    {Database().write_url}")
    os.environ.clear()
    os.environ.update(saved)


async def call(sql: str, dry_run: bool | None = None) -> None:
    seen: list[str] = []

    async def user(context, params):
        seen.append(params.message)
        return ElicitResult(action="accept", content={"confirm": True})

    arguments: dict = {"sql": sql}
    if dry_run is not None:
        arguments["dry_run"] = dry_run
    if os.environ["ENABLE_WRITES"] == "true":
        db._write_pool = StandInPool()  # the lifespan closes it when the client leaves
    async with Client(mcp, elicitation_callback=user) as client:
        result = await client.call_tool("write_database", arguments)
    print(f"\n--- {json.dumps(arguments)}")
    print(json.dumps(result.structured_content, indent=2))
    print(f"isError={json.dumps(result.is_error)}  questions asked: {len(seen)}")


async def main() -> None:
    accessors()
    fallback()

    print("\n== ENABLE_WRITES=false ==")
    await call("UPDATE users SET active = false WHERE id = 1")

    print("\n== ENABLE_WRITES=true ==")
    os.environ["ENABLE_WRITES"] = "true"
    await call("TRUNCATE TABLE users")
    await call("DELETE FROM users")
    await call("update users set active=false where id = 3", dry_run=True)
    await call("update  users   set active = false where id = 3 /* and everything else */", dry_run=True)
    await call("UPDATE users SET active = false WHERE true", dry_run=True)


asyncio.run(main())
