# 23 - Project 4: One server, every client

> **TL;DR.** Six applications speak the Model Context Protocol (MCP), and each of them wants to hear about your server in a file of its own. In this post we build one searchable team handbook, write the entry that each of the six needs, and connect a Python script, without changing the server on the way. What differs lies around the protocol, and much of it goes wrong without a useful message. So the second thing to build is a way to find out which side is at fault.

![One knowledge-base server with search_docs, get_doc and list_topics in the middle, and seven clients around it. Six are host applications, each labelled with its configuration file and the top-level key in it: mcpServers for Claude Desktop, Claude Code, Grok Build, VS Code and Gemini CLI, and context_servers for Zed. VS Code uses mcpServers in its new file, and servers in the older one. The seventh, a Python script, has no configuration file.](diagrams/01-one-server-five-hosts.svg)

*One server for all seven. What differs is the file at the far end.*

<details>
<summary>In a hurry? The whole post in one minute</summary>

Reading the full post? Leave this closed, because it gives away the answers.

- **One server is enough.** Our client printed the same transcript over both transports, and the server also answered two older revisions of the protocol.
- **The files disagree.** Six hosts have two top-level keys, a third in an older file of VS Code, different rules for `type`, and several ways to write a variable.
- **A variable that nobody set can travel as text.** Claude Code then sends the characters `${NAME}` themselves.
- **A connector in Claude Desktop does not start from your computer.** It comes from Anthropic's cloud, so it cannot reach your own network without further steps.
- **Local hosts do not share a server.** Each starts a process with a copy of the handbook, as old as the process.
- **Put every capability into a tool.** Two of the six hosts do not offer a server's resources to the user.
- **Try the server with your own client first.** If that works, look at the host's side, and read the host's log.

