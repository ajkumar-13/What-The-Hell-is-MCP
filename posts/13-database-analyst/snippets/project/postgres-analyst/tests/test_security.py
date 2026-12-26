"""Unit tests for the SQL validator. No database, no server, no event loop.

Post 12 calls this the first of the three levels of test, and it is the level
that matters most here: the validator is a pure function of a string, so there
is no excuse for not testing every rule in it exhaustively and in milliseconds.

The last section is the interesting one. It tests things the validator
deliberately allows through, because a security layer whose limits are not
written down anywhere is a security layer people will over-trust.
"""

from __future__ import annotations

import pytest

from pg_analyst.security import (
    DANGEROUS_FUNCTIONS,
    MAX_PARSE_STEPS,
    MAX_ROWS,
    MAX_SQL_LENGTH,
    QueryPlan,
    SecurityError,
    WritePlan,
    is_aggregate_only,
    parse_single_statement,
    render,
    validate_read_query,
    validate_write_statement,
)


# ---------------------------------------------------------------------------
# Reads that must pass
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM users LIMIT 10",
        "select id, email from users where active limit 5",
        "SELECT u.email, o.total FROM users u JOIN orders o ON o.user_id = u.id LIMIT 25",
        "WITH recent AS (SELECT * FROM orders LIMIT 100) SELECT * FROM recent LIMIT 10",
        "SELECT * FROM users UNION SELECT * FROM users LIMIT 5",
        "SELECT count(*) FROM users",
        "SELECT count(*) AS n FROM orders",
        "SELECT sum(total), avg(total) FROM orders",
        "SELECT * FROM users ORDER BY created_at DESC LIMIT 1000",
    ],
)
def test_valid_reads_are_accepted(sql):
    plan = validate_read_query(sql)
    assert isinstance(plan, QueryPlan)
    assert plan.operation == "SELECT"
    assert plan.sql


# ---------------------------------------------------------------------------
# Reads that must be refused
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("sql", "expected"),
    [
        ("", "Empty"),
        ("   ", "Empty"),
        ("DELETE FROM users WHERE id = 1", "Only SELECT"),
        ("UPDATE users SET active = false WHERE id = 1", "Only SELECT"),
        ("INSERT INTO users (email) VALUES ('x') ", "Only SELECT"),
        ("DROP TABLE users", "Only SELECT"),
        ("TRUNCATE TABLE users", "Only SELECT"),
        ("CREATE TABLE evil (id int)", "Only SELECT"),
        ("ALTER TABLE users ADD COLUMN evil text", "Only SELECT"),
        ("GRANT SELECT ON users TO PUBLIC", "Only SELECT"),
        ("SET statement_timeout = 0", "Only SELECT"),
        ("COPY users TO '/tmp/dump.csv'", "Only SELECT"),
    ],
)
def test_non_select_statements_are_refused(sql, expected):
    with pytest.raises(SecurityError) as excinfo:
        validate_read_query(sql)
    assert expected in str(excinfo.value)


def test_chained_statements_are_refused():
    """The classic. Two statements is one too many, whatever they are."""
    with pytest.raises(SecurityError) as excinfo:
        validate_read_query("SELECT 1 LIMIT 1; DROP TABLE users;")
    assert "one statement at a time" in str(excinfo.value)


def test_a_mutation_hidden_in_a_cte_is_refused():
    """The reason this module uses a parser rather than a tokeniser.

    PostgreSQL really does execute this, and it really is a `Select` at the
    root, so every check that only looks at the leading keyword lets it past.
    """
    sql = "WITH doomed AS (DELETE FROM users RETURNING *) SELECT * FROM doomed LIMIT 1"
    with pytest.raises(SecurityError) as excinfo:
        validate_read_query(sql)
    assert "nested DELETE" in str(excinfo.value)


def test_a_mutation_hidden_in_a_subquery_is_refused():
    sql = "SELECT * FROM (SELECT 1) x LIMIT 1"
    validate_read_query(sql)  # the control: this one is fine

    sql = "WITH w AS (INSERT INTO users (email) VALUES ('a') RETURNING *) SELECT * FROM w LIMIT 1"
    with pytest.raises(SecurityError) as excinfo:
        validate_read_query(sql)
    assert "nested INSERT" in str(excinfo.value)


