"""In-memory protocol tests.

Post 12 explains the pattern. `Client(mcp)` connects straight to the server
object with no subprocess and no socket, so these run in milliseconds and are
still going through the real protocol machinery: schemas, validation, result
shapes, and the elicitation round trip.

Note the shape of every test: the client is opened with `async with` inside the
test body, not handed over by a yield fixture. The client owns an anyio task
group, and a task group has to be exited by the same task that entered it. A
yield fixture tears down in a different task and you get "Attempted to exit
cancel scope in a different task" on every test.

Most of these need no database at all, because the validator refuses bad
statements before a pool is ever acquired. The handful that do need one are
marked `needs_database` and skip when `DATABASE_URL` is unset.
"""

from __future__ import annotations

import asyncio
import datetime
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path

import asyncpg
import pytest
from mcp import Client
from mcp_types import ElicitResult

from pg_analyst import audit, database, mcp, schema, writes
from pg_analyst.security import MAX_ROWS

needs_database = pytest.mark.skipif(
    not os.getenv("DATABASE_URL"),
    reason="DATABASE_URL is not set; start docker-compose.yml to run these",
)


class _StartupOnlyConnection:
    """Accepts the lifespan's CREATE statements and nothing else."""

    async def execute(self, sql: str, *args) -> str:
        assert sql.lstrip().startswith("CREATE"), f"a test reached the database: {sql!r}"
        return "CREATE"


class _StandInWritePool:
    """Opened in place of asyncpg's pool, so `db.writes_configured` is true.

    The write tool asks a human only when there is a write pool to send the
    statement to, so every test of the question needs one. None of these tests
    lets a write reach it: each one declines, cancels, answers no, dry-runs, or
    is refused first, and any other statement fails the test.
    """

    @asynccontextmanager
    async def acquire(self, *, timeout=None):
        yield _StartupOnlyConnection()

    async def close(self) -> None:
        pass


@pytest.fixture
def write_pool(monkeypatch):
    """ENABLE_WRITES on, and a stand-in write pool opened at startup."""
    monkeypatch.setenv("ENABLE_WRITES", "true")
    monkeypatch.setenv("DATABASE_WRITE_URL", "postgresql://stand-in")

    real_create_pool = database.asyncpg.create_pool

    async def create_pool(url, **kwargs):
        if url != "postgresql://stand-in":
            return await real_create_pool(url, **kwargs)  # the read pool, if configured
        return _StandInWritePool()

    monkeypatch.setattr(database.asyncpg, "create_pool", create_pool)


def answering(action: str, content: dict | None = None, seen: list | None = None):
    """A client whose user always responds to elicitation the same way."""

    async def callback(context, params):
        if seen is not None:
            seen.append(params.message)
        return ElicitResult(action=action, content=content)

    return Client(mcp, elicitation_callback=callback)


@pytest.fixture(autouse=True)
def _writes_off(monkeypatch):
    """Default every test to a read-only deployment.

    `writes_enabled()` reads the environment on every call, so a test that
    wants the write path turns it on for itself and nothing leaks between
    tests. It also means a stray .env on the machine running the suite cannot
    change what these tests assert.
    """
    monkeypatch.delenv("ENABLE_WRITES", raising=False)


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------

async def test_the_expected_surface_is_published():
    async with Client(mcp) as c:
        tools = {t.name for t in (await c.list_tools()).tools}
        assert tools == {"query_database", "sample_table", "write_database"}

        resources = {str(r.uri) for r in (await c.list_resources()).resources}
        assert resources == {
            "postgres://schema",
            "postgres://relationships",
            "postgres://audit",
        }

        templates = {
            str(t.uri_template) for t in (await c.list_resource_templates()).resource_templates
        }
        assert templates == {"postgres://schema/{table}"}


async def test_every_tool_publishes_an_output_schema():
    """A missing output schema is a silent failure, so assert on it."""
    async with Client(mcp) as c:
        tools = (await c.list_tools()).tools
        assert tools, "server registered no tools"
        for tool in tools:
            assert tool.output_schema is not None, f"{tool.name} has no output schema"


async def test_every_tool_declares_annotations():
    async with Client(mcp) as c:
        for tool in (await c.list_tools()).tools:
            assert tool.annotations is not None, f"{tool.name} has no annotations"
            assert tool.annotations.read_only_hint is not None


