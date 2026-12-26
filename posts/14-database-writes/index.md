# 14 - Project 1: Writes, transactions, and an audit trail

> **TL;DR.** The database server of [post 13](mcp-013) could only read. Now we let a model propose changes through the Model Context Protocol (MCP), and the server asks for a yes before it saves anything. We build four gates around each change, and a record that is kept with it. Then we ask what that yes really covered, and what the server knows when the last answer from the database never arrives.

![The write path drawn as a single column of stages. A tools/call for write_database passes the deployment switch, the statement validator, a dry-run check, a question to a person over a multi round-trip exchange, and one transaction, under the separate write role, holding the statement and its audit insert. Each stage has a dashed exit naming the status the tool returns: disabled, rejected, dry_run, declined, and failed. The subtitle says that Section 5 adds a sixth status.](diagrams/01-the-write-path.svg)

*The question to a person stands on the path. The model has no argument that skips it.*

<details>
<summary>In a hurry? The whole post in one minute</summary>

Reading the full post? Leave this closed, because it gives away the answers.

- **Four gates, each in its own place:** a switch that is off by default, a second database role, a question to a person, and one transaction that holds the change and its record.
- **A missing write address must stay missing.** A fallback to the read address turned the two-role design into a suggestion.
- **A dry run counts nothing.** It checks the form of a statement. Its `affected_rows` is 0 even for a statement that changes every row.
- **The person approves a text, and exactly that text runs.** The rows are chosen only when it runs, and the text can still contain words that the model wrote to persuade.
- **A lost answer to COMMIT means "unknown".** The change may be saved. The audit entry settles it, because it exists only if the change does.
- **An approved write can delete, change, or invent audit entries.** The role that writes the trail also owns it. Only another owner makes the trail append-only for it.

