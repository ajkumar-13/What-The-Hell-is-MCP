"""The write path: one tool, four gates, one transaction.

Post 14. A write is categorically different from a read, and the difference is
not that it is riskier: it is that it is irreversible by a system that has no
memory of what the previous value was. So the write path adds four things the
read path does not have.

1. **A deployment switch.** `ENABLE_WRITES` is off by default. A server that
   was never meant to write cannot be talked into it.
2. **A separate role.** Writes go through `DATABASE_WRITE_URL`, a second login
   with its own grants. The read path physically cannot reach it.
3. **A human.** The statement is shown to the user and executed only if they
   say yes, through `Resolve` + `Elicit`. The approval parameter is invisible
   to the model, so the model cannot approve its own write.
4. **A transaction with the audit row inside it.** The change and the record of
   the change commit together or not at all.

## Why the confirmation question must be deterministic

The 2026-07-28 revision has no back channel: the server cannot call the client
and wait. It returns "I need this first", the client answers, and the client
calls the same tool again. The SDK matches a recorded answer against a SHA-256
digest of the exact rendered question, so a question that is not a pure
function of the tool's arguments never matches its own answer and the call
loops until `input_required_max_rounds` gives up.

`_confirmation_question()` below derives every character from the validated
plan, which derives from `sql`. No timestamps, no row counts, no live lookups.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Annotated

import asyncpg
from mcp.server.mcpserver import (
    AcceptedElicitation,
    CancelledElicitation,
    DeclinedElicitation,
    Elicit,
    ElicitationResult,
    Resolve,
)
from mcp_types import CallToolResult, ToolAnnotations
from pydantic import BaseModel, Field

from .app import log as server_log
from .app import mcp, tool_error
from .audit import record_operation
from .database import DatabaseNotConfigured, db, writes_enabled
from .markdown import one_line
from .security import SecurityError, WritePlan, validate_write_statement

log = logging.getLogger("postgres-analyst.writes")


class WriteApproval(BaseModel):
    """What the human is asked before a statement is committed."""

    confirm: bool = Field(
        description="Confirm that this statement should be committed.",
    )
    reason: str = Field(
        default="",
        description="Optional note recorded alongside the change in the audit log.",
    )


@dataclass
class WriteResult:
    """The outcome of a write attempt.

    `status` is one of:

    - `disabled`:  ENABLE_WRITES is not true on this server.
    - `rejected`:  the validator refused the statement. Nothing ran.
    - `dry_run`:   the statement is valid; nothing ran, nobody was asked.
    - `declined`:  a human was asked and said no, or dismissed the prompt.
    - `committed`: it ran, and it is in the audit log.
    - `failed`:    nothing was saved. Either there is no write pool, so nobody
                   was asked; or the attempt went wrong, and `audit_id` names
                   its row in the audit log, or is 0 if that row could not be
                   written.
    - `unknown`:   something went wrong at COMMIT, so the change may have been
                   saved or not. `audit_id` names a row that exists only if it
                   was saved.

    `disabled`, `rejected`, `failed`, and `unknown` come back with
    `isError: true`. `affected_rows` counts only what is known to be saved, so
    it is 0 for every status except `committed`.
    """

    status: str
    operation: str
    table: str
    executed_sql: str
    affected_rows: int
    audit_id: int
    detail: str


def _outcome(
    plan: WritePlan | None,
    status: str,
    detail: str,
    *,
    affected: int = 0,
    audit_id: int = 0,
) -> WriteResult:
    """Build a `WriteResult`, filling the plan fields in when there is a plan."""
    return WriteResult(
        status=status,
        operation=plan.operation if plan else "",
        table=plan.table if plan else "",
        executed_sql=plan.sql if plan else "",
        affected_rows=affected,
        audit_id=audit_id,
        detail=detail,
    )


def _confirmation_question(plan: WritePlan) -> str:
    """Render the confirmation prompt. Pure function of the plan."""
    # A bar before every line: a line break in a value cannot fake the end.
    statement = "\n".join(f"| {one_line(line)}" for line in plan.sql.split("\n"))
    return (
        f"Commit this {plan.operation} against {one_line(plan.table)}?\n\n"
        f"{statement}\n\n"
        "It runs inside a single transaction and is recorded in the audit log."
    )


def _confirm_write(
    sql: str, dry_run: bool
) -> Elicit[WriteApproval] | ElicitationResult[WriteApproval]:
    """Decide what, if anything, to ask the human.

    A resolver may take any of the tool's arguments by name, and the SDK fills
    in defaults the caller omitted, so `dry_run` is always a real bool here.

    Four conditions send back a stand-in `DeclinedElicitation` instead of an
    `Elicit`, and no question is put to the user at all:

    - writes are switched off, so there is nothing to approve;
    - this is a dry run, so nothing will be executed;
    - there is no write pool, so an approved write could not run;
    - the statement is going to be refused anyway, and asking a human to
      approve something the server has already decided to reject teaches them
      to click through prompts without reading them.

    The tool body handles each of those cases before it ever looks at the
    approval, so the stand-in is never mistaken for a real accept.
    """
    if not writes_enabled() or dry_run or not db.writes_configured:
        return DeclinedElicitation()

    try:
        plan = validate_write_statement(sql)
    except SecurityError:
        return DeclinedElicitation()

    return Elicit(_confirmation_question(plan), WriteApproval)


def affected_rows(command_tag: str) -> int:
    """Rows touched, from PostgreSQL's command tag.

    The tags are `INSERT 0 3`, `UPDATE 5`, and `DELETE 2`: the count is always
    the last field.
    """
    parts = (command_tag or "").split()
    if not parts:
        return 0
    try:
        return int(parts[-1])
    except ValueError:
        return 0


# What can go wrong between PostgreSQL and this process. `TimeoutError` is an
# `OSError` only from Python 3.11 on, so it is named as well.
_DATABASE_ERRORS = (
    asyncpg.PostgresError,
    asyncpg.InterfaceError,
    DatabaseNotConfigured,
    asyncio.TimeoutError,
    OSError,
)


def _in_words(error: Exception) -> str:
    """An error as text. A `TimeoutError` carries no message of its own."""
    return f"{type(error).__name__}: {error}" if str(error) else type(error).__name__


def _reported_by_postgres(error: Exception) -> bool:
    """Whether PostgreSQL itself refused, which always undoes the transaction.

    asyncpg uses the same base class for a lost connection (SQLSTATE class 08),
    a server that is shutting down (57P..), and a statement whose completion is
    unknown (40003). Neither those nor a FATAL error say how a COMMIT ended.
    """
    if not isinstance(error, asyncpg.PostgresError):
        return False
    if getattr(error, "severity_en", None) in ("FATAL", "PANIC"):
        return False
    return not (error.sqlstate or "").startswith(("08", "57P", "40003"))


async def _record_failure(plan: WritePlan, note: str, error: Exception) -> int:
    """Write the failure row on a fresh write-pool connection.

    This runs after the transaction is already over, which is exactly
    why it cannot reuse that connection: any audit row written inside the
    transaction went away with it. A fresh connection from the **write** pool
    is the only thing that works. With the read-only pool, this insert would
    fail too, and no failure would ever be recorded.

    It swallows its own errors on purpose. Losing the audit row is bad; losing
    the caller's original error message behind a second exception is worse.
    """
    try:
        return await record_operation(
            operation=plan.operation,
            target_table=plan.table,
            sql_text=plan.sql,
            success=False,
            error_message=str(error) or type(error).__name__,
            note=note,
        )
    except Exception as exc:  # noqa: BLE001 - deliberate, see docstring
        log.error("could not record the failed write in the audit log: %s", exc)
        return 0


@mcp.tool(
    title="Write to the database",
    annotations=ToolAnnotations(
        title="Write to the database",
        read_only_hint=False,
        destructive_hint=True,
        idempotent_hint=False,
        open_world_hint=False,
    ),
)
async def write_database(
    sql: str,
    approval: Annotated[ElicitationResult[WriteApproval], Resolve(_confirm_write)],
    dry_run: bool = False,
) -> Annotated[CallToolResult, WriteResult]:
    """Run one INSERT, UPDATE, or DELETE, after a human confirms it.

    UPDATE and DELETE must carry a WHERE clause. Schema changes, TRUNCATE,
    COPY, GRANT, and MERGE are refused outright. The statement runs inside a
    transaction, and the audit row is written inside that same transaction.

    Call this with `dry_run=True` first. A dry run validates the statement,
    shows exactly what would run, touches no data, and asks nobody anything.

    If the status is `unknown`, the change may have been saved or not. Do not
    send it again before you have looked: `detail` says where.

    Args:
        sql: One INSERT, UPDATE, or DELETE statement.
        dry_run: Validate and report without executing. Defaults to False.
    """
    # `approval` never appears in the published input schema: the SDK strips
    # every Resolve-backed parameter. That is what stops the model supplying
    # its own approval and making this whole function decorative.

    # Refusals and errors (disabled, rejected, failed, unknown) go back through
    # `tool_error`, so they carry `isError: true`. A dry run, a commit, and a
    # human saying no are not failures of the tool and come back as ordinary
    # results.

    # -- gate 1: is this deployment allowed to write at all? ---------------
    if not writes_enabled():
        return tool_error(
            _outcome(
                None,
                "disabled",
                "Writes are switched off on this server. Set ENABLE_WRITES=true "
                "and provide DATABASE_WRITE_URL to enable them.",
            )
        )

    # -- the validator: does the statement have an allowed shape? ----------
    try:
        plan = validate_write_statement(sql)
    except SecurityError as exc:
        log.info("write refused: %s", exc)
        return tool_error(
            _outcome(None, "rejected", f"Refused by the SQL validator: {exc}")
        )

    # -- dry run: report and stop, before anybody is asked anything --------
    if dry_run:
        return _outcome(
            plan,
            "dry_run",
            "Valid. Nothing was executed and nobody was asked to confirm. "
            "Call again with dry_run=False to run it for real.",
        )

    # -- gate 2: is there a write pool, opened with the separate role? -----
    # Checked before the approval, like the resolver, so nobody was asked and
    # the stand-in is never read.
    if not db.writes_configured:
        return tool_error(
            _outcome(
                plan,
                "failed",
                "DATABASE_WRITE_URL is not set, so this server has no write pool. "
                "Nothing was executed and nobody was asked to confirm.",
            )
        )

    # -- gate 3: did a human say yes? --------------------------------------
    if isinstance(approval, DeclinedElicitation):
        return _outcome(plan, "declined", "The user declined to confirm this write.")
    if isinstance(approval, CancelledElicitation):
        return _outcome(plan, "declined", "The confirmation prompt was dismissed.")

    assert isinstance(approval, AcceptedElicitation)
    if not approval.data.confirm:
        return _outcome(plan, "declined", "The user answered no to the confirmation.")

    note = approval.data.reason.strip()

    # -- gate 4: one transaction, with the audit row inside it -------------
    committing = False
    try:
        async with db.write_transaction() as conn:
            # PostgreSQL prepares only one command. A bare execute() would run several.
            statement = await conn.prepare(plan.sql)
            await statement.fetch()
            touched = affected_rows(statement.get_statusmsg())
            audit_id = await record_operation(
                operation=plan.operation,
                target_table=plan.table,
                sql_text=plan.sql,
                affected_rows=touched,
                success=True,
                note=note,
                conn=conn,
            )
            committing = True
        # Leaving the block sent COMMIT, for both statements together. Had the
        # audit insert raised, the write above it would have rolled back with
        # it, which is the behaviour you want: no unlogged change.
    except asyncio.CancelledError:
        # Nobody is waiting for a result any more, so the log is all that is left.
        if committing:
            server_log.error(
                "cancelled at COMMIT, outcome unknown; audit entry %s exists only "
                "if the change was saved", audit_id
            )
        raise
    except Exception as exc:  # noqa: BLE001 - sorted out below, or raised again
        reported = _reported_by_postgres(exc)
        if committing and not reported:
            # No second audit row: a "failed" beside a success row that did
            # commit would make the trail contradict itself.
            server_log.error("outcome of COMMIT unknown: %s", _in_words(exc))
            return tool_error(
                _outcome(
                    plan,
                    "unknown",
                    f"Something went wrong at COMMIT ({_in_words(exc)}), so the "
                    "change may have been saved or not. Do not repeat it blindly. "
                    f"Look in the data, or in mcp_audit_log: entry {audit_id} with "
                    "this statement is there only if the change was saved. If it is "
                    "missing, wait and look again: PostgreSQL may still be busy.",
                    audit_id=audit_id,
                )
            )
        if not isinstance(exc, _DATABASE_ERRORS):
            raise
        audit_id = await _record_failure(plan, note, exc)
        server_log.warning("write failed, nothing was saved: %s", _in_words(exc))
        return tool_error(
            _outcome(
                plan,
                "failed",
                f"Rolled back. PostgreSQL said: {exc}"
                if reported
                else "Nothing was saved, because the error came before COMMIT was "
                f"sent: {_in_words(exc)}",
                audit_id=audit_id,
            )
        )

    server_log.info(
        "committed %s on %s, %d row(s), audit id %s",
        plan.operation,
        plan.table,
        touched,
        audit_id,
    )
    return _outcome(
        plan,
        "committed",
        f"Committed. {touched} row(s) changed, recorded in the audit log as "
        f"entry {audit_id}.",
        affected=touched,
        audit_id=audit_id,
    )