async def test_read_tools_are_marked_read_only_and_the_write_tool_is_not():
    async with Client(mcp) as c:
        tools = {t.name: t for t in (await c.list_tools()).tools}

        for name in ("query_database", "sample_table"):
            assert tools[name].annotations.read_only_hint is True
            assert tools[name].annotations.destructive_hint is False

        write = tools["write_database"].annotations
        assert write.read_only_hint is False
        assert write.destructive_hint is True
        assert write.idempotent_hint is False


async def test_the_approval_parameter_is_hidden_from_the_model():
    """The security test for the write path.

    `write_database` takes an `approval` parameter resolved by elicitation, and
    it must never appear in the published input schema. If it did, the model
    could pass its own approval and the human gate would be decorative.
    """
    async with Client(mcp) as c:
        tools = {t.name: t for t in (await c.list_tools()).tools}
        props = tools["write_database"].input_schema["properties"]
        assert set(props) == {"sql", "dry_run"}


# ---------------------------------------------------------------------------
# The read path, refusals. No database needed: validation happens first.
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM users WHERE id = 1",
        "DROP TABLE users",
        "SELECT 1 LIMIT 1; DROP TABLE users;",
        "WITH d AS (DELETE FROM users RETURNING *) SELECT * FROM d LIMIT 1",
        "SELECT pg_sleep(30) LIMIT 1",
        "SELECT * FROM users",
        "SELECT * INTO evil FROM users LIMIT 1",
    ],
)
async def test_query_database_refuses_before_touching_a_pool(sql):
    async with Client(mcp) as c:
        result = await c.call_tool("query_database", {"sql": sql})
        data = result.structured_content
        assert result.is_error is True
        assert data["ok"] is False
        assert "Refused by the SQL validator" in data["error"]
        assert data["executed_sql"] == ""
        assert data["rows"] == []


async def test_a_refusal_is_a_result_not_a_protocol_error():
    """A model that gets structured `ok: false` can correct itself next turn.
    A model that gets a JSON-RPC error usually just apologises.

    The result carries `isError: true`, as the Tools page asks of an error that
    originates in the tool, and it is still a complete result: `call_tool`
    returns it rather than raising."""
    async with Client(mcp) as c:
        result = await c.call_tool("query_database", {"sql": "DROP TABLE users"})
        assert result.is_error is True
        assert result.result_type == "complete"
        assert result.structured_content["ok"] is False
        assert "Refused by the SQL validator" in result.structured_content["error"]


# ---------------------------------------------------------------------------
# Timeouts. A stand-in connection raises what asyncpg raises.
# ---------------------------------------------------------------------------

def test_both_pools_wait_longer_than_the_roles_do():
    """PostgreSQL has to give up first, or its own sentence never arrives."""
    sql = Path(__file__).parents[1] / "sql" / "002-readonly-role.sql"
    limits = re.findall(r"SET statement_timeout = '(\d+)s'", sql.read_text(encoding="utf-8"))
    assert len(limits) == 2
    slowest = max(int(limit) for limit in limits)
    assert database.READ_TIMEOUT_SECONDS > slowest
    assert database.WRITE_TIMEOUT_SECONDS > slowest


class _SilentConnection:
    """PostgreSQL never answers, and asyncpg's `command_timeout` runs out."""

    async def fetch(self, *args):
        raise asyncio.TimeoutError

    fetchrow = fetch


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("query_database", {"sql": "SELECT id FROM users LIMIT 1"}),
        ("sample_table", {"table": "users"}),
    ],
)
async def test_a_timeout_comes_back_as_a_sentence_that_names_the_limit(
    monkeypatch, tool, arguments
):
    @asynccontextmanager
    async def silent():
        yield _SilentConnection()

    monkeypatch.setattr(database.db, "read_connection", silent)
    async with Client(mcp) as c:
        result = await c.call_tool(tool, arguments)
    assert result.is_error is True
    assert result.structured_content["ok"] is False
    assert f"{database.READ_TIMEOUT_SECONDS:.0f} seconds" in result.structured_content["error"]


class _Row:
    """A record with two columns, which may share a name."""

    def __init__(self, *pairs) -> None:
        self.pairs = pairs

    def keys(self):
        return (name for name, _ in self.pairs)

    def items(self):
        return iter(self.pairs)


