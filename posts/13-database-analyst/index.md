# 13 - Project 1: A secure database analyst

> **TL;DR.** We let a model write its own queries in Structured Query Language (SQL) and run them against a PostgreSQL database, through a server that speaks the Model Context Protocol (MCP). A validator reads every query first, and we build that validator on a real parser. Then we ask what it is worth on the day it is wrong, and what is still standing behind it.

![Five stacked layers between a model's SQL and the data. The top three sit in the server, drawn with dashed outlines and labelled Filter: a parse and tree walk with sqlglot, a function blocklist of 78 names, anywhere outside a string, and a required LIMIT capped at one thousand rows. The bottom two sit in PostgreSQL, drawn with heavy solid outlines and labelled Enforcement: the login role mcp_readonly granted SELECT on the tables, and a thirty-second statement timeout set on the role. Beside every layer is the limit of what it can stop.](diagrams/01-defense-in-depth.svg)

*Five layers of defence. Three of them judge a piece of text, and two of them live in the database.*

<details>
<summary>In a hurry? The whole post in one minute</summary>

Reading the full post? Leave this closed, because it gives away the answers.

- **The server decides what "read" means, and the database enforces it.** The validator is a filter. The database role is the control.
- **A refusal costs no connection.** The checks run first, so 216 of the project's 229 tests need no database.
- **Judge the parsed statement, not its text.** A search for `pg_sleep` refuses a harmless customer name, and a look at the first word lets a hidden `DELETE` through.
- **A parser can give up without saying so.** `sqlglot` wrapped four statements in an opaque node, and the blocklist then found nothing in a statement that calls `pg_sleep`. So we refuse the opaque node itself.
- **You need the grant and the read-only setting.** The grant protects your tables, and a session cannot hand itself a privilege. But a function can write without a table, and no list knows every function. Then only the setting refuses it.
- **Allowed is not the same as harmless.** A query for a thousand names and email addresses passes every check, and `string_agg` packs a whole column into one row. Only a narrower grant or a view helps.

**Have ten minutes?** Read [Section 7](#7-when-the-parser-gives-up-without-saying-so) for the check that saw nothing, [Section 8](#8-the-database-role-is-the-real-control) for the role, and the [case file](#case-file-the-table-that-nobody-meant-to-show).

</details>

> **Before you start.** This is a teaching project for a small, seeded database in a container. Do not point it at a production database.
>
> **Prerequisites:** [Post 12 - Testing and debugging MCP](mcp-012).
>
> **Safe to skip?** You can skip this post if you can say which layers of a database tool only filter and which enforce, know what your SQL parser does with syntax it cannot model, and test a validator without a database, including what it allows.
>
> **After reading, you will be able to:**
>
> - Build a read-only database tool whose refusals happen before any connection is acquired.
> - Separate the layers that only filter a statement from the two that enforce, and say which of a server's layers is which.
> - Refuse the syntax a SQL parser quietly gave up on, instead of trusting a check that never ran.
> - Test a security layer with no database at all, including the cases it deliberately allows.

---

## 1. The question: what makes read access to a database defensible?

You are in the reading room of an archive. You may read what is on your list, and take nothing away. Two things keep it that way. At the desk, an attendant reads every request slip and sends back the improper ones. Behind the desk is a locked door, and your key does not fit it.

One day you hand in a slip in a script that the attendant cannot read. They look it over, find no forbidden word on it, and wave it through. How do you feel about that door now?

This post builds both, for a database. A team wants to ask questions of the company's data in plain English. The questions change every day, and writing a tool for each stops being practical after about four. So the server offers one tool that takes SQL, and the model writes the SQL.

`DROP TABLE` is the fear that everyone names first, and it is the wrong one. A model that has been told to answer questions does not usually try it, and Section 6 refuses it by its type. The failures that hurt are quieter:

- A query returns every row of a customers table, because nobody said not to. Now four thousand email addresses are in a conversation.
- A statement looks like a harmless `SELECT` and carries a `DELETE` in a **common table expression** (CTE), a named subquery in front of the main one.
- A join with no useful index keeps a production replica busy for nine minutes.
- A tool's argument is pasted straight into a statement, which is a classic SQL injection.

So **what makes giving a model read access defensible, and which layer is the control rather than the filter?** A filter judges what comes in, and it can be wrong. A control limits what can happen even then. Our design rule names both: **the server decides what "read" means, and the database enforces it.**

All of this is about what the server allows. It does not stop prompt injection, text that steers the model to a query in the first place ([post 19](mcp-019)). Simon Willison's "lethal trifecta" is private data, exposure to untrusted content, and a way to send data out. This tool supplies the first. Add the other two, and it is dangerous however good its validator is.

## 2. Architecture

The read path has six modules. The split has a purpose: the validator imports nothing from the database, so all its tests run in seconds without one.

```text
postgres-analyst/
├── docker-compose.yml          a throwaway PostgreSQL 17, loopback only
├── .env.example                the two URLs and the write switch
├── sql/
│   ├── 001-seed.sql            three tables with real foreign keys
│   └── 002-readonly-role.sql   the two login roles. The real control.
├── src/pg_analyst/
│   ├── app.py                  the MCPServer instance and the lifespan
│   ├── database.py             connection pools and how one is acquired
│   ├── security.py             SQL validation. No database import at all.
│   ├── schema.py               introspection, exposed as resources
│   ├── query.py                the read tools
│   ├── markdown.py             keeps names inside their cell
│   ├── audit.py                post 14
│   └── writes.py               post 14
└── tests/
    ├── test_security.py        156 tests, no database, no event loop
    └── test_server.py          in-memory protocol tests
```

[`app.py`](codebox) creates the server, and every other module hangs its tools and resources on that one object. This avoids a circular import. Its last line:

```python
mcp = MCPServer("postgres-analyst", lifespan=lifespan)
```

Two calls earlier in the file matter more than they seem to. `load_dotenv()` runs at import, before anything reads `os.environ`. Without it, the server would see `DATABASE_URL` only when the host happened to pass it in, and look broken beside a perfectly correct `.env` file.

The second call sends every log record to standard error:

```python
logging.basicConfig(
    stream=sys.stderr,
    level=logging.INFO,
    format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
)
```

Over stdio (standard input and output), standard output is the protocol channel. [Post 04](mcp-004) shows which stray prints `mcp==2.3.0` catches, and which still corrupt the stream. Logging to standard error does not depend on any of that.

## 3. Pools, and reading configuration at call time

Opening a connection and logging in takes time, and a model may call a tool six times in one turn. A **pool** keeps a few connections open and lends them out. [`database.py`](codebox) opens it in the lifespan, which runs once per process:

```python
                self._read_pool = await asyncpg.create_pool(
                    url,
                    min_size=1,
                    max_size=10,
                    command_timeout=READ_TIMEOUT_SECONDS,
                )
```

`command_timeout` is 35 seconds, counted on the client's side. It ends a call that would otherwise leave the host hanging. It does nothing for the database if the client goes away, so Section 8 sets a second timeout on the role, of 30 seconds.

The order matters. PostgreSQL gives up first, and its own sentence reaches the caller: `canceling statement due to statement timeout`. And if the answer takes too long, `asyncpg` raises a `TimeoutError`, which the tool turns into a sentence that names the 35 seconds. Each loan from the pool has the same limit, for the wait at the start and for giving the connection back.

**Nothing reads the environment at import.** `read_url` is a property and `writes_enabled()` is a function, so `load_dotenv()` has always run first, whatever order Python imports the modules in. A test can also flip a setting without reloading anything.

**A missing `DATABASE_URL` is a warning, and a wrong one is fatal.** Without the address, the server starts, writes a `WARNING`, and answers each call with `isError: true` and a sentence that names the repair. The schema resource of Section 4 reads `Schema unavailable:` and the same sentence. With a wrong address, the exception leaves the lifespan and the server does not start. [`startup_modes.py`](codebox) tries both, the second time with a port that nothing listens on:

```
opening the client raised ConnectionRefusedError, raised through app.py:lifespan -> database.py:connect
```

<details>
<summary>Show the start without an address</summary>

The timestamps are left out:

```
startup log:
  WARNING  postgres-analyst.database: DATABASE_URL is not set. The server is starting without a read pool and every database tool will refuse to run.
  INFO     postgres-analyst: postgres-analyst ready (reads only)

query_database: resultType 'complete', isError true
{
  "ok": false,
  "executed_sql": "SELECT email FROM users LIMIT 5",
  "row_count": 0,
  "columns": [],
  "rows": [],
  "notice": "",
  "error": "DATABASE_URL is not set, so this server has no read pool. Point it at a PostgreSQL role that holds SELECT and restart."
}
```

</details>

> **Tip.** The symptom tells you where to look. If every tool says that `DATABASE_URL` is not set, the `.env` is missing, or the host's entry for the server has no `env`. If the server dies on launch, the address is wrong or the database is down: `docker compose ps` should call the container healthy first.

## 4. Schema introspection, as a resource

A model cannot write a correct query for a database that it has never seen. You could paste the schema into the system prompt. That works until somebody changes a table, and from then on it is a confident source of wrong column names.

So the server looks the schema up whenever it is asked, which is called **introspection**. It publishes the result as a resource. As [post 07](mcp-007) explained, resources are application-driven: the host or the user decides to attach them, while the model decides to call a tool. A schema is context for a conversation. It does nothing. [`schema.py`](codebox) publishes three:

| Address | What it returns |
|---|---|
| `postgres://schema` | every table and column the read-only role can see |
| `postgres://schema/{table}` | one table, for a database too large to dump whole |
| `postgres://relationships` | foreign keys, so that the model joins instead of guessing |

All three return Markdown, because in this project's view a model reads a table more reliably than deeply nested JSON. The `{table}` in the address is untrusted input. It reaches the query as a **bind parameter**, a value sent beside the statement and never as part of its text. A hostile value can name another table that the role may read, or match no rows. It cannot change the statement.

> **Predict first.** The table `orders` has two foreign keys, to `users` and to `products`. Our role holds `SELECT` on all three tables, and no other privilege on them. It looks for foreign keys in `information_schema`, a standard set of views that describe a database. What does it find?
>
> - **A.** Both keys, because it may read all three tables.
> - **B.** An error, because it is not an administrator.
> - **C.** No keys, and no error.

<details>
<summary>Check your prediction</summary>

**C.** The view `table_constraints` shows only constraints on tables that you own, or on which you hold some privilege other than `SELECT`. Our role has nothing but `SELECT`, so it gets an empty answer. An error would have been kinder, because somebody would have noticed.

</details>

An earlier version of the project had this bug, and a second one:

- **Privilege.** `information_schema.table_constraints` hides the tables on which a role holds only `SELECT`, and `constraint_column_usage` lists only columns of tables that the role itself owns. So the read role saw no primary key and no foreign key at all.
- **Names.** These views identify a constraint by schema and name. PostgreSQL keeps a foreign key's name unique only within its table. If two tables use the same name, a join on the name pairs the columns of one with the columns of the other.

The corrected queries read `pg_catalog.pg_constraint`. Every role can read it by default, and it identifies a constraint's table by an object number, `conrelid`. This is the test for a primary key:

```sql
        FROM pg_catalog.pg_constraint con
        JOIN pg_catalog.pg_class cls ON cls.oid = con.conrelid
        JOIN pg_catalog.pg_namespace ns ON ns.oid = cls.relnamespace
        JOIN pg_catalog.pg_attribute att
            ON att.attrelid = con.conrelid
           AND att.attnum = ANY (con.conkey)
        WHERE con.contype = 'p'
          AND ns.nspname::text = c.table_schema::text
          AND cls.relname::text = c.table_name::text
          AND att.attname::text = c.column_name::text
```

A wrong answer here spreads. This document tells the model which column identifies a row, so a missing or false key can become a wrong `WHERE` in every query that follows. The foreign-key query also uses object numbers, `conrelid` and `confrelid`, so a shared name cannot mix two tables up. The `::text` casts are a precaution, because columns of `information_schema` have a type of their own, `sql_identifier`.

> **Good to know.** The schema resource follows the grants, because `information_schema.columns` lists only what the current role may use. The catalogue does not: by default, it is open to every role. So the foreign-key query also asks `has_table_privilege` about both tables. Without that, it could name a table that the role is not allowed to read.

One more habit costs almost nothing. Every name that goes into a Markdown cell passes two small functions, `_escape()` and `code_span()`:

```python
f"| {code_span(_escape(row['column_name']))} | {_escape(row['data_type'])} "
```

Table and column names are data, and a quoted name may contain almost any character. If an untrusted party can write to the database, a line break would forge a whole row in a table that the model takes for the truth, and a pipe an extra cell. `_escape()` stops both. A backtick would end the code format, and an image link behind it could be loaded, so `code_span()` puts a longer row of backticks around the name.

## 5. The query tool, and the shape of a refusal

As always, the wire comes first. The call is an ordinary `tools/call`. Revision 2026-07-28 has no `initialize` and no session, so the request brings its protocol revision and the client's capabilities along in `_meta`.

<details>
<summary>Show the request</summary>

[`refusal_on_the_wire.py`](codebox) records what the SDK's client hands to its transport, which adds `jsonrpc` and `id`. The `clientInfo` is the SDK's default. The specification says that clients **should** send it.

```json
{
  "method": "tools/call",
  "params": {
    "name": "query_database",
    "arguments": {
      "sql": "WITH doomed AS (DELETE FROM users RETURNING *) SELECT * FROM doomed LIMIT 1"
    },
    "_meta": {
      "io.modelcontextprotocol/protocolVersion": "2026-07-28",
      "io.modelcontextprotocol/clientInfo": {
        "name": "mcp",
        "version": "0.1.0"
      },
      "io.modelcontextprotocol/clientCapabilities": {}
    }
  }
}
```

</details>

The tool that answers is in [`query.py`](codebox):

```python
@mcp.tool(
    title="Run a read-only SQL query",
    annotations=READ_ONLY,
)
async def query_database(sql: str) -> Annotated[CallToolResult, QueryResult]:
```

This return type is how the software development kit (SDK) marks a tool that sometimes builds its own result. `QueryResult` supplies the output schema. A successful read returns a plain `QueryResult`, and a refusal returns a `CallToolResult`. The body begins with the validator:

```python
    try:
        plan = validate_read_query(sql, max_rows=MAX_ROWS)
    except SecurityError as exc:
        # Refused. No pool was touched, no connection was acquired.
        log.info("query refused: %s", exc)
        return tool_error(
            QueryResult(
                ok=False,
                executed_sql="",
                row_count=0,
                error=f"Refused by the SQL validator: {exc}",
            )
        )
```

Every refusal in the project goes through `tool_error()`, which keeps the structured data and sets the flag:

```python
    body = asdict(result)
    return CallToolResult(
        is_error=True,
        structured_content=body,
        content=[TextContent(type="text", text=json.dumps(body, indent=2))],
    )
```

![A left-to-right pipeline for one query_database call. A strip of seven chips names the checks in order: one statement, root is a query, no nested write, no SELECT INTO, no row lock, no blocked name, and LIMIT, clamped. Failing any of them drops to a refusal carrying ok false, an empty executed_sql and isError true that never touches a pool. Past the checks, the statement is regenerated from the parse tree, parsed again and compared, a connection is acquired from the read-only pool, the rows are fetched, values are coerced so NUMERIC becomes a string, and a structured result is returned. A second failure branch shows PostgreSQL itself refusing with permission denied or a statement timeout.](diagrams/02-query-pipeline.svg)

*The checks come before the pool. What runs is built from the parsed statement.*

Three decisions in this pipeline deserve a reason.

**The checks run before anything is acquired.** A refused statement never gets near a connection.

**A refusal is a result, not a protocol error.** The [Tools page](https://modelcontextprotocol.io/specification/2026-07-28/server/tools) says that clients **should** pass tool execution errors to the model, so that it can correct itself, and that protocol errors are less likely to lead to a recovery. Here is the refusal as it came back:

```
resultType: "complete"
isError: true
_meta: {"io.modelcontextprotocol/serverInfo": {"name": "postgres-analyst", "version": ""}}
structuredContent:
{
  "ok": false,
  "executed_sql": "",
  "row_count": 0,
  "columns": [],
  "rows": [],
  "notice": "",
  "error": "Refused by the SQL validator: A nested DELETE appears inside this statement. A CTE or subquery cannot carry a mutation past this layer."
}
content[0] is one text block carrying the same object: True
```

The flag is for the host, and the `error` sentence is for the model. The `version` is empty because the project never gives one to `MCPServer`.

**The caller learns what really ran.** `executed_sql` is the statement as the server rebuilt it. Section 6 explains why the two can differ.

### A table name cannot be a parameter

The second tool, `sample_table`, shows a few rows of one table, because "show me what is in this column" does not deserve a hand-written query. It is also where an injection would live. PostgreSQL does not accept a table name as a bind parameter, so the name has to go into the statement's text. The caller's own text must never go there. This is `resolve_table_name` in [`schema.py`](codebox):

```python
    row = await conn.fetchrow(_TABLE_EXISTS_SQL, INTROSPECTED_SCHEMA, table)
    if row is None:
        raise LookupError(
            f"There is no table named '{table}' in the {INTROSPECTED_SCHEMA} schema."
        )
    return row["table_name"]
```

The caller's text is looked up in `information_schema.tables`, as a bind parameter. The query is then built from the name that the database handed back, so the list of real tables is the allowlist. Views are not on it, and a request for one is refused. `sqlglot` quotes that name, and the limit becomes a number with `max(1, min(int(limit), MAX_SAMPLE_ROWS))`, where `MAX_SAMPLE_ROWS` is 100. Neither value can carry syntax.

The project's injection test sends three names, among them `users"; DROP TABLE users; --`. It expects `ok: false`, the words "no table named", and an empty `executed_sql` each time. It needs a database, so it is skipped without one.

## 6. The validating SQL layer, and its honest limits

Every function in [`security.py`](codebox) takes a text and needs nothing else. It parses the text with `sqlglot` in the PostgreSQL dialect, which gives an **abstract syntax tree** (AST): the statement as nested nodes, such as a `Select` that contains a `Table` and a `Limit`. The checks then walk through the nodes.

An earlier version searched the text instead, with `if func in sql.lower()` for each function on a **blocklist**, a list of names that are refused. That rule refuses this:

```sql
SELECT * FROM users WHERE full_name = 'pg_sleep' LIMIT 1
```

Nothing is called here. `pg_sleep` is a piece of text, and a customer with an unlucky surname is not an attacker. The tree knows the difference. [`validator_cases.py`](codebox), which runs every statement of this section against `sqlglot` 30.13.0, shows that this one passes unchanged.

Looking only at the first word would not help either. PostgreSQL really executes this statement, whose root is a `Select`:

```sql
WITH doomed AS (DELETE FROM users RETURNING *) SELECT * FROM doomed LIMIT 1
```

The walk finds the `Delete` below that root, and refuses:

```
root type  = Select
walk types = ['CTE', 'Delete', 'From', 'Identifier', 'Limit', 'Literal', 'Returning', 'Select', 'Star', 'Table', 'TableAlias', 'With']
```

### The checks in order

`validate_read_query` first refuses a text of more than 5,000 characters, and it stops a parse after 20,000 steps, because every other call waits meanwhile. Then it runs seven checks:

| Check | What it refuses |
|---|---|
| `parse_single_statement` | more than one statement, text that does not parse, an opaque node (Section 7), a backslash in an `E'...'` string, a number such as `1_000` |
| root type | anything that is not `Select`, `Union`, `Intersect`, or `Except` |
| `reject_nested_mutations` | any of thirteen mutation node types below the root |
| `into` | `SELECT ... INTO`, a write in a `SELECT`'s clothes |
| locking clause | `FOR UPDATE`, `FOR SHARE`, and the other row locks, anywhere in the tree |
| `check_dangerous_functions` | 78 names, anywhere outside a string, because `(30::float8).pg_sleep` is a call too |
| `enforce_limit` | a missing `LIMIT`, a `LIMIT` that is not a plain number; more than 1,000 rows is reduced |

A row lock is on the list because it can keep others from changing the row until the transaction ends.

<details>
<summary>Show five refusals</summary>

```
'SELECT 1 LIMIT 1; DROP TABLE users;'
  -> Submit one statement at a time. This parsed as 2 statements, which is the shape of
     a chained-statement attack.
'SELECT * FROM users'
  -> Every query must carry a LIMIT of at most 1000 rows. Add 'LIMIT n' to the
     statement.
'SELECT pg_sleep(30) LIMIT 1'
  -> The name 'pg_sleep' is not allowed. It is on the list of functions that can stall,
     lock, write, read files, or run SQL that this check cannot see.
'SELECT * INTO evil FROM users LIMIT 1'
  -> SELECT ... INTO creates a new table. Refused on the read path.
'SELECT * FROM users LIMIT 1 FOR UPDATE'
  -> A locking clause (FOR UPDATE, FOR SHARE) takes row locks, which is not a read.
     Refused on the read path.
```

</details>

**A missing `LIMIT` is refused, not added.** A model can write `LIMIT 50` itself, and a query that returns something other than what was written is worse than an error that names the repair. A `LIMIT` that is too large is reduced, because the intention is clear, and a `notice` tells the caller. If every column is a plain aggregate of PostgreSQL, one row comes back, and the rule asks for no limit. With groups, it does:

```
'SELECT * FROM users LIMIT 100000'
  -> allowed, runs as 'SELECT * FROM users LIMIT 1000'  limit=1000 clamped=True
'SELECT count(*) FROM users'
  -> allowed, runs as 'SELECT COUNT(*) FROM users'  limit=None clamped=False
'SELECT country, count(*) FROM users GROUP BY country'
  -> Every query must carry a LIMIT of at most 1000 rows. Add 'LIMIT n' to the
     statement.
```

> **Find the mistake.** A colleague writes in the review: "Every query needs a `LIMIT` of at most 1,000, and a count returns one row. So no single call can bring more than a thousand addresses into a conversation." What have they missed?

<details>
<summary>Show the mistake</summary>

**One row can hold a whole column.** `string_agg` is an aggregate too, and it joins every address into one text:

```
"SELECT string_agg(email, ',') FROM users"
  -> allowed, runs as "SELECT STRING_AGG(email, ',') FROM users"  limit=None clamped=False
```

`json_agg` does the same for whole rows, even under `LIMIT 1`. The rule counts rows. It does not measure data.

</details>

So this limit is a brake for careless queries. How much one call can carry away depends on what the role may read.

> **Tip.** Refusals are part of the design: a missing `LIMIT`, a `VACUUM`, or an `EXPLAIN` comes back with a sentence that names the rule. If a legitimate need is refused again and again, give it a tool of its own, and leave the validator as strict as it is.

### What runs is rebuilt from the tree

The validator does not pass the original text on. In `render()`, it writes a new statement from the tree:

```python
        sql = statement.sql(dialect=PlainPostgres, comments=False)
        same = parse_single_statement(sql) == statement
```

Without `comments=False`, `sqlglot` copies comments through, and a comment is a good place to hide text from somebody who only skims. That matters more in [post 14](mcp-014), where a person approves the statement. This comment does not survive:

```
'SELECT   1 /* ; DROP TABLE users */ LIMIT 1  '
  -> allowed, runs as 'SELECT 1 LIMIT 1'  limit=1 clamped=False
```

The writing can go wrong, too. A doubled quote stands for one quote, so to PostgreSQL everything from `1` to `--` is one harmless text here:

```
"SELECT INTERVAL '1'' , refresh_totals() --' LIMIT 1"
  -> allowed, runs as "SELECT INTERVAL '1'' , refresh_totals() --' LIMIT 1"  limit=1 clamped=False
     sqlglot alone would write: SELECT INTERVAL '1' , refresh_totals() --' LIMIT 1
```

`sqlglot` 30.13.0 forgets the doubling. The text ends early, and a call is loose. Our version of the dialect, `PlainPostgres`, turns this and other rewriting off. **But check what will really run, not only what came in.** `render()` parses its own text again and refuses it unless the tree is the same and every string, quoted name, and operator is still there. That refuses some legal queries too, such as `data -> key`.

There is a limit: `sqlglot` checks `sqlglot` here, and it is not PostgreSQL's own parser. What it misreads both times gets through: `full_name::string` runs as `full_name::TEXT`, even where `string` is a type of your own. So the read-only role protects the data, and not this check. `executed_sql` shows the caller what ran.

## 7. When the parser gives up without saying so

Now for the slip that the attendant could not read. `sqlglot` does not know every statement of PostgreSQL. Take a `DO` block, a piece of code that runs at once:

```sql
DO $$ BEGIN PERFORM pg_sleep(30); END $$
```

> **Predict first.** `pg_sleep` is the first name on our blocklist, and this block would call it. We parse the block and give the result to the blocklist check alone. What does the check report?
>
> - **A.** That `pg_sleep` is not allowed, because the name is in the statement.
> - **B.** Nothing. It finishes without a complaint.
> - **C.** It never runs, because the parser raises an error first.

<details>
<summary>Check your prediction</summary>

**B.** `sqlglot` logs a warning, wraps the raw text in one opaque node, and carries on. The check skips strings, and the body of the block is a single string. A would be right for a search in the text, and we gave that up for good reasons. C is what a careful reader expects, and it happens only with text that `sqlglot` rejects outright.

</details>

The opaque node has the type `exp.Command`. The warning goes to the log, which here means standard error, and nothing in a tool's body sees it. [`validator_cases.py`](codebox) prints what each check makes of such a tree, for this statement and a second one:

```
'DO $$ BEGIN PERFORM pg_sleep(30); END $$'
    sqlglot logged    : 'DO $$ BEGIN PERFORM pg_sleep(30); END $$' contains unsupported syntax. Falling back to parsing as a 'Command'.
    type(tree)        = Command
    walk types        = ['Command', 'Literal']
    names to check    = ['do']
    the blocklist and nested-mutation checks raise nothing
    a read root?      = False
    enforce_limit()   : refuses, Every query must carry a LIMIT of at most 1000 rows. Add 'LIMIT n' to the statement.
'EXPLAIN ANALYZE DELETE FROM users'
    sqlglot logged    : 'EXPLAIN ANALYZE DELETE FROM users' contains unsupported syntax. Falling back to parsing as a 'Command'.
    type(tree)        = Command
    walk types        = ['Command', 'Literal']
    names to check    = ['explain']
    the blocklist and nested-mutation checks raise nothing
    a read root?      = False
    enforce_limit()   : refuses, Every query must carry a LIMIT of at most 1000 rows. Add 'LIMIT n' to the statement.
```

`VACUUM FULL users` and `CALL do_it()` give the same tree. The second statement above is the worse one. `EXPLAIN ANALYZE` executes the statement that it measures, so the `DELETE` would really run.

**A check that finds nothing and a check that can see nothing return the same answer.** Every check that looks for something inside the tree passed, because there was no inside.

The last lines of each entry show what would still have refused these statements here. The root is not one of the four read types, and there is no `LIMIT`. Both are luck. If the root check listed the types to refuse, a `Command` would pass it, and the `LIMIT` rule would be the last one standing, for a reason that has nothing to do with safety. So [`security.py`](codebox) refuses the opaque node by name, as soon as it has a tree, on the read path and the write path alike:

```python
    if isinstance(statement, exp.Command):
        raise SecurityError(
            "The parser could not model this statement and fell back to an "
            "opaque command node, so none of the safety checks could look "
            "inside it. Refused."
        )
```

`exp.Command` is also one of the thirteen mutation types, so an opaque node deeper in a statement is refused too. [`refusal_on_the_wire.py`](codebox) sends all four statements to `query_database`. Each comes back with `ok: false`, an empty `executed_sql`, and the same error:

```
error: Refused by the SQL validator: The parser could not model this statement and fell back to an opaque command node, so none of the safety checks could look inside it. Refused.
```

![Two panels. The left panel shows a statement selecting every email address and full name from the users table with a limit of one thousand passing all seven checks and being allowed, labelled up to a thousand rows of personal data, with the caption that nothing here is a bug. The right panel shows an anonymous DO block calling pg_sleep parsed into an opaque Command node with only a string literal below it, the tree-reading checks marked with flat dashes because there is nothing to inspect, and two endings side by side: the blocklist holds pg_sleep and saw nothing, while this server refuses the opaque node on sight.](diagrams/03-what-the-validator-cannot-see.svg)

*Left, the checks see everything and pass, and the result may still be a data breach. Section 10 returns to that one. Right, they pass because they cannot see.*

The rule has a cost, and we accept it on purpose: **valid PostgreSQL gets refused**. `VACUUM`, `CALL`, `EXPLAIN`, and `DO` are all legal, and this server refuses all four.

> **Watch out.** This is not only about `sqlglot`. When a parser degrades instead of failing, every check behind it degrades with it, and nobody is told. Find out what your parser does with input that it does not understand. If it returns something opaque, refuse the opaque thing.

## 8. The database role is the real control

Everything so far is a filter, and each part of it can be wrong in its own way:

- The blocklist names 78 functions that were known to be dangerous when it was written. PostgreSQL and its extensions ship new ones, your colleagues write their own, and the list does not update itself.
- Names lie. What looks like a table can be a view, and the view can call a `SECURITY DEFINER` function, which runs with the rights of its owner. The parser sees a name.
- Cost is invisible. A three-way self join with no useful index can keep a database busy for minutes, and in the tree it looks like any cheap query.
- The validator has no idea what is sensitive.

What is left when all of that fails is [`002-readonly-role.sql`](codebox). A grant does not guess. These are its statements for the read role, without the comments and the creation of the role:

```sql
GRANT CONNECT ON DATABASE analytics TO mcp_readonly;
GRANT USAGE ON SCHEMA public TO mcp_readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO mcp_readonly;

ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT SELECT ON TABLES TO mcp_readonly;

REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE CREATE ON SCHEMA public FROM mcp_readonly;

REVOKE TEMPORARY ON DATABASE analytics FROM PUBLIC;

ALTER ROLE mcp_readonly SET default_transaction_read_only = ON;
ALTER ROLE mcp_readonly SET statement_timeout = '30s';
ALTER ROLE mcp_readonly SET idle_in_transaction_session_timeout = '60s';
```

**The grant.** The role received `SELECT` on the tables, and no `INSERT`, `UPDATE`, or `DELETE`. It owns no table and is not a superuser, so no `GRANT` that the session sends can give it the missing privileges. `ALTER DEFAULT PRIVILEGES` extends this to the future: a table that the same login creates later becomes readable for the role as well.

**The two settings.** With `default_transaction_read_only`, a stray `INSERT` fails with `cannot execute INSERT in a read-only transaction`, as the comment in the file puts it. `statement_timeout` is the answer to queries whose cost the parser cannot see, and to `pg_sleep` behind a wrapper that no list knows. PostgreSQL itself applies it, so it still works when the client has stopped listening.

But both are defaults, and a session may change them with `SET` or `set_config()`. The validator refuses both, so a filter is guarding the enforcement, and a list of names cannot be complete. Suppose that a colleague defines `refresh_totals()` tomorrow, and that it calls `set_config`:

```
'SELECT refresh_totals() LIMIT 1'
  -> allowed, runs as 'SELECT REFRESH_TOTALS() LIMIT 1'  limit=1 clamped=False
```

In this server, the damage is small. A changed `default_transaction_read_only` counts only for later transactions. And when a connection comes back, `asyncpg`'s pool sends `RESET ALL`, which restores the role's defaults. Do not build on that luck: it ends as soon as somebody runs two statements on one connection.

**What each of them covers.** The grant protects your tables, and no session can widen it. But a table is not the only thing that can be written. PostgreSQL ships functions such as [`lo_create`](https://www.postgresql.org/docs/17/lo-funcs.html), which creates a large object, a kind of file inside the database. Every role may execute it by default. The validator knows this name, but not the name of a function that wraps it, and then only the read-only setting refuses. So you need both.

**The two revokes that people skip.** On PostgreSQL 14 and earlier, everybody may by default create tables in the schema `public`, so "read-only" quietly includes "can make new tables". The compose file runs PostgreSQL 17, where a new database no longer allows this, so the line is easy to leave out of a script that later meets an older server. `REVOKE TEMPORARY` does the same for temporary tables.

> **Watch out.** Your own functions can also get past the grant. By [default](https://www.postgresql.org/docs/17/ddl-priv.html), every role may execute every new one. If it is `SECURITY DEFINER` and writes to a table, it does so with its owner's rights, and again only the read-only setting is left. The seeded database has no such function. In yours, look for one and revoke `EXECUTE`.

### Two tests that go around the filter

Two tests prove that this layer exists without the Python. They skip the validator and use the pool directly, as a bug in the query path would. The first sends `SELECT lo_create(0)`, which the grants allow, so only the setting can refuse it. The second tests the grant. From [`test_server.py`](codebox):

```python
    async with Client(mcp), database.db.read_connection() as conn:
        await conn.execute("SET default_transaction_read_only = off")
        transaction = conn.transaction()
        await transaction.start()
        try:
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                await conn.execute("DELETE FROM orders WHERE id = 1")
        finally:
            await transaction.rollback()
```

Both need a live PostgreSQL, so they are among the thirteen tests that are skipped when `DATABASE_URL` is unset.

> **Find the mistake.** A colleague wants to replace both tests with one: "I send a plain `DELETE` to the read pool and accept any refusal. If that passes, the setting and the grant both work." What does their test not tell them?

<details>
<summary>Show the mistake</summary>

**Which layer refused.** PostgreSQL 17 checks the read-only setting before the privileges, so the setting answers, and nobody asks the grant. A role that had been given `DELETE` by accident would pass. That is why the test above switches the setting off first, and why each test expects one particular error.

</details>

The tests can also tell you that the layer is missing. If the second one fails with `DID NOT RAISE`, your `DATABASE_URL` names a role that may write, typically the `postgres` superuser of the compose file. Every filter still works, and the control is not there. Point the address at `mcp_readonly`.

## 9. Structured results

A tool that returns a formatted text makes the model take it apart again. Here every tool returns a dataclass. The SDK makes an `outputSchema` from the return type and puts the object into `structuredContent`, which Python calls `structured_content`. One text block carries the same object as JSON, for clients that read only `content`.

```python
@dataclass
class QueryResult:
    """The result of a read.

    The class-body annotations are load-bearing. A class that only assigns
    attributes in `__init__` has no type hints for the SDK to read, and the
    tool ships with `outputSchema: null` and no warning at all.
    """

    ok: bool
    executed_sql: str
    row_count: int
    columns: list[str] = field(default_factory=list)
    rows: list[dict[str, Any]] = field(default_factory=list)
    notice: str = ""
    error: str = ""
```

[Post 06](mcp-006) shows the failure that the docstring describes, and [post 12](mcp-012) has the test that catches it. This project runs that test on every tool.

PostgreSQL also returns types that JSON does not have, and `jsonable()` translates them. The first branch after the simple types is the interesting one:

```python
    if isinstance(value, decimal.Decimal):
        # str, not float. A NUMERIC column is exact and float is not, and
        # silently losing precision on a money column is a bad way to find out.
        return str(value)
```

[`published_surface.py`](codebox) passes one value of each awkward type through it:

```
  Decimal      -> '639.98'
  datetime     -> '2026-07-24T09:30:00+00:00'
  date         -> '2026-07-24'
  timedelta    -> '2 days, 3:00:00'
  UUID         -> '12345678-1234-5678-1234-567812345678'
  IPv4Address  -> '192.0.2.10'
  bytes        -> '<16 bytes>'
```

Dates and times follow ISO 8601, the international standard. An interval keeps Python's own spelling. Bytes become a count.

A row is an object, and an object keeps one value for each name. So two columns called `id` give an error that asks for `AS`.

<details>
<summary>Show everything that the server publishes</summary>

`write_database` and `postgres://audit` belong to [post 14](mcp-014). While `ENABLE_WRITES` is off, the write tool only reports that it is disabled.

```
tool query_database
  input properties : ['sql']
  output schema    : QueryResult, required ['ok', 'executed_sql', 'row_count', 'columns', 'rows']
  annotations      : readOnlyHint=True destructiveHint=False idempotentHint=True openWorldHint=False
tool sample_table
  input properties : ['table', 'limit']
  output schema    : TableSample, required ['ok', 'table', 'executed_sql', 'row_count', 'columns', 'rows']
  annotations      : readOnlyHint=True destructiveHint=False idempotentHint=True openWorldHint=False
tool write_database
  input properties : ['sql', 'dry_run']
  output schema    : WriteResult, required ['status', 'operation', 'table', 'executed_sql', 'affected_rows', 'audit_id', 'detail']
  annotations      : readOnlyHint=False destructiveHint=True idempotentHint=False openWorldHint=False
resources: ['postgres://audit', 'postgres://relationships', 'postgres://schema']
templates: ['postgres://schema/{table}']
```

</details>

Both read tools carry `readOnlyHint`, and the hint is honest. It enforces nothing: clients **must** treat annotations as untrusted unless they come from a trusted server. What keeps these tools to reading is the pool that they borrow from, and the role behind it.

## 10. Testing the security layer, including what it allows

Without a database, the project's tests end like this:

```
........................................................................ [ 31%]
........................................................................ [ 62%]
........................................................................ [ 94%]
sssssssssssss                                                            [100%]
216 passed, 13 skipped in 4.33s
```

The split by file shows the design. The times vary by machine:

```text
tests/test_security.py   156 passed in 3.05s
tests/test_server.py     60 passed, 13 skipped in 2.93s
```

The 156 tests in [`test_security.py`](codebox) need no database, no event loop, and no server. The thirteen skips need a live PostgreSQL. Most of the other 60 drive the server in memory, refusals included, because a refusal never reaches a pool.

The part to copy is the end of [`test_security.py`](codebox): five tests for things that the validator **allows**. This is the first, and the most important one:

```python
def test_a_full_table_read_of_sensitive_data_is_perfectly_valid_sql():
    """The validator has no concept of "sensitive". Column-level policy is a
    database concern, not a parser concern."""
    plan = validate_read_query("SELECT email, full_name FROM users LIMIT 1000")
    assert plan.limit == 1000
```

This query passes every check and returns up to a thousand rows of personal data. With the `string_agg` of Section 6, it would be every address. To a parser both look like honest analysis. The other four pin down more limits:

- `test_a_where_clause_that_matches_everything_satisfies_the_where_rule`: `WHERE true` satisfies a rule of the write path.
- `test_an_expensive_query_looks_exactly_like_a_cheap_one`: a three-way self join with `LIMIT 1000` passes.
- `test_the_validator_cannot_tell_a_table_from_a_view`.
- `test_a_function_that_somebody_defines_later_is_on_no_blocklist`.

None of these is a bug. They mark the border of what a parser can know. And unlike a comment, a test complains when it stops being true.

Where the first one matters, another regular expression will not help. The answer lies in the database. The role can be given only some columns, or only some rows, which PostgreSQL calls row-level security. Or it gets a **restricted view**, which shows a selection of a table. By [default](https://www.postgresql.org/docs/17/sql-createview.html), a view reads its tables with the rights of the view's owner. So a role can hold `SELECT` on the view and nothing on the table.

## 11. Make it run: the project, the scripts, and the database

The whole project is in the [code panel](codebox). It serves stdio, which is what a desktop host starts. Four scripts print what this post quotes. Each takes a few seconds and needs no database: `DATABASE_URL` is forced to be empty, so a `.env` on the machine changes nothing.

- [`startup_modes.py`](codebox): a missing address, then a wrong one (Section 3).
- [`refusal_on_the_wire.py`](codebox): the request, the refusal, the four opaque statements, and a timeout raised by a stand-in connection (Sections 3, 5 and 7).
- [`validator_cases.py`](codebox): the validator on every statement quoted (Sections 6 to 8).
- [`published_surface.py`](codebox): tools, schemas, annotations, resources, and `jsonable()` (Section 9).

The database comes from [`docker-compose.yml`](codebox): PostgreSQL 17 on 127.0.0.1:5432, which seeds the tables and then creates both roles. Copy `.env.example` to `.env`. `DATABASE_URL` then names `mcp_readonly`, writes stay off, and the thirteen skipped tests run.

> **Watch out.** Two things surprise people here. With a `.env` in place, a stopped container makes the thirteen tests fail instead of skipping: start it, or move the `.env` aside. And a change in `sql/` has no effect at first, because the image runs those files only when its data volume is new. Removing the volume and starting again creates a new one, and deletes the data in the old one.

A fifth script, [`against_postgres.py`](codebox), needs the container. It tries both resources and both read tools. Then it sends a `DELETE` straight to the read pool, twice. The second time it first switches `default_transaction_read_only` off, so that the grant alone has to refuse. It changes nothing.

We do not quote its output here. What this page says about PostgreSQL's own refusals is what the project's database tests assert, and you can run them yourself.

## Case file: the table that nobody meant to show

You know the layers. Now something has got past them. The company below is invented.

A cheese wholesaler supplies 340 shops. Its sales analyst works with an assistant that is connected to our server, on the company's own database. Two years ago, the administrator's login ran the role file from Section 8, once.

This morning the analyst asks which shops buy less than last year, and why. The assistant reads `postgres://schema`, finds a table called `payment_notes`, and fetches 300 rows. One note says that a shop's owner is seriously ill and cannot pay before spring. The analyst never knew that this table existed. In March, somebody in accounts had asked the administrator to load a spreadsheet, and it was loaded with the administrator's login.

> **Case question 1.** The table is much younger than the role file. How did the assistant's role get the right to read it?
>
> - **A.** Through the line in the role file that gives it `SELECT` on later tables.
> - **B.** Through a gap in the validator, which should have refused this table.
> - **C.** Through the schema resource, which told the model the table's name.

<details>
<summary>Check your answer</summary>

**A.** `ALTER DEFAULT PRIVILEGES` covers the tables that the same login creates later, and the administrator's login created this one. The validator worked as designed, because it does not know what is sensitive. The resource gave no rights, because it lists only what the role can already read.

</details>

> **Case question 2.** What do you change first?
>
> - **A.** Teach the validator to refuse every statement that names `payment_notes`.
> - **B.** Take the table out of the schema resource, so that no model hears of it.
> - **C.** Take the role's `SELECT` on this table away, and the default for later ones.

<details>
<summary>Check your answer</summary>

**C.** The database then refuses the read, whoever writes the query, and the table leaves the schema resource by itself. You need both halves: a changed default does not touch tables that exist, and the revoke does not touch the next spreadsheet. A stops one name, and a view over the same table has another. B hides the table from polite models, and a guessed name still works.

</details>

> **Case question 3.** Sales does need to know which shops pay late. Accounts builds an ordinary view, `late_payers`, with two columns: the shop, and the days overdue. What do you give the role?
>
> - **A.** `SELECT` on the view and on `payment_notes`, because the view reads from it.
> - **B.** `SELECT` on the view alone.
> - **C.** `SELECT` on both, and a note in the tool's description to use only the view.

<details>
<summary>Check your answer</summary>

**B.** An ordinary view reads its table with the rights of its owner, so the role needs nothing on `payment_notes`. With A the notes are open again, and the view protects nobody. C adds a polite request to A. A model may follow it, and nothing makes it.

</details>

<details>
<summary>Close the case</summary>

Today the role loses the table and the default, and gets the view. From now on somebody grants each table by name. And because the default has been at work for two years, somebody lists every other table that the role can read. The rows that were read do not come back: they are in the conversation, and with a hosted model they went to its provider. So the person responsible for data protection has to hear of it today. Nobody attacked anything. Every layer did as it was told.

</details>

## Common pitfalls

A last look at the traps, each of which you have now met:

1. Treating the validator as the boundary, when it only reduces how often the database has to say no. Build [`002-readonly-role.sql`](codebox) first.
2. Trusting a parser that gives up politely, so that every check runs and sees nothing.
3. Searching the text for forbidden names, which refuses a customer called `pg_sleep` and misses the same function behind a wrapper.
4. Judging a statement by its first word, although a `DELETE` can hide in a CTE.
5. Reading keys through `information_schema` with a role that holds only `SELECT`, and believing the empty answer.
6. Pasting a table name from a tool's argument into a statement, instead of the name that the database hands back.

## Further reading

- Specification, [*"Tools"*](https://modelcontextprotocol.io/specification/2026-07-28/server/tools), revision 2026-07-28: protocol errors and tool execution errors, and the rule that annotations are untrusted.
- Specification, [*"Resources"*](https://modelcontextprotocol.io/specification/2026-07-28/server/resources), revision 2026-07-28: why the schema is context that the application attaches.
- [PostgreSQL roles and privileges](https://www.postgresql.org/docs/17/user-manag.html): login roles, `GRANT`, and what a role may do.
- PostgreSQL documentation, [*Client Connection Defaults*](https://www.postgresql.org/docs/17/runtime-config-client.html): `statement_timeout` and `default_transaction_read_only`, which a session can override.
- [`sqlglot`](https://github.com/tobymao/sqlglot): release 30.13.0 produced every parse quoted here, including the fallback to `Command`.
- [`asyncpg`](https://magicstack.github.io/asyncpg/current/): the pool and its `command_timeout`.
- Willison, S. [*"The lethal trifecta for AI agents"*](https://simonwillison.net/2025/Jun/16/the-lethal-trifecta/) (2025-06-16): the post that named the trifecta.
- Willison, S. [*"Supabase MCP can leak your entire SQL database"*](https://simonwillison.net/2025/Jul/6/supabase-mcp-lethal-trifecta/) (2025-07-06): the same three ingredients, in a real MCP server for a database.
- [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk), release 2.3.0: `MCPServer`, `Client`, and the output schema built from a return type.

## What to read next

- **[Post 14 - Project 1: Writes, transactions, and an audit trail](mcp-014):** the same server learns `INSERT`, `UPDATE`, and `DELETE`, with a person who approves each change and a record that commits together with it.
- **[Post 19 - Security: the attacks the protocol does not stop](mcp-019):** the attacks that a good SQL validator does nothing about, starting with the prompt injection that chose the query.