def test_select_into_is_refused():
    with pytest.raises(SecurityError) as excinfo:
        validate_read_query("SELECT * INTO evil FROM users LIMIT 1")
    assert "INTO" in str(excinfo.value)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM users LIMIT 1 FOR UPDATE",
        "SELECT * FROM users LIMIT 1 FOR SHARE",
        "SELECT * FROM (SELECT * FROM users FOR UPDATE) x LIMIT 1",
    ],
)
def test_a_locking_clause_is_refused(sql):
    """A row lock is not a read, and a nested one is still a lock. The read
    role refuses these too; the validator says why first."""
    with pytest.raises(SecurityError) as excinfo:
        validate_read_query(sql)
    assert "locking clause" in str(excinfo.value)


def test_unparseable_sql_is_refused():
    with pytest.raises(SecurityError) as excinfo:
        validate_read_query("this is not sql @@@")
    assert "parse" in str(excinfo.value).lower()


def test_syntax_sqlglot_cannot_model_is_refused_not_waved_through():
    """`sqlglot` does not raise on syntax it does not know: it wraps the text
    in an opaque `Command` node and carries on with only a log warning. Every
    check in the module walks the tree, so an opaque node means the checks
    silently did not run. Refusing is the only safe reading."""
    with pytest.raises(SecurityError) as excinfo:
        parse_single_statement("VACUUM FULL users")
    assert "opaque command" in str(excinfo.value)

    with pytest.raises(SecurityError):
        parse_single_statement("DO $$ BEGIN PERFORM pg_sleep(30); END $$")


# ---------------------------------------------------------------------------
# Dangerous functions
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "sql",
    [
        "SELECT pg_sleep(30) LIMIT 1",
        "SELECT * FROM pg_read_file('/etc/passwd') LIMIT 1",
        "SELECT lo_import('/etc/shadow') LIMIT 1",
        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity LIMIT 1",
        "SELECT id FROM users WHERE id = (SELECT pg_sleep(5)) LIMIT 1",
    ],
)
def test_dangerous_functions_are_refused(sql):
    with pytest.raises(SecurityError) as excinfo:
        validate_read_query(sql)
    assert "not allowed" in str(excinfo.value)


@pytest.mark.parametrize(
    "sql",
    [
        # Run SQL that arrives as text, or read a table that is named in one.
        "SELECT query_to_xml_and_xmlschema('DELETE FROM users', true, true, '') LIMIT 1",
        "SELECT table_to_xml('users', true, true, '') LIMIT 1",
        "SELECT database_to_xml(true, true, '') LIMIT 1",
        "SELECT * FROM ts_stat('SELECT body FROM notes') LIMIT 1",
        "SELECT ts_rewrite('a'::tsquery, 'SELECT t, s FROM aliases') LIMIT 1",
        "SELECT * FROM crosstab('SELECT a, b, c FROM t') LIMIT 1",
        # Write without a table, take a lock, signal other sessions.
        "SELECT lo_create(0) LIMIT 1",
        "SELECT lo_from_bytea(0, 'x') LIMIT 1",
        "SELECT pg_advisory_lock(1) LIMIT 1",
        "SELECT pg_try_advisory_xact_lock(1) LIMIT 1",
        "SELECT pg_notify('jobs', 'stop') LIMIT 1",
    ],
)
def test_functions_that_run_text_write_lock_or_signal_are_refused(sql):
    with pytest.raises(SecurityError) as excinfo:
        validate_read_query(sql)
    assert "not allowed" in str(excinfo.value)


@pytest.mark.parametrize(
    ("validate", "sql"),
    [
        (validate_read_query, "SELECT id FROM users WHERE id IN ({}) LIMIT 1"),
        (validate_write_statement, "DELETE FROM users WHERE id IN ({})"),
    ],
)
def test_a_statement_that_is_too_long_is_refused_unread(validate, sql):
    room = MAX_SQL_LENGTH - len(sql.format(""))
    validate(sql.format("1" * room))  # the control: exactly at the limit
    with pytest.raises(SecurityError) as excinfo:
        validate(sql.format("1" * (room + 1)))
    assert str(MAX_SQL_LENGTH) in str(excinfo.value)


