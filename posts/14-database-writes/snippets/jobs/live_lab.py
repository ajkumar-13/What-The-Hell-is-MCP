"""The write path against a real PostgreSQL.

This job needs the database of post 13's project, seeded and with both roles, and
the project's .env file with ENABLE_WRITES=true. Without them it stops at once.

It sends one UPDATE as a dry run, and then with four answers: accept, decline,
cancel, and an accept with an empty checkbox. Then it sends a DELETE that the
database refuses, because user 1 has orders and a foreign key protects them. At
the end it reads the audit trail. Look for one `ok` row and one `failed` row.

The UPDATE sets a value that user 3 already has in the seeded data, so the data
ends as it began, apart from the audit rows.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # leave no __pycache__ behind in code/
ROOT = Path(__file__).resolve().parents[4]
PROJECT = ROOT / "posts" / "13-database-analyst" / "snippets" / "project" / "postgres-analyst"

import asyncio  # noqa: E402
import json  # noqa: E402

sys.path.insert(0, str(PROJECT / "src"))

from mcp import Client  # noqa: E402
from mcp_types import ElicitResult  # noqa: E402

from pg_analyst import mcp  # noqa: E402  (load_dotenv() runs here)
from pg_analyst.database import writes_enabled  # noqa: E402

UPDATE = "UPDATE users SET active = false WHERE id = 3"
REFUSED = "DELETE FROM users WHERE id = 1"


def user(action: str, content: dict | None = None):
    async def callback(context, params):
        return ElicitResult(action=action, content=content)

    return callback


async def call(sql: str, action: str, content: dict | None = None, dry_run: bool = False) -> None:
    arguments: dict = {"sql": sql}
    if dry_run:
        arguments["dry_run"] = True
    async with Client(mcp, elicitation_callback=user(action, content)) as client:
        result = await client.call_tool("write_database", arguments)
    data = result.structured_content
    label = "dry run" if dry_run else (f"{action} {json.dumps(content)}" if content else action)
    print(f"{label:<26} status={data['status']!r} rows={data['affected_rows']} audit_id={data['audit_id']}")
    print(f"{'':<26} {data['detail']}")


async def main() -> None:
    if not (os.getenv("DATABASE_URL") and os.getenv("DATABASE_WRITE_URL") and writes_enabled()):
        sys.exit("Set DATABASE_URL, DATABASE_WRITE_URL and ENABLE_WRITES=true in the project's .env file first.")

    print(f"== {UPDATE} ==")
    await call(UPDATE, "accept", {"confirm": True}, dry_run=True)
    await call(UPDATE, "accept", {"confirm": True, "reason": "post 14 lab"})
    await call(UPDATE, "decline")
    await call(UPDATE, "cancel")
    await call(UPDATE, "accept", {"confirm": False})

    print(f"\n== {REFUSED} ==")
    await call(REFUSED, "accept", {"confirm": True})

    print("\n== postgres://audit ==")
    async with Client(mcp) as client:
        print((await client.read_resource("postgres://audit")).contents[0].text)


asyncio.run(main())