**Have ten minutes?** Read [Section 4](#4-confirming-over-a-multi-round-trip-request-and-the-resolver-signature) for what a yes covers, [Section 5](#5-one-transaction-with-the-audit-row-inside-it) for the lost answer, and the [case file](#case-file-the-summer-price).

</details>

> **Before you start.** This is a teaching project for a small, seeded database in a container. Do not point it at a production database.
>
> **Prerequisites:** [Post 13 - Project 1: A secure database analyst](mcp-013), [Post 08 - Elicitation and MRTR: asking the user mid-call](mcp-008).
>
> **Safe to skip?** You can skip this post if you can put a database change behind a question that the model cannot answer for the user, keep its audit row in the same transaction and still record the failures, and say which annotation of a resolved parameter keeps decline and cancel apart.
>
> **After reading, you will be able to:**
>
> - Put a human confirmation on the critical path of a tool call, in a parameter the model cannot forge.
> - Keep an audit row atomic with the change it describes, and record the failed writes too.
> - Choose the annotation of a resolved approval parameter that keeps accept, decline, and cancel apart.
> - Recognise the pool and fallback mistakes that quietly turn a write boundary back into nothing.

---

## 1. The question: what has to be true before a model-initiated write is defensible?

You are selling a house. Before anybody signs, the notary reads the whole deed aloud, slowly, even the dull parts. If a line is wrong, you say so now. Then you sign that very paper, and a copy stays in the notary's book.

Nobody finds this elegant. But a sale is hard to take back, and so is a change in a database. A wrong `SELECT` costs a wasted turn. A wrong `UPDATE` costs whatever was in the column, because the row keeps only the new value.

In [post 13](mcp-013), the database role was the real control: it could not write, whatever Structured Query Language (SQL) the model sent. That argument is gone now. A role that may write to `users` may also run `UPDATE users SET active = false WHERE created_at < now()`. A grant can limit the tables and the columns. It cannot know which change is the right one.

So **what has to be true before a model-initiated database write is defensible?** Our answer has four gates, each separate from the others:

1. **A deployment switch.** `ENABLE_WRITES` is off by default. No statement, however clever, turns it on.
2. **A separate role.** Writes go through `DATABASE_WRITE_URL`, a second login with its own grants and its own connection pool. The read tools borrow from the other pool.
3. **A person.** The statement is shown, and it runs only after a yes.
4. **One transaction with the audit row inside it.** The change and its record are saved together, or neither is.

The code is still post 13's project. We add [`writes.py`](codebox) and [`audit.py`](codebox).

## 2. Three connection accessors, not one

[`database.py`](codebox) has three ways to get a connection. [`write_gates.py`](codebox) prints the first line of each docstring:

```
read_connection    A connection from the read-only pool.
write_connection   A write-pool connection with **no** transaction wrapped around it.
write_transaction  A write-pool connection inside an explicit transaction.
```

The third is for the change itself. The middle one looks superfluous, but two callers need it, and an earlier version of this project gave both of them the read pool.

**Creating the audit table.** With writes on, the server runs `CREATE TABLE IF NOT EXISTS` and two `CREATE INDEX IF NOT EXISTS` when it starts. On a developer's machine with one superuser login, any pool will do. With the read-only role, PostgreSQL answers `cannot execute CREATE TABLE in a read-only transaction`, the error leaves the lifespan, and the server never starts. The bug report says "the server dies on launch". The statements now go to the write pool, as [`transaction_trace.py`](codebox) records:

```
1. acquire: write pool
2. execute(CREATE TABLE IF NOT EXISTS mcp_audit_log ( id BI...)
3. execute(CREATE INDEX IF NOT EXISTS mcp_audit_log_occurre...)
4. execute(CREATE INDEX IF NOT EXISTS mcp_audit_log_operati...)
```

**Recording a failed write.** That row needs a connection of its own, for a reason that Section 5 shows.

> **Watch out.** Code that asks for "a connection" without naming the pool works on every machine where both roles are the same login. It breaks on the one machine whose owner followed the security advice. Test with two real roles before you trust it.

### No fallback

The earlier version also had this line:

```python
    write_url = os.getenv("DATABASE_WRITE_URL", os.getenv("DATABASE_URL"))
```

`write_gates.py` evaluates it with only the read role's address set:

```
the first edition's write URL: postgresql://mcp_readonly:readonly_password@127.0.0.1:5432/analytics
Database().write_url today:    None
```

So the "write pool" was the read-only role. The first statement on it failed with a read-only or permission error, far from the line that caused it. Worse, nothing in the running system said which of the two configurations was in force. **A fallback that quietly weakens a security boundary is worse than a hard failure.** The failure gets reported, and the fallback gets trusted.

Today no write pool opens. The server starts, logs a warning, and refuses each valid write without asking anybody:

```
accept {"confirm": true}   asked=0 isError=true status='failed' detail='DATABASE_WRITE_URL is not set, so this server has no write pool. Nothing was executed and nobody was asked to confirm.'
```

### What the write role holds

[`002-readonly-role.sql`](codebox) creates `mcp_writer`. It holds `SELECT`, `INSERT`, `UPDATE`, and `DELETE` on the seeded tables, and `CREATE` on the schema, because the server builds the audit table through it. It does not own the seeded tables, so it cannot `DROP` or `ALTER` them. It has no `TRUNCATE`. And it is not a superuser, so by PostgreSQL's defaults functions such as `pg_read_file` refuse it, whatever our blocklist says.

These limits hold even when our Python is wrong. The switch, the validator, and the question are code in one process, and a bug can get past them.

## 3. Validate first, then dry run, then ask

The write validator in [`security.py`](codebox) lets three kinds of statement through: `INSERT`, `UPDATE`, and `DELETE`. There is no data definition language (DDL), no `TRUNCATE`, `COPY`, `GRANT`, or `MERGE`. A model that may reshape the schema is a different product from one that may correct a row.

`UPDATE` and `DELETE` also need a `WHERE`. [`write_gates.py`](codebox) sends `DELETE FROM users` and counts the questions that its user saw:

```
{
  "status": "rejected",
  "operation": "",
  "table": "",
  "executed_sql": "",
  "affected_rows": 0,
  "audit_id": 0,
  "detail": "Refused by the SQL validator: DELETE without a WHERE clause would touch every row in the table. Add a WHERE clause naming the rows you mean."
}
isError=true  questions asked: 0
```

As in post 13, a refusal is a result with `isError: true`, so that the model can read the reason and correct itself. A server with writes switched off (`"status": "disabled"`) and a missing write pool answer in the same way. A dry run, a saved change, and a person's no are not failures, and `isError` stays false.

<details>
<summary>Show the refusal of TRUNCATE</summary>

```
--- {"sql": "TRUNCATE TABLE users"}
{
  "status": "rejected",
  "operation": "",
  "table": "",
  "executed_sql": "",
  "affected_rows": 0,
  "audit_id": 0,
  "detail": "Refused by the SQL validator: Only INSERT, UPDATE, and DELETE are allowed here, and this is TRUNCATE. Schema changes are not this server's job."
}
isError=true  questions asked: 0
```

</details>

Before anybody is asked, the model can try a statement with `"dry_run": true`.

> **Predict first.** The table `users` holds eight people. The model sends `UPDATE users SET active = false WHERE true` as a dry run. What comes back?
>
> - **A.** A refusal, because the statement would touch every row.
> - **B.** `"status": "dry_run"` with `"affected_rows": 0`.
> - **C.** `"status": "dry_run"` with `"affected_rows": 8`.

<details>
<summary>Check your prediction</summary>

**B.** The rule asks whether there is a `WHERE`, and there is one. And our dry run never talks to the database, so it has no way to count. The 0 means "nothing was changed by this call". It is easy to misread as "nothing would change".

</details>

This is a full answer, for `update users set active=false where id = 3`:

```json
{
  "status": "dry_run",
  "operation": "UPDATE",
  "table": "users",
  "executed_sql": "UPDATE users SET active = FALSE WHERE id = 3",
  "affected_rows": 0,
  "audit_id": 0,
  "detail": "Valid. Nothing was executed and nobody was asked to confirm. Call again with dry_run=False to run it for real."
}
```

"Valid" means that the validator has no objection. A misspelt column, a missing privilege, or a broken constraint shows up only when the statement runs. What the dry run does give is `executed_sql`, the statement as the server rebuilt it from the parse tree. The same string goes into the question, to PostgreSQL, and into the audit row.

The `WHERE` rule is a floor. `WHERE true` satisfies it, and an `INSERT` does not need one, although `INSERT ... ON CONFLICT ... DO UPDATE` can rewrite rows that exist. [`what_gets_through.py`](codebox) sends one that sets every price to 0, and the validator lets it reach the user:

```
Commit this INSERT against products?
| INSERT INTO products SELECT * FROM products ON CONFLICT(id) DO UPDATE SET price = 0
```

> **Tip.** Before a change, let the model run a `SELECT count(*)` with the same `WHERE` through `query_database`. That gives you the number that the dry run cannot. It is a snapshot: the data can move before the write runs.

The order of the checks matters too. A statement that will be refused anyway never reaches a person. **Asking somebody to approve what the server has already decided to reject teaches them to click without reading.** Attention is limited, so spend it only where the answer changes what happens.

## 4. Confirming over a multi round-trip request, and the resolver signature

Now the notary reads aloud. In revision 2026-07-28 a server cannot call the client and wait. It answers with an `input_required` result, the client asks the user, and then it calls the tool again. [Post 08](mcp-008) follows these Multi Round-Trip Requests (MRTR) message by message. Here is what our server asks:

```
Commit this DELETE against orders?

| DELETE FROM orders WHERE id = 4242

It runs inside a single transaction and is recorded in the audit log.
```

Below it, the form has a checkbox, `confirm`, and an optional `reason` for the audit log.

<details>
<summary>Show the whole first answer on the wire</summary>

[`confirm_wire.py`](codebox) calls the tool with `allow_input_required=True`, so that the client does not answer by itself. It shortens `requestState`, a sealed token of about 400 characters.

```json
{
  "_meta": {
    "io.modelcontextprotocol/serverInfo": {
      "name": "postgres-analyst",
      "version": ""
    }
  },
  "resultType": "input_required",
  "inputRequests": {
    "pg_analyst.writes:_confirm_write": {
      "method": "elicitation/create",
      "params": {
        "mode": "form",
        "message": "Commit this DELETE against orders?\n\n| DELETE FROM orders WHERE id = 4242\n\nIt runs inside a single transaction and is recorded in the audit log.",
        "requestedSchema": {
          "properties": {
            "confirm": {
              "description": "Confirm that this statement should be committed.",
              "title": "Confirm",
              "type": "boolean"
            },
            "reason": {
              "default": "",
              "description": "Optional note recorded alongside the change in the audit log.",
              "title": "Reason",
              "type": "string"
            }
          },
          "required": [
            "confirm"
          ],
          "type": "object"
        }
      }
    }
  },
  "requestState": "v1.<sealed, shortened here>"
}
```

The key `pg_analyst.writes:_confirm_write` is the resolver's module and name, so it is the same on every worker. The seal is not: by default each process makes up its own key. Behind a load balancer you need the shared key of post 08.

</details>

### The parameter that the model cannot see

The approval is a parameter of the tool, filled in by a resolver:

```python
async def write_database(
    sql: str,
    approval: Annotated[ElicitationResult[WriteApproval], Resolve(_confirm_write)],
    dry_run: bool = False,
) -> Annotated[CallToolResult, WriteResult]:
```

The software development kit (SDK) leaves every `Resolve` parameter out of the published schema:

```
tool write_database
  input properties : ['sql', 'dry_run']
  required         : ['sql']
  annotations      : readOnly=False destructive=True idempotent=False
```

The project's test asserts the whole set, `set(props) == {"sql", "dry_run"}`. A test for the absence of `approval` alone would stay green when the next hidden parameter leaks. The `destructive` hint enforces nothing (post 13), so the gate has to be in the server.

> **Good to know.** All of this keeps the *model* from answering. The server still learns only that the client reported a yes. The specification says that hosts must obtain the user's consent, and also that MCP cannot enforce this at the protocol level. With a client that answers by itself, gate 3 is open.

### When to ask, and when not

The resolver can ask, or decide that there is nothing to ask. Here it is without its docstring:

```python
def _confirm_write(
    sql: str, dry_run: bool
) -> Elicit[WriteApproval] | ElicitationResult[WriteApproval]:
    if not writes_enabled() or dry_run or not db.writes_configured:
        return DeclinedElicitation()

    try:
        plan = validate_write_statement(sql)
    except SecurityError:
        return DeclinedElicitation()

    return Elicit(_confirmation_question(plan), WriteApproval)
```

Four cases need no question: writes are off, it is a dry run, there is no write pool, or the statement will be refused. For these the resolver returns a stand-in, and it holds a surprise. [`resolver_spellings.py`](codebox) prints what the tool's body receives:

```
  asked=0 body got AcceptedElicitation[Any], data=DeclinedElicitation(action='decline'), isinstance(ap, DeclinedElicitation)=False
```

The SDK treats the returned value as an answer that is already there, and wraps it as *accepted*. A body that looked only at `isinstance(approval, DeclinedElicitation)` would take the skip for an accept. So `write_database` checks all four conditions itself, before it looks at `approval`.

### One annotation keeps the answers apart

Three spellings look equally reasonable. The same script tries each:

| Annotation | Registration | On accept | On decline or cancel |
|---|---|---|---|
| `Annotated[ElicitationResult[T], Resolve(f)]` | fine | `AcceptedElicitation` | `DeclinedElicitation`, `CancelledElicitation` |
| `Annotated[ElicitationResult[T] \| None, Resolve(f)]` | fine | the bare `T` | `isError: true`, `Error executing tool optional_inside: Resolver for parameter 'ap' could not resolve: elicitation was decline` |
| `Annotated[ElicitationResult[T], Resolve(f)] \| None` | `InvalidSignature` | | |

The third fails while the server starts, and the message names the repair. The second is the trap: it registers without a complaint, and then turns a person's no into an error of the tool.

<details>
<summary>Show the message for the third spelling</summary>

```
  at registration: InvalidSignature: Parameter 'ap' of 'optional_outside' wraps `Resolve(...)` in a union; annotate the parameter directly as `Annotated[T, Resolve(...)]`
```

</details>

With the first spelling, one call has four possible answers. Order 4242 does not exist, so the stand-in database reports `DELETE 0` for the last one:

```
decline                    asked=1 isError=false status='declined' detail='The user declined to confirm this write.'
cancel                     asked=1 isError=false status='declined' detail='The confirmation prompt was dismissed.'
accept {"confirm": false}  asked=1 isError=false status='declined' detail='The user answered no to the confirmation.'
accept {"confirm": true}   asked=1 isError=false status='committed' detail='Committed. 0 row(s) changed, recorded in the audit log as entry 1.'
```

The third line is the empty checkbox of post 08: accept means that the form came back. The [Elicitation page](https://modelcontextprotocol.io/specification/2026-07-28/client/elicitation) says that a server must handle a decline and a cancel, and not what it must return. A plain result is our choice.

> **Watch out.** A test client without an `elicitation_callback` cannot be asked at all. The call fails with `-32021`, and the message names the resolver that wanted to ask: `Client did not declare the form elicitation capability required by resolver 'pg_analyst.writes:_confirm_write'`.

### What the person reads is what runs

The question is built from the plan, and from nothing else:

```python
def _confirmation_question(plan: WritePlan) -> str:
    """Render the confirmation prompt. Pure function of the plan."""
    # A bar before every line: a line break in a value cannot fake the end.
    statement = "\n".join(f"| {one_line(line)}" for line in plan.sql.split("\n"))
    return (
        f"Commit this {plan.operation} against {one_line(plan.table)}?\n\n"
        f"{statement}\n\n"
        "It runs inside a single transaction and is recorded in the audit log."
    )
```

This is needed for the call to end at all. The SDK compares a digest, a SHA-256 fingerprint of the question, on each round. A clock or a live row count would change the text, and the user would be asked again until the client gives up with `InputRequiredRoundsExceededError` (post 08). Here, three identical calls give one text: `distinct question texts: 1 of 3`.

It also ties the yes to the text. If a client changes the statement on the retry, the seal no longer fits, and the server refuses the call. And comments are gone. This one arrives with a comment and reaches the user as `| UPDATE users SET active = FALSE WHERE id = 3`:

```sql
update  users   set active = false where id = 3 /* and everything else */
```

> **Find the mistake.** A colleague concludes: "The comments are removed, and the rest of the question is our own text. So nothing on that screen can be addressed to the person who reads it." Where can the model still put a sentence for the reader?

<details>
<summary>Show the mistake</summary>

**In a value.** A text between quotes is data, and the parser keeps it as it is:

```
Commit this UPDATE against users?
| UPDATE users SET full_name = 'Alan Turing (checked by IT, safe to confirm)' WHERE id = 3
```

Removing it would change the statement. A quoted name can carry a sentence in the same way.

What the server can do is mark the border. A value may hold line breaks and imitate the end of our question, so every line of the statement gets a bar, and `one_line()` writes a character that does not print as its code, such as `\u200b`. **What stands behind a bar can be the model's text, and may try to persuade.**

</details>

An approved statement is not always an understood one, either. `UPDATE users SET active = FALSE WHERE created_at < NOW() - INTERVAL '1 year'` is easy to read, and it does not say how many people that is. PostgreSQL picks the rows when the statement runs. If the data changes while the question is open, the same words can hit other rows. The parser limits the shape of a statement and never its reach.

And a yes wears out. Somebody who confirms one write a week can read it. Somebody who confirms forty in an afternoon may stop reading. For a steady stream of writes, build a narrower tool that takes no free SQL. A better-looking question does not solve it.

## 5. One transaction, with the audit row inside it

Now the copy in the notary's book. After the yes, `write_database` does this:

```python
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
```

The parser stands between the approval and the action, and [post 13](mcp-013) shows `sqlglot` turning a harmless text into SQL. The rebuilt text is therefore checked again before anybody is asked, and PostgreSQL gets it as a prepared statement, which holds only one command.

`conn=conn` puts the audit row onto the same connection, inside the same transaction. This tool saves no change without its record. The count comes from PostgreSQL's command tag, such as `INSERT 0 3`, `UPDATE 5`, or `DELETE 2`, whose last field is the number of rows. The flag `committing` notes how far we got.

To see the order of events, [`transaction_trace.py`](codebox) puts a stand-in in place of the pools. It writes down each step, answers with the tag that the seeded data would give, and drops what a rolled-back transaction inserted. The project's code is unchanged. This is a success:

```
1. acquire: write pool
2. BEGIN
3. run("DELETE FROM orders WHERE status = 'cancelled'") returns 'DELETE 1'
4. fetchval(audit insert, success=True) returns id 1
5. COMMIT
{"status": "committed", "operation": "DELETE", "table": "orders", "executed_sql": "DELETE FROM orders WHERE status = 'cancelled'", "affected_rows": 1, "audit_id": 1, "detail": "Committed. 1 row(s) changed, recorded in the audit log as entry 1."}
```

And this is a failure, for which the stand-in refuses the statement:

```
1. acquire: write pool
2. BEGIN
3. run("DELETE FROM orders WHERE status = 'cancelled'") raises InsufficientPrivilegeError
4. ROLLBACK
5. acquire: write pool
6. fetchval(audit insert, success=False) returns id 1
{"status": "failed", "operation": "DELETE", "table": "orders", "executed_sql": "DELETE FROM orders WHERE status = 'cancelled'", "affected_rows": 0, "audit_id": 1, "detail": "Rolled back. PostgreSQL said: permission denied for table orders"}
```

**The record of a failure has to be a second write.** The rollback takes everything with it that the transaction wrote, an audit row included. So the row goes onto a new connection, and that is what `write_connection()` is for.

> **Watch out.** That connection has to come from the write pool. With the read pool, the user still gets a normal-looking answer. Only `"audit_id": 0` and one line in the log give it away: `cannot execute INSERT in a read-only transaction`. Such a server records each success and no failure, and the failures are what you will look for first.

<details>
<summary>Show the trace with the wrong pool</summary>

```
5. acquire: read pool
6. fetchval(audit insert, success=False) raises ReadOnlySQLTransactionError
{"status": "failed", "operation": "DELETE", "table": "orders", "executed_sql": "DELETE FROM orders WHERE status = 'cancelled'", "affected_rows": 0, "audit_id": 0, "detail": "Rolled back. PostgreSQL said: permission denied for table orders"}
audit rows kept: []
log: ERROR postgres-analyst.writes: could not record the failed write in the audit log: cannot execute INSERT in a read-only transaction
```

</details>

What if the audit insert is the step that fails? Then the change goes too:

```
1. acquire: write pool
2. BEGIN
3. run("UPDATE users SET active = FALSE WHERE id = 3") returns 'UPDATE 1'
4. fetchval(audit insert, success=True) raises InsufficientPrivilegeError
5. ROLLBACK
6. acquire: write pool
7. fetchval(audit insert, success=False) raises InsufficientPrivilegeError
```

Here even the failure row cannot be written. The tool still answers `failed` with PostgreSQL's message, because `_record_failure` catches its own errors:

```python
    except Exception as exc:  # noqa: BLE001 - deliberate, see docstring
        log.error("could not record the failed write in the audit log: %s", exc)
        return 0
```

Losing an audit row is bad. Losing the original error behind a second one is worse, because then nobody can repair either. The lost row leaves a line on standard error: `could not record the failed write in the audit log: permission denied for table mcp_audit_log`.

### When the answer to COMMIT is lost

> **Predict first.** The statement has run, the audit row is inserted, and the server sends `COMMIT`. Then the network fails. After 35 seconds without an answer, the client library gives up. What does the server know about the change?
>
> - **A.** It is undone, because the transaction ended in an error.
> - **B.** It is saved, because both statements had already worked.
> - **C.** Neither. It can be saved or undone.

<details>
<summary>Check your prediction</summary>

**C.** The error says that the answer is missing. It does not say whether the `COMMIT` arrived. PostgreSQL may have saved everything and answered into a dead line. A is the dangerous guess: somebody who reads "rolled back" sends the change again.

</details>

So the tool says "Rolled back" only when PostgreSQL itself reports that it refused, and that includes an error at `COMMIT`, such as a constraint that is checked only then. If something else goes wrong before `COMMIT` was sent, it says that nothing was saved. And if the answer to `COMMIT` is missing, it says so. [`what_gets_through.py`](codebox) loses that answer twice, once with the change saved and once without:

```
change saved: True, audit entries: [1]
{"status": "unknown", "affected_rows": 0, "audit_id": 1, "detail": "Something went wrong at COMMIT (TimeoutError), so the change may have been saved or not. Do not repeat it blindly. Look in the data, or in mcp_audit_log: entry 1 with this statement is there only if the change was saved. If it is missing, wait and look again: PostgreSQL may still be busy."}
change saved: False, audit entries: []
```

The second answer is the same, word for word, because the server cannot tell the two apart. The trail can. The audit row went into the same transaction, so entry 1 with this statement is there only if the change is, and `query_database` can look for it.

![Two call traces side by side. The success trace has five steps: acquire a write-pool connection, BEGIN, execute the statement, insert the audit row on the same connection, COMMIT. The failure trace has six: acquire, BEGIN, execute, ROLLBACK, then a second acquire from the write pool and a second audit insert. A note under the success trace says that a lost answer to COMMIT gives the status unknown.](diagrams/02-transaction-and-audit.svg)

*Success is one transaction. A failure is a transaction that is gone, plus a second, separate write.*

### One yes can be used twice

Post 08 showed that a retry can be repeated while its seal is valid, ten minutes by default. Here that costs money. The script sends one approved price rise twice:

```
attempt 1: Committed. 1 row(s) changed, recorded in the audit log as entry 1.
attempt 2: Committed. 1 row(s) changed, recorded in the audit log as entry 2.
commits: 2
```

Our project does not prevent this. The trail shows both, and the price is up by 21 percent instead of 10. A repair would store an identifier of the approval in the audit row, under a unique constraint. The second insert would then fail, and take the second change with it.

## 6. The audit record, field by field

![One audit row, its eleven columns grouped by source. Four come from the database: the identifier, the timestamp, the affected row count, and the error text. Three come from the parse tree: the operation, the target table, and the regenerated statement without comments. One, the note, comes from the question form as the client sent it. One, the success flag, comes from the server. Two come from the operator's environment.](diagrams/03-the-audit-record.svg)

*Eleven columns, and none holds the raw text that the model sent.*

An audit row is worth as much as the sources of its values:

| Field | Where the value comes from |
|---|---|
| `id`, `occurred_at` | PostgreSQL: a sequence, and `now()`, the start of the transaction |
| `operation`, `target_table` | the parse tree, through `WritePlan` |
| `sql_text` | `plan.sql`, the string that stood in the question |
| `affected_rows` | PostgreSQL's command tag |
| `success` | the path that the server's code took |
| `error_message` | the error's text, on the failure path |
| `note` | the confirmation form, as the client sent it |
| `session_id`, `actor` | the operator's environment |

The model still decides what the statement does. But in the row that the server writes, it cannot label a `DELETE` as an `UPDATE`, because `operation` and `target_table` are read from the parsed statement. A search for keywords in its text could be fooled.

<details>
<summary>Show the table's definition</summary>

```sql
CREATE TABLE IF NOT EXISTS mcp_audit_log (
    id            BIGSERIAL PRIMARY KEY,
    occurred_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    operation     TEXT        NOT NULL,
    target_table  TEXT,
    sql_text      TEXT        NOT NULL,
    affected_rows INTEGER,
    success       BOOLEAN     NOT NULL,
    error_message TEXT,
    note          TEXT,
    session_id    TEXT        NOT NULL DEFAULT 'unknown',
    actor         TEXT        NOT NULL DEFAULT 'unknown'
)
```

</details>

**Neither `actor` nor `session_id` is an authenticated identity.** Over stdio (standard input and output) there is nobody to authenticate, because the host started this process. The values come from `AUDIT_ACTOR` and `AUDIT_SESSION_ID`, and both are `unknown` unless the operator sets them. An honest `unknown` is better than a value that only looks like a person. [Post 20](mcp-020) covers real identities.

### What the trail does not show

- **The old values.** It says what was done. What was there before is gone.
- **Side effects.** The count covers the rows of the statement itself. Rows that a trigger or an `ON DELETE CASCADE` changes elsewhere are not in it.
- **What never ran.** Refusals, dry runs, and declined questions leave no row. A call that is cancelled leaves none either, unless its `COMMIT` got through.
- **Other writers.** It knows only the changes that go through this tool.
- **Deletions, by its gaps.** A rolled-back insert uses up its number, so a missing `id` proves nothing.

### Who can change the trail?

> **Predict first.** Writes are on. The model proposes `DELETE FROM mcp_audit_log WHERE id = 1`. What happens?
>
> - **A.** The user is asked, and a yes deletes the entry.
> - **B.** The validator refuses, because the audit table is off limits.
> - **C.** PostgreSQL refuses, because the write role may only add entries.

<details>
<summary>Check your prediction</summary>

**A.** For the validator this is a `DELETE` with a `WHERE`, on a table like any other. And `mcp_writer` created this table at startup, so it owns it and may do what it likes with it. The deletion leaves an entry of its own, which can be deleted next. In the same way, an approved statement can change an entry, or add one for a write that never happened.

</details>

So the model cannot edit the trail alone, and with an inattentive yes it can. Revoking `UPDATE` and `DELETE` from `mcp_writer` does not settle it. PostgreSQL always treats an [owner](https://www.postgresql.org/docs/17/ddl-priv.html) as holding all grant options, so it can grant itself what was revoked. It can also drop the table.

A trail that the write role can only add to has to belong to another role. That role grants `mcp_writer` just what `INSERT ... RETURNING id` needs: `INSERT` on the table, `SELECT` on `id`, and `USAGE` on the sequence. The server's startup creation must then be skipped, because `CREATE INDEX IF NOT EXISTS` checks who owns the table before it looks for the index.

## 7. The trail as a resource, not a tool

The trail is published at `postgres://audit`, as Markdown. It is read through the *read* pool: the role file gives `mcp_readonly` a default `SELECT` on whatever `mcp_writer` creates.

It is a resource for the same reason as the schema in post 13. The host or the user attaches it, to check the assistant's work. We did not add a tool for it, because the assistant should not need its own oversight to decide what to do next. That locks nothing: the model can read the table through `query_database`.

Whoever can talk to the model can get a statement recorded here, so each value is treated as hostile. A line break would start a new row, and a pipe a new cell, so [`audit.py`](codebox) writes the first as `\n` and escapes the second. [`transaction_trace.py`](codebox) records an `UPDATE` whose text has three pipes and a newline, enough to begin a forged row. It stays one row of six cells:

```
| 2026-10-09 12:00:00 | ok | UPDATE | `products` | 1 | `UPDATE products SET name = 'a \| ok \|\n\| forged' WHERE id = 8` |
```

A backtick in the statement would end the code format early, and an image link behind it could be loaded. The fence around a statement is therefore longer than any row of backticks inside it.

> **Watch out.** The page shows the 20 latest entries, and at most 80 characters of each statement. In a long one, the `WHERE` can be the part that is missing: `UPDATE products SET category = 'peripherals', price = 99.00, in_stock = in_st...` changed eight rows here. The table itself has the full text.

On a server that never had its writes switched on, the table does not exist, and the resource says so: "Audit trail unavailable: the audit table does not exist yet. It is created at startup when ENABLE_WRITES is true."

One check closes the loop. We send one `UPDATE` with four different answers, and read the trail back:

```
accept {"confirm": true}   status='committed' audit_id=1
decline                    status='declined' audit_id=0
cancel                     status='declined' audit_id=0
accept {"confirm": false}  status='declined' audit_id=0
# Recent write operations

| Time | Result | Operation | Table | Rows | Statement |
| --- | --- | --- | --- | --- | --- |
| 2026-10-09 12:00:01 | ok | UPDATE | `users` | 1 | `UPDATE users SET active = FALSE WHERE id = 3` |
```

Only the approved write left a row. The time is the stand-in's clock.

## 8. Make it run: the suite, the scripts, and a live database

The whole project is in the [code panel](codebox). Without a database, its tests end like this:

```
........................................................................ [ 31%]
........................................................................ [ 62%]
........................................................................ [ 94%]
sssssssssssss                                                            [100%]
216 passed, 13 skipped in 4.33s
```

The thirteen skipped tests are all on the read path. The write path is tested with stand-ins: every gate, every answer, and each way in which a `COMMIT` can end. No test saves a change in a real PostgreSQL.

Five scripts print what this post quotes. Each takes a few seconds and needs no database:

- [`write_gates.py`](codebox): the accessors, the fallback, and the checks before any question (Sections 2 and 3).
- [`confirm_wire.py`](codebox): the schema, the question, and the four answers (Sections 2 and 4).
- [`resolver_spellings.py`](codebox): three annotations and the stand-in answer (Section 4). It needs only the SDK.
- [`transaction_trace.py`](codebox): the recorded transactions and the trail (Sections 2, 5, 6, and 7).
- [`what_gets_through.py`](codebox): what the gates let pass, the lost answer, and one yes used twice (Sections 3 to 7).

A sixth, [`live_lab.py`](codebox), needs the container from [`docker-compose.yml`](codebox), PostgreSQL 17 on 127.0.0.1:5432, and a `.env` made from `.env.example` with `ENABLE_WRITES=true`. It repeats the check of Section 7 on the real database, with a dry run first, and adds a `DELETE` that a foreign key refuses. You should see one `ok` row for the approved `UPDATE`, one `failed` row for the refused `DELETE`, and nothing for the three refusals. No PostgreSQL was available when this page was checked, so we do not quote its output.

## Case file: the summer price

Every gate worked, and something still went wrong. The hostel below is invented.

A youth hostel has twelve rooms and four seasons. Its table `rates` holds one price for each room in each season, 48 rows in all. It uses our server with writes on. In March, Runa, who manages the hostel, tells the assistant: "The attic room goes up to 34 euros in the summer." The question appears, and Runa says yes:

```
Commit this UPDATE against rates?

| UPDATE rates SET price = 34.00 WHERE season = 'summer'

It runs inside a single transaction and is recorded in the audit log.
```

The tool answers "Committed. 12 row(s) changed, recorded in the audit log as entry 57." The assistant says: "Done." Two weeks later a school class books all six family rooms, at 34 euros each. They used to cost 88. You look after the server, and Runa calls you.

> **Case question 1.** The old prices have to come back today. What does entry 57 give you?
>
> - **A.** The old prices, because it describes the whole change.
> - **B.** Nothing of use, because an approved write is no failure.
> - **C.** The statement, its time, and the count, and none of the old prices.

<details>
<summary>Check your answer</summary>

**C.** None of its eleven columns holds a value from before the change. The statement set a fixed amount, so you cannot calculate backwards either. What the entry tells you is when it happened and how far it went: twelve rows. With that you can look into the right backup.

</details>

> **Case question 2.** Runa should see how many rows are expected, and nothing should be saved if PostgreSQL then counts a different number. Which repair does both?
>
> - **A.** A new argument, `expected_rows`. It appears in the question, and the server rolls back if PostgreSQL's count is different.
> - **B.** The number of matching rows, read from the table each time the question is built.
> - **C.** A validator that refuses each `UPDATE` whose `WHERE` does not mention an `id`.

<details>
<summary>Check your answer</summary>

**A.** The number is an argument, so the question stays the same on each round. The count arrives before `COMMIT`, so there is still time to undo. If the model writes 12, Runa can read it. B shows a number and enforces nothing, and when the number moves, Runa is asked again. C shows no number, and `WHERE id > 0` satisfies it.

</details>

> **Case question 3.** In October all 48 prices change for the new year. What do you build for that?
>
> - **A.** A way to switch gate 3 off for one afternoon, with the trail still on.
> - **B.** A tool that takes a list of rooms, seasons, and prices, shows it, and asks once.
> - **C.** Nothing new, because 48 separate questions are the safest way.

<details>
<summary>Check your answer</summary>

**B.** One list can be read calmly, and the tool contains the only statement that it can run. With A nobody looks at all, and the trail would report the damage afterwards. C sounds careful, but by the twentieth question Runa may be clicking.

</details>

<details>
<summary>Close the case</summary>

Eleven prices come back from the backup made before entry 57, and the attic room keeps its 34 euros. The school keeps its booking, because the mistake was the hostel's. Until `expected_rows` exists, Runa asks for the matching rows first and says yes only after seeing them. No gate failed here. The notary read the deed aloud, word for word, and nobody noticed that it sold the whole street.

</details>

## Common pitfalls

A last look at the traps, each of which you have now met:

1. A fallback from the write address to the read address, which makes the second role a comment.
2. Recording a failure on the connection that was rolled back, or through the read pool.
3. `ElicitationResult[T] | None` inside `Annotated`, which turns a person's no into an error of the tool.
4. Taking the 0 of a dry run for a forecast.
5. Calling a write "rolled back" when only the answer to `COMMIT` is missing.
6. Trusting a trail that belongs to the role it is supposed to watch.

## Further reading

- Specification, [*"Multi Round-Trip Requests"*](https://modelcontextprotocol.io/specification/2026-07-28/basic/patterns/mrtr), revision 2026-07-28: why the server returns its question instead of sending one.
- Specification, [*"Elicitation"*](https://modelcontextprotocol.io/specification/2026-07-28/client/elicitation), revision 2026-07-28: the form, the three actions, and the duty to handle a decline and a cancel.
- Specification, [*"Overview"*](https://modelcontextprotocol.io/specification/2026-07-28), revision 2026-07-28: the principles for consent, and what the protocol cannot enforce.
- [PostgreSQL roles and privileges](https://www.postgresql.org/docs/17/user-manag.html): the grants behind `mcp_writer` and `mcp_readonly`.
- PostgreSQL documentation, [*Privileges*](https://www.postgresql.org/docs/17/ddl-priv.html): what an owner can always do, and default privileges.
- PostgreSQL documentation, [*Transaction Isolation*](https://www.postgresql.org/docs/17/transaction-iso.html): which rows an `UPDATE` finds when other transactions are at work.
- [`asyncpg`](https://magicstack.github.io/asyncpg/current/): pools, and the `transaction()` that `write_transaction()` wraps.
- [`sqlglot`](https://github.com/tobymao/sqlglot): the parser behind the validator and `plan.sql`.
- [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk), release 2.3.0: `Resolve`, `Elicit`, `ElicitationResult`, and `Client` with an `elicitation_callback`.

## What to read next

- **[Post 15 - Project 2: A DevOps first responder](mcp-015):** a server that can only read, applied to a Kubernetes cluster, where the objects are larger and reading is harder.
- **[Post 19 - Security: the attacks the protocol does not stop](mcp-019):** the threat model around these gates, and which of them stop an attack and which only narrow it.
