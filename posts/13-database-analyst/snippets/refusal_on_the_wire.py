"""Post 13, Sections 3, 5 and 7: a refused tools/call, as it crosses the wire.

The script sends `query_database` a SELECT with a DELETE hidden in front of it. It
prints the request that the client hands to its transport, which adds `jsonrpc` and
`id`, and then the result. Look at three fields of the result: `isError` is true, `ok`
is false, and `executed_sql` is empty, because nothing ran.

After that it sends the four statements of Section 7 that sqlglot cannot model. All
four come back with the same error.

The last part puts a stand-in for the database connection in place. It raises the
TimeoutError that asyncpg raises when `command_timeout` runs out. The tool answers with
a sentence that names the limit.

To see the request, the script wraps a private method of mcp 2.3.0,
`client.session._dispatcher.send_raw_request`. It only watches and changes nothing. A
later release may move that method. No database is needed: the statements are refused
before the server asks for a connection, and the timeout comes from the stand-in.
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
from contextlib import asynccontextmanager  # noqa: E402

# Empty values mean "not set" to the project, so it opens no connection to a database.
os.environ.update(DATABASE_URL="", DATABASE_WRITE_URL="", ENABLE_WRITES="false")
sys.path.insert(0, str(PROJECT / "src"))

from mcp import Client  # noqa: E402

from pg_analyst import mcp  # noqa: E402
from pg_analyst.database import db  # noqa: E402

CTE = "WITH doomed AS (DELETE FROM users RETURNING *) SELECT * FROM doomed LIMIT 1"
OPAQUE = (
    "VACUUM FULL users",
    "DO $$ BEGIN PERFORM pg_sleep(30); END $$",
    "CALL do_it()",
    "EXPLAIN ANALYZE DELETE FROM users",
)


class SlowConnection:
    """Stands in for a connection whose query runs longer than `command_timeout`."""

    async def fetch(self, sql):
        raise TimeoutError


@asynccontextmanager
async def slow_connection():
    yield SlowConnection()


async def main() -> None:
    async with Client(mcp) as client:
        dispatcher = client.session._dispatcher
        send = dispatcher.send_raw_request
        seen: list[tuple[str, dict, dict]] = []

        # Pass each call on unchanged, and keep a copy of what went out and came back.
        async def observe(method, params, opts=None):
            result = await send(method, params, opts)
            seen.append((method, params, result))
            return result

        dispatcher.send_raw_request = observe
        await client.call_tool("query_database", {"sql": CTE})
        dispatcher.send_raw_request = send

        method, params, result = next(s for s in seen if s[0] == "tools/call")
        print("== the request ==")
        print(json.dumps({"method": method, "params": params}, indent=2))
        print("\n== the result ==")
        print(f"resultType: {json.dumps(result['resultType'])}")
        print(f"isError: {json.dumps(result.get('isError'))}")
        print(f"_meta: {json.dumps(result.get('_meta'))}")
        print("structuredContent:")
        print(json.dumps(result["structuredContent"], indent=2))
        same = json.loads(result["content"][0]["text"]) == result["structuredContent"]
        print(f"content[0] is one text block carrying the same object: {same}")

        print("\n== section 7: four statements sqlglot cannot model, sent to query_database ==")
        errors = set()
        for sql in OPAQUE:
            r = await client.call_tool("query_database", {"sql": sql})
            data = r.structured_content
            errors.add(data["error"])
            print(f"{sql!r}: ok={json.dumps(data['ok'])} executed_sql={data['executed_sql']!r}")
        print(f"distinct error strings: {len(errors)}")
        for error in sorted(errors):
            print(f"error: {error}")

        print("\n== section 3: PostgreSQL does not answer at all ==")
        db.read_connection = slow_connection
        r = await client.call_tool("query_database", {"sql": "SELECT 1 LIMIT 1"})
        print(f"isError: {json.dumps(r.is_error)}")
        print(f"error: {r.structured_content['error']}")


asyncio.run(main())