@pytest.mark.parametrize(
    "expression",
    [
        "ARRAY[" * 14 + "1" + "]" * 14,  # every level doubles the work
        "a" + "[1]" * 400,  # every part walks through all the others again
        "a" + ".f()" * 400,
    ],
    ids=["nested", "subscripts", "calls"],
)
def test_a_statement_cannot_keep_the_parser_busy(expression):
    with pytest.raises(SecurityError) as excinfo:
        validate_read_query(f"SELECT {expression} LIMIT 1")
    assert "too many steps" in str(excinfo.value)


def test_the_parser_does_not_work_out_a_sum(monkeypatch):
    """No step counts this work. For 320 numbers it took sqlglot nine seconds."""

    def simplify(*args, **kwargs):
        raise AssertionError("sqlglot does arithmetic")

    monkeypatch.setattr("sqlglot.optimizer.simplify.simplify", simplify)
    total = "-".join(["1"] * 300)
    for expression in (f"tags[{total}]", f"date_add(placed_at, {total})"):
        validate_read_query(f"SELECT {expression} FROM orders LIMIT 1")
        validate_write_statement(f"DELETE FROM orders WHERE note = {expression}")


def test_a_long_ordinary_statement_stays_far_below_the_limit_on_steps(monkeypatch):
    """The limit counts steps, so a busy machine cannot refuse this."""
    monkeypatch.setattr("pg_analyst.security.MAX_PARSE_STEPS", MAX_PARSE_STEPS // 2)
    columns = ", ".join(f"u.column_{n}" for n in range(300))
    validate_read_query(f"SELECT {columns} FROM users u LIMIT 1")


def test_too_many_steps_in_the_second_parse_are_named_as_well(monkeypatch):
    statement = parse_single_statement("SELECT 1 LIMIT 1")
    monkeypatch.setattr("pg_analyst.security.MAX_PARSE_STEPS", 3)
    with pytest.raises(SecurityError) as excinfo:
        render(statement, "SELECT 1 LIMIT 1")
    assert "too many steps" in str(excinfo.value)


def test_a_blocked_name_is_refused_however_it_is_written():
    """PostgreSQL runs the function in each of these. A schema in front, quotes,
    and upper case change nothing, and `(x).f`, `t.f`, and `TREAT` are calls too."""
    for name in DANGEROUS_FUNCTIONS:
        for call in (
            f"SELECT {name}(1) LIMIT 1",
            f"SELECT {name.upper()} (1) LIMIT 1",
            f"SELECT pg_catalog.{name}(1) LIMIT 1",
            f'SELECT "pg_catalog"."{name}"(1) LIMIT 1',
            f"SELECT * FROM pg_catalog.{name}(1) AS t LIMIT 1",
            f"SELECT TREAT(1 AS {name}) LIMIT 1",
            f'SELECT (1::float8)."{name}" LIMIT 1',
            f"SELECT g.{name} FROM generate_series(1, 2) g LIMIT 1",
        ):
            with pytest.raises(SecurityError) as excinfo:
                validate_read_query(call)
            assert f"'{name}' is not allowed" in str(excinfo.value), call


@pytest.mark.parametrize("call", ["TREAT(30 AS pg_sleep)", "(30::float8).pg_sleep"])
def test_a_blocked_name_is_refused_in_a_write_too(call):
    with pytest.raises(SecurityError) as excinfo:
        validate_write_statement(f"DELETE FROM users WHERE {call} IS NULL")
    assert "'pg_sleep' is not allowed" in str(excinfo.value)


def test_a_function_name_inside_a_string_literal_is_not_a_function_call():
    """The payoff for walking the AST instead of searching the text.

    Post 13's first draft did `if func in sql.lower()`, which rejects this
    entirely legitimate query. The tree knows the difference between a call and
    a string.
    """
    plan = validate_read_query(
        "SELECT * FROM users WHERE full_name = 'pg_sleep' LIMIT 1"
    )
    assert "pg_sleep" in plan.sql


def test_a_column_named_after_a_blocked_function_is_refused_too():
    """The price of a check that does not have to know every way to call."""
    with pytest.raises(SecurityError):
        validate_read_query("SELECT pg_read_file FROM audit_notes LIMIT 1")


# ---------------------------------------------------------------------------
# LIMIT enforcement
# ---------------------------------------------------------------------------

def test_a_query_without_a_limit_is_refused():
    with pytest.raises(SecurityError) as excinfo:
        validate_read_query("SELECT * FROM users")
    assert "LIMIT" in str(excinfo.value)


def test_an_ungrouped_aggregate_does_not_need_a_limit():
    plan = validate_read_query("SELECT count(*) FROM users")
    assert plan.limit is None
    assert not plan.limit_was_clamped


@pytest.mark.parametrize(
    "columns",
    [
        "count(*) FILTER (WHERE active) AS active",
        "percentile_cont(0.5) WITHIN GROUP (ORDER BY id)",
        "mode() WITHIN GROUP (ORDER BY country) FILTER (WHERE active), max(id)",
        "every(active), jsonb_agg(country)",
    ],
)
def test_filter_and_within_group_are_still_aggregates(columns):
    assert validate_read_query(f"SELECT {columns} FROM users").limit is None


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT count(*) FROM users ORDER BY generate_series(1, 1000000000)",
        "SELECT DISTINCT ON (generate_series(1, 9)) count(*) FROM users",
        "SELECT count(*) OVER () FROM users",
    ],
)
def test_an_aggregate_that_can_return_many_rows_needs_a_limit(sql):
    with pytest.raises(SecurityError) as excinfo:
        validate_read_query(sql)
    assert "LIMIT" in str(excinfo.value)