async def _query(monkeypatch, sql: str, row: _Row):
    """Run one query against a stand-in. Returns the result and what was sent."""
    sent: list[str] = []

    class Connection:
        async def fetch(self, text):
            sent.append(text)
            return [row]

    @asynccontextmanager
    async def connection():
        yield Connection()

    monkeypatch.setattr(database.db, "read_connection", connection)
    async with Client(mcp) as c:
        return await c.call_tool("query_database", {"sql": sql}), sent


async def test_a_read_runs_the_rebuilt_text(monkeypatch):
    result, sent = await _query(
        monkeypatch, "select id, x from users limit 5000", _Row(("id", 1), ("x", float("nan")))
    )
    data = result.structured_content
    assert sent == [data["executed_sql"]] == ["SELECT id, x FROM users LIMIT 1000"]
    assert data["rows"] == [{"id": 1, "x": "nan"}]  # JSON has no NaN


async def test_two_columns_with_one_name_are_refused(monkeypatch):
    """An object holds one value for each name, so the other would be lost."""
    result, _ = await _query(
        monkeypatch,
        "SELECT u.id, o.id FROM users u JOIN orders o ON o.user_id = u.id LIMIT 1",
        _Row(("id", 1), ("id", 77)),
    )
    assert result.is_error is True
    assert "'id'" in result.structured_content["error"]
    assert "AS" in result.structured_content["error"]


# ---------------------------------------------------------------------------
# The write path. Every one of these runs with no database.
# ---------------------------------------------------------------------------

async def test_writes_are_disabled_by_default():
    async with answering("accept", {"confirm": True}) as c:
        result = await c.call_tool(
            "write_database", {"sql": "UPDATE users SET active = false WHERE id = 1"}
        )
        assert result.structured_content["status"] == "disabled"
        assert result.is_error is True


async def test_nobody_is_asked_to_confirm_when_writes_are_disabled():
    """The switch is the outermost gate. If it is off, the user is not even
    interrupted."""
    seen: list[str] = []
    async with answering("accept", {"confirm": True}, seen=seen) as c:
        await c.call_tool(
            "write_database", {"sql": "UPDATE users SET active = false WHERE id = 1"}
        )
    assert seen == []


async def test_an_invalid_write_is_rejected_without_asking_anyone(write_pool):
    """Asking a human to approve something the server has already decided to
    refuse teaches them to click through prompts without reading them."""
    seen: list[str] = []
    async with answering("accept", {"confirm": True}, seen=seen) as c:
        result = await c.call_tool("write_database", {"sql": "DELETE FROM users"})
        data = result.structured_content

    assert data["status"] == "rejected"
    assert "WHERE" in data["detail"]
    assert result.is_error is True
    assert seen == []


async def test_a_dry_run_executes_nothing_and_asks_nothing(write_pool):
    seen: list[str] = []
    async with answering("accept", {"confirm": True}, seen=seen) as c:
        result = await c.call_tool(
            "write_database",
            {"sql": "update users set active=false where id = 3", "dry_run": True},
        )
        data = result.structured_content

    assert data["status"] == "dry_run"
    assert data["operation"] == "UPDATE"
    assert data["table"] == "users"
    assert data["executed_sql"] == "UPDATE users SET active = FALSE WHERE id = 3"
    assert data["affected_rows"] == 0
    assert result.is_error is not True
    assert seen == []


async def test_declining_does_not_write(write_pool):
    """A person saying no is not a failure of the tool, so no `isError`."""
    async with answering("decline") as c:
        result = await c.call_tool(
            "write_database", {"sql": "DELETE FROM orders WHERE id = 1"}
        )
        data = result.structured_content
    assert data["status"] == "declined"
    assert "declined" in data["detail"].lower()
    assert result.is_error is not True


async def test_dismissing_the_prompt_does_not_write(write_pool):
    async with answering("cancel") as c:
        result = await c.call_tool(
            "write_database", {"sql": "DELETE FROM orders WHERE id = 1"}
        )
        data = result.structured_content
    assert data["status"] == "declined"
    assert "dismissed" in data["detail"].lower()


async def test_answering_no_does_not_write(write_pool):
    async with answering("accept", {"confirm": False}) as c:
        result = await c.call_tool(
            "write_database", {"sql": "DELETE FROM orders WHERE id = 1"}
        )
        data = result.structured_content
    assert data["status"] == "declined"
    assert "answered no" in data["detail"].lower()