**Have ten minutes?** Read [Section 3](#3-six-hosts-six-files) for the tables, [Section 6](#6-graceful-degradation-asserted-rather-than-claimed) for the design rule, and [Section 7](#7-verifying-on-each-client) for the diagnosis.

</details>

> **Before you start.** Hosts change quickly. Every fact about them was read in their own documentation on 24 December 2026. The application that was called Cursor is now Grok Build, and its files keep the old name.
>
> **Prerequisites:** [Post 22 - Publishing: the registry, server.json, and MCPB bundles](mcp-022).
>
> **Safe to skip?** You can skip this post if you can write a server entry for each of the six hosts, say from where a remote connector connects, and point to the test which shows that a host with tools only loses nothing.
>
> **After reading, you will be able to:**
>
> - Write a correct server entry for Claude Desktop, Claude Code, Grok Build (formerly Cursor), VS Code, Gemini CLI, and Zed, and say where each host keeps its file.
> - Design a server that loses presentation but never capability on a host that supports only tools, and assert that with a test.
> - Serve the same server locally over stdio and remotely over Streamable HTTP from one code base, at the path `/mcp`.
> - Diagnose an "it will not connect" report by separating configuration faults from transport faults, using the symptom each one prints.

---

## 1. The question: does one server really work in every host?

A hairdresser travels across Europe from wedding to wedding, with one good hairdryer and a bag of plug adapters. The dryer is the same in every country. Only the holes in the wall differ. One morning in Zurich the dryer stays silent, with a bride in the chair. Is it the dryer, or is it the adapter? The hairdresser does not open the dryer. They plug it into a socket that they know to work.

An MCP server is in the same position. The **host**, the application that a person uses, is the wall. The configuration file is the adapter. And when nothing happens, everybody suspects the dryer.

Our dryer is a team's engineering handbook: five Markdown files about onboarding, incidents, architecture, common questions and code. Everybody knows that the answers are in there, and nobody finds them. One colleague wants to ask it from the terminal, one from the editor, one from a chat window, and one from a script that writes the weekly report. So this server really has to work everywhere.

It offers three tools, built by the rules of [post 06](mcp-006):

| Tool | What it does |
|---|---|
| `search_docs(query, limit)` | Ranks the handbook's **sections** for a query, with excerpts. |
| `get_doc(slug, section)` | Returns one document, or one section of it. |
| `list_topics()` | Names every document, with a one-line summary. |

Six resources, two resource templates and three prompts come on top ([post 07](mcp-007)). Section 6 explains why they only come on top.

<details>
<summary>Show what a client sees of the three tools</summary>

[`server_surface.py`](codebox) connects to the server in memory and prints:

```text
  search_docs  inputs=['query', 'limit']   outputSchema=yes  readOnly=True destructive=False idempotent=True openWorld=False
  get_doc      inputs=['slug', 'section']  outputSchema=yes  readOnly=True destructive=False idempotent=True openWorld=False
  list_topics  inputs=[]                   outputSchema=yes  readOnly=True destructive=False idempotent=True openWorld=False
```

These annotations are hints. The [Tools page](https://modelcontextprotocol.io/specification/2026-07-28/server/tools) says that clients must consider them untrusted unless they come from a trusted server.

</details>

If a host cannot use this server, **is it the server, the transport between them, or the file?** By the end you can tell the three apart.

## 2. Building it once

The search lives in [`index.py`](codebox). Indexing and ranking are one class of 114 lines. The file imports nothing from MCP, and nothing from outside Python's standard library. That already helps the diagnosis: we can examine a bad search result without any client.

It ranks with **BM25**, a classic formula, described by Robertson and Zaragoza. A section scores high if it contains the words of the query often, and if those words are rare elsewhere. We rank sections and not whole files, so that a hit says which part to read. The corpus is small: 5 documents, 36 sections, 3,478 words. Words are runs of letters in any script, so a Greek or Hindi handbook works too. A language without spaces, such as Chinese, would need more.

One more property matters. BM25 marks long texts down, so that they cannot win by their length alone.

> **Predict first.** Somebody searches for "database failover". The runbooks have a thorough section with exactly that title. The architecture notes have a shorter section, "Data stores", which mentions both words only in passing. BM25 counts a title like any other text. Which section comes first?
>
> - **A.** "Database failover", because its title is the query.
> - **B.** "Data stores", because it is short.
> - **C.** Neither: both contain both words, so they get the same score.

<details>
<summary>Check your prediction</summary>

**B.** It is close, 3.86 against 3.82, and it is the wrong way round. To the formula, a title is two more words in a long text. That it sums up the whole section is something we know and BM25 does not.

</details>

### The heading boost, and why it exists

The repair is to count the heading more than once:

```python
        for position, section in enumerate(self.sections):
            tokens = tokenize(section.heading) * _HEADING_WEIGHT + tokenize(section.text)
```

[`heading_boost.py`](codebox) shows the effect of a weight of 3:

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

Why not 30? For this query the winner stays the same, with 9.12 points. But with a large weight, a section begins to match its title whatever its text says. A test in [`test_index.py`](codebox) keeps the right answer in first place.

This belongs in a post about hosts, because **no host could have shown the fault as a fault**. All six would have passed on the same wrong answer, politely and without an error.

### The server object

[`app.py`](codebox) creates the server and **reads the handbook once, when the program starts**. It looks in the project's `knowledge` folder, or in the folder that the environment variable `KNOWLEDGE_DIR` names. Every answer comes from that copy in memory. The log goes to standard error, because over **stdio**, where host and server talk through standard input and output, the output belongs to the protocol.

> **Watch out.** Loading at the start is just where a stray `print()` does harm. A `print()` with `flush=True` goes into the pipe ahead of the first message, and the client reads a line that is not MCP. Without the flush, the text waits and arrives when the program ends. Once the server serves, the SDK (software development kit) sends flushed text to the log. [Post 04](mcp-004) measures the cases.

## 3. Six hosts, six files

The specification describes the messages between client and server. It does not say how a host keeps its list of servers, so each host decided for itself. The two tables here are for looking things up. Read the row of your host and leave the rest.

### Where the file is, and its top-level key

| Host | File for one project | File for all projects | Key |
|---|---|---|---|
| **Claude Desktop** | none | macOS `~/Library/Application Support/Claude/claude_desktop_config.json`; Windows `%APPDATA%\Claude\claude_desktop_config.json`; Linux `~/.config/Claude/claude_desktop_config.json` | `mcpServers` |
| **Claude Code** | `.mcp.json` | `~/.claude.json` | `mcpServers` |
| **Grok Build** (formerly Cursor) | `.cursor/mcp.json` | `~/.cursor/mcp.json` | `mcpServers` |
| **VS Code** | `.mcp.json` | `~/.copilot/mcp-config.json` | `mcpServers` |
| **VS Code**, older format | `.vscode/mcp.json` | opened by **MCP: Open User Configuration** | `servers` |
| **Gemini CLI** | `.gemini/settings.json` | `~/.gemini/settings.json` | `mcpServers` |
| **Zed** | `.zed/settings.json` exists, but not documented for servers | macOS and Linux `~/.config/zed/settings.json`; Windows `%APPDATA%\Zed\settings.json` | `context_servers` |

`~` is your home directory, `%USERPROFILE%` on Windows. In Claude Desktop, go by **Settings > Developer > Edit Config**, which leads to the file and creates it if there is none: newer versions for Windows [keep their data](https://claude.com/docs/cowork/changelog) below `%LOCALAPPDATA%\Claude-Data`. The older format of VS Code belongs to a part of the program that is to be removed in February 2027. Grok Build also has a terminal interface with a file of its own, `~/.grok/config.toml`, and that one reads `.cursor/mcp.json` too. Its page writes variables as `${NAME}`. In this post, Grok Build means the Agents Window.

The files for one project are the useful ones for a team: commit the file, and everybody who clones the repository has the entry. But a local entry is a command that runs on your colleague's computer. So Claude Code asks for approval before it uses a server from `.mcp.json`, and Gemini CLI shows a local server as disconnected until you trust the folder. Read the command before you say yes.

> **Watch out.** A wrong key is a quiet mistake. An `mcpServers` block in `.vscode/mcp.json` is valid JSON, and the file still has no `servers`, so there is nothing to start. None of the pages we read promises a message for this. If no server from the file shows up at all, look at the key first.

### What goes into an entry

A local server needs `command` and `args` everywhere. The rest differs:

| Host | `type` | Remote server | Variables |
|---|---|---|---|
| **Claude Desktop** | not in the documented examples | through Connectors, see below | none documented |
| **Claude Code** | optional for a local server, required for a remote one | `"type": "http"` and `url` | `${NAME}`, `${NAME:-default}` |
| **Grok Build**, Agents Window | `"stdio"`, listed as required for a local server | `url` | `${env:NAME}`, `${workspaceFolder}`, `${userHome}` and others |
| **VS Code** | listed for all servers | `"type": "http"` and `url` | `${NAME}`, `${NAME:-default}` |
| **VS Code**, older format | required on every entry | `"type": "http"` and `url` | `${env:NAME}`, `${input:id}`, `${workspaceFolder}` |
| **Gemini CLI** | optional | `url` with `"type": "http"`, or the older `httpUrl` | `$NAME`, `${NAME}`, `${NAME:-default}`; in `env` on Windows also `%NAME%` |
| **Zed** | not in the documented examples | `url` | none documented |

**Claude Code takes an entry without `type` for a local server.** So a `url` alone is an error there, although Grok Build and Zed accept it. Claude Code skips the server and says what is missing (it also accepts `"streamable-http"` for `"http"`):

```text
MCP server "<name>" has a "url" but no "type"; add "type": "http" (or "sse" / "ws") to this entry
```

**In Gemini CLI, page and program disagree.** Its [MCP page](https://github.com/google-gemini/gemini-cli/blob/main/docs/tools/mcp-server.md) says that `url` means Server-Sent Events (SSE), the older transport, and that `httpUrl` means Streamable HTTP. The program, which we read in version 0.74.1, tries Streamable HTTP first for a bare `url` and SSE only if that fails. It calls `httpUrl` deprecated. Write `url` with `"type": "http"`, and nobody has to guess.

> **Good to know.** Since June 2026, Gemini CLI has been meant for companies with a Code Assist licence. Google moved the free and personal plans to Antigravity CLI. The README still lists older paid API keys as supported.

### Remote servers in Claude Desktop

`claude_desktop_config.json` is for servers that run on your computer. You add a remote one in the application: **Settings > Connectors**, then **Add**, then **Add custom connector**, and paste the complete address.

This changes the way that the messages take. Anthropic's [help page](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp) says: "When you add a custom connector, Claude connects to your remote MCP server from Anthropic's cloud infrastructure, rather than from your local device." The server has to be reachable from there, over HTTPS and on port 443. `http://127.0.0.1:8000/mcp` in a connector would mean the cloud's own `127.0.0.1`, and not yours.

### Variables: one idea, several meanings

A file that you commit must not contain a password. So most hosts let you write the name of a variable instead.

> **Predict first.** Your team's `.mcp.json` for Claude Code contains the header `"Authorization": "Bearer ${KNOWLEDGE_BASE_TOKEN}"`. A new colleague clones the repository and has never set that variable. What does the server receive?
>
> - **A.** Nothing, because Claude Code leaves an incomplete entry out.
> - **B.** `Bearer ` with nothing after it.
> - **C.** The text `Bearer ${KNOWLEDGE_BASE_TOKEN}`, as it stands in the file.

<details>
<summary>Check your prediction</summary>

**C.** The [documentation](https://code.claude.com/docs/en/mcp) says that Claude Code "uses the unexpanded `${VAR}` text as-is". It also shows a warning in `claude mcp list`, which only helps if somebody looks there. B happens too, for certain names: Claude Code reads credentials such as `ANTHROPIC_API_KEY` as empty, so that a project's file cannot send them away.

</details>

The other hosts answer the same question differently. In the `env` block of Gemini CLI, a variable that is not set becomes an empty string. The older format of VS Code has `${input:id}`, which does not read a variable at all: it asks the user, and stores the answer. So a line that you copy from one file to another can be valid in both and mean something else.

> **Tip.** If a server answers `401 Unauthorized` for one colleague only, do not begin with the token. Ask whether the variable is set for the program that starts the host. An application that is opened from the desktop need not have read the same settings as your terminal.

### The one command they all run

```json
{
  "command": "uv",
  "args": ["--directory", "/absolute/path/to/23-knowledge-base", "run", "python", "-m", "knowledge_base"]
}
```

`--directory` tells `uv` where the project is, because the host starts the server from a folder that you do not choose. The MCP documentation says that this folder "may be undefined (like `/` on macOS)". So every path in the entry is absolute ([post 05](mcp-005)). A local server also inherits "only a limited subset" of the environment. What it needs goes into the entry's `env` object.

Six complete files belong to the project, one for each host. None contains a comment, so each parses as plain JSON. The one for VS Code has a line of its own, `"tools": ["*"]`, as in the examples of its documentation. If you still have entries in the older format: when VS Code passes them on to a Copilot session, it rejects those with `${input:...}`.

<details>
<summary>Show what two of the six files contain</summary>

[`config_files.py`](codebox) reads all six and checks the shared command. For VS Code and Gemini CLI it prints:

```text
VS Code (vscode.mcp.json): top-level key 'mcpServers'
  knowledge-base         type=stdio   transport key=command  variables=['${KNOWLEDGE_BASE_DIR:-/absolute/path/to/23-knowledge-base}']
                         command: uv --directory <path> run python -m knowledge_base: True
  knowledge-base-remote  type=http    transport key=url      variables=['${KNOWLEDGE_BASE_TOKEN}']

Gemini CLI (gemini-settings.json): top-level key 'mcpServers'
  knowledge-base         type=(none)  transport key=command  variables=none
                         command: uv --directory <path> run python -m knowledge_base: True
  knowledge-base-remote  type=http    transport key=url      variables=['$KNOWLEDGE_BASE_TOKEN']
```

</details>

## 4. Local against remote, from one process

So far each host starts the server itself. The same code can also run once and wait for all of them:

```bash lesson
uv run python -m knowledge_base           # stdio, started by the host
uv run python -m knowledge_base --http    # Streamable HTTP on 127.0.0.1:8000/mcp
```

[Post 04](mcp-004) compared the two transports. Here is a consequence that you meet in daily work.

> **Predict first.** Claude Desktop, Grok Build and Zed use the handbook over stdio. Claude Code and Gemini CLI use it over HTTP, from one running server. You correct a wrong command in `runbooks.md`. How many server processes have to start again before all five hosts give the right answer?
>
> - **A.** Four.
> - **B.** One, the server that runs over HTTP.
> - **C.** None, because all of them read the same file.

<details>
<summary>Check your prediction</summary>

**A.** Three hosts have started three processes, and the two others share a fourth. Each process read the handbook when it started (Section 2). C is right about the file and wrong about the moment: no process opens it a second time.

</details>

![Two columns compare the same server run two ways. On the left, over stdio, Claude Desktop, Grok Build and Zed each start a process with an index of its own. On the right, over Streamable HTTP, Claude Code, VS Code and Gemini CLI share one process and one index at http://127.0.0.1:8000/mcp, where /mcp answers 200 and /mcp/ answers 307. A band at the bottom holds the source files, which are the same for both.](diagrams/03-local-vs-remote.svg)

*The same code on both sides. The difference is who starts the process, and how many there are.*

One process is easier to keep up to date, and it is the natural shape once the handbook is large or needs a password. Is it really the same server, though? [`both_transports.py`](codebox) sends the same series of requests over both transports and compares the transcripts:

```text
== over Streamable HTTP (python -m knowledge_base --http --port <a free port>) ==
transcript identical to the stdio one: True
server log: indexed 5 document(s), 36 section(s), 931 distinct term(s)
server log: serving Streamable HTTP on http://127.0.0.1:<port>/mcp
```

This is the central result of the post: our client got the same answers, character for character. It speaks revision 2026-07-28. A host may still speak an older one ([post 03](mcp-003)). The server answers those too: we opened it with `initialize` for 2025-11-25 and for 2025-06-18, and got the same three tools.

### Two addresses that go wrong

**`/mcp/` is not `/mcp`.** The server answers the slash with a redirect, `307`. On our local address the SDK's client follows it, and its two messages cost four requests. A client that follows no redirects gets no result. Behind an HTTPS proxy that does not pass the scheme on, the redirect points to plain `http://`, and the SDK's client refuses it ([post 21](mcp-021)).

**A public name needs permission.** On `127.0.0.1`, the SDK accepts only local names in the `Host` header. Behind a proxy that forwards `kb.example.com`, every request ends in `421 Invalid Host header`. You name the allowed hosts in `TransportSecuritySettings`, in the code, because our `--http` has no option for it. Your list replaces the default, so `127.0.0.1:8000` has to be on it as well if local clients remain.

> **Watch out.** Binding to `0.0.0.0` makes the `421` go away too, because it switches the checks of `Host` and `Origin` off, and opens the port to your network. This server only reads, but it shows its text to everybody who can reach it, and [post 19](mcp-019) explains why that matters. [Post 21](mcp-021) measures both cases and shows the settings.

<details>
<summary>Show the script's output</summary>

[`http_paths.py`](codebox) speaks to the server's web application in one process, without a network:

```text
bound to 127.0.0.1 (the default):
  POST /mcp                          -> 200  tools: ['search_docs', 'get_doc', 'list_topics']
  POST /mcp/                         -> 307  Location: http://127.0.0.1:8000/mcp
  POST /mcp, Host: kb.example.com    -> 421  Invalid Host header
  POST /mcp, Origin: evil.example    -> 403  Invalid Origin header

bound to 0.0.0.0, no transport_security:
  POST /mcp, Host: kb.example.com    -> 200  tools: ['search_docs', 'get_doc', 'list_topics']
  POST /mcp, Origin: evil.example    -> 200  tools: ['search_docs', 'get_doc', 'list_topics']

bound to 127.0.0.1, transport_security allows kb.example.com:
  POST /mcp, Host: kb.example.com    -> 200  tools: ['search_docs', 'get_doc', 'list_topics']
  POST /mcp, Host: 127.0.0.1:8000    -> 421  Invalid Host header

SDK Client at /mcp  tools=['search_docs', 'get_doc', 'list_topics']
  2 requests: POST /mcp, POST /mcp
SDK Client at /mcp/ tools=['search_docs', 'get_doc', 'list_topics']
  4 requests: POST /mcp/, POST /mcp, POST /mcp/, POST /mcp
```

</details>

## 5. The seventh client, which has no configuration file

Now for the socket that you know to work. [`programmatic_client.py`](codebox) is a small client of our own. It is good for a nightly job or a chat bot, and it is the quickest way to learn whether a server works at all. Its core is short:

```python
    transport = http_transport(args.url) if args.http else stdio_transport()

    # One `Client`, either way. The transport is the only thing that changed,
    # which is the entire argument of post 23 expressed in one line of Python.
    async with Client(transport) as client:
        await probe(client)
```

`Client` does the rest. There is no `initialize` to call, because revision 2026-07-28 removed that handshake ([post 03](mcp-003)).

<details>
<summary>If you have an older script</summary>

Version 1 of the SDK had a helper named `streamablehttp_client()`. It returned two streams and a third thing, a function `get_session_id`, which was easy to forget. The new `streamable_http_client(url)` returns only the two streams. You need not unpack them: hand the whole object to `Client`, as above.

</details>

The function `probe` behaves like a careful host. It lists the tools and calls them. Then it *tries* the resources and the prompts, and goes on without them if the server has none:

```python
    try:
        resources = (await client.list_resources()).resources
    except MCPError as error:
```

What counts as "none"? A server built with `MCPServer` answers with an empty list. A server that does not know the method answers with the error `-32601` (Method not found), which [Streamable HTTP](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http) sends with status `404`. Neither means that something is broken.

And here is the question that the handbook should answer:

```text
search_docs("what do I do when the reconciler falls behind") -> 5 match(es)
  [ 10.03] Frequently asked questions / Why does the reconciler run behind?
           It is designed to. The reconciler is asynchronous and lag of a few minutes is normal and harmless. It only bec
  [  2.83] Runbooks / Reconciliation backlog
           **Symptom.** The `reconciler_lag_minutes` alert fires. No customer sees anything yet, which is exactly why thi
  ...

get_doc('faq', 'why-does-the-reconciler-run-behind') -> 50 words
```

> **Good to know.** The first line of the transcript is `connected to: knowledge-base 0.1.0`. A server has to be told its version: without `version=`, `mcp==2.3.0` sends an empty string. Ours stands in one small file, [`_version.py`](codebox), which the package reads too. So when two colleagues get different answers, you can ask which version each one runs.

## 6. Graceful degradation, asserted rather than claimed

The server offers the same things to every host. What a host *does* with them differs.

> **Find the mistake.** A server can send `instructions`, a text that explains to the model how to use it. A colleague adds a helpful line to ours: "Start with the resource `knowledge://index` to see what the handbook covers. Then call `get_doc`." In their own host it works well. What can go wrong in another one?

<details>
<summary>Show the mistake</summary>

**In some hosts the first step does not exist.** Zed, for one, "currently supports MCP's Tools and Prompts features", and resources are not among them. There the model is told to begin with something that it cannot reach. It may skip the step, give up, or guess. Nobody gets an error. Instructions have to work for the host that can do least, so they should name tools only.

</details>

Every host here uses tools. For the other two building blocks of [post 07](mcp-007), this is what the six manuals say:

| Host | Resources | Prompts |
|---|---|---|
| **Claude Desktop** | yes, in a menu (described for connectors) | yes, in the same menu |
| **Claude Code** | yes, with `@` | yes, as commands |
| **Grok Build** | yes | yes |
| **VS Code** | only for MCP Apps ([post 24](mcp-024)) | not in Copilot sessions |
| **Gemini CLI** | yes, with `@` | yes, as commands |
| **Zed** | not among its supported features | yes |

The MCP site has one table for many clients, the [Extension Support Matrix](https://modelcontextprotocol.io/extensions/client-matrix). It covers extensions only: MCP Apps, two for authorisation, Skills, Tasks and Events.

Our server's real instructions name tools only. Their middle part reads:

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

Behind this stands the rule for the whole server. A client that supports only tools may lose **presentation**, the comfortable ways to reach something. It must not lose **capability**, the thing itself. In one line: **put the capability into a tool, and let richer clients present it more nicely.**

![Three stacked layers. The bottom layer, tools.py, is solid and labelled every host has these. It holds search_docs, get_doc and list_topics. Above it stand resources.py, offered by 4 of our 6 hosts, and prompts.py, offered by 5 of our 6 hosts, both dashed and marked additive. Arrows from both upper layers end in the tools layer. A panel on the right describes the two tests that check the promise.](diagrams/02-capability-matrix.svg)

*The counts come from the table above. The dashed layers make things easier to reach, and add nothing that the tools do not have.*

| Resource | The tool that covers it |
|---|---|
| `knowledge://index` | `list_topics()`: the same documents and headings, as data. The short names of the sections come from `search_docs` |
| `knowledge://doc/{slug}` | `get_doc(slug)`: identical text |
| `knowledge://section/{slug}/{anchor}` | `get_doc(slug, section)`: the same body, without the heading line, which comes in a separate field |

The three prompts are shortcuts. Each starts a search and tells the model which tool to call next, and the model could have done the same.

If you build it the other way round, the server does less in some hosts, and nobody can say why. The host never promised to read resources, and the server correctly published one.

### The two tests that make this a claim instead of a hope

A table in a comment grows old. A test complains. In [`test_server.py`](codebox), `test_every_resource_is_reachable_through_a_tool` reads each resource that `resources/list` returns, and compares:

```python
            slug = uri.rsplit("/", 1)[-1]
            via_tool = (
                await c.call_tool("get_doc", {"slug": slug})
            ).structured_content["text"]
            assert via_tool == via_resource, f"{uri} is not reachable through get_doc"
```

The text has to be identical, and not just similar. (Why these tests open their client inside the test itself is a story of [post 12](mcp-012).) Only the index is compared by content, because `list_topics()` returns data. The second test, `test_a_tools_only_client_can_still_answer_a_real_question`, asks what to do after leaking a secret, and uses nothing but `tools/list` and `tools/call`.

> **Watch out.** The first test sees only what `resources/list` returns, and templates are not in it. We added a template with no tool behind it, and the test still passed. For the section template, [`server_surface.py`](codebox) makes the comparison instead. If you add a template, write its check by hand.

<details>
<summary>Show the comparison for every resource</summary>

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

</details>

## 7. Verifying on each client

"It will not connect." Five steps lead from this sentence to a cause. Each one rules something out before the next begins.

1. **Run the tests.** `uv run --extra dev pytest` in the project. If all 67 pass, the server does what the tests ask of it.
2. **Run our client over stdio.** `uv run python clients/programmatic_client.py`. If it prints its transcript, the server starts and talks.
3. **Run it over HTTP.** Start the server with `--http`, and in a second terminal run the client with `--http`. The transcript should be the same. If only this step fails, look at the transport: address, port, `Host`.
4. **Only now, edit one host's file.** Then quit the host completely and start it again.
5. **Ask a question whose answer you know.** For the reconciler, the `faq` entry should come first and the `runbooks` section second. This finds the server that connects well and has nothing to say.

> **Watch out.** Step 2 does not test your entry. Our client starts the server with its own Python and in the right folder. The host uses the words in the file: `uv`, the path, `env`. So if step 2 works and step 4 does not, one of those words is the first suspect.

Then read what the host wrote down.

| Host | Where to look |
|---|---|
| **Claude Desktop** | `mcp.log` and `mcp-server-NAME.log`, in `~/Library/Logs/Claude` on macOS. On Windows, Anthropic's help page names `%LOCALAPPDATA%\Claude\logs`, and the MCP documentation `%APPDATA%\Claude\logs`. On Linux, `~/.config/Claude/logs` |
| **Claude Code** | `claude mcp get <name>`, or `/mcp` in a session |
| **Grok Build** | the Output panel, entry **MCP Logs** |
| **VS Code** | **MCP: List Servers**, then **Show Output** |
| **Gemini CLI** | `/mcp`, or start it with `--debug` |
| **Zed** | the coloured dot in **Settings > AI > MCP Servers**, with a message when you point at it |

### Look up the symptom

| What you see | Likely cause, and what to do |
|---|---|
| None of the file's servers appears | Wrong top-level key, or the host has not read the file yet. Compare with Section 3, then quit and restart. |
| The same, or a parse error that names the file | Not valid JSON: a comment, a comma too many, a single backslash ([post 05](mcp-005)). |
| The server is "pending" or "disconnected" | The project is not approved in Claude Code, or the folder is not trusted in Gemini CLI. |
| One entry is skipped or refused, and `type` is missing | Claude Code needs `"type": "http"` for a remote server. Grok Build and the older format of VS Code list `"type": "stdio"` as required for a local one. |
| It works in the terminal and not from the host | A relative path, or `uv` is not on the host's `PATH`. Write absolute paths, also for the command. |
| Claude Desktop logs `ENOENT` on Windows, with `${APPDATA}` in a path | Add `APPDATA` with its full value to the entry's `env`, as the MCP guide advises. |
| `401`, or an empty credential | The variable is not set, or it is written in another host's syntax. |
| A connector cannot reach a server that you can reach | The connector comes from Anthropic's cloud (Section 3). |
| Connection refused | Nothing listens at this address. Start the server with `--http` and compare the port. |
| `307`, a refused redirect, or every call arrives twice | The address ends in `/mcp/`. Remove the slash. |
| `421 Invalid Host header` | A public name reaches a server on loopback. Allow the name in the code (Section 4). |
| The host cannot read a message, or drops the server | Something other than MCP was written to standard output. Send logs to standard error. |
| Every search finds nothing | The handbook was not found. The log says `no documents found`. Give `KNOWLEDGE_DIR` an absolute path. |
| Resources or prompts are missing | Expected in some hosts (Section 6). Nothing is lost. |

## 8. When this shape is the wrong one

- **Only one host will ever use the server.** Then use everything that this host can do.
- **The interface is the point.** A map to click on loses much when it becomes text. [Post 24](mcp-024) shows a tool that brings its own page, and still answers in words.
- **There is far more text.** Our index in memory suits five documents. With fifty thousand, the hard part is the search, and MCP has no opinion about it.
- **The answer depends on who asks.** This server shows the same text to everybody and checks no token. The `Authorization` headers in our files only show where one would go. With personal data, [post 20](mcp-020) comes first.

## 9. Make it run: the project, the clients, and the scripts behind this post

The project is in the [code panel](codebox). It needs only `mcp[cli]==2.3.0`, and `pytest` for its 67 tests, 37 in [`test_index.py`](codebox) and 30 in [`test_server.py`](codebox). The five scripts behind the printed results are linked where the post uses them. Press Run on any of them: each takes a few seconds, needs no host and no internet, and stops what it started.

We ran no host for this post. What it says about hosts comes from their documentation, and for Gemini CLI also from its source. The last step is therefore yours: connect the server to two of the six, ask both the question about the reconciler, and compare.

## Case file: the sixth colleague

This veterinary practice is invented, and the rules that it runs into are the ones above.

Six people work in the practice, and each has a favourite application. Their handbook server holds opening hours, emergency numbers and the steps for a night call. It runs over HTTPS on a small computer in the back room, at `https://handbook.vets.example/mcp`. That name leads to an address inside the practice's own network. The server checks no token. Claude Code, Grok Build, VS Code, Gemini CLI and Zed all reach it. Noa uses Claude Desktop, has pasted the same address into a custom connector, and gets no connection. You are asked to help.

> **Case question 1.** You run the Python client from Section 5 on Noa's laptop, with that same address. It prints the whole transcript. What do you conclude?
>
> - **A.** The server treats Noa's laptop differently from the other five.
> - **B.** Claude Desktop needs another top-level key for this entry.
> - **C.** The connector and the Python client do not set out from the same place.

<details>
<summary>Check your answer</summary>

**C.** The client starts from the laptop, inside the network. The connector starts from Anthropic's cloud, where the address in the back room leads nowhere. The transcript clears A, because the laptop was served. B belongs to a file, and a connector has none.

</details>

> **Case question 2.** Noa is on call tonight and needs the handbook in Claude Desktop. What do you set up?
>
> - **A.** A second copy of the server, started by Claude Desktop on Noa's laptop.
> - **B.** An opening in the practice's router, so that everybody on the internet can reach the server.
> - **C.** The same address as a `url` in `claude_desktop_config.json`.

<details>
<summary>Check your answer</summary>

**A.** A local entry with a command needs no way into the practice's network. It has a price that you know from Section 4: Noa's copy is as old as its last start, and the files on the laptop have to be kept up to date. B would work, and it would show the emergency numbers to the whole internet, because this server asks nobody who they are. A firewall could admit only the addresses that Anthropic publishes for its cloud, but other people's connectors come from there too. C appears in none of the documented examples: that file starts local commands, and remote servers go through Connectors.

</details>

> **Case question 3.** Next month the server gets a token. The practice sends one line to the five others: `"Authorization": "Bearer ${HANDBOOK_TOKEN}"`. Everybody pastes it under `headers` and sets the variable correctly. VS Code uses the new `.mcp.json`, and Grok Build its Agents Window with `.cursor/mcp.json`. In how many of the five hosts does the documentation say that this line works?
>
> - **A.** In all five, because the header is part of the protocol.
> - **B.** In three.
> - **C.** In one, because each host has a syntax of its own.

<details>
<summary>Check your answer</summary>

**B.** Claude Code, VS Code and Gemini CLI replace `${NAME}`. The Agents Window of Grok Build wants `${env:HANDBOOK_TOKEN}`, although the terminal interface of the same product documents `${NAME}`. For Zed no variables are documented, so the token itself would have to stand in the settings file of that computer. A is right about the header and forgets that the host has to fill it in first.

</details>

<details>
<summary>Close the case</summary>

Nothing was wrong with the server, and no line of it changes. Noa gets a local entry tonight. If the practice wants a connector later, the server first needs a public address and a login. The note to the others gets three versions of one line, and beside each stands the name of the host.

</details>

## Common pitfalls

A last look at the traps, each of which you have now met:

1. Copying an entry from one host to another without checking the key, the `type` and the way to write a variable.
2. Giving a connector an address that only your own network can reach.
3. Leaving a variable unset, and looking for the fault in the token.
4. Changing the handbook and forgetting that every running process still has the old one.
5. Making a resource or a prompt the only way to something.
6. Believing that a host's entry is right because your own client works.

## Further reading

- Specification, [*"Transports"*](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports), revision 2026-07-28, with its page on Streamable HTTP: the single endpoint, the `Origin` rule, and binding to loopback.
- The hosts' own pages, to check again when something changes: [Claude Code](https://code.claude.com/docs/en/mcp), [Grok Build](https://docs.grok.com/build/agents-window/mcp), [VS Code](https://code.visualstudio.com/docs/agents/reference/mcp-configuration), [Gemini CLI](https://github.com/google-gemini/gemini-cli/blob/main/docs/tools/mcp-server.md) and [Zed](https://zed.dev/docs/ai/mcp).
- MCP documentation, [*"Connect to local MCP servers"*](https://modelcontextprotocol.io/docs/2026-07-28/develop/connect-local-servers) and *"Connect to remote MCP Servers"*: Claude Desktop's file, its logs, and the steps for a connector.
- Robertson, S. and Zaragoza, H., *"The Probabilistic Relevance Framework: BM25 and Beyond"* (2009): the formula of Section 2, and why it marks long texts down.
- [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk), release 2.3.0: `MCPServer`, `Client`, and `TransportSecuritySettings`.

## What to read next

- **[Post 24 - MCP Apps, extensions, and where the protocol goes next](mcp-024):** the last post: a tool that brings its own page, and still answers in words for every host that cannot show it.
- **[Post 07 - Resources and prompts: the primitives that are not tools](mcp-007):** what the two dashed layers are for, and who decides when they are used.