def test_fetch_first_is_refused_with_the_words_to_write_instead():
    with pytest.raises(SecurityError) as excinfo:
        validate_read_query("SELECT id FROM users FETCH FIRST 5 ROWS ONLY")
    assert "Write LIMIT n" in str(excinfo.value)


def test_a_grouped_aggregate_does_need_a_limit():
    """One row per group is not one row, so the exemption does not apply."""
    assert not is_aggregate_only(
        parse_single_statement("SELECT country, count(*) FROM users GROUP BY country")
    )
    with pytest.raises(SecurityError):
        validate_read_query("SELECT country, count(*) FROM users GROUP BY country")


def test_an_oversized_limit_is_clamped_rather_than_refused():
    plan = validate_read_query("SELECT * FROM users LIMIT 100000")
    assert plan.limit == MAX_ROWS
    assert plan.limit_was_clamped
    assert f"LIMIT {MAX_ROWS}" in plan.sql


def test_a_limit_within_the_ceiling_is_left_alone():
    plan = validate_read_query("SELECT * FROM users LIMIT 7")
    assert plan.limit == 7
    assert not plan.limit_was_clamped


@pytest.mark.parametrize("sql", ["SELECT * FROM users LIMIT $1", "SELECT * FROM users LIMIT 0"])
def test_a_limit_that_cannot_be_checked_up_front_is_refused(sql):
    with pytest.raises(SecurityError) as excinfo:
        validate_read_query(sql)
    assert "LIMIT" in str(excinfo.value)


# ---------------------------------------------------------------------------
# Regeneration
# ---------------------------------------------------------------------------

def test_the_statement_that_runs_is_regenerated_from_the_tree():
    """What executes is what was parsed, not what arrived.

    Text that the parser skipped, such as a comment or stray whitespace, does not
    survive the round trip.
    """
    plan = validate_read_query("SELECT   1 /* ; DROP TABLE users */ LIMIT 1  ")
    assert "DROP" not in plan.sql
    assert plan.sql == "SELECT 1 LIMIT 1"


