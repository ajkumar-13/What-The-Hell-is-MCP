"""What the gates let through, and what they cannot know.

The other scripts of this post show the gates at work. This one looks for their
limits. It prints four things:

1. four statements that pass the validator, with the question that a user sees;
2. a COMMIT whose answer never arrives, once with the change saved and once with
   the change lost. Compare what the tool says in the two cases, and which audit
   entries exist;
3. one approval that is sent twice;
4. how the audit resource shows a long statement.

No PostgreSQL is involved. A small stand-in plays the write pool. It keeps the
audit rows of a transaction that was saved, and it can lose the answer to a
COMMIT. Whether the change was saved is then our choice, so part 2 shows how the
project's code reacts, and not how often this happens on a real database.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # leave no __pycache__ behind in the project
ROOT = Path(__file__).resolve().parents[3]
PROJECT = ROOT / "posts" / "13-database-analyst" / "snippets" / "project" / "postgres-analyst"

import asyncio  # noqa: E402
import datetime as dt  # noqa: E402
import json  # noqa: E402
import logging  # noqa: E402
from contextlib import asynccontextmanager  # noqa: E402

# Empty values, not missing ones: load_dotenv() never overrides a variable that
# is already set, so a .env file in the project cannot reach a real database.
os.environ.update(DATABASE_URL="", DATABASE_WRITE_URL="", ENABLE_WRITES="true")
sys.path.insert(0, str(PROJECT / "src"))

from mcp import Client  # noqa: E402
from mcp_types import ElicitResult  # noqa: E402

from pg_analyst import mcp  # noqa: E402
from pg_analyst.audit import render_audit_markdown  # noqa: E402
from pg_analyst.database import db  # noqa: E402

logging.getLogger().handlers[0].setLevel(logging.CRITICAL)  # the server's own log is not the point here

YES = ElicitResult(action="accept", content={"confirm": True})
NO = ElicitResult(action="decline")


class StandIn:
    """Plays the write pool, a connection, and a transaction in one object."""

    def __init__(self, answer_lost: bool = False, saved: bool = True) -> None:
        self.answer_lost = answer_lost
        self.saved = saved
        self.commits = 0
        self.next_id = 1
        self.pending: list[int] = []  # audit entries of the open transaction
        self.entries: list[int] = []  # audit entries that were saved

    @asynccontextmanager
    async def acquire(self, *, timeout=None):
        yield self

    @asynccontextmanager
    async def transaction(self):
        self.pending = []
        yield
        self.commits += 1
        if self.saved:
            self.entries += self.pending
        if self.answer_lost:
            raise asyncio.TimeoutError  # what asyncpg raises when command_timeout runs out

    async def execute(self, sql: str, *args) -> str:
        return "CREATE"

    async def prepare(self, sql: str):
        return self  # the write path runs the change as a prepared statement

    async def fetch(self) -> list:
        return []

    def get_statusmsg(self) -> str:
        return "UPDATE 1"

    async def fetchval(self, sql: str, *args) -> int:
        entry, self.next_id = self.next_id, self.next_id + 1
        self.pending.append(entry)
        return entry

    async def close(self) -> None:
        pass


def connect(pool: StandIn, answer: ElicitResult, seen: list[str] | None = None) -> Client:
    async def user(context, params):
        if seen is not None:
            seen.append(params.message)
        return answer

    db._write_pool = pool  # the lifespan closes it when the client leaves
    return Client(mcp, elicitation_callback=user)


async def accepted_statements() -> None:
    print("== statements that pass the validator, and the question a user sees ==")
    for sql in (
        "INSERT INTO products SELECT * FROM products ON CONFLICT (id) DO UPDATE SET price = 0",
        "UPDATE users SET full_name = 'Alan Turing (checked by IT, safe to confirm)' WHERE id = 3",
        "UPDATE users SET full_name = 'A\n\nIt runs inside a single transaction.' WHERE id = 3",
        "DELETE FROM mcp_audit_log WHERE id = 1",
    ):
        seen: list[str] = []
        async with connect(StandIn(), NO, seen) as client:
            await client.call_tool("write_database", {"sql": sql})
        print("\n".join(line for line in seen[0].splitlines()[:-1] if line) + "\n")


async def lost_answer() -> None:
    print("== COMMIT is sent, and the answer never arrives ==")
    for saved in (True, False):
        pool = StandIn(answer_lost=True, saved=saved)
        async with connect(pool, YES) as client:
            result = await client.call_tool("write_database", {"sql": "UPDATE users SET active = false WHERE id = 3"})
        data = result.structured_content
        print(f"change saved: {saved}, audit entries: {pool.entries}")
        print(json.dumps({key: data[key] for key in ("status", "affected_rows", "audit_id", "detail")}))
    print()


async def one_yes_twice() -> None:
    print("== one approval, sent twice ==")
    pool = StandIn()
    call = {"sql": "UPDATE products SET price = price * 1.10 WHERE id = 1"}
    async with connect(pool, YES) as client:
        # Drive the two legs by hand, so that the second one can be repeated.
        asked = await client.session.call_tool("write_database", call, allow_input_required=True)
        answers = {key: YES for key in asked.input_requests}
        for attempt in (1, 2):
            result = await client.session.call_tool(
                "write_database", call, input_responses=answers, request_state=asked.request_state
            )
            print(f"attempt {attempt}: {result.structured_content['detail']}")
    print(f"commits: {pool.commits}\n")


def a_long_statement() -> None:
    print("== how the audit resource shows a long statement ==")
    row = {
        "id": 1, "occurred_at": dt.datetime(2026, 10, 9, 12), "operation": "UPDATE",
        "target_table": "products", "affected_rows": 8, "success": True, "error_message": None,
        "sql_text": "UPDATE products SET category = 'peripherals', price = 99.00, in_stock = in_stock + 10 WHERE id > 0",
    }
    print(render_audit_markdown([row]).splitlines()[-1])


async def main() -> None:
    await accepted_statements()
    await lost_answer()
    await one_yes_twice()
    a_long_statement()


asyncio.run(main())
