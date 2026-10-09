# knowledge-base

The server from post 23: a team's engineering handbook, made searchable, served
over MCP, and connected to six hosts and one Python client without changing a
line of server code.

The server is the smaller half of this directory. The configuration files in
[`clients/`](clients/) are the deliverable, because that is where readers
actually get stuck.

| Path | What it is |
|---|---|
| `knowledge/` | The corpus. Five Markdown documents, committed, not generated. |
| `src/knowledge_base/index.py` | Loading and BM25 ranking, hand-written, no dependencies. |
| `src/knowledge_base/tools.py` | `search_docs`, `get_doc`, `list_topics`. |
| `src/knowledge_base/resources.py` | Each document as a resource, plus two templates. |
| `src/knowledge_base/prompts.py` | Three user-invocable prompts, plus completions. |
| `clients/` | One configuration per host, and one client written in Python. |

## Requirements

Python 3.10 or newer, and [uv](https://docs.astral.sh/uv/).

## Install

```bash
uv sync --extra dev
```

The `mcp` dependency is **pinned exactly** to `2.3.0`, a release of the 2.x line
that implements protocol revision 2026-07-28. A 1.x install breaks the imports
outright: this code imports `MCPServer` from `mcp.server.mcpserver`, and the 1.x
line has `FastMCP` under `mcp.server.fastmcp` instead, a module 2.x no longer
has (`mcp.types` survives in 2.x only as a mirror of `mcp_types`).

Nothing else is installed. The ranking in `index.py` is Okapi BM25 written out
against the standard library, so there is no search dependency to install, pin,
or explain. The `dev` extra adds only the test tools.

## Run

```bash
uv run python -m knowledge_base           # stdio, what a desktop host spawns
uv run python -m knowledge_base --http    # Streamable HTTP on 127.0.0.1:8000/mcp
```

Under stdio, **standard output is the protocol channel**. While it serves, the
SDK points file descriptor 1 at standard error, so a flushed `print()` inside a
handler lands harmlessly in the log. An unflushed `print()`, at import time or
in a handler, waits in Python's buffer and reaches the pipe at exit, and a
flushed one at import time reaches the pipe before the first frame. Either way
the client reads a line that is not a frame; post 04 measures these cases. All
logging goes to standard error, set up once in `app.py`.

## Test

```bash
uv run --extra dev pytest
```

`51 passed`, in a few seconds, with no network: 23 tests in
`tests/test_index.py` and 28 in `tests/test_server.py`.

Two files, split by what each can say when it fails:

- `tests/test_index.py` imports no MCP at all. When a search result looks wrong,
  it says whether the bug is in the ranking.
- `tests/test_server.py` opens an in-memory client against the real server
  object. Each test opens its client with `async with` in the test body rather
  than taking it from a yield fixture: the client owns an anyio task group, a
  task group must be exited by the task that entered it, and a yield fixture
  tears down in a different task and fails every test in teardown with
  "Attempted to exit cancel scope in a different task".

The two tests at the bottom of `test_server.py` are the ones post 23 exists
for. See [Graceful degradation](#graceful-degradation).

---

## Where each configuration file goes

The files in `clients/` are named for their host, not for their destination.
Copy the contents to the location below, or merge them into the file already
there. A `~` is the home directory: `$HOME` on macOS and Linux,
`%USERPROFILE%` on Windows.

| Host | Scope | Location |
|---|---|---|
| **Claude Desktop** | global | macOS `~/Library/Application Support/Claude/claude_desktop_config.json`; Windows `%APPDATA%\Claude\claude_desktop_config.json`; or **Settings > Developer > Edit Config** |
| **Claude Code** | project | `.mcp.json` in the project root |
| **Claude Code** | user | `~/.claude.json` |
| **Cursor** | project | `.cursor/mcp.json` in the project root |
| **Cursor** | global | `~/.cursor/mcp.json` |
| **VS Code** | workspace | `.vscode/mcp.json` (or the portable `.mcp.json`) |
| **VS Code** | user profile | the command palette's **MCP: Open User Configuration** |
| **Gemini CLI** | project | `.gemini/settings.json` in the project root |
| **Gemini CLI** | user | `~/.gemini/settings.json` |
| **Zed** | user settings | the command palette's **zed: open settings file** |

Notes on the awkward rows:

- **Claude Desktop is documented for macOS and Windows**, with those two paths
  and no Linux one, and this README does not guess at one. **Settings >
  Developer > Edit Config** opens the file, creating it if it does not exist.
- **VS Code documents the user configuration by command, not by path**, because
  the file lives in the user's profile.
- **Zed's page gives the command and the `context_servers` key**, but no path.

Project-scoped files are the useful ones for a team: commit `.mcp.json`,
`.cursor/mcp.json`, or `.vscode/mcp.json` and everybody who clones the
repository gets the server.

### These files contain no comments, on purpose

None of the six files here contains a `//` comment, so that every file parses
with a plain `json.load` and an entry can be pasted from one into another
without a surprise. That is also why the locations are in this table rather
than at the top of each file.

---

## The configuration matrix

Everything a reader gets wrong, in one table, read from each host's own
configuration documentation.

| | Top-level key | `type` field | stdio | Streamable HTTP | Variables |
|---|---|---|---|---|---|
| **Claude Desktop** | `mcpServers` | none | `command` + `args` | not in this file | none documented |
| **Claude Code** | `mcpServers` | optional for stdio, **required** for remote | `command` + `args` | `"type": "http"` + `url` | `${VAR}`, `${VAR:-default}` |
| **Cursor** | `mcpServers` | `"stdio"` marked required for stdio; absent on the remote example | `command` + `args` | `url` | `${env:NAME}`, `${workspaceFolder}`, `${userHome}`, ... |
| **VS Code** | `servers` | **required on every entry** | `"type": "stdio"` | `"type": "http"` + `url` | `${workspaceFolder}`, `${input:id}` |
| **Gemini CLI** | `mcpServers` | **no such field** | `command` | `httpUrl` | `$VAR`, `${VAR}`, `%VAR%` on Windows, documented for `env` only |
| **Zed** | `context_servers` | none | `command` + `args` | `url` | none documented |

Six rows, four disagreements. Read them one at a time.

### The top-level key

`mcpServers` for Claude Desktop, Claude Code, Cursor, and Gemini CLI. `servers`
for VS Code's `.vscode/mcp.json`. `context_servers` for Zed. There is no
protocol reason for this: the specification defines the messages between a
client and a server and says nothing about how a host stores its list of
servers, so each host chose its own key, and none can change it now without
breaking every installation that already exists. VS Code also documents a
second, "portable" format, a `.mcp.json` at the workspace root with a top-level
`mcpServers` object.

A `mcpServers` block pasted into `.vscode/mcp.json` leaves that file with no
`servers` key, so there is no server in it to start, and no host documentation
promises an error message for a key it does not recognize.

### The `type` field

Three different rules.

- **VS Code requires it on every entry**, stdio included: `"type": "stdio"`, or
  `"type": "http"` (or `"sse"`) for a remote server.
- **Claude Code makes it optional for stdio and mandatory for remote.** An entry
  with a `url` and no `type` is a configuration error, because Claude Code reads
  an entry with no `type` as a stdio server. It skips that server and reports:
  `MCP server "<name>" has a "url" but no "type"; add "type": "http" (or "sse" / "ws") to this entry`.
  Releases before v2.1.202 reported the same misconfiguration as
  `command: expected string, received undefined`. Claude Code also accepts
  `"streamable-http"` as an alias for `"http"`, the name the specification uses.
- **Cursor's stdio field table marks `"type": "stdio"` as required**, and its
  remote example has no `type` at all, only `url` and `headers`. The committed
  `cursor.mcp.json` follows both.
- **Gemini CLI has no `type` field at all** and infers the transport from which
  key carries the address. This is the most expensive trap in the table:

  | Key | Transport |
  |---|---|
  | `command` | stdio |
  | `url` | SSE, the deprecated HTTP+SSE transport of earlier revisions |
  | `httpUrl` | Streamable HTTP |

  Put a Streamable HTTP endpoint under `url` and Gemini CLI will faithfully try
  to speak SSE to it. Use `httpUrl`.

### Remote servers in Claude Desktop

**Neither of the MCP site's Claude Desktop guides puts a `url` entry in
`claude_desktop_config.json`.** The guide to local servers documents that file
for servers Claude Desktop launches itself, with `command` and `args`. The guide
to remote servers adds them as Custom Connectors, through the interface:

1. **Settings > Connectors** (`Ctrl+Comma`, or the menu icon, then File, then Settings).
2. **Add** at the top right, then **Add custom connector**.
3. Paste the server's complete URL, with its `https://` scheme and its path, and
   complete whatever authentication the server asks for.

That guide describes remote servers as hosted on the internet, so a connector
wants an address Claude can reach, which a loopback `http://127.0.0.1:8000/mcp`
is not. `clients/claude_desktop_config.json` therefore has one stdio entry and
nothing else, which is the honest shape of that file.

### Variables

Five syntaxes for one idea.

| Host | Syntax | Notes |
|---|---|---|
| Claude Desktop | none documented | Absolute paths. For an `ENOENT` on Windows whose log names `${APPDATA}` in a path, the local-server guide's troubleshooting adds the expanded `%APPDATA%` to the entry's `env`. |
| Claude Code | `${VAR}`, `${VAR:-default}` | Expands in `command`, `args`, `env`, `url`, and `headers`. |
| Cursor | `${env:NAME}` | Plus `${userHome}`, `${workspaceFolder}`, `${workspaceFolderBasename}`, `${pathSeparator}`, `${/}`, in the same five fields. |
| VS Code | `${input:id}` | Plus predefined variables such as `${workspaceFolder}`. Declare secrets under `inputs`. |
| Gemini CLI | `$VAR` or `${VAR}` | Documented for the `env` block only. `%VAR%` also works on Windows. An undefined variable resolves to the empty string. |
| Zed | none documented | Write the value out. |

Note the shape of the disagreement: Claude Code's `${VAR}` reads a *process*
environment variable, VS Code's `${input:id}` asks the *user* through an input
the file declares, and Cursor's `${env:NAME}` reads the environment behind an
`env:` namespace. A string copied between two of these files can parse cleanly
in both and mean something different in each.

Gemini CLI documents expansion only for the `env` block, so the
`$KNOWLEDGE_BASE_TOKEN` in the remote entry's `headers` in
`clients/gemini-settings.json` relies on behavior its page does not describe.

Every hard-coded path in `clients/` is a placeholder like
`/absolute/path/to/23-knowledge-base`, to be replaced with a real absolute path.
The Cursor and VS Code files use `${workspaceFolder}` instead, which the host
expands, and the Claude Code file uses `${KNOWLEDGE_BASE_DIR:-...}` with the
placeholder as its default. Relative paths fail because a host's working
directory is rarely the one the author assumed, and the Claude Desktop guide's
troubleshooting asks for absolute paths.

---

## Graceful degradation

"Works with every client" is a marketing claim. The engineering claim underneath
it is narrower and testable: **a client that supports only tools must lose
presentation, not capability.**

Hosts differ in which primitives they read: Zed's documentation, for one, says
it supports MCP's tools and prompts, which leaves resources out. So this server
is built in three layers, most-supported first:

| Layer | Assumed support | What a client without it loses |
|---|---|---|
| `tools.py` | universal | everything: there is no server without it |
| `resources.py` | common | a menu of attachable documents |
| `prompts.py` | patchy | three slash-command shortcuts |

Every resource maps to a tool call that reaches the same content, and every
prompt is a shortcut for a sequence of tool calls the model could make itself:

| Resource | Tool call that covers it |
|---|---|
| `knowledge://index` | `list_topics()`, the same facts as data rather than Markdown |
| `knowledge://doc/{slug}` | `get_doc(slug)`, identical text |
| `knowledge://section/{slug}/{anchor}` | `get_doc(slug, section)`, the same body; the resource adds a `# heading` line |

Two tests hold the line:

- `test_every_resource_is_reachable_through_a_tool` walks the concrete
  resources `resources/list` returns: the index is checked on content, and each
  document must come back as identical text from `get_doc`. Add a concrete
  resource without a tool path to it and the suite fails. The section template
  is not in that list, so the test does not reach it.
- `test_a_tools_only_client_can_still_answer_a_real_question` answers a genuine
  handbook question using nothing but `tools/list` and `tools/call`.

The rule in one line: **put the capability in a tool, then let richer clients
present it more nicely.** Doing it the other way round produces a server that
quietly does less on some hosts than on others, and nobody can say why.

`clients/programmatic_client.py` demonstrates the client half of the same idea.
It probes for resources and prompts, prints what it found, and carries on
without them.

---

## Connecting it, host by host

The command every stdio configuration in `clients/` runs:

```json
{
  "command": "uv",
  "args": ["--directory", "/absolute/path/to/23-knowledge-base", "run", "python", "-m", "knowledge_base"]
}
```

`uv --directory <path> run` is what makes this survive a host that launches the
server from an arbitrary working directory: `uv` resolves the project and its
virtual environment from the path given, not from the current directory.

To serve every host from one process instead, run it once over HTTP:

```bash
uv run python -m knowledge_base --http
```

and point the remote entries at `http://127.0.0.1:8000/mcp`.

**The path is `/mcp`, with no trailing slash.** `/mcp/` is not served.
Starlette answers it with a `307` redirect whose `Location` is the absolute URL
of `/mcp`. The SDK's client follows a redirect only within the endpoint's
origin, which this one is, so it connects, but every message pays a wasted
round trip; a client that does not follow redirects gets no result.

Two more things before exposing it beyond loopback:

- `--host 0.0.0.0` makes it reachable from the whole network **and** switches
  the SDK's `Host` and `Origin` checks off, so a request with a foreign `Origin`
  is served. This server is read-only, but "read-only" and "safe to publish"
  are different claims.
- The SDK checks `Host` and `Origin` (DNS-rebinding protection) only when the
  server binds a loopback address: `127.0.0.1`, `localhost`, or `::1`. A reverse
  proxy that forwards a public hostname to a loopback-bound server gets `421`
  (`Invalid Host header`) on every request until
  `transport_security=TransportSecuritySettings(allowed_hosts=[...])` names
  that host. An explicit `allowed_hosts` replaces the loopback defaults, so keep
  `127.0.0.1:8000` in the list if local clients remain.

## Troubleshooting

| Symptom | Cause |
|---|---|
| Server shows as failed, no error text | Read the host's log, not its interface. The Claude Desktop guide puts its logs in `~/Library/Logs/Claude` on macOS and `%APPDATA%\Claude\logs` on Windows, with the server's standard error in `mcp-server-SERVERNAME.log` (here `mcp-server-knowledge-base.log`). |
| `search_docs` returns nothing for everything | The corpus was not found. The server logs the WARNING `no documents found; searches will return nothing.` at startup. Set `KNOWLEDGE_DIR` to the absolute path of `knowledge/`. |
| Works in a terminal, fails from the host | A relative path, or `uv` not on the host's `PATH`. A host started from a desktop launcher need not read the shell's start-up files. Use absolute paths for the command and the project. |
| The host shows none of the file's servers | The wrong top-level key: `servers` for VS Code's `.vscode/mcp.json`, `context_servers` for Zed, `mcpServers` for the rest. |
| A VS Code or Cursor stdio entry does not start | Check for `"type": "stdio"`, which both hosts' field tables mark as required. |
| Gemini CLI cannot connect to a working HTTP server | The URL is under `url`, which means SSE. Move it to `httpUrl`. |
| Claude Code skips a remote server | `MCP server "<name>" has a "url" but no "type"; add "type": "http" (or "sse" / "ws") to this entry`. Add `"type": "http"`. Releases before v2.1.202 reported `command: expected string, received undefined` instead. |
| An extra redirect, or a client that gets no result | A trailing slash: `POST /mcp/` answers `307`, not `404`. The path is `/mcp`. |
| `421` with `Invalid Host header` | DNS-rebinding protection on a loopback-bound server behind a proxy that forwards another Host; bound to `0.0.0.0` the check is off; an explicit `allowed_hosts` replaces the loopback defaults. Name the host in `transport_security`, keeping `127.0.0.1:8000` if local clients remain. |
| A Gemini CLI stdio server receives an empty credential | An undefined variable in `env`, which Gemini CLI resolves to the empty string rather than erroring. Define it before starting Gemini CLI. |
| A parse error in the client's log, or a host that drops the server | Something wrote to standard output outside the session: a flushed `print()` at import time, or an unflushed one that reached the pipe at exit. Configure `logging` to standard error, as `app.py` does. |
| Everything works except resources or prompts | Expected. That host does not read them, and by design nothing is lost. |
| Configuration edits appear to do nothing | Quit the host completely and restart it; the Claude Desktop guide gives exactly that instruction. |
