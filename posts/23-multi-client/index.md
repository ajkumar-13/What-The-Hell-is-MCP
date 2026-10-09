# 23 - Project 4: One server, every client

> **TL;DR.** The Model Context Protocol (MCP) promises that one server works in every host, and the wire format keeps that promise: the knowledge base built here answers its probe identically over stdio and over Streamable HTTP. The six hosts in this post disagree instead about their configuration files, about the top-level key, whether a `type` field exists, which key names the transport, and how a variable is written, and they disagree about which primitives they read. The server is built once, configured for all six and connected to a plain Python client without a line of server code changing, and tested so that a host which reads only tools loses presentation and keeps every capability.
>
> **Prerequisites:** [Post 22](../22-publishing/index.md).
> **Safe to skip?** Skip it if the reader can already write a server entry for each of the six hosts from memory, explain why `POST /mcp/` and a forwarded `Host` header each break a working server, and point to the test that proves a tools-only host loses nothing.
>
> **After reading, you will be able to:**
>
> - Write a correct server entry for Claude Desktop, Claude Code, Cursor, VS Code, Gemini CLI, and Zed, and say where each host keeps its file.
> - Design a server that loses presentation but never capability on a host that supports only tools, and assert that with a test.
> - Serve the same server locally over stdio and remotely over Streamable HTTP from one code base, at the path `/mcp`.
> - Diagnose an "it will not connect" report by separating configuration faults from transport faults, using the symptom each one prints.

![One knowledge-base server box in the center offering search_docs, get_doc and list_topics. Six host cards surround it, each naming its configuration file and the top-level JSON key that file uses: mcpServers for Claude Desktop, Claude Code, Cursor and Gemini CLI, servers for VS Code, and context_servers for Zed. A seventh client, a Python script, sits below the server with no configuration file at all.](diagrams/01-one-server-five-hosts.svg)

*The same messages run down every arrow; what differs is the first line of each host's file.*

---

## 1. The question: does one server really work in every host?

A team's engineering handbook is five Markdown documents in a repository: onboarding, runbooks, architecture notes, frequently asked questions, and code snippets. Everybody knows the answers are in there. Nobody can find them, because finding them means remembering which file and then scrolling.

That makes a good fourth project for one reason above all others: **it is the kind of server every member of a team wants in a different application.** The engineer on call wants it in a terminal, the one writing code wants it in an editor, the one writing an incident review wants it in a chat window, and the engineer who automates the weekly report wants it in a script with no user interface at all.

The **host** is the application the user runs, the **client** is the protocol-speaking object inside it, one per connected server, and the **server** is what this post builds. If MCP works, this is one server and six configuration files; when a host fails to use it, the question is whether the wire format or the configuration is to blame.

The complete project is [code/23-knowledge-base/](../../code/23-knowledge-base/), and every path below that starts with `src/`, `tests/` or `clients/` is relative to it. Its suite has 51 tests, 23 in `tests/test_index.py` and 28 in `tests/test_server.py`; two of the 28, in section 6, are the real subject of this post.

### What the server does

Three tools, designed the way [post 06](../06-tools-in-depth/index.md) designs tools: typed arguments, dataclass results with an output schema, and annotations.

| Tool | What it does |
|---|---|
| `search_docs(query, limit)` | Ranks handbook **sections** against a query, with excerpts. |
| `get_doc(slug, section)` | Returns one document, or one section of one. |
| `list_topics()` | Names every document with a one-line summary. |

All three are annotated `read_only_hint=True`, `destructive_hint=False`, `idempotent_hint=True`, `open_world_hint=False`, and all three publish an output schema. `snippets/server_surface.py` connects to the server in memory and prints what a client sees:

```text
  search_docs  inputs=['query', 'limit']   outputSchema=yes  readOnly=True destructive=False idempotent=True openWorld=False
  get_doc      inputs=['slug', 'section']  outputSchema=yes  readOnly=True destructive=False idempotent=True openWorld=False
  list_topics  inputs=[]                   outputSchema=yes  readOnly=True destructive=False idempotent=True openWorld=False
```

Annotations are hints: the Tools page says clients must consider them untrusted unless they come from trusted servers, so a host may still ask before every call. A host that trusts this server can skip the confirmation for a read.

On top of the tools sit six concrete resources, two resource templates, and three prompts, the primitives of [post 07](../07-resources-and-prompts/index.md). Those are additive, and section 6 is about why that word is doing real work.

## 2. Building it once

The retrieval layer, [`src/knowledge_base/index.py`](../../code/23-knowledge-base/src/knowledge_base/index.py), imports nothing from MCP and nothing from outside the standard library. No MCP means a bad search result can be bisected without opening a client; no dependencies means the only thing installed before this server starts is the MCP software development kit (SDK).