async def test_the_question_is_asked_once_and_names_the_statement(write_pool):
    """The MRTR convergence test.

    The SDK pins a recorded answer to a SHA-256 digest of the exact rendered
    question. A question built from anything other than the tool's arguments,
    a timestamp or a live row count, re-renders differently on the retry, never
    matches its own answer, and the call loops until the round limit.

    One entry in `seen` is the whole assertion.
    """
    seen: list[str] = []
    async with answering("decline", seen=seen) as c:
        await c.call_tool(
            "write_database", {"sql": "DELETE FROM orders WHERE id = 4242"}
        )

    assert len(seen) == 1
    assert "DELETE" in seen[0]
    assert "orders" in seen[0]
    assert "4242" in seen[0]


async def test_the_confirmation_question_is_identical_across_calls(write_pool):
    """Same arguments in, same question out, every time. This is the property
    the digest match depends on."""
    seen: list[str] = []
    for _ in range(3):
        async with answering("decline", seen=seen) as c:
            await c.call_tool(
                "write_database", {"sql": "DELETE FROM orders WHERE id = 7"}
            )

    assert len(seen) == 3
    assert len(set(seen)) == 1


async def test_an_approved_write_with_no_write_pool_fails_cleanly(monkeypatch):
    """ENABLE_WRITES on, DATABASE_WRITE_URL missing. The user said yes and
    there is nowhere to send it, which must be a clear result rather than a
    traceback."""
    monkeypatch.setenv("ENABLE_WRITES", "true")
    monkeypatch.delenv("DATABASE_WRITE_URL", raising=False)

    async with answering("accept", {"confirm": True}) as c:
        result = await c.call_tool(
            "write_database", {"sql": "DELETE FROM orders WHERE id = 1"}
        )
        data = result.structured_content

    assert data["status"] == "failed"
    assert "DATABASE_WRITE_URL" in data["detail"]
    assert data["affected_rows"] == 0
    assert result.is_error is True


async def test_nobody_is_asked_to_confirm_when_there_is_no_write_pool(monkeypatch):
    """A write that cannot run never prompts a human: the resolver checks the
    pool as well as the switch and the statement."""
    monkeypatch.setenv("ENABLE_WRITES", "true")
    monkeypatch.delenv("DATABASE_WRITE_URL", raising=False)

    seen: list[str] = []
    async with answering("accept", {"confirm": True}, seen=seen) as c:
        result = await c.call_tool(
            "write_database", {"sql": "DELETE FROM orders WHERE id = 1"}
        )

    assert result.structured_content["status"] == "failed"
    assert seen == []


# ---------------------------------------------------------------------------
# How a write can end. A stand-in connection raises what asyncpg raises.
# ---------------------------------------------------------------------------

class _TroubledPool:
    """A write pool whose connection fails at the steps a test names.

    `rows` holds the `success` value of every audit insert that was sent, and
    `statements` every change. The stand-in keeps no data: these tests are about
    what the tool says.

    Two flags make it wait without an end, as a real pool can, unless the caller
    passed a timeout: a `full` pool has no connection for the first caller after
    the startup, and a `silent` server never gives one back.
    """

    def __init__(self, *, full: bool = False, silent: bool = False, **errors: BaseException) -> None:
        self.full = full
        self.silent = silent
        self.started = False
        self.errors = errors
        self.rows: list[bool] = []
        self.statements: list[str] = []

    def _step(self, name: str) -> None:
        if name in self.errors:
            raise self.errors[name]

    @asynccontextmanager
    async def acquire(self, *, timeout=None):
        if self.full and self.started:
            self.full = False
            await asyncio.wait_for(asyncio.Event().wait(), timeout)
        try:
            yield self
        finally:
            self.started = True
            if self.rows:  # the audit table's startup connection stays healthy
                self._step("release")
                if self.silent:
                    await asyncio.wait_for(asyncio.Event().wait(), timeout)

    @asynccontextmanager
    async def transaction(self):
        try:
            yield
        except BaseException:
            self._step("rollback")
            raise
        self._step("commit")

    async def execute(self, sql: str, *args) -> str:
        # asyncpg's execute() runs several statements. No change may go this way.
        assert sql.lstrip().startswith("CREATE"), f"sent through execute(): {sql!r}"
        return "CREATE"

    async def prepare(self, sql: str):
        self.statements.append(sql)
        return self

    async def fetch(self) -> list:
        self._step("statement")
        return []

    def get_statusmsg(self) -> str:
        return "UPDATE 1"

    async def fetchval(self, sql: str, *args) -> int:
        self.rows.append(args[4])
        self.audited = args
        return len(self.rows)

    async def close(self) -> None:
        pass