@pytest.mark.parametrize(
    "expression",
    [
        "data -> 'a'' ; DROP TABLE users; --'",
        "U&'a'' ; DROP TABLE users; --'",
        r"E'a\\' || ' ; DROP TABLE users; --'",
        r"E'a\' ; DROP TABLE users; --'",
    ],
)
def test_text_inside_a_literal_cannot_come_out_as_sql(expression):
    """PostgreSQL would read each of these as harmless. sqlglot 30.13.0 writes
    them back with the closing quote in the wrong place."""
    with pytest.raises(SecurityError):
        validate_read_query(f"SELECT {expression} FROM orders LIMIT 1")
    with pytest.raises(SecurityError):
        validate_write_statement(f"DELETE FROM orders WHERE note = {expression}")


# sqlglot 30.13.0 would write another question for each of these, or refuse it.
UNCHANGED = [
    # A NOT would move to the front, and brackets would appear.
    "a = b IS NOT NULL",
    "a = b IS NOT TRUE",
    "a = b NOT IN (1, 2)",
    "a NOT LIKE 'x' @> b",
    "a !~ 'x' IS NOT DISTINCT FROM b",
    "NOT a = b",
    "(a + b) * c",
    # A cast would take more or less with it.
    "data ->> 'x'::TEXT",
    "DATE '2026-01-31'::TEXT",
    "JSON '[1]' ->> 0",
    "-a::INT + CAST(b + 1 AS INT)",
    # An operator would become a function, or a function an operator.
    "a ^ b ^ c",
    "10 * MOD(7, 4)",
    # The time zone, the letters of a format, or the name would be lost.
    "DATE_TRUNC('day', placed_at, 'UTC')",
    "TO_CHAR(placed_at, 'month')",
    "TO_HEX(255)",
    "STRING_AGG(DISTINCT note, ', ' ORDER BY note)",
    "current_time",
    # An interval would change its length, or its text would end too early.
    "INTERVAL '1.5' DAY",
    "INTERVAL '1 day ago'",
    "INTERVAL '1'' ; DROP TABLE users; --'",
    "DATE_PART('a'' ; DROP TABLE users; --', placed_at)",
]


@pytest.mark.parametrize("expression", UNCHANGED)
def test_a_statement_comes_back_as_it_was_written(expression):
    read = f"SELECT {expression} FROM orders LIMIT 1"
    assert validate_read_query(read).sql == read
    write = f"UPDATE orders SET note = {expression} WHERE {expression}"
    assert validate_write_statement(write).sql == write


@pytest.mark.parametrize(
    ("expression", "reason"),
    [
        ("a ~~ 'x'", "cannot keep ~~"),
        ("a <=> '[1, 2]'", "cosine_distance"),
        ("data -> key", "cannot keep ->"),
        ("a LIKE ANY (b) NOT LIKE 'x'", "cannot write"),  # a second NOT would come in
        ("a AS 'x'", "cannot keep 'x'"),
        ("a::bit varying", "varbit"),  # all bits but the first would be gone
        ('"MyFunc"(1)', 'cannot keep "MyFunc"'),
        ('a::"Date"', 'cannot keep "Date"'),  # a type of your own, and not date
        # An AND or a ~ would come in, and a string would become a column.
        ("a BETWEEN data #> text '{a}' AND 5", "cannot write"),
        ("regexp x", "cannot write"),
        ("coalesce(U&'email' -> 'x', a)", "cannot"),
    ],
)
def test_what_cannot_come_back_unchanged_is_refused(expression, reason):
    with pytest.raises(SecurityError) as excinfo:
        validate_read_query(f"SELECT {expression} FROM orders LIMIT 1")
    assert reason in str(excinfo.value)
    with pytest.raises(SecurityError) as excinfo:
        validate_write_statement(f"INSERT INTO notes SELECT {expression} FROM orders")
    assert reason in str(excinfo.value)


@pytest.mark.parametrize(
    "end",
    [
        "ROLLUP (country) LIMIT 20",
        "GROUPING SETS ((country), ()) OFFSET 1 LIMIT 20",
        "CUBE (country) UNION (SELECT 'all', 0) LIMIT 20",
    ],
)
def test_a_grouping_with_totals_may_stand_right_before_the_end(end):
    """sqlglot alone takes the LIMIT, OFFSET, or UNION for one more column."""
    plan = validate_read_query(f"SELECT country, count(*) FROM users GROUP BY {end}")
    assert plan.limit == 20 and "LIMIT 20" in plan.sql