The ranking is Okapi BM25 (BM for best matching, the ranking function of Robertson and Zaragoza's probabilistic relevance framework), written out by hand: indexing and ranking together are one class, `KnowledgeIndex`, of 114 source lines with its docstrings. The retrieval unit is a **section**, split on `##` headings, not a document. A section match tells a model that "Database failover" is the part of `runbooks.md` to read, and hands back an excerpt that proves it. `snippets/heading_boost.py` prints the size of what is being ranked:

```text
corpus: 5 documents, 36 sections, 931 distinct terms, 3,478 words
documents: architecture, faq, onboarding, runbooks, snippets
class KnowledgeIndex (indexing and BM25 ranking): 114 source lines
project _HEADING_WEIGHT = 3, k1 = 1.5, b = 0.75
```

### The heading boost, and why it exists

Raw BM25 ranks the wrong thing first for the most obvious query in the handbook. BM25's `b` parameter normalizes for length, so that a long section cannot out-score a short one merely by containing more words, and the consequence is that a short passage containing the query terms scores very well. The "Data stores" section of `architecture.md` is short and mentions "managed failover" in passing. The runbook section titled "Database failover" is thorough. With the heading counted into its section's terms once, as raw BM25 over heading and body would count it, the snippet prints:

```text
query: "database failover"
heading weight 1:
  1. [  3.86] architecture / Data stores
  2. [  3.82] runbooks / Database failover
  3. [  1.47] snippets / Database pool
heading weight 3:
  1. [  5.83] runbooks / Database failover
  2. [  3.89] architecture / Data stores
  3. [  2.13] faq / How do I get a database connection string?
```

The fix is field boosting. A section's heading is the most deliberate summary that section has, so `KnowledgeIndex` counts it into the section's term frequencies `_HEADING_WEIGHT` times, three in the project:

```python
        for position, section in enumerate(self.sections):
            tokens = tokenize(section.heading) * _HEADING_WEIGHT + tokenize(section.text)
```

Three, not thirty. On this query a weight of 30 keeps the same leader, at a score of 9.12, but the project's comment gives the reason not to go there: past a point a section matches its own title whatever its body says, which is a different wrong answer. A regression test in [`tests/test_index.py`](../../code/23-knowledge-base/tests/test_index.py), `test_the_heading_boost_beats_a_short_passing_mention`, holds the line:

```python
    hits = index.search("database failover", limit=5)
    assert hits[0].heading == "Database failover"
    assert hits[0].slug == "runbooks"
```

This belongs in a post about interoperability because **it is invisible from the protocol layer**: every host in section 3 would have shown the wrong answer, identically and without complaint.

### The server object

[`src/knowledge_base/app.py`](../../code/23-knowledge-base/src/knowledge_base/app.py) holds the one server instance, the logger, and the one loaded copy of the corpus. The corpus is read and indexed at import time, because it is a few tens of kilobytes and re-reading it per request would only make results depend on when a file was last saved. Its `instructions`, the middle of the `MCPServer(...)` call in that file, tell the model the order to use the tools in:

```python
        "Three tools, and they are meant to be used in this order:\n"
        "1. search_docs(query) ranks handbook sections against a query and "
        "returns short excerpts. Start here for anything open-ended.\n"
        "2. get_doc(slug, section) returns the full text of a document, or of "
        "one section of it. Use it after search_docs to read a promising hit in "
        "full; the slug and section come straight from the search result.\n"
        "3. list_topics() names every document. Use it when you need to know "
        "what the handbook covers before you can form a query.\n"
```

`instructions` is the closest thing MCP has to a README aimed at the model. Note what it does not mention: resources and prompts. A client that supports neither must still read these instructions and use this server correctly, and that constraint is the whole degradation strategy compressed into one paragraph. `snippets/server_surface.py` prints what a client receives:

```text
serverInfo: name='knowledge-base' title='Team Knowledge Base' version=''
protocol:   2026-07-28
instructions: 812 characters; names resources: False, names prompts: False
```

The empty `version` is the SDK's behavior at 2.3.0: `serverInfo` arrives in the result's `_meta` and carries the server's own version string, which is empty because the constructor above passes no `version=`.

Logging goes to standard error, set up once in `app.py`. Under stdio, standard output **is** the protocol channel. The SDK points file descriptor 1 at standard error while it serves, so a flushed `print()` inside a handler lands harmlessly in the log, but an unflushed one waits in Python's buffer and reaches the pipe at exit, and a flushed `print()` at import time, which is exactly where this package loads its corpus, reaches the pipe before serving starts. Either way the client reads a line that is not a frame. [Post 04](../04-transports/index.md) measures all three cases.

## 3. Six hosts, six files

Every host stores its servers in a JavaScript Object Notation (JSON) file, and for a remote server it needs a Uniform Resource Locator (URL) for Streamable HTTP, MCP's transport over the Hypertext Transfer Protocol (HTTP). Here is the whole disagreement in one table, read from each host's own configuration documentation (the six pages are in Further reading).

| | Top-level key | `type` field | stdio | Streamable HTTP | Variables |
|---|---|---|---|---|---|
| **Claude Desktop** | `mcpServers` | none | `command` + `args` | not in this file | none documented |
| **Claude Code** | `mcpServers` | optional for stdio, **required** for remote | `command` + `args` | `"type": "http"` + `url` | `${VAR}`, `${VAR:-default}` |
| **Cursor** | `mcpServers` | `"stdio"` marked required for stdio; none on the remote example | `command` + `args` | `url` | `${env:NAME}`, `${workspaceFolder}`, `${userHome}`, ... |
| **VS Code** | `servers` | **required on every entry** | `"type": "stdio"` | `"type": "http"` + `url` | `${workspaceFolder}`, `${input:id}` |
| **Gemini CLI** | `mcpServers` | **no such field** | `command` | `httpUrl` | `$VAR`, `${VAR}`, `%VAR%` on Windows |
| **Zed** | `context_servers` | none | `command` + `args` | `url` | none documented |

Six rows, four disagreements. Take them one at a time.

### The top-level key

`mcpServers` for Claude Desktop, Claude Code, Cursor, and Gemini CLI. **`servers` for VS Code's `.vscode/mcp.json`. `context_servers` for Zed.**

There is no protocol reason for this. The specification defines the messages between a client and a server and says nothing about how a host stores its list of servers, so each host chose its own key, and none can change it now without breaking every installation that already exists. VS Code shows how hosts cope: its documentation describes a second, "portable" format, a `.mcp.json` at the workspace root with a top-level `mcpServers` object, beside its own `servers` format in `.vscode/mcp.json`.

The failure is quiet. A `mcpServers` block pasted into `.vscode/mcp.json` leaves that file with no `servers` key, so there is no server in it to start, and no host documentation promises an error message for a key it does not recognize.

### The `type` field: three different rules

**VS Code requires it on every entry**, stdio included: `"type": "stdio"`, or `"type": "http"` (or `"sse"`) for a remote server.

**Claude Code makes it optional for stdio and mandatory for remote.** Its documentation says an entry with a `url` and no `type` is a configuration error, because Claude Code reads an entry with no `type` as a stdio server. It skips that server and reports:

```
MCP server "<name>" has a "url" but no "type"; add "type": "http" (or "sse" / "ws") to this entry
```

Releases before v2.1.202 reported it as `command: expected string, received undefined`. Claude Code also accepts `"streamable-http"` as an alias for `"http"`, the name the specification uses.

**Cursor's stdio field table marks `"type": "stdio"` as required, and its remote example has no `type` at all**, only `url` and `headers`.

**Gemini CLI has no `type` field.** It infers the transport from *which key carries the address*:

| Key | Transport |
|---|---|
| `command` | stdio |
| `url` | Server-Sent Events (SSE), the deprecated HTTP+SSE transport of earlier revisions |
| `httpUrl` | Streamable HTTP |

This is the most expensive trap in the table. Put a Streamable HTTP endpoint under `url` and Gemini CLI will faithfully try to speak SSE to it. Nothing in the file looks wrong: the key that carries the meaning is the one nobody thinks about. Use `httpUrl`, as the committed file does:

```json
    "knowledge-base-remote": {
      "httpUrl": "http://127.0.0.1:8000/mcp",
      "headers": {
        "Authorization": "Bearer $KNOWLEDGE_BASE_TOKEN"
      },
      "timeout": 30000
    }
```

### Remote servers in Claude Desktop are not in the file at all

**Neither guide puts a `url` entry in `claude_desktop_config.json`.** The MCP site's guide to connecting local servers documents that file for servers Claude Desktop launches itself, with `command` and `args`. Its guide to remote servers adds them as Custom Connectors, through the interface:

1. **Settings > Connectors** (`Ctrl+Comma`, or the menu icon, then **File**, then **Settings**).
2. **Add** at the top right, then **Add custom connector**.
3. Paste the server's complete URL, with its `https://` scheme and its path, and complete whatever authentication the server asks for.

That guide describes remote servers as hosted on the internet, so a connector wants an address Claude can reach, which a loopback `http://127.0.0.1:8000/mcp` is not. [`clients/claude_desktop_config.json`](../../code/23-knowledge-base/clients/claude_desktop_config.json) in this project therefore has one stdio entry and nothing else, which is the honest shape of that file.

### Variables: five syntaxes for one idea

| Host | Syntax | Notes |
|---|---|---|
| Claude Desktop | none documented | Absolute paths. For an `ENOENT` on Windows whose log names `${APPDATA}` in a path, the local-server guide's troubleshooting adds the expanded `%APPDATA%` to the entry's `env`. |
| Claude Code | `${VAR}`, `${VAR:-default}` | Expands in `command`, `args`, `env`, `url`, and `headers`. |
| Cursor | `${env:NAME}` | Plus `${userHome}`, `${workspaceFolder}`, `${workspaceFolderBasename}`, `${pathSeparator}`, `${/}`, in the same five fields. |
| VS Code | `${input:id}` | Plus predefined variables such as `${workspaceFolder}`. Declare secrets under `inputs`. |
| Gemini CLI | `$VAR` or `${VAR}` | Documented for the `env` block only. `%VAR%` also works on Windows. An undefined variable resolves to the empty string. |
| Zed | none documented | Write the value out. |

The disagreement is not just spelling. Claude Code's `${VAR}` reads a **process** environment variable. VS Code's `${input:id}` asks the **user**, through an input the file declares. Cursor's `${env:NAME}` reads the environment behind an `env:` namespace. A string copied between two of these files can parse cleanly in both and mean something different in each. Every file can also pass the server its own environment through an `env` object, which is where a credential for a stdio server belongs.

Gemini CLI's rule deserves its own line: **in the `env` block, an undefined variable resolves to the empty string.** Not an error, not the literal text: a missing credential reaches the server as an empty value. The page documents expansion nowhere else, so the `$KNOWLEDGE_BASE_TOKEN` in the committed remote entry's `headers` relies on behavior the page does not describe.

`snippets/config_files.py` reads the six committed files with a plain `json.load` and prints what each one actually uses. The Gemini CLI rows:

```text
Gemini CLI (gemini-settings.json): top-level key 'mcpServers'
  knowledge-base         type=(none)  transport key=command  variables=none
                         command: uv --directory <path> run python -m knowledge_base: True
  knowledge-base-remote  type=(none)  transport key=httpUrl  variables=['$KNOWLEDGE_BASE_TOKEN']
```

### Where the files go

| Host | Scope | Location |
|---|---|---|
| **Claude Desktop** | global | macOS `~/Library/Application Support/Claude/claude_desktop_config.json`; Windows `%APPDATA%\Claude\claude_desktop_config.json`; or **Settings > Developer > Edit Config** |
| **Claude Code** | project | `.mcp.json` in the project root |
| **Claude Code** | user | `~/.claude.json` |
| **Cursor** | project | `.cursor/mcp.json` in the project root |
| **Cursor** | global | `~/.cursor/mcp.json` |
| **VS Code** | workspace | `.vscode/mcp.json` (or the portable `.mcp.json`) |
| **VS Code** | user profile | the command palette's **MCP: Open User Configuration** |
| **Gemini CLI** | project | `.gemini/settings.json` |
| **Gemini CLI** | user | `~/.gemini/settings.json` |
| **Zed** | user settings | the command palette's **zed: open settings file** |

A `~` is the home directory on every operating system: `$HOME` on macOS and Linux, `%USERPROFILE%` on Windows. Three rows need a note.

- **Claude Desktop is documented for macOS and Windows**, with those two paths and no Linux one, and this post does not guess at one. **Settings > Developer > Edit Config** opens the file, creating it if it does not exist.
- **VS Code documents the user configuration by command, not by path**, because the file lives in the user's profile.
- **Zed's page gives the command and the `context_servers` key**, but no path.

Project-scoped files are the useful ones for a team. Commit `.mcp.json`, `.cursor/mcp.json`, or `.vscode/mcp.json` and everybody who clones the repository gets the server.

### The one command they all run

```json
{
  "command": "uv",
  "args": ["--directory", "/absolute/path/to/23-knowledge-base", "run", "python", "-m", "knowledge_base"]
}
```

`uv --directory <path> run` is what makes this survive a host that launches the server from an arbitrary working directory: `uv` resolves the project and its virtual environment from the path given, not from the current directory. `snippets/config_files.py` checks that every stdio entry in [`clients/`](../../code/23-knowledge-base/clients/) is that command with a different wrapper around it, and all six are.

Every hard-coded path in those files is a placeholder like `/absolute/path/to/23-knowledge-base`, to be replaced with a real absolute path. The Cursor and VS Code files use `${workspaceFolder}` instead, which the host expands, and the Claude Code file uses `${KNOWLEDGE_BASE_DIR:-...}` with the placeholder as its default. Relative paths fail because a host's working directory is rarely the one the author assumed, and the Claude Desktop guide's troubleshooting asks for absolute paths.

### One deliberate omission

None of the six committed files contains a `//` comment, so each parses with a plain `json.load`, as the snippet's first line confirms, and an entry pastes from one into another without surprise. The locations live in the project README instead.

## 4. Local against remote, from one process

The same code serves both transports. [Post 04](../04-transports/index.md) explained the choice; here is what it costs, which is one command-line flag:

```bash
uv run python -m knowledge_base           # stdio, what a desktop host spawns
uv run python -m knowledge_base --http    # Streamable HTTP on 127.0.0.1:8000/mcp
```

![Two columns comparing the same server run two ways. On the left, stdio: Claude Desktop, Cursor and Zed each spawn their own process with its own index, configured by an absolute path with no network. On the right, Streamable HTTP: Claude Code, VS Code and Gemini CLI share one process and one index at POST http://127.0.0.1:8000/mcp, with the measured 200 for /mcp and 307 for /mcp/. A band at the bottom holds the identical source files.](diagrams/03-local-vs-remote.svg)

*The same code, the same tools, the same schemas. Only who owns the process changes.*

Under stdio each host spawns its own copy: six hosts, six processes, six copies of the index. Over Streamable HTTP one process serves them all, the only shape that makes sense once the corpus is large or lives behind credentials. `snippets/both_transports.py` runs the project's own Python client against both and compares the output byte for byte:

```text
== over Streamable HTTP (python -m knowledge_base --http --port <a free port>) ==
transcript identical to the stdio one: True
server log: indexed 5 document(s), 36 section(s), 931 distinct term(s)
server log: serving Streamable HTTP on http://127.0.0.1:<port>/mcp
```

That is this post's central result in its smallest form: the same requests over two transports get the same answers.

### The trailing slash, measured

**The path is `/mcp`, with no trailing slash.** The Streamable HTTP page requires a server to provide a single HTTP endpoint path, the MCP endpoint, and leaves the path to the server; `/mcp` is `streamable_http_path`'s default in the SDK, and it is the only path served. `snippets/http_paths.py` builds the same Starlette application that `--http` serves and sends it a hand-composed `tools/list` in process, with no socket:

```text
bound to 127.0.0.1 (the default):
  POST /mcp                          -> 200  tools: ['search_docs', 'get_doc', 'list_topics']
  POST /mcp/                         -> 307  Location: http://127.0.0.1:8000/mcp
```

Not a 404. Starlette answers the trailing-slash form with a `307 Temporary Redirect` to the absolute URL of `/mcp`, and a client that does not follow redirects stops there with no result. The SDK's client follows a redirect only when it stays within the endpoint's origin and keeps the method, which this one does, so it connects, but the snippet also counts what it sent:

```text
SDK Client at /mcp  tools=['search_docs', 'get_doc', 'list_topics']
  2 requests: POST /mcp, POST /mcp
SDK Client at /mcp/ tools=['search_docs', 'get_doc', 'list_topics']
  4 requests: POST /mcp/, POST /mcp, POST /mcp/, POST /mcp
```

Two messages, `server/discover` and `tools/list`, cost four requests at the wrong path: **every message pays a wasted round trip**, and every proxy in front of the server is one more place for that redirect to go wrong. Write `/mcp`.

### Two more things before leaving loopback

The SDK checks the `Host` and `Origin` headers of every request, its protection against Domain Name System (DNS) rebinding, when the server binds a loopback address (`127.0.0.1`, `localhost`, or `::1`), which is the knowledge base's default. A reverse proxy that forwards the public hostname to a server bound to loopback therefore gets `421` on every request, until `transport_security=TransportSecuritySettings(...)` names that host. The same snippet:

```text
bound to 127.0.0.1 (the default):
  POST /mcp, Host: kb.example.com    -> 421  Invalid Host header
  POST /mcp, Origin: evil.example    -> 403  Invalid Origin header

bound to 0.0.0.0, no transport_security:
  POST /mcp, Host: kb.example.com    -> 200  tools: ['search_docs', 'get_doc', 'list_topics']
  POST /mcp, Origin: evil.example    -> 200  tools: ['search_docs', 'get_doc', 'list_topics']

bound to 127.0.0.1, transport_security allows kb.example.com:
  POST /mcp, Host: kb.example.com    -> 200  tools: ['search_docs', 'get_doc', 'list_topics']
  POST /mcp, Host: 127.0.0.1:8000    -> 421  Invalid Host header
```

Two consequences follow. First, `--host 0.0.0.0` makes the server reachable from the whole network **and** switches both checks off, so a request with a foreign `Origin` is served; the Streamable HTTP page says servers must validate `Origin` on all incoming connections and, running locally, should bind only to `127.0.0.1`. This server is read-only, but "read-only" and "safe to publish" are different claims, and [post 19](../19-security/index.md) is about the gap between them. Second, an explicit `allowed_hosts` list replaces the loopback defaults rather than adding to them, so a configuration that names the public hostname must name `127.0.0.1:8000` as well if anything still connects locally.

## 5. The seventh client, which has no configuration file

[`clients/programmatic_client.py`](../../code/23-knowledge-base/clients/programmatic_client.py) is the client to reach for in continuous integration, in a chat bot, or in a batch job. It is also the fastest way to find out whether a server works at all, before debugging a desktop application.

Three things in it correct a widely copied older version.

**One `Client`, not a `ClientSession` plus a manual `initialize()`.** In SDK 2.x, `mcp.Client` is the whole client: transport, request correlation, and the multi round-trip retry loop. There is no `initialize` to call, because revision 2026-07-28 removed it, as [post 03](../03-wire-protocol/index.md) shows on the wire.

**`streamable_http_client(url)` is a transport, not a set of streams to unpack.** The version 1 helper was `streamablehttp_client()`, and it yielded a third value, a `get_session_id` callback, beside the two streams, and the third value was easy to drop when unpacking. The replacement yields a `TransportStreams` 2-tuple, and the right thing to do with it is not to unpack it at all. The project's `http_transport(url)` returns `streamable_http_client(url)` unchanged, and `main()` in the same file hands either transport straight to `Client`:

```python
    transport = http_transport(args.url) if args.http else stdio_transport()

    # One `Client`, either way. The transport is the only thing that changed,
    # which is the entire argument of post 23 expressed in one line of Python.
    async with Client(transport) as client:
        await probe(client)
```

**The endpoint is `/mcp`.** Same rule as section 4, from the other side of the wire.

The body of the script is capability probing, which is what a careful host does. It lists the tools, calls them, and only then **tries** resources and prompts, carrying on without them:

```python
    # ---- resources: additive. Absence is not an error. --------------------
    try:
        resources = (await client.list_resources()).resources
    except MCPError as error:
        # An MCPServer with no resources answers an empty list; a server that
        # does not implement the method, or did not advertise the capability,
        # answers -32601 (Method not found), and a well-behaved client keeps
        # going. Everything above still worked.
        print(f"resources: unavailable ({error.message})")
    else:
        print(f"resources ({len(resources)}):")
        for resource in resources:
            print(f"  {resource.uri}")
```

An `MCPServer` that registers no resources answers `resources/list` with an empty list: `snippets/server_surface.py` builds a one-tool server and prints `resources/list -> []`. The `except` branch is for the other case, which the Base protocol page maps to `-32601` (Method not found), with HTTP status `404` on Streamable HTTP.

Over stdio the script spawns the server exactly as a desktop host would. Its first line, as `snippets/both_transports.py` prints it, is `connected to: knowledge-base ` with a trailing space, the empty version string of section 2. Then comes the question the handbook should answer:

```text
search_docs("what do I do when the reconciler falls behind") -> 5 match(es)
  [ 10.03] Frequently asked questions / Why does the reconciler run behind?
           It is designed to. The reconciler is asynchronous and lag of a few minutes is normal and harmless. It only bec
  [  2.83] Runbooks / Reconciliation backlog
           **Symptom.** The `reconciler_lag_minutes` alert fires. No customer sees anything yet, which is exactly why thi
  ...

get_doc('faq', 'why-does-the-reconciler-run-behind') -> 50 words
```

## 6. Graceful degradation, asserted rather than claimed

"Works with every client" is a marketing sentence. The engineering sentence underneath it is testable:

> A client that supports only tools must lose presentation, not capability.

Hosts differ in which primitives they read. Zed's documentation, for one, says it "currently supports MCP's Tools and Prompts features", which leaves resources out. There is no central table of core-primitive support to consult: the Extension Support Matrix on the MCP site, kept up by community pull requests, is the one cross-host table, and it tracks extensions (on 2026-10-09: MCP Apps, two authorization extensions, and Skills over MCP), not tools, resources, or prompts. So the server is built in three layers, most-supported first.

![Three stacked layers. The bottom layer, tools.py, is drawn solid, labeled universal and load-bearing, and holds search_docs, get_doc and list_topics. Above it, resources.py, labeled common, and prompts.py, labeled patchy, are drawn dashed and marked additive. Arrows from both upper layers end inside the tools box, and a side panel names the two tests that assert the mapping.](diagrams/02-capability-matrix.svg)

*Capability goes in the bottom layer. The upper two make it easier to reach, and nothing else.*

| Layer | Assumed support | What a client without it loses |
|---|---|---|
| `tools.py` | universal | everything: there is no server without it |
| `resources.py` | common | a menu of attachable documents |
| `prompts.py` | patchy | three slash-command shortcuts |

Every resource maps to a tool call that reaches the same text. `snippets/server_surface.py` checks each one:

```text
every resource against the tool that covers it:
  knowledge://index              names every document list_topics() returns (5): True
  knowledge://doc/architecture   get_doc('architecture') text identical: True
  knowledge://doc/faq            get_doc('faq') text identical: True
  knowledge://doc/onboarding     get_doc('onboarding') text identical: True
  knowledge://doc/runbooks       get_doc('runbooks') text identical: True
  knowledge://doc/snippets       get_doc('snippets') text identical: True
  knowledge://section/runbooks/database-failover (template)
    get_doc text identical: False; resource = '# ' + heading + blank line + get_doc text + newline: True
```

| Resource | Tool call that covers it |
|---|---|
| `knowledge://index` | `list_topics()`, the same facts as data rather than Markdown |
| `knowledge://doc/{slug}` | `get_doc(slug)`, identical text |
| `knowledge://section/{slug}/{anchor}` | `get_doc(slug, section)`, the same body; the resource adds a `# heading` line, which `get_doc` returns in its `section` field |

And every prompt is a shortcut for a sequence of tool calls the model could have made itself, which is why each prompt body ends by naming the tools it expects to be used next.

### The two tests that make this a claim instead of a hope

A table in a docstring rots. A test does not. `test_every_resource_is_reachable_through_a_tool` in [`tests/test_server.py`](../../code/23-knowledge-base/tests/test_server.py) opens an in-memory client, reads every resource `resources/list` returns into `via_resource`, and ends:

```python
            slug = uri.rsplit("/", 1)[-1]
            via_tool = (
                await c.call_tool("get_doc", {"slug": slug})
            ).structured_content["text"]
            assert via_tool == via_resource, f"{uri} is not reachable through get_doc"
```

For every document URI it asserts that a tool call returns **identical** text. Not equivalent text, not text containing the same facts. The index is the one exception, checked on content in an earlier branch because `list_topics()` returns data. Add a concrete resource without a tool path to it and the suite fails, with the URI in the message. The test walks only what `resources/list` returns, so the section template is outside it; the snippet's last line is the check that covers that row of the table.

The second test, `test_a_tools_only_client_can_still_answer_a_real_question`, answers a real handbook question (what to do after leaking a secret) using nothing but `tools/list` and `tools/call`, which is what the server looks like to the least capable host.

Every test in that file opens its client with `async with` inside the test body, never from a yield fixture; section 4 of [post 12](../12-testing-and-debugging/index.md) shows why.

### The rule, stated once

**Put the capability in a tool, then let richer clients present it more nicely.**

Doing it the other way round produces a server that quietly does less on a host without resources than on a host with them, and nobody can say why. The failure is silent because neither side is broken: the host correctly does not implement a primitive it never claimed, and the server correctly published one.

## 7. Verifying on each client

Each step rules out a class of problem before the next can be confused by it.

**1. Run the tests.** `uv run --extra dev pytest` inside the project. If the 51 tests pass, the server is fine and everything after this is configuration.

**2. Run the programmatic client over stdio.** `uv run python clients/programmatic_client.py` spawns the server as a desktop host would and prints what it found. If this works and a host does not, the difference is the host's environment, not the server.

**3. Run it over HTTP.** Start `uv run python -m knowledge_base --http` in one terminal and `uv run python clients/programmatic_client.py --http` in another. This separates transport problems from configuration problems; section 4's comparison says the two transcripts should be identical.

**4. Then, and only then, edit a host's configuration file.** One host at a time, and restart the host completely afterward: the Claude Desktop guide, for one, says to quit the application completely and restart it to load a new configuration.

**5. Ask a question with a known answer.** "What do I do when the reconciler falls behind?" should come back with the `faq` entry on why the reconciler runs behind first and the `runbooks` section on the reconciliation backlog second, as section 5's transcript shows. A host that connects and finds nothing may have pointed `KNOWLEDGE_DIR` at a directory with no Markdown in it, which the server reports in its log (section 10).

## 8. When this shape is the wrong one

**When only one host will ever use it.** A server written for one host can use that host's specific features without apology.

**When the capability genuinely requires a primitive some hosts lack.** A server whose entire point is an interactive interface cannot degrade to tools, and should not pretend to. [Post 24](../24-mcp-apps-and-frontier/index.md) is about that case, and about the extension that addresses it.

**When the corpus is large.** An in-memory BM25 index suits five documents. Over fifty thousand the interesting problems move to the retrieval layer, where MCP has no opinion at all.

**When the data is per-user.** This server serves the same corpus to everyone, which is why it needs no authorization; the `Authorization` headers in the committed remote entries show where a token goes, and the server checks none. The moment the answer depends on who is asking, [post 20](../20-authorization/index.md) comes first.

## 9. Make it run: the project, the clients, and the scripts behind this post

The project is the post's code, and its suite needs no network and no host. From inside `code/23-knowledge-base/`:

```bash
uv sync --extra dev                                    # once: the environment, with the test tools
uv run --extra dev pytest                              # 51 passed
uv run python clients/programmatic_client.py           # the seventh client, over stdio
uv run python -m knowledge_base --http                 # terminal 1: the server over Streamable HTTP
uv run python clients/programmatic_client.py --http    # terminal 2: the same client over HTTP
```

```text
tests\test_index.py .......................                              [ 45%]
tests\test_server.py ............................                        [100%]
============================= 51 passed in 2.32s ==============================
```

The count is the result; the seconds vary by machine. The project pins `mcp[cli]==2.3.0` exactly and depends on nothing else; the `dev` extra adds only the test tools.

Five scripts under `snippets/` produce every transcript quoted in this post. Each runs from the series root, whose environment pins the same SDK, with no arguments in a few seconds, and imports the package from the project's `src/` (and, for `both_transports.py`, the client from `clients/`). None needs a host or the network, and each stops whatever it started before it exits.

```bash
uv run python posts/23-multi-client/snippets/heading_boost.py     # section 2: corpus size and the three rankings
uv run python posts/23-multi-client/snippets/server_surface.py    # sections 1, 2, 5 and 6: tools, identity, the mapping, errors
uv run python posts/23-multi-client/snippets/config_files.py      # section 3: what the six committed files contain
uv run python posts/23-multi-client/snippets/http_paths.py        # section 4: the trailing slash, Host and Origin, in process
uv run python posts/23-multi-client/snippets/both_transports.py   # sections 4, 5, 7 and 10: the client over stdio and HTTP
```

`both_transports.py` is the only one that opens a port: it starts `python -m knowledge_base --http` on a free loopback port, runs the probe against it, and stops it. `http_paths.py` speaks to the application over an ASGI (Asynchronous Server Gateway Interface) transport and binds nothing.

Nothing here can run a desktop host, so the lab's last step is the reader's: connect the server from at least two of the six hosts with the committed files, ask the section 7 question in each, and compare the answers with the transcript above.

## 10. What can go wrong?

The failures readers actually hit, in the order the steps of section 7 would expose them. Each symptom is either printed by a script of this post or quoted from the host's documentation.

| Symptom | Cause and fix |
|---|---|
| A server marked failed, with no error text | Read the host's log, not its interface. The Claude Desktop guide puts its logs in `~/Library/Logs/Claude` on macOS and `%APPDATA%\Claude\logs` on Windows, with the server's standard error in `mcp-server-SERVERNAME.log`. |
| Works in a terminal, fails from the host | A relative path, or `uv` not on the host's `PATH`. A host started from a desktop launcher need not read the shell's start-up files, so what a `.zshrc` or `.bashrc` sets may never reach the server. Use absolute paths for the command and the project. |
| The host shows none of the file's servers | The wrong top-level key: `servers` for VS Code's `.vscode/mcp.json`, `context_servers` for Zed, `mcpServers` for the rest. |
| A VS Code or Cursor stdio entry does not start | Check for `"type": "stdio"`, which both hosts' field tables mark as required. |
| Claude Code skips a remote server | `MCP server "<name>" has a "url" but no "type"; add "type": "http" (or "sse" / "ws") to this entry`. Add `"type": "http"`. |
| Gemini CLI cannot connect to a working HTTP server | The URL is under `url`, which means SSE. Move it to `httpUrl`. |
| Every call costs two requests, or a client reports a redirect | A trailing slash: `POST /mcp/` answers `307` with `Location: http://127.0.0.1:8000/mcp`. The path is `/mcp`. |
| `421` with `Invalid Host header` | A proxy forwards a public hostname to a server bound to loopback. Name the host in `transport_security=TransportSecuritySettings(allowed_hosts=[...])`, keeping `127.0.0.1:8000` in the list if local clients remain. |
| A foreign `Origin` is served without complaint | The server is bound to `0.0.0.0` with no `transport_security`, which switches the `Host` and `Origin` checks off. Bind to loopback, or configure the checks. |
| A Gemini CLI stdio server receives an empty credential | An undefined variable in `env`, which Gemini CLI resolves to the empty string rather than erroring. Define the variable before starting Gemini CLI. |
| Every search returns nothing | The corpus was not found. With `KNOWLEDGE_DIR` naming an empty directory, `both_transports.py` prints `indexed 0 document(s)` and the WARNING `no documents found; searches will return nothing.` Point `KNOWLEDGE_DIR` at the absolute path of `knowledge/`. |
| A parse error in the client's log, or a host that drops the server | Something wrote to standard output outside the session: a flushed `print()` at import time, or an unflushed one that reached the pipe at exit. Configure `logging` to standard error, as `app.py` does. |
| Everything works except resources or prompts | Expected. That host does not read them, and by design nothing is lost. |
| Configuration edits appear to do nothing | Quit the host completely and restart it; the Claude Desktop guide gives exactly that instruction. |

## Common pitfalls

1. **Assuming the configuration key is the same everywhere.** It is `mcpServers` for four of the six hosts here, `servers` for VS Code's own file, and `context_servers` for Zed, and the wrong key leaves the host with no server to start and no documented error to read.
2. **Putting a Streamable HTTP URL under Gemini CLI's `url` key.** There is no `type` field to correct it: `url` means SSE, `httpUrl` means Streamable HTTP, and the file looks correct either way.
3. **Adding a remote server to `claude_desktop_config.json` as `{"url": ...}`.** That file is for servers Claude Desktop launches; remote servers are Custom Connectors, added under Settings, Connectors.
4. **Writing the endpoint with a trailing slash.** `POST /mcp/` returns `307`, not `404`; the SDK's client follows it and pays a second request per message, and a client that does not follow redirects gets no result.
5. **Binding to `0.0.0.0` to get past a `421`.** It does make the `421` go away, by switching off the `Host` and `Origin` checks altogether; name the public host in `transport_security` instead.
6. **Making a resource or a prompt load-bearing.** If the only way to reach some content is a primitive half the hosts ignore, the server silently does less on those hosts; put the capability in a tool and assert the mapping with a test.

## Further reading

- Specification, *"Transports"* and *"Transports: Streamable HTTP"*, revision 2026-07-28. The single MCP endpoint, the `Origin` rule, and the loopback binding advice behind section 4. <https://modelcontextprotocol.io/specification/2026-07-28/basic/transports>
- Each host's own configuration documentation: Claude Desktop, Claude Code, Cursor, the VS Code MCP configuration reference, the Gemini CLI MCP server page, and the Zed MCP page. Every row of the tables in section 3 comes from one of these, and they are the pages to re-check when a host changes, because none of this is specified anywhere central.
- MCP documentation, *"Connect to local MCP servers"* and *"Connect to remote MCP Servers"*. The Claude Desktop file locations, logs and restart instruction, and the Custom Connector steps. <https://modelcontextprotocol.io/docs/2026-07-28/develop/connect-local-servers>
- Extension Support Matrix. The one cross-host support table on the MCP site, maintained by the community through pull requests; it tracks extensions rather than core primitives. <https://modelcontextprotocol.io/extensions/client-matrix>
- Robertson, S. and Zaragoza, H., *"The Probabilistic Relevance Framework: BM25 and Beyond"* (2009). The `k1` and `b` parameters in section 2, and why length normalization does what it does.
- MCP Python SDK, release 2.3.0. `MCPServer`, `streamable_http_app()`, `TransportSecuritySettings`, and the `Client` every script and test here uses. <https://github.com/modelcontextprotocol/python-sdk>
- [code/23-knowledge-base/](../../code/23-knowledge-base/). The complete project, with the six configuration files and the suite run in section 9.

Full citations are in [REFERENCES.md](../../REFERENCES.md).

## What to read next

- **[Post 24 - MCP Apps, extensions, and where the protocol goes next](../24-mcp-apps-and-frontier/index.md):** the closing post, where everything new arrives as an extension and the first official one lets a server ship an interface, the one case where degrading to tools is not enough.
- **[Post 07 - Resources and prompts: the primitives that are not tools](../07-resources-and-prompts/index.md):** the two primitives this post treats as additive, what each is for, and why a host may present them or ignore them.