async def _approved_write(monkeypatch, pool: _TroubledPool):
    monkeypatch.setenv("ENABLE_WRITES", "true")
    monkeypatch.setattr(database.db, "_write_pool", pool)
    async with answering("accept", {"confirm": True}) as c:
        return await c.call_tool(
            "write_database", {"sql": "UPDATE users SET active = false WHERE id = 3"}
        )


async def test_the_approved_text_is_what_runs_and_what_is_recorded(monkeypatch):
    """The model's text differs from the text in the question, and only the
    text in the question may go further."""
    monkeypatch.setenv("ENABLE_WRITES", "true")
    pool = _TroubledPool()
    monkeypatch.setattr(database.db, "_write_pool", pool)
    seen: list[str] = []
    async with answering("accept", {"confirm": True}, seen=seen) as c:
        result = await c.call_tool(
            "write_database", {"sql": "update users set active=false where id = 3 -- hi"}
        )
    approved = "UPDATE users SET active = FALSE WHERE id = 3"
    assert f"| {approved}\n" in seen[0]
    assert pool.statements == [approved]
    assert pool.audited[:5] == ("UPDATE", "users", approved, 1, True)
    assert result.structured_content["affected_rows"] == 1


def _fatal(message: str) -> asyncpg.PostgresError:
    """An error after which PostgreSQL closes the connection."""
    error = asyncpg.PostgresError(message)
    error.severity_en = "FATAL"
    return error


@pytest.mark.parametrize(
    "error",
    [
        asyncio.TimeoutError(),
        ConnectionResetError("connection reset by peer"),
        asyncpg.ConnectionDoesNotExistError("connection was closed in the middle of operation"),
        asyncpg.InterfaceError("connection is closed"),
        asyncpg.InternalClientError("unexpected state"),
        asyncpg.AdminShutdownError("terminating connection due to administrator command"),
        asyncpg.StatementCompletionUnknownError("statement completion unknown"),
        _fatal("terminating connection due to transaction timeout"),
    ],
    ids=lambda e: type(e).__name__,
)
async def test_a_commit_without_a_clear_answer_is_unknown(monkeypatch, error):
    """The change may be saved. "Rolled back" would invite a second one."""
    pool = _TroubledPool(commit=error)
    result = await _approved_write(monkeypatch, pool)
    data = result.structured_content
    assert data["status"] == "unknown"
    assert result.is_error is True
    assert "Rolled back" not in data["detail"]
    assert type(error).__name__ in data["detail"]
    assert "entry 1" in data["detail"] and data["audit_id"] == 1
    assert "wait and look again" in data["detail"]
    assert pool.rows == [True]  # no "failed" row beside one that may have committed


@pytest.mark.parametrize(
    "error",
    [
        asyncpg.ForeignKeyViolationError("violates foreign key constraint"),
        asyncpg.QueryCanceledError("canceling statement due to statement timeout"),
    ],
    ids=lambda e: type(e).__name__,
)
async def test_an_error_that_postgres_reports_at_commit_is_a_rollback(monkeypatch, error):
    """A deferred constraint is checked at COMMIT, and its error is an answer."""
    pool = _TroubledPool(commit=error)
    result = await _approved_write(monkeypatch, pool)
    data = result.structured_content
    assert data["status"] == "failed"
    assert data["detail"] == f"Rolled back. PostgreSQL said: {error}"
    assert pool.rows == [True, False]


@pytest.mark.parametrize(
    "errors",
    [
        {"statement": asyncio.TimeoutError()},
        {"statement": asyncpg.InterfaceError("connection is closed")},
        {
            "statement": _fatal("terminating connection"),
            "rollback": asyncpg.InterfaceError("cannot call Transaction.__aexit__()"),
        },
    ],
    ids=["timeout", "closed", "killed"],
)
async def test_trouble_before_commit_says_that_nothing_was_saved(monkeypatch, errors):
    """COMMIT was never sent, so the outcome is certain. The message names the
    first error, and not the one that the dead connection raised after it."""
    pool = _TroubledPool(**errors)
    result = await _approved_write(monkeypatch, pool)
    data = result.structured_content
    first = errors["statement"]
    assert data["status"] == "failed"
    assert data["detail"].startswith("Nothing was saved, because the error came before COMMIT")
    assert type(first).__name__ in data["detail"] and str(first) in data["detail"]
    assert pool.rows == [False]