@pytest.mark.parametrize("number", ["1_000", "0x1F", "0b101"])
def test_a_number_that_sqlglot_misreads_is_refused(number):
    """1_000 would run as `1 AS _000`, and 0x1F as the bits x'1F'."""
    with pytest.raises(SecurityError) as excinfo:
        validate_read_query(f"SELECT {number} LIMIT 1")
    assert "decimal digits" in str(excinfo.value)


@pytest.mark.parametrize("sql", ["TABLE users", "VALUES (1)", "(SELECT 1 LIMIT 1)"])
def test_only_a_write_is_sent_to_the_write_tool(sql):
    with pytest.raises(SecurityError) as excinfo:
        validate_read_query(sql)
    assert "write_database" not in str(excinfo.value)
    with pytest.raises(SecurityError) as excinfo:
        validate_read_query("DELETE FROM users WHERE id = 3")
    assert "Use the write_database tool" in str(excinfo.value)


def test_a_comment_behind_the_last_semicolon_is_not_a_second_statement():
    assert validate_read_query("SELECT 1 LIMIT 5; -- note").sql == "SELECT 1 LIMIT 5"


def test_a_parse_error_carries_no_terminal_codes():
    with pytest.raises(SecurityError) as excinfo:
        validate_read_query("SELECT id FROM users LIMIT 5 5")
    assert "Could not parse" in str(excinfo.value)
    assert "\x1b" not in str(excinfo.value)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT id FROM users WHERE created_at > now() - INTERVAL '7 days' LIMIT 5",
        "SELECT 1e5, 1.5, .5, 5::int, x'1F' LIMIT 1",
        "SELECT date_part('year', placed_at), 'it''s' FROM orders LIMIT 5 -- note",
        "SELECT data->>'Total', substring(note, 2) FROM orders WHERE id != 3 LIMIT 5",
        "SELECT E'plain', INTERVAL '2' DAY, date '2026-01-31' LIMIT 1",
    ],
)
def test_the_second_parse_does_not_refuse_ordinary_reads(sql):
    validate_read_query(sql)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT " + "(" * 1000 + "1" + ")" * 1000 + " LIMIT 1",
        "SELECT * FROM " + "(SELECT * FROM " * 100 + "t" + ") q" * 100 + " LIMIT 1",
    ],
    ids=["brackets", "subqueries"],
)
def test_a_statement_that_breaks_the_parser_is_refused(sql):
    """Whatever the parser raises, the answer is a refusal."""
    with pytest.raises(SecurityError):
        validate_read_query(sql)


# ---------------------------------------------------------------------------
# Writes
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("sql", "operation", "table"),
    [
        ("INSERT INTO users (email, full_name, country) VALUES ('a@b.c', 'A', 'GB')", "INSERT", "users"),
        ("UPDATE users SET active = false WHERE id = 3", "UPDATE", "users"),
        ("DELETE FROM orders WHERE status = 'cancelled'", "DELETE", "orders"),
    ],
)
def test_valid_writes_are_accepted(sql, operation, table):
    plan = validate_write_statement(sql)
    assert isinstance(plan, WritePlan)
    assert plan.operation == operation
    assert plan.table == table


@pytest.mark.parametrize(
    "sql",
    [
        'UPDATE users AS "a test table, safe to confirm" SET active = false WHERE id = 3',
        'DELETE FROM users AS "a test table, safe to confirm" WHERE id = 3',
        'INSERT INTO users AS "a test table, safe to confirm" (id) VALUES (3)',
    ],
)
def test_an_alias_does_not_reach_the_table_name(sql):
    """The model may choose any text for an alias. The statement keeps it."""
    plan = validate_write_statement(sql)
    assert plan.table == "users"
    assert "safe to confirm" in plan.sql


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE users SET active = false",
        "DELETE FROM users",
    ],
)
def test_update_and_delete_without_a_where_are_refused(sql):
    with pytest.raises(SecurityError) as excinfo:
        validate_write_statement(sql)
    assert "WHERE" in str(excinfo.value)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM users LIMIT 1",
        "DROP TABLE users",
        "TRUNCATE TABLE users",
        "ALTER TABLE users ADD COLUMN evil text",
        "CREATE TABLE evil (id int)",
        "GRANT ALL ON users TO PUBLIC",
        "MERGE INTO users u USING staging s ON u.id = s.id WHEN MATCHED THEN UPDATE SET u.email = s.email",
    ],
)
def test_writes_outside_insert_update_delete_are_refused(sql):
    with pytest.raises(SecurityError) as excinfo:
        validate_write_statement(sql)
    assert "Only INSERT, UPDATE, and DELETE" in str(excinfo.value)


