"""The SQL validation layer, and an honest account of what it cannot do.

Posts 13 and 14. This module has no database dependency at all, which is why
`tests/test_security.py` runs with no PostgreSQL anywhere.

## How it works

Every statement is parsed with `sqlglot` in its PostgreSQL dialect, and the
checks below walk the resulting tree. That is a real difference from a
tokeniser or a regex, and it shows up immediately:

    SELECT * FROM users WHERE note = 'pg_sleep' LIMIT 1

A substring blocklist rejects that. The AST does not, because `pg_sleep` there
is a string literal, not a call. Conversely:

    WITH doomed AS (DELETE FROM users RETURNING *) SELECT * FROM doomed LIMIT 1

is a `Select` at the root and passes any "does it start with SELECT" test. The
AST walk finds the `Delete` node nested inside it and refuses.

The statement that eventually runs is regenerated from the tree rather than
taken from the string that arrived, with comments dropped on the way out. Two
things follow from that. Text that the parser skipped, such as a comment, does
not survive the round trip. And the statement in the confirmation prompt, the statement in
the audit row, and the statement PostgreSQL executes are one string.

Writing the statement again is a step that can go wrong, too. sqlglot is made
to translate between databases, and it also changes statements that need no
translation: `a = b IS NOT NULL` comes back as `NOT a = b IS NULL`, which asks
something else. `PlainPostgres` turns this off. And `render()` parses the new
text once more, and refuses it unless the tree is the one that was checked and
every string, quoted name, and operator is still there.

## What this layer still cannot catch

Read this part before you decide the parser is the security control. It is not.

- **It has no idea what is sensitive.** `SELECT * FROM users LIMIT 1000` is a
  perfectly valid, perfectly allowed query that returns a thousand rows of
  personal data. Column- and row-level policy is a database concern.
- **The `LIMIT` rule counts rows, not data.** `SELECT string_agg(email, ',') FROM
  users` returns one row with every address in it, and needs no `LIMIT`.
- **A blocklist is a blocklist.** `DANGEROUS_FUNCTIONS` names the functions
  that were dangerous when this was written. PostgreSQL ships new ones,
  extensions ship more, and anybody may define their own; the list does not
  update itself.
- **Names lie.** A table can be a view, and a view can sit on top of a
  `SECURITY DEFINER` function that does whatever it likes with the privileges
  of its owner. The parser sees an identifier.
- **`sqlglot` checks `sqlglot`.** The second parse finds text that `sqlglot`
  itself reads differently. Where `sqlglot` and PostgreSQL disagree about a
  statement, it finds nothing: if your database has a type named `string`,
  `x::string` still runs as `x::TEXT`. So the tools hand `executed_sql` back to the
  caller, and both paths send it in a way that PostgreSQL accepts only for a
  single command.
- **It assumes `standard_conforming_strings = on`,** PostgreSQL's default. With
  the setting off, a backslash also counts in an ordinary string.
- **Valid PostgreSQL gets refused.** Much of the syntax that `sqlglot` does not
  model comes back as an opaque `exp.Command` node, and this module refuses those,
  because a node it cannot see inside is a node it cannot check.
- **Cost is invisible.** A three-way self join with no useful index is a denial
  of service and looks exactly like a normal query in the tree.

The control that actually holds is the one in `sql/002-readonly-role.sql`: a
login role that has been granted only `SELECT` on the tables, with
`default_transaction_read_only`, a `statement_timeout`, and an
`idle_in_transaction_session_timeout`. When this module lets a write to
a table through, the grant still refuses it. The settings are defaults that a
session may change, and yet they are needed: a function that wraps `lo_create`
writes without a table, and only the read-only setting refuses it.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from itertools import pairwise

import sqlglot
from sqlglot import exp
from sqlglot.dialects.postgres import Postgres
from sqlglot.tokens import Token, TokenType


class SecurityError(Exception):
    """Raised when a statement is refused before it reaches the database."""


class TooManySteps(SecurityError):
    """The parser was stopped, so nothing is known about the statement."""


#: The most rows any single read may return. Also the ceiling this module
#: clamps an over-large LIMIT down to.
MAX_ROWS = 1000

#: Limits for the parser, because every other call waits while it works. An
#: ordinary statement needs about one step for each word or symbol. Steps give
#: the same answer on a slow machine and on a fast one, and seconds do not.
MAX_SQL_LENGTH = 5000
MAX_PARSE_STEPS = 20_000

ENDS_OF_GROUP_BY = {
    TokenType.WINDOW,
    TokenType.LIMIT,
    TokenType.OFFSET,
    TokenType.FETCH,
    TokenType.UNION,
    TokenType.INTERSECT,
    TokenType.EXCEPT,
}
INTERVAL_UNITS = {"YEAR", "MONTH", "DAY", "HOUR", "MINUTE", "SECOND", "TO"}

#: Functions refused on both the read and the write path. Every one of these
#: does something a SQL analyst has no business doing. The names come from
#: PostgreSQL 17 and three of its optional extensions, and the list is not
#: complete. Server control such as `pg_switch_wal` is missing, because
#: PostgreSQL closes it to ordinary roles, and so is any function that somebody
#: defines tomorrow. `nextval` is left out, because an INSERT may need it.
DANGEROUS_FUNCTIONS = frozenset(
    """
    pg_sleep pg_sleep_for pg_sleep_until

    pg_terminate_backend pg_cancel_backend pg_notify pg_reload_conf
    set_config setval pg_logical_emit_message

    pg_advisory_lock pg_advisory_lock_shared
    pg_advisory_xact_lock pg_advisory_xact_lock_shared
    pg_try_advisory_lock pg_try_advisory_lock_shared
    pg_try_advisory_xact_lock pg_try_advisory_xact_lock_shared
    pg_advisory_unlock pg_advisory_unlock_shared pg_advisory_unlock_all

    pg_read_file pg_read_binary_file pg_stat_file
    pg_ls_dir pg_ls_logdir pg_ls_waldir pg_ls_tmpdir pg_ls_archive_statusdir
    pg_ls_logicalmapdir pg_ls_logicalsnapdir pg_ls_replslotdir

    lo_creat lo_create lo_from_bytea lo_open lo_close loread lowrite
    lo_lseek lo_lseek64 lo_tell lo_tell64 lo_truncate lo_truncate64
    lo_get lo_put lo_unlink lo_import lo_export

    query_to_xml query_to_xmlschema query_to_xml_and_xmlschema
    table_to_xml table_to_xmlschema table_to_xml_and_xmlschema
    schema_to_xml schema_to_xmlschema schema_to_xml_and_xmlschema
    database_to_xml database_to_xmlschema database_to_xml_and_xmlschema
    cursor_to_xml cursor_to_xmlschema

    ts_stat ts_rewrite

    dblink dblink_exec dblink_connect dblink_connect_u
    dblink_open dblink_send_query
    crosstab crosstab2 crosstab3 crosstab4 connectby xpath_table
    """.split()
)

#: PostgreSQL's own aggregates. Without GROUP BY, each turns all rows into one.
AGGREGATES = frozenset(
    """
    any_value array_agg avg bit_and bit_or bit_xor bool_and bool_or count every
    json_agg json_agg_strict json_object_agg jsonb_agg jsonb_agg_strict jsonb_object_agg
    max min range_agg range_intersect_agg string_agg sum xmlagg
    corr covar_pop covar_samp regr_avgx regr_avgy regr_count regr_intercept regr_r2
    regr_slope regr_sxx regr_sxy regr_syy
    stddev stddev_pop stddev_samp var_pop var_samp variance
    mode percentile_cont percentile_disc
    """.split()
)

# Root node types a read may have. `Union`, `Intersect`, and `Except` are the
# set operators; all four are `exp.Query` subclasses and all four carry a
# top-level LIMIT.
_READ_ROOTS = (exp.Select, exp.Union, exp.Intersect, exp.Except)

# Root node types a write may have, mapped to the word used in errors, in the
# confirmation prompt, and in the audit row.
_WRITE_ROOTS: dict[type[exp.Expression], str] = {
    exp.Insert: "INSERT",
    exp.Update: "UPDATE",
    exp.Delete: "DELETE",
}

# Any of these appearing anywhere below the root is a refusal. `exp.Command` is
# in the list because it is what sqlglot produces when it gives up on a
# fragment: an unparsed node is an unchecked node.
_MUTATIONS = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Merge,
    exp.Drop,
    exp.Create,
    exp.Alter,
    exp.TruncateTable,
    exp.Copy,
    exp.Grant,
    exp.Revoke,
    exp.Set,
    exp.Command,
)

_NODE_NAMES: dict[type[exp.Expression], str] = {
    exp.Select: "SELECT",
    exp.Union: "UNION",
    exp.Intersect: "INTERSECT",
    exp.Except: "EXCEPT",
    exp.Insert: "INSERT",
    exp.Update: "UPDATE",
    exp.Delete: "DELETE",
    exp.Merge: "MERGE",
    exp.Drop: "DROP",
    exp.Create: "CREATE",
    exp.Alter: "ALTER",
    exp.TruncateTable: "TRUNCATE",
    exp.Copy: "COPY",
    exp.Grant: "GRANT",
    exp.Revoke: "REVOKE",
    exp.Set: "SET",
}


CANNOT_WRITE = (
    "The parser cannot write this statement back without changing it. "
    "Simplify the part with unusual quotes, names, or operators."
)

_STRINGS = (
    TokenType.STRING,
    TokenType.NATIONAL_STRING,
    TokenType.BYTE_STRING,
    TokenType.HEREDOC_STRING,
    TokenType.UNICODE_STRING,
    TokenType.HEX_STRING,
    TokenType.BIT_STRING,
)


@dataclass(frozen=True)
class QueryPlan:
    """A read that passed every check.

    `sql` is regenerated from the tree, so it is what will actually run, and it
    is what gets shown to the caller. It is not necessarily byte-identical to
    what was submitted.
    """

    operation: str
    sql: str
    limit: int | None
    limit_was_clamped: bool


@dataclass(frozen=True)
class WritePlan:
    """A write that passed every check but has not been confirmed or run."""

    operation: str
    table: str
    sql: str


def render(statement: exp.Expression, source: str) -> str:
    """Turn a validated tree back into the SQL that will actually run.

    `comments=False` is the load-bearing argument. Without it sqlglot copies
    comments through verbatim, and a comment is a place to hide text from
    somebody skim-reading a confirmation prompt or an audit row. They are inert
    to PostgreSQL, so dropping them costs nothing.

    sqlglot does not write everything back correctly. So the new text is parsed
    again, and it has to give the tree that was checked. That finds nothing where
    sqlglot dropped something while it read. So every string, quoted name, and
    operator of the `source` has to be in the new text, too.
    """
    try:
        sql = statement.sql(dialect=PlainPostgres, comments=False)
        same = parse_single_statement(sql) == statement
        old, new = must_come_back(source), must_come_back(sql)
        lost = old - new
        # sqlglot reads BETWEEN without its AND, and the column name regexp as ~.
        same = same and all(new[word] <= old[word] for word in ("AND", "~"))
    except TooManySteps:
        raise
    except Exception as exc:  # a failure here is a refusal as well
        raise SecurityError(CANNOT_WRITE) from exc
    if lost:
        raise SecurityError(
            f"The parser cannot keep {min(lost)} as it is. Write this part in another way, "
            "such as LIKE for ~~, cosine_distance(a, b) for a <=> b, or "
            "jsonb_extract_path(a, b) for a -> b."
        )
    if not same:
        raise SecurityError(CANNOT_WRITE)
    return sql


def must_come_back(sql: str) -> Counter:
    """How often each string, each quoted name, and each operator occurs."""
    found = Counter()
    for token in tokenize(sql):
        if token.token_type in _STRINGS:
            found[f"'{token.text}'"] += 1
        elif token.token_type is TokenType.IDENTIFIER:
            found[f'"{token.text}"'] += 1
        elif token.token_type is TokenType.AND:
            found["AND"] += 1
        # A comma may become FROM, as in substring(name, 2).
        elif not re.search(r"[\w;,.]", token.text):
            found[{"!=": "<>", "==": "="}.get(token.text, token.text)] += 1
    return found


def check_length(sql: str) -> None:
    """Refuse a statement that is too long, before anything reads it."""
    if len(sql or "") > MAX_SQL_LENGTH:
        raise SecurityError(
            f"The statement has {len(sql)} characters, and the most allowed here is "
            f"{MAX_SQL_LENGTH}. Split it, or make it shorter."
        )


def keep_form(form: str, parse: Callable) -> Callable:
    """The same parse function, but the node remembers how it was written."""

    def parse_and_note(*args) -> exp.Expression | None:
        node = parse(*args)
        if node is not None:
            node.meta["form"] = form
        return node

    return parse_and_note


class PlainParser(Postgres.parser_class):
    """sqlglot's parser for PostgreSQL, without translations, and with a limit.

    It may read the same words in several ways, and with some brackets every
    level doubles the work: `ARRAY[ARRAY[...` can take hours in 200 characters.
    So it counts its steps.
    """

    # A function that sqlglot does not know comes back as it was. One that it knows
    # may change: date_trunc('day', placed_at, 'UTC') loses its zone. Only these stay,
    # because words such as FROM can stand between their brackets.
    FUNCTIONS = {}
    NO_PAREN_FUNCTIONS = {}
    FUNCTION_PARSERS = {
        name: Postgres.parser_class.FUNCTION_PARSERS[name]
        for name in ("CAST", "EXTRACT", "OVERLAY", "POSITION", "SUBSTRING", "TRIM")
    }

    # PlainWriter needs to know how these four were written.
    FUNCTION_PARSERS["CAST"] = keep_form("CAST", FUNCTION_PARSERS["CAST"])
    COLUMN_OPERATORS = dict(Postgres.parser_class.COLUMN_OPERATORS)
    COLUMN_OPERATORS[TokenType.DCOLON] = keep_form("::", COLUMN_OPERATORS[TokenType.DCOLON])
    UNARY_PARSERS = dict(Postgres.parser_class.UNARY_PARSERS)
    UNARY_PARSERS[TokenType.NOT] = keep_form("NOT", UNARY_PARSERS[TokenType.NOT])
    _parse_paren = keep_form("(", Postgres.parser_class._parse_paren)

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.steps = 0

    def count(self, steps: int) -> None:
        self.steps += steps
        if self.steps > MAX_PARSE_STEPS:
            raise TooManySteps(
                "This statement takes the parser too many steps. Use fewer brackets."
            )

    def _advance(self, times: int = 1) -> None:
        # sqlglot calls this for every step from one word to another.
        self.count(1)
        super()._advance(times)

    def _parse_disjunction(self) -> exp.Expression | None:
        # Behind ROLLUP (a), CUBE (a), or GROUPING SETS (a), sqlglot takes LIMIT,
        # WINDOW, and UNION for one more column.
        if self._curr.token_type in ENDS_OF_GROUP_BY:
            return None
        return super()._parse_disjunction()

    def _parse_bracket(self, this: exp.Expression | None = None) -> exp.Expression | None:
        # In `a[1][1]...` and `a.f().f()...`, sqlglot walks through the whole
        # expression again for each new part, so every node counts as a step.
        if this is not None:
            self.count(sum(1 for _ in this.walk()))
        return super()._parse_bracket(this)

    def _parse_interval(self, *args, **kwargs) -> exp.Expression | None:
        # sqlglot turns INTERVAL '1.5' DAY into '1.5 days', but PostgreSQL drops the half.
        if self._curr.token_type is not TokenType.INTERVAL:
            return None
        if self._next.token_type is not TokenType.STRING:
            return None
        self._advance()
        value, unit = self._parse_primary(), []
        while self._curr.token_type is not TokenType.IDENTIFIER and (
            self._curr.text.upper() in INTERVAL_UNITS
        ):
            unit.append(self._curr.text.upper())
            self._advance()
        return exp.Interval(this=value, unit=exp.var(" ".join(unit)) if unit else None)


class PlainWriter(Postgres.generator_class):
    """sqlglot's writer, with every NOT, cast, and bracket where it stood.

    sqlglot moves them, and then PostgreSQL reads another question. It writes
    `a = b IS NOT NULL` as `NOT a = b IS NULL`, and `data ->> 'x'::text` as
    `CAST(data ->> 'x' AS TEXT)`.
    """

    SINGLE_STRING_INTERVAL = False
    MULTI_ARG_DISTINCT = True  # string_agg(DISTINCT country, ', ')
    TRANSFORMS = {
        **Postgres.generator_class.TRANSFORMS,
        exp.Pow: lambda self, node: self.binary(node, "^"),
    }

    def paren_sql(self, node: exp.Paren) -> str:
        # Brackets without the note are sqlglot's own.
        return super().paren_sql(node) if node.meta.get("form") == "(" else self.sql(node.this)

    def cast_sql(self, node: exp.Cast, safe_prefix: str | None = None) -> str:
        form = node.meta.get("form")
        if form == "CAST":
            return super().cast_sql(node, safe_prefix)
        value, to = self.sql(node, "this"), self.sql(node, "to")
        return f"{value}::{to}" if form == "::" else f"{to} {value}"  # or DATE '2026-01-31'

    def not_sql(self, node: exp.Not) -> str:
        if node.meta.get("form") == "NOT":
            return super().not_sql(node)
        # The NOT stood inside: x IS NOT NULL, x NOT IN (1, 2), x !~ 'a'.
        left = self.sql(node.this, "this")
        node.this.set("this", exp.Var(this=""))
        right = self.sql(node.this).lstrip()
        if right.startswith("IS "):
            return f"{left} IS NOT {right[3:]}"
        return f"{left} !{right}" if right.startswith("~") else f"{left} NOT {right}"


class PlainPostgres(Postgres):
    """sqlglot's PostgreSQL, except that it leaves a statement as it is.

    With an offset other than 0, sqlglot works out the sum in `a[1-1-1...]`. For a
    long one that takes seconds, and no step is counted.
    """

    INDEX_OFFSET = 0
    Parser = PlainParser
    Generator = PlainWriter


def tokenize(sql: str) -> list[Token]:
    """The words, strings, and symbols of a statement, before any parsing."""
    return sqlglot.tokenize(sql, dialect="postgres")


def describe(node: exp.Expression) -> str:
    """A human-readable name for a node, for error messages."""
    if isinstance(node, exp.Command):
        return "an unparseable command"
    return _NODE_NAMES.get(type(node), type(node).__name__.upper())


def parse_single_statement(sql: str) -> exp.Expression:
    """Parse exactly one statement, or refuse.

    Refusing more than one statement is what stops `SELECT 1; DROP TABLE users`
    at the door, and it is cheaper and far more reliable than trying to decide
    which of several statements is the "real" one.
    """
    text = (sql or "").strip()
    if not text:
        raise SecurityError("Empty statement.")

    try:
        tokens = tokenize(text)
        parsed = PlainParser(dialect=PlainPostgres).parse(tokens, text)
    except TooManySteps:
        raise
    except Exception as exc:  # whatever went wrong, nothing has been checked
        # sqlglot underlines the place with codes that only a terminal knows.
        reason = re.sub(r"\x1b\[\d*m", "", str(exc))
        raise SecurityError(f"Could not parse this as PostgreSQL: {reason}") from exc

    # A comment behind the last semicolon comes back as a Semicolon node.
    statements = [s for s in parsed if s is not None and not isinstance(s, exp.Semicolon)]

    # In E'...' a backslash changes what follows it, a closing quote included,
    # and sqlglot does not keep it when it writes the string back.
    for token in tokens:
        if token.token_type is TokenType.BYTE_STRING and "\\" in text[token.start : token.end]:
            raise SecurityError(
                "A backslash in an E'...' string is not supported. Write the text "
                "in an ordinary string."
            )

    # sqlglot reads 1_000 as 1 AS _000, and the number 0x1F as the bits x'1F'.
    for token in tokens:
        after = text[token.end + 1 : token.end + 2]
        if (token.token_type is TokenType.NUMBER and (after.isalpha() or after == "_")) or (
            token.token_type in (TokenType.HEX_STRING, TokenType.BIT_STRING)
            and text[token.start] == "0"
        ):
            raise SecurityError("Write a number with decimal digits only, such as 1000.")

    # sqlglot reads x::bit varying as x::bit AS varying, and one bit is left.
    if any(a.text.upper() == "BIT" and b.text.upper() == "VARYING" for a, b in pairwise(tokens)):
        raise SecurityError("Write varbit instead of bit varying.")

    if not statements:
        raise SecurityError("Empty statement.")

    if len(statements) > 1:
        raise SecurityError(
            f"Submit one statement at a time. This parsed as {len(statements)} "
            "statements, which is the shape of a chained-statement attack."
        )

    statement = statements[0]

    # sqlglot often does not raise on syntax it does not model; it wraps the text
    # in a Command node and moves on, with only a logger warning. Every check
    # below walks the tree, so an opaque node is a check that silently did not
    # happen. Refuse it explicitly.
    if isinstance(statement, exp.Command):
        raise SecurityError(
            "The parser could not model this statement and fell back to an "
            "opaque command node, so none of the safety checks could look "
            "inside it. Refused."
        )

    return statement


def names_outside_strings(statement: exp.Expression) -> set[str]:
    """Every word of the statement that would run, in lower case, strings left out."""
    try:
        tokens = tokenize(statement.sql(dialect=PlainPostgres, comments=False))
    except Exception as exc:
        raise SecurityError(CANNOT_WRITE) from exc
    return {token.text.lower() for token in tokens if token.token_type not in _STRINGS}


def check_dangerous_functions(statement: exp.Expression) -> None:
    """Refuse a statement that has a name from the blocklist outside its strings.

    PostgreSQL knows many ways to write a call: `f(x)`, `(x).f`, `t.f`,
    `TREAT(x AS f)`. A search for calls has to know them all. A search for the
    name does not, and it costs only a column or table that has such a name.

    `WHERE note = 'pg_sleep'` passes, because that name is inside a string. So
    does a wrapper that calls `pg_sleep` under another name. That is unfixable
    here and is why the read role's `statement_timeout` exists.
    """
    hits = sorted(names_outside_strings(statement) & DANGEROUS_FUNCTIONS)
    if hits:
        raise SecurityError(
            f"The name '{hits[0]}' is not allowed. It is on the list of functions that "
            "can stall, lock, write, read files, or run SQL that this check cannot see."
        )


def reject_nested_mutations(root: exp.Expression) -> None:
    """Refuse any mutation below the root node.

    This is the check that stops a data-modifying CTE. PostgreSQL genuinely
    allows `WITH x AS (DELETE ... RETURNING *) SELECT * FROM x`, and it is a
    `Select` at the root, so anything that only looks at the first keyword lets
    it straight through.
    """
    for node in root.walk():
        if node is root:
            continue
        if isinstance(node, _MUTATIONS):
            raise SecurityError(
                f"A nested {describe(node)} appears inside this statement. "
                "A CTE or subquery cannot carry a mutation past this layer."
            )


def is_aggregate_only(statement: exp.Expression) -> bool:
    """True for `SELECT count(*) FROM t` and friends.

    An ungrouped aggregate returns one row by construction, so requiring a
    LIMIT on it would be noise. A grouped aggregate returns one row per group
    and gets no exemption. ORDER BY and DISTINCT get none either, because a
    function that returns many rows can stand there.
    """
    if not isinstance(statement, exp.Select):
        return False
    if any(statement.args.get(part) for part in ("group", "order", "distinct")):
        return False
    projections = statement.expressions
    if not projections:
        return False
    for projection in projections:
        value = projection.unalias()
        # FILTER (...) and WITHIN GROUP (...) stand around the aggregate.
        while isinstance(value, (exp.Filter, exp.WithinGroup)):
            value = value.this
        if not isinstance(value, exp.Anonymous) or value.name.lower() not in AGGREGATES:
            return False
    return True


def enforce_limit(
    statement: exp.Expression, max_rows: int = MAX_ROWS
) -> tuple[exp.Expression, int | None, bool]:
    """Require a LIMIT, and cap it.

    Returns the (possibly rewritten) statement, the effective limit, and
    whether it had to be clamped.

    A missing LIMIT is refused rather than silently added. The model is capable
    of writing `LIMIT 50`, and a query that quietly returns a different result
    set than the one that was written is worse for everybody than an error
    message that says exactly what to add.
    """
    limit = statement.args.get("limit")

    if limit is None:
        if is_aggregate_only(statement):
            return statement, None, False
        raise SecurityError(
            f"Every query must carry a LIMIT of at most {max_rows} rows. "
            "Add 'LIMIT n' to the statement."
        )

    if isinstance(limit, exp.Fetch):
        raise SecurityError("Write LIMIT n instead of FETCH FIRST n ROWS.")

    value = limit.expression
    if not isinstance(value, exp.Literal) or value.is_string:
        raise SecurityError(
            "LIMIT must be a plain integer literal. A parameter or an "
            "expression there cannot be checked before the query runs."
        )

    try:
        requested = int(value.name)
    except ValueError as exc:
        raise SecurityError("LIMIT must be a plain integer literal.") from exc

    if requested < 1:
        raise SecurityError("LIMIT must be at least 1.")

    if requested > max_rows:
        return statement.limit(max_rows), max_rows, True

    return statement, requested, False


def validate_read_query(sql: str, max_rows: int = MAX_ROWS) -> QueryPlan:
    """Validate a statement for the read path. Raises `SecurityError`."""
    check_length(sql)
    statement = parse_single_statement(sql)

    if not isinstance(statement, _READ_ROOTS):
        advice = "Write it as one SELECT ... LIMIT n."
        if type(statement) in _WRITE_ROOTS:
            advice = "Use the write_database tool for changes."
        raise SecurityError(
            f"Only SELECT is allowed here, and this is {describe(statement)}. {advice}"
        )

    reject_nested_mutations(statement)

    # SELECT ... INTO creates a table, which is a write wearing a SELECT's
    # clothes. It is a Select at the root and carries no mutation node, so it
    # needs its own check.
    if statement.args.get("into") is not None or statement.find(exp.Into) is not None:
        raise SecurityError(
            "SELECT ... INTO creates a new table. Refused on the read path."
        )

    # FOR UPDATE, FOR NO KEY UPDATE, FOR SHARE, and FOR KEY SHARE take row
    # locks, anywhere in the tree. A lock is not a read: it can block writers for
    # as long as the transaction stays open. The read role cannot take one
    # anyway, but refusing here gives the model a sentence instead of a
    # PostgreSQL error.
    if statement.find(exp.Lock) is not None:
        raise SecurityError(
            "A locking clause (FOR UPDATE, FOR SHARE) takes row locks, which is "
            "not a read. Refused on the read path."
        )

    check_dangerous_functions(statement)
    statement, limit, clamped = enforce_limit(statement, max_rows)

    return QueryPlan(
        operation="SELECT",
        sql=render(statement, sql),
        limit=limit,
        limit_was_clamped=clamped,
    )


def validate_write_statement(sql: str) -> WritePlan:
    """Validate a statement for the write path. Raises `SecurityError`.

    Note what is *not* here: no DDL, no `TRUNCATE`, no `COPY`, no `GRANT`, no
    `MERGE`. A model with a shell into your schema is a different product from
    a model that can correct a row, and this server is the second one.
    """
    check_length(sql)
    statement = parse_single_statement(sql)

    operation = _WRITE_ROOTS.get(type(statement))
    if operation is None:
        raise SecurityError(
            f"Only INSERT, UPDATE, and DELETE are allowed here, and this is "
            f"{describe(statement)}. Schema changes are not this server's job."
        )

    reject_nested_mutations(statement)
    check_dangerous_functions(statement)

    # An UPDATE or DELETE with no WHERE rewrites or removes every row in the
    # table. This is the single most common way an assistant with write access
    # ruins somebody's afternoon.
    #
    # It is a floor, not a guarantee: `WHERE true` satisfies it. What actually
    # bounds the damage is that a human reads the statement in the confirmation
    # prompt before it runs, and that the whole thing is one transaction.
    if operation in ("UPDATE", "DELETE") and statement.args.get("where") is None:
        raise SecurityError(
            f"{operation} without a WHERE clause would touch every row in the "
            "table. Add a WHERE clause naming the rows you mean."
        )

    # PostgreSQL turns an UPDATE of this view into SET, which is not allowed here.
    if "pg_settings" in target_table(statement).lower():
        raise SecurityError("An UPDATE of pg_settings is a SET, which is not allowed here.")

    return WritePlan(
        operation=operation,
        table=target_table(statement),
        sql=render(statement, sql),
    )


def target_table(statement: exp.Expression) -> str:
    """The table a write is aimed at, for the prompt and the audit row."""
    target = statement.this
    if isinstance(target, exp.Schema):
        # INSERT INTO t (a, b) parses the column list as a Schema wrapping the
        # Table, so the table is one level further down.
        target = target.this
    if not isinstance(target, exp.Table):
        target = statement.find(exp.Table)
    if target is None:
        return "unknown"

    # Without the alias: the model may choose any text for it.
    target = target.copy()
    target.set("alias", None)
    return target.sql(dialect=PlainPostgres)