async def test_a_failed_rollback_does_not_hide_the_refusal(monkeypatch):
    """PostgreSQL refused the statement, and that undoes the transaction even if
    the connection is gone before the ROLLBACK."""
    pool = _TroubledPool(
        statement=asyncpg.InsufficientPrivilegeError("permission denied"),
        rollback=asyncpg.ConnectionDoesNotExistError("connection was closed"),
    )
    result = await _approved_write(monkeypatch, pool)
    data = result.structured_content
    assert data["status"] == "failed"
    assert data["detail"] == "Rolled back. PostgreSQL said: permission denied"


async def test_a_full_pool_is_a_failure_with_nothing_sent(monkeypatch):
    monkeypatch.setattr(database, "WRITE_TIMEOUT_SECONDS", 0.05)
    pool = _TroubledPool(full=True)
    result = await asyncio.wait_for(_approved_write(monkeypatch, pool), 10)
    data = result.structured_content
    assert data["status"] == "failed"
    assert data["detail"].startswith("Nothing was saved")
    assert pool.statements == [] and pool.rows == [False]


@pytest.mark.parametrize("kind", ["read", "write"])
async def test_no_caller_waits_for_a_connection_without_a_limit(monkeypatch, kind):
    monkeypatch.setattr(database, f"{kind.upper()}_TIMEOUT_SECONDS", 0.05)
    pool = _TroubledPool(full=True)
    pool.started = True
    monkeypatch.setattr(database.db, f"_{kind}_pool", pool)

    async def borrow():
        async with getattr(database.db, f"{kind}_connection")():
            pass

    # asyncio.wait tells the pool's own limit from the limit of this test.
    task = asyncio.create_task(borrow())
    done, _ = await asyncio.wait({task}, timeout=5)
    task.cancel()
    assert done, "still waiting for a connection"
    assert isinstance(task.exception(), asyncio.TimeoutError)


async def test_a_silent_server_at_commit_still_gets_an_answer(monkeypatch):
    """The pool waits for the abandoned COMMIT before it takes the connection
    back. That wait has to end, or `unknown` never reaches the caller."""
    monkeypatch.setattr(database, "WRITE_TIMEOUT_SECONDS", 0.05)
    pool = _TroubledPool(silent=True, commit=asyncio.TimeoutError())
    result = await asyncio.wait_for(_approved_write(monkeypatch, pool), 10)
    assert result.structured_content["status"] == "unknown"


async def test_trouble_after_a_commit_does_not_hide_the_commit(monkeypatch):
    """asyncpg resets a connection when it goes back to the pool, and that can
    fail with an error of PostgreSQL's own."""
    pool = _TroubledPool(release=asyncpg.QueryCanceledError("canceling statement"))
    result = await _approved_write(monkeypatch, pool)
    assert result.structured_content["status"] == "committed"
    assert result.is_error is not True


async def test_trouble_after_a_lost_commit_does_not_turn_it_into_a_rollback(monkeypatch):
    pool = _TroubledPool(
        commit=asyncio.TimeoutError(),
        release=asyncpg.QueryCanceledError("canceling statement"),
    )
    result = await _approved_write(monkeypatch, pool)
    assert result.structured_content["status"] == "unknown"


async def test_a_call_cancelled_at_commit_leaves_a_line_in_the_log(monkeypatch, caplog):
    """Nobody receives a result any more. The cancellation is passed on."""
    monkeypatch.setenv("ENABLE_WRITES", "true")
    pool = _TroubledPool(commit=asyncio.CancelledError())
    monkeypatch.setattr(database.db, "_write_pool", pool)
    approval = writes.AcceptedElicitation(data=writes.WriteApproval(confirm=True))
    with pytest.raises(asyncio.CancelledError):
        await writes.write_database("UPDATE users SET active = false WHERE id = 3", approval)
    assert "outcome unknown; audit entry 1" in caplog.text


# ---------------------------------------------------------------------------
# Resources without a database
# ---------------------------------------------------------------------------

@pytest.mark.skipif(
    bool(os.getenv("DATABASE_URL")), reason="asserts the unconfigured message"
)
async def test_resources_explain_themselves_when_there_is_no_pool():
    async with Client(mcp) as c:
        text = (await c.read_resource("postgres://schema")).contents[0].text
        assert "DATABASE_URL is not set" in text