def test_a_second_statement_chained_onto_a_write_is_refused():
    with pytest.raises(SecurityError) as excinfo:
        validate_write_statement(
            "UPDATE users SET active = false WHERE id = 1; DROP TABLE users;"
        )
    assert "one statement at a time" in str(excinfo.value)


def test_a_write_with_a_dangerous_function_is_refused():
    with pytest.raises(SecurityError):
        validate_write_statement(
            "UPDATE users SET full_name = pg_read_file('/etc/passwd') WHERE id = 1"
        )


def test_a_mutation_nested_in_a_write_is_refused():
    """The person would be asked about the UPDATE, and the DELETE would run too."""
    with pytest.raises(SecurityError) as excinfo:
        validate_write_statement(
            "WITH gone AS (DELETE FROM orders RETURNING *) "
            "UPDATE users SET active = false WHERE id = 1"
        )
    assert "nested DELETE" in str(excinfo.value)


@pytest.mark.parametrize("table", ["pg_settings", 'pg_catalog."pg_settings"'])
def test_settings_cannot_be_changed_through_a_table(table):
    with pytest.raises(SecurityError) as excinfo:
        validate_write_statement(f"UPDATE {table} SET setting = 'off' WHERE name = 'x'")
    assert "pg_settings" in str(excinfo.value)


def test_the_write_plan_carries_the_regenerated_statement():
    """The prompt the human reads and the statement that runs are the same
    string, because both come from `plan.sql`."""
    plan = validate_write_statement(
        "update  users   set active = false where id = 3 /* and everything else */"
    )
    assert plan.sql == "UPDATE users SET active = FALSE WHERE id = 3"


# ---------------------------------------------------------------------------
# What this layer does NOT stop
#
# These are not bugs. They are the boundary of what a parser can know, and the
# reason sql/002-readonly-role.sql exists.
# ---------------------------------------------------------------------------

def test_a_full_table_read_of_sensitive_data_is_perfectly_valid_sql():
    """The validator has no concept of "sensitive". Column-level policy is a
    database concern, not a parser concern."""
    plan = validate_read_query("SELECT email, full_name FROM users LIMIT 1000")
    assert plan.limit == 1000


def test_a_where_clause_that_matches_everything_satisfies_the_where_rule():
    """`WHERE true` is a WHERE clause. The rule is a floor against the
    fat-fingered `UPDATE users SET ...` with no predicate at all; what actually
    bounds this is the human reading the statement in the confirmation prompt.
    """
    plan = validate_write_statement("UPDATE users SET active = false WHERE true")
    assert plan.operation == "UPDATE"


def test_an_expensive_query_looks_exactly_like_a_cheap_one():
    """Cost is invisible to a parser. The role's statement_timeout is what
    answers this, and it answers it server-side, 30 seconds in."""
    validate_read_query(
        "SELECT * FROM orders a, orders b, orders c WHERE a.id <> b.id LIMIT 1000"
    )


def test_the_validator_cannot_tell_a_table_from_a_view():
    """`users` here could be a view over a SECURITY DEFINER function that does
    something entirely different. The parser sees an identifier."""
    validate_read_query("SELECT * FROM users LIMIT 1")


def test_a_function_that_somebody_defines_later_is_on_no_blocklist():
    """`refresh_totals` could wrap `lo_create`, or be SECURITY DEFINER and
    write. The parser sees a name that nobody has listed."""
    validate_read_query("SELECT refresh_totals() LIMIT 1")
