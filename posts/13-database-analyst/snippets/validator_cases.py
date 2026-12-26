"""Post 13, Sections 6 to 8: what the SQL validator allows, refuses, rewrites, and cannot see.

The script calls the project's validator directly, with no server, no client, and no
database.

The first part sends it the statements of Section 6 and prints the verdict on each. For
an allowed statement, compare what went in with what would run: the validator writes the
statement again from the parsed tree.

The second part shows what sqlglot 30.13.0 returns for four statements that it cannot
model. Look at the names that the blocklist sees in the first one. The statement would
call pg_sleep, and that name is not among them, because it is inside a string.

The last statement calls a function that somebody might define tomorrow. No list can
know its name, so the validator lets it through.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # leave no cache files behind in the project
ROOT = Path(__file__).resolve().parents[3]
PROJECT = ROOT / "posts" / "13-database-analyst" / "snippets" / "project" / "postgres-analyst"

import logging  # noqa: E402
import textwrap  # noqa: E402

import sqlglot  # noqa: E402

# Keep a .env on this machine from pointing the project at a real database.
os.environ.update(DATABASE_URL="", DATABASE_WRITE_URL="", ENABLE_WRITES="false")
sys.path.insert(0, str(PROJECT / "src"))

from pg_analyst import security  # noqa: E402
from pg_analyst.security import SecurityError, validate_read_query  # noqa: E402


class Collect(logging.Handler):
    """Keep what sqlglot logs, so it can be printed beside the tree it describes."""

    def __init__(self) -> None:
        super().__init__()
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage())


def wrap(text: str, indent: str = "  ", first: str | None = None) -> str:
    return textwrap.fill(text, width=88, initial_indent=first or indent, subsequent_indent=indent)


def verdict(sql: str) -> None:
    """Print a statement, and then either the refusal or the statement that would run."""
    print(repr(sql))
    try:
        plan = validate_read_query(sql)
    except SecurityError as exc:
        print(wrap(str(exc), indent="     ", first="  -> "))
        return
    print(f"  -> allowed, runs as {plan.sql!r}  limit={plan.limit} clamped={plan.limit_was_clamped}")


def walk_types(tree) -> list[str]:
    """The kinds of node in the tree. This is all that the checks have to go by."""
    return sorted({type(node).__name__ for node in tree.walk()})


def main() -> None:
    print(f"sqlglot {sqlglot.__version__}; {len(security.DANGEROUS_FUNCTIONS)} blocked functions; "
          f"{len(security._MUTATIONS)} mutation node types")

    print("\n== section 6: a string literal is not a call ==")
    literal = "SELECT * FROM users WHERE full_name = 'pg_sleep' LIMIT 1"
    plan = validate_read_query(literal)
    print(f"in : {literal!r}")
    print(f"out: {plan.sql!r}")
    print(f"regenerated statement identical to the input: {plan.sql == literal}")

    print("\n== section 6: a mutation inside a common table expression ==")
    cte = "WITH doomed AS (DELETE FROM users RETURNING *) SELECT * FROM doomed LIMIT 1"
    tree = sqlglot.parse_one(cte, dialect="postgres")
    print(f"root type  = {type(tree).__name__}")
    print(f"walk types = {walk_types(tree)}")
    verdict(cte)

    print("\n== section 6: refusals ==")
    for sql in (
        "SELECT 1 LIMIT 1; DROP TABLE users;",
        "SELECT * FROM users",
        "SELECT pg_sleep(30) LIMIT 1",
        "SELECT * INTO evil FROM users LIMIT 1",
        "SELECT * FROM users LIMIT 1 FOR UPDATE",
    ):
        verdict(sql)

    print("\n== section 6: LIMIT, clamped, exempt, and not exempt ==")
    for sql in (
        "SELECT * FROM users LIMIT 100000",
        "SELECT count(*) FROM users",
        "SELECT country, count(*) FROM users GROUP BY country",
        # One row, and the whole column in it. The rule counts rows and does not measure data.
        "SELECT string_agg(email, ',') FROM users",
    ):
        verdict(sql)

    print("\n== section 6: what runs is regenerated from the tree ==")
    verdict("SELECT   1 /* ; DROP TABLE users */ LIMIT 1  ")
    # sqlglot 30.13.0 writes some statements back wrongly. The validator turns most of this
    # off, parses its own text again, and refuses what is still different.
    for sql in ("SELECT INTERVAL '1'' , refresh_totals() --' LIMIT 1",
                "SELECT data -> key FROM events LIMIT 1"):
        written = sqlglot.parse_one(sql, dialect="postgres").sql(dialect="postgres")
        verdict(sql)
        print(f"     sqlglot alone would write: {written}")
    # PostgreSQL has no type `string`, but a database may define one. sqlglot reads it as
    # TEXT both times, so the second parse finds nothing.
    verdict("SELECT full_name::string FROM users LIMIT 1")

    print("\n== section 7: syntax sqlglot cannot model ==")
    collect = Collect()
    logging.getLogger("sqlglot").addHandler(collect)
    for sql in (
        "DO $$ BEGIN PERFORM pg_sleep(30); END $$",
        "EXPLAIN ANALYZE DELETE FROM users",
        "VACUUM FULL users",
        "CALL do_it()",
    ):
        collect.messages.clear()
        tree = sqlglot.parse_one(sql, dialect="postgres")
        print(repr(sql))
        for message in collect.messages:
            print(f"    sqlglot logged    : {message}")
        print(f"    type(tree)        = {type(tree).__name__}")
        print(f"    walk types        = {walk_types(tree)}")
        print(f"    names to check    = {sorted(security.names_outside_strings(tree))}")
        # Both checks would raise an error if they found something. They find nothing.
        security.check_dangerous_functions(tree)
        security.reject_nested_mutations(tree)
        print("    the blocklist and nested-mutation checks raise nothing")
        print(f"    a read root?      = {isinstance(tree, security._READ_ROOTS)}")
        try:
            security.enforce_limit(tree)
            print("    enforce_limit()   : passes")
        except SecurityError as exc:
            print(f"    enforce_limit()   : refuses, {exc}")
    logging.getLogger("sqlglot").removeHandler(collect)

    print("\nand the validator, on the same four:")
    refusals = set()
    for sql in ("DO $$ BEGIN PERFORM pg_sleep(30); END $$", "EXPLAIN ANALYZE DELETE FROM users",
                "VACUUM FULL users", "CALL do_it()"):
        try:
            validate_read_query(sql)
        except SecurityError as exc:
            refusals.add(str(exc))
    print(f"  {len(refusals)} distinct refusal for all four:")
    for message in sorted(refusals):
        print(wrap(message, indent="  "))

    print("\n== section 8: a function that no list can know ==")
    verdict("SELECT refresh_totals() LIMIT 1")


if __name__ == "__main__":
    # sqlglot's warnings also reach the project's stderr handler; keep stdout to the transcript.
    main()
