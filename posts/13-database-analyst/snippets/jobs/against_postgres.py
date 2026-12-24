"""Post 13, Sections 4, 5 and 8: the parts of the read path that need a real PostgreSQL.

This script needs the database of the project's docker-compose.yml, which seeds three
tables and creates both roles. It also needs a .env copied from .env.example, whose
DATABASE_URL names the role mcp_readonly. With both in place it takes a few seconds.

It prints five things:

1. the schema of `users`, with its primary key marked, and the foreign keys;
2. one valid query, and one whose LIMIT is reduced;
3. sample_table on a real table, and on the three hostile names of the project's
   injection test;
4. the role's settings, and what PostgreSQL answers to a DELETE that goes straight to
   the read pool, past the validator;
5. the same DELETE after the session has switched default_transaction_read_only off,
   which a session is allowed to do.

Compare the errors in parts 4 and 5. In the last part the setting is gone, so the
refusal has to come from the grant. Nothing changes in the database, provided that
DATABASE_URL really names mcp_readonly.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # leave no cache files behind in the project
ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "posts" / "13-database-analyst" / "snippets" / "project" / "postgres-analyst" / "src"))

import asyncpg  # noqa: E402
from mcp import Client  # noqa: E402

from pg_analyst import mcp  # noqa: E402  (load_dotenv() runs here)
from pg_analyst.database import db  # noqa: E402


async def main() -> None:
    if not db.read_url:
        sys.exit("DATABASE_URL is not set; see the setup in this file's docstring")

    async with Client(mcp) as client:
        print("== 1. postgres://schema/users ==")
        print((await client.read_resource("postgres://schema/users")).contents[0].text)
        print("\n== 1. postgres://relationships ==")
        print((await client.read_resource("postgres://relationships")).contents[0].text)

        print("\n== 2. query_database ==")
        for sql in ("SELECT email, country FROM users LIMIT 3", "SELECT id FROM users LIMIT 999999"):
            data = (await client.call_tool("query_database", {"sql": sql})).structured_content
            print(json.dumps(data, indent=2))

        print("\n== 3. sample_table ==")
        for table in ("products", "no_such_table", 'users"; DROP TABLE users; --', "users WHERE 1=1"):
            data = (await client.call_tool("sample_table", {"table": table, "limit": 1})).structured_content
            print(f"{table!r}: ok={data['ok']} executed_sql={data['executed_sql']!r} error={data['error']!r}")

        print("\n== 4. the role, past the validator ==")
        async with db.read_connection() as conn:
            for setting in ("default_transaction_read_only", "statement_timeout",
                            "idle_in_transaction_session_timeout"):
                print(f"SHOW {setting}: {await conn.fetchval(f'SHOW {setting}')}")
            try:
                await conn.execute("DELETE FROM orders WHERE id = 1")
            except asyncpg.PostgresError as exc:
                print(f"DELETE: {type(exc).__name__} (SQLSTATE {exc.sqlstate}): {exc}")

        print("\n== 5. the same DELETE with the read-only default switched off ==")
        async with db.read_connection() as conn:
            await conn.execute("SET default_transaction_read_only = off")
            try:
                await conn.execute("DELETE FROM orders WHERE id = 1")
            except asyncpg.PostgresError as exc:
                print(f"DELETE: {type(exc).__name__} (SQLSTATE {exc.sqlstate}): {exc}")
            await conn.execute("RESET default_transaction_read_only")


asyncio.run(main())