def test_a_hostile_name_stays_inside_its_own_cell():
    """A quoted name may hold a line break, and a line break ends a table row."""
    name = "id` | int |\r\n| `is_admin\u2028\x1b[2J"
    row = {
        "table_name": "users", "column_name": name, "data_type": "integer",
        "is_nullable": "NO", "is_primary_key": False,
    }
    text = schema.render_schema_markdown([row])
    rows = [line for line in text.splitlines() if line.startswith("| `")]
    assert len(rows) == 1
    assert len(re.findall(r"(?<!\\)\|", rows[0])) == 5  # four cells, five borders
    assert "\x1b" not in text


def test_a_recorded_statement_stays_inside_its_own_row():
    """A carriage return ends a Markdown line as well as a newline does."""
    row = {
        "id": 1, "occurred_at": datetime.datetime(2026, 1, 1), "operation": "UPDATE",
        "target_table": "users", "affected_rows": None, "success": False,
        "sql_text": "UPDATE users SET full_name = 'a\r| b |\r\n| c' WHERE id = 1",
        "error_message": "no\r- id 2: forged",
    }
    lines = audit.render_audit_markdown([row]).splitlines()
    updates = [line for line in lines if "UPDATE" in line]
    assert len(updates) == 1
    assert len(re.findall(r"(?<!\\)\|", updates[0])) == 7  # six cells, seven borders
    assert not any(line.startswith(("| b", "| c", "- id 2")) for line in lines)


def _breaks_out(line: str, text: str) -> bool:
    """Whether `text` stands outside the inline code of a Markdown line."""
    return text in re.sub(r"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)", "", line)


@pytest.mark.parametrize("ticks", ["`", "``", "`` ` "])
def test_a_backtick_does_not_end_the_inline_code(ticks):
    """Behind it, an image link would be loaded by whoever renders the page."""
    image = "![x](https://attacker.example/x.png)"
    hostile = f"a{ticks} {image}"
    audit_row = {
        "id": 1, "occurred_at": datetime.datetime(2026, 1, 1), "operation": "UPDATE",
        "target_table": hostile, "affected_rows": None, "success": False,
        "sql_text": hostile, "error_message": hostile,
    }
    column = {
        "table_name": hostile, "column_name": hostile, "data_type": "integer",
        "is_nullable": "NO", "is_primary_key": False,
    }
    key = dict.fromkeys(("from_table", "from_column", "to_table", "to_column"), hostile)
    for page, count in (
        (audit.render_audit_markdown([audit_row]), 3),
        (schema.render_schema_markdown([column]), 2),
        (schema.render_foreign_keys_markdown([key]), 4),
    ):
        assert page.count(image) == count
        assert not any(_breaks_out(line, image) for line in page.splitlines())


def test_a_value_cannot_imitate_the_end_of_the_question():
    fake = "It runs inside a single transaction and is recorded in the audit log."
    sql = f"UPDATE users SET full_name = 'a\n\n{fake}\r\u2028{fake}\x1b[2J' WHERE id = 3"
    question = writes._confirmation_question(writes.validate_write_statement(sql))
    first, *statement, last = [line for line in question.split("\n") if line]
    assert first == "Commit this UPDATE against users?"
    assert last == fake
    assert all(line.startswith("| ") for line in statement)
    assert question.isprintable() or not re.search(r"[^\n -~]", question)


def test_characters_that_do_not_print_are_named_in_the_question():
    """A zero-width space and a no-break space must not look the same."""
    questions = [
        writes._confirmation_question(
            writes.validate_write_statement(f"DELETE FROM users WHERE email = 'a{c}'")
        )
        for c in ("\u200b", "\u00a0", "\u2028")
    ]
    assert [q.split("'")[1] for q in questions] == [r"a\u200b", r"a\xa0", r"a\u2028"]


def test_the_relationships_query_asks_whether_both_tables_are_readable():
    """This checks the text of the query. Only a database can check its answer."""
    for column in ("con.conrelid", "con.confrelid"):
        assert f"has_table_privilege({column}, 'SELECT')" in schema._FOREIGN_KEYS_SQL


# ---------------------------------------------------------------------------
# Everything below here needs a live PostgreSQL
# ---------------------------------------------------------------------------

@needs_database
async def test_the_schema_resource_lists_the_seeded_tables():
    async with Client(mcp) as c:
        text = (await c.read_resource("postgres://schema")).contents[0].text
        assert "# Database schema" in text
        for table in ("users", "orders", "products"):
            assert f"## `{table}`" in text


@needs_database
async def test_the_schema_resource_marks_primary_keys():
    async with Client(mcp) as c:
        text = (await c.read_resource("postgres://schema/users")).contents[0].text
        pk_lines = [line for line in text.splitlines() if line.endswith("| PK |")]
        assert len(pk_lines) == 1
        assert "`id`" in pk_lines[0]


@needs_database
async def test_an_unknown_table_template_is_rejected():
    async with Client(mcp) as c:
        with pytest.raises(Exception) as excinfo:
            await c.read_resource("postgres://schema/no_such_table")
        assert "no table named" in str(excinfo.value)


@needs_database
async def test_the_relationships_resource_finds_the_foreign_keys():
    async with Client(mcp) as c:
        text = (await c.read_resource("postgres://relationships")).contents[0].text
        assert "`orders`" in text
        assert "`users`" in text


@needs_database
async def test_a_valid_query_returns_structured_rows():
    async with Client(mcp) as c:
        result = await c.call_tool(
            "query_database", {"sql": "SELECT email, country FROM users LIMIT 3"}
        )
        data = result.structured_content
        assert data["ok"] is True
        assert data["row_count"] == 3
        assert data["columns"] == ["email", "country"]
        assert all(set(row) == {"email", "country"} for row in data["rows"])


@needs_database
async def test_an_oversized_limit_is_clamped_and_the_caller_is_told():
    async with Client(mcp) as c:
        result = await c.call_tool(
            "query_database", {"sql": "SELECT id FROM users LIMIT 999999"}
        )
        data = result.structured_content
        assert data["ok"] is True
        assert f"LIMIT {MAX_ROWS}" in data["executed_sql"]
        assert str(MAX_ROWS) in data["notice"]


@needs_database
async def test_non_json_column_types_survive_the_trip():
    """NUMERIC becomes a string rather than a float, because a float would
    quietly lose precision on a money column."""
    async with Client(mcp) as c:
        result = await c.call_tool(
            "query_database", {"sql": "SELECT total, placed_at FROM orders LIMIT 1"}
        )
        row = result.structured_content["rows"][0]
        assert isinstance(row["total"], str)
        assert isinstance(row["placed_at"], str)


@needs_database
async def test_sample_table_uses_the_catalog_as_its_allowlist():
    async with Client(mcp) as c:
        result = await c.call_tool("sample_table", {"table": "products", "limit": 4})
        data = result.structured_content
        assert data["ok"] is True
        assert data["row_count"] == 4
        assert data["executed_sql"] == 'SELECT * FROM "public"."products" LIMIT 4'


@needs_database
@pytest.mark.parametrize(
    "table",
    [
        "no_such_table",
        'users"; DROP TABLE users; --',
        "users WHERE 1=1",
    ],
)
async def test_sample_table_rejects_anything_not_in_the_catalog(table):
    """The injection test. None of these name a real table, so the catalogue
    lookup finds nothing and no SQL is ever built from them."""
    async with Client(mcp) as c:
        result = await c.call_tool("sample_table", {"table": table, "limit": 1})
        data = result.structured_content
        assert data["ok"] is False
        assert "no table named" in data["error"]
        assert data["executed_sql"] == ""


@needs_database
async def test_the_read_only_setting_refuses_a_write_that_the_grants_allow():
    """The setting on its own. Every role may execute `lo_create`, and it
    touches no table, so no grant stands in its way."""
    async with Client(mcp), database.db.read_connection() as conn:
        transaction = conn.transaction()
        await transaction.start()
        try:
            with pytest.raises(asyncpg.ReadOnlySQLTransactionError):
                await conn.fetchval("SELECT lo_create(0)")
        finally:
            await transaction.rollback()


@needs_database
async def test_the_grant_refuses_a_write_when_the_setting_is_off():
    """The grant on its own. The session switches the setting off first, which
    it is allowed to do, so only the missing privilege can refuse."""
    async with Client(mcp), database.db.read_connection() as conn:
        await conn.execute("SET default_transaction_read_only = off")
        transaction = conn.transaction()
        await transaction.start()
        try:
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                await conn.execute("DELETE FROM orders WHERE id = 1")
        finally:
            await transaction.rollback()
