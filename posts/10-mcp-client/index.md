# 10 - Building your own MCP client

> **TL;DR.** A model never sees a server. It sees what a client of the Model Context Protocol (MCP) passes on, and it cannot see what was left out. In this post we build such a client: one function that connects to any server, a reader for results, and both ways of answering a server that asks a question in the middle of a call. Most of it is short, and the two mistakes that cost the most look like careful code.

![A client shown as one box between a host on the left and a server on the right. Inside the box, five numbered parts are named: the transport, request identifier correlation, the response cache, the multi round-trip driver, and the result reader, which tells the host in one flag whether the call worked, and what it brought. A band across the bottom states the lifetime rule: the client wraps a task group, so the task that opens the connection must also close it.](diagrams/01-client-internals.svg)

*Five parts, one connection, and one rule about who may close it.*

<details>
<summary>In a hurry? The whole post in one minute</summary>

Reading the full post? Leave this closed, because it gives away the answers.

- **A failed tool does not raise.** It returns an ordinary result with `isError: true`. A `try`/`except` around the call never sees it, and the model takes the error for an answer.
- **Fold the failures of a call into one flag.** Ours is `ok`, and a failure reaches the model with `TOOL FAILED` in front. A lost HTTP connection ends the whole block instead, so it needs a handler there.
- **`ok=False` does not mean that nothing happened.** The tool may have done its work before the answer was lost or rejected.
- **Text is one of five kinds of content block.** Describe pictures and sound, keep them for the host, and give unknown kinds a placeholder.
- **The task that opens a connection has to close it.** Two contexts closed by hand from another task left a server process running. One `async with` did not.
- **A callback is also a declaration.** Without an `elicitation_callback`, a tool that needs to ask is refused with `-32021`, even if you answer questions by hand.
- **Never call a bare `input()` in a coroutine.** While the user thinks, every connection stands still, and so does every timeout.

**Have ten minutes?** Read [Section 1](#1-the-question-the-client-that-lied-to-its-model) for the lie, [Section 4](#4-lifetimes-and-the-subprocess-the-cleanup-code-leaked) for the leak, and [Section 6](#6-calling-a-tool-and-reading-the-result-properly) for the reader that repairs the first.

</details>

> **Before you start.**
>
> **Prerequisites:** [Post 05 - Your first MCP server](mcp-005).
>
> **Safe to skip?** You can skip this post if you can open one server over stdio, HTTP, and in memory with the Python SDK's `Client`, tell a failed tool from a failed request, drive an `input_required` result by hand, and close a connection without leaving a process behind.
>
> **After reading, you will be able to:**
>
> - Connect to a server over standard input and output, Streamable HTTP, or in memory, through one code path.
> - Read every content block type a tool can return, and branch on isError rather than on exceptions.
> - Answer a server that asks a question mid-call, both automatically through a callback and by hand.
> - Tear a connection down without leaking the subprocess it held, even when the code inside the connection raises.

---

## 1. The question: the client that lied to its model

You are at the doctor's, in a country whose language you do not speak. The doctor says: "We could not do the test. Your pulse was 140, and the limit is 100. Come back on Tuesday."

Your interpreter turns to you: "Your pulse was 140. The limit is 100. Come back on Tuesday."

Every word of that is correct. You go home and tell your family that the test is done.

A client is the interpreter between a model and a server. Here is one that leaves out a sentence, from [`lying_client.py`](codebox). It looks defensive, and many hand-written clients start like this:

```python
async def naive_call(session, tool_use):
    try:
        result = await session.call_tool(tool_use.name, tool_use.input)
        text = "\n".join(c.text for c in result.content if hasattr(c, "text")).strip()
    except Exception as e:
        text = f"TOOL_ERROR: {type(e).__name__}: {e}"
    return text
```

We let it ask the server of [post 05](mcp-005) to find a process, with a text where a number belongs. The server refuses. This is what the model gets to read:

```
starts with TOOL_ERROR: False
Error executing tool find_process: 2 validation errors for find_processArguments
```

The `except` never ran. It catches a request that is rejected, or a server process that dies. But a tool that fails raises nothing. As [post 03](mcp-003) showed, its failure arrives as a successful response of JSON-RPC, the message format under MCP, with `isError` set to `true`. This client read the text and left out the flag.

Here we were lucky, because the text happens to begin with "Error". The next server may send only "Pulse 140, limit 100", and then nothing is left that tells a failure from an answer.

<details>
<summary>Show the raw result</summary>

```json
{
  "_meta": {
    "io.modelcontextprotocol/serverInfo": {
      "name": "system-info",
      "version": "0.2.0"
    }
  },
  "content": [
    {
      "type": "text",
      "text": "Error executing tool find_process: 2 validation errors for find_processArguments\nname\n  Field required [type=missing, input_value={'limit': 'not-a-number'}, input_type=dict]\n    For further information visit https://errors.pydantic.dev/2.14/v/missing\nlimit\n  Input should be a valid integer, unable to parse string as an integer [type=int_parsing, input_value='not-a-number', input_type=str]\n    For further information visit https://errors.pydantic.dev/2.14/v/int_parsing"
    }
  ],
  "isError": true,
  "resultType": "complete"
}
```

</details>

The flag is the first of three defects in this small client:

- **It reads failures as answers.** Section 6 repairs that.
- **It keeps only text.** A result can also hold pictures, sound, links, and embedded resources, and the join drops all of them without a word. It never looks at `structuredContent` either, the form of the answer that a program can use.
- **It does not say who closes the connection.** That can leave processes running, and it gets a section of its own, Section 4.

**What does a client have to do so that the model hears what the server said?** The rest of this post builds one that does. You can read the finished project in the [code panel](codebox).

## 2. Client and host, one more time

[Post 02](mcp-002) gave each word its job. The **host** is the application. It owns the model, the conversation, and every decision about permission. A **client** is the object inside it that speaks the protocol, one for each connected server. The **server** offers tools, resources, and prompts.

In our project the line between client and host runs between files:

- **This post, the client:** [`connection.py`](codebox), [`results.py`](codebox), and [`interactive.py`](codebox).
- **[Post 11](mcp-011), the host:** [`catalog.py`](codebox), [`permissions.py`](codebox), [`providers.py`](codebox), and [`loop.py`](codebox).

A host with four servers holds four clients. Merging their tools into one list for the model is the host's work.

## 3. Three transports, one `Client`

We use the client of the Python software development kit (SDK), `mcp==2.3.0`. Its class `Client` looks at what you hand it, and decides from that how to connect:

| What `Client(...)` is given | What it does |
|---|---|
| an `MCPServer` object | connects inside this process, without a child process or a socket |
| a `str` | treats it as the address of a Streamable HTTP server, always |
| a `StdioServerParameters` | starts the command as a child process and talks over standard input and output (stdio) |
| anything else | uses it as a transport, such as `stdio_client(params)` or `streamable_http_client(url, http_client=...)` |

`StdioServerParameters` has been accepted directly since release 2.1.0. Older code wraps it in `stdio_client(...)`, which still works.

> **Watch out.** There is no `Client("stdio://...")`. A string is always an HTTP address, so the HTTP library rejects it. The error arrives in a wrapping that Section 4 explains: `raised ExceptionGroup; inside it: UnsupportedProtocol: Request URL has an unsupported protocol 'stdio://'.`

When you open a `Client`, it sends `server/discover`. If the server is too old to know that method, the client falls back to the `initialize` handshake. That is the probe from [post 04](mcp-004), and with the default `mode="auto"` you get it for free.

> **Predict first.** We open a `Client` over stdio and make one call, to `get_system_info`. The tool publishes an output schema, a promise about the shape of its answer, and this client checks answers against it. Nobody has asked for the list of tools. How many messages has the client written when we get our result?
>
> - **A.** One, the call.
> - **B.** Two, the discovery and the call.
> - **C.** Three.

<details>
<summary>Check your prediction</summary>

**C.** To check the answer, the client needs the schema, and the schema stands in the list of tools. So after the answer has arrived, and before you see it, the client sends a `tools/list`. B is what the application asked for, plus the greeting.

</details>

[`wire_frames.py`](codebox) records them. This is the second one, the call:

```json
{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"get_system_info","arguments":{},"_meta":{"io.modelcontextprotocol/protocolVersion":"2026-07-28","io.modelcontextprotocol/clientInfo":{"name":"mcp","version":"0.1.0"},"io.modelcontextprotocol/clientCapabilities":{"elicitation":{"form":{},"url":{}}}}}}
```

The SDK wrote the whole `_meta`, and it does so for every request, because a server must not rely on what an earlier one said. Two entries are your business. `clientInfo` is the SDK's own name unless you pass a `client_info`. And `elicitation` stands there only because the script passed a callback for questions, which will matter in Section 7.

Over HTTP the same JSON is the body of a POST, and [`transports.py`](codebox) shows that the SDK also writes the headers from [post 04](mcp-004):

```http
POST /mcp HTTP/1.1
Content-Type: application/json
Accept: application/json, text/event-stream
MCP-Protocol-Version: 2026-07-28
Mcp-Method: tools/call
Mcp-Name: get_system_info
```

> **Good to know.** Some servers want one of a tool's arguments repeated in a header, and the client learns that from the list of tools. So list the tools before you call them over HTTP. If the server answers `HeaderMismatch` (`-32020`), the SDK fetches the list and sends the call once more.

### One function for all three

In the project, a `ServerSpec` describes how to reach a server. This function in [`connection.py`](codebox) turns it into what `Client` wants:

```python
async def _transport_for(spec: ServerSpec, stack: AsyncExitStack) -> Any:
    """Build the argument `Client(...)` wants, by transport.

    `Client` dispatches on the shape of what it is given: an `MCPServer` runs
    in process, a `str` is always an HTTP URL (there is no `stdio://` form),
    and anything else is used as a transport.
    """
    if spec.transport == "memory":
        if spec.server is None:
            raise ValueError(f"server {spec.name!r}: memory transport needs a server object")
        return spec.server

    if spec.transport == "http":
        if not spec.url:
            raise ValueError(f"server {spec.name!r}: http transport needs a url")
        if not spec.headers:
            # The plain form. `Client("https://...")` would also work; going
            # through the transport keeps one code path.
            return streamable_http_client(spec.url)
        # Headers, auth, and timeouts need a client you built. Note the
        # import: v2 ships httpx2, and `import httpx` here would give you a
        # different library whose exceptions the SDK never raises.
        import httpx2

        http_client = await stack.enter_async_context(
            httpx2.AsyncClient(
                headers=spec.headers, timeout=httpx2.Timeout(30.0, read=300.0)
            )
        )
        return streamable_http_client(spec.url, http_client=http_client)

    if not spec.command:
        raise ValueError(f"server {spec.name!r}: stdio transport needs a command")
    params = StdioServerParameters(
        command=spec.command,
        args=spec.args,
        env=spec.env,
        cwd=spec.cwd,
    )
    return stdio_client(params)
```

[`transports.py`](codebox) opens the server of post 05 through it three times:

```
memory server 'system-info' version '0.2.0', protocol 2026-07-28, tools: get_system_info, find_process, terminate_process, watch_cpu
stdio  server 'system-info' version '0.2.0', protocol 2026-07-28, tools: get_system_info, find_process, terminate_process, watch_cpu
       processes the stdio connection started: True; still running after the block: 0
http   server 'system-info' version '0.2.0', protocol 2026-07-28, tools: get_system_info, find_process, terminate_process, watch_cpu
```

The one in memory is not a stand-in. Every request goes through the server's real handlers, schemas, and checks. Only the process, the socket, and the JSON-RPC framing are missing. That is why the project's tests run in seconds, and [post 12](mcp-012) builds on it.

A `ServerSpec` can also come from a file. `ServerSpec.from_config` reads the `mcpServers` format from [post 05](mcp-005): an entry with a `url` is HTTP, and one with a `command` is stdio. The advice about absolute paths holds here too. Our [`servers.example.json`](codebox) uses a relative one, which works only from inside the project's own folder.

### If you know version 1 of the SDK

Three things have changed, and each can cost you an afternoon:

- **The library is `httpx2`, not `httpx`.** The two are separate. The SDK never raises an exception of `httpx`, and `streamable_http_client` does not expect its clients.
- **`streamablehttp_client` is gone.** The function is `streamable_http_client`, with one more underscore. It yields two streams and no longer a third value, `get_session_id`, because there are no sessions any more.
- **A timeout is a number of seconds.** `read_timeout_seconds` used to be a `timedelta`. Now it is a float, and nothing checks the type when you build the `Client`.

The last one fails late. [`lifetimes.py`](codebox) passes a `timedelta`, and the first request breaks without naming the parameter: `escaped as ExceptionGroup; inside it: TypeError: unsupported operand type(s) for +: 'float' and 'datetime.timedelta'`.

> **Watch out.** A slash too many at the end of the address can go unnoticed. Our server answers a POST to `/mcp/` with status 307, a redirect to `/mcp`, and an empty body. The SDK follows a redirect that stays on the same server and keeps the method. A client of your own that does not follow it sees an empty answer.

<details>
<summary>Show both clients at the wrong address</summary>

`PORT` stands for the free port that the script picked.

```
POST /mcp/ without following redirects: HTTP 307, Location http://127.0.0.1:PORT/mcp, body 0 bytes
the SDK client on /mcp/: connected, 4 tools
```

</details>

## 4. Lifetimes, and the subprocess the cleanup code leaked

A stdio connection owns a process, and somebody has to end it. This is how code for version 1 often did it, kept in [`lifetimes.py`](codebox) in a class called `HandRolled`:

```python
    async def open(self):
        # Do not do this.
        self._transport_cm = stdio_client(params)
        self._read, self._write = await self._transport_cm.__aenter__()
        self.session = ClientSession(self._read, self._write)
        await self.session.__aenter__()

    async def close(self):
        await self.session.__aexit__(None, None, None)
        await self._transport_cm.__aexit__(None, None, None)
```

It opens two things, and closes them in reverse order. We open it in one task, close it from another, and look at the list of processes:

```
== hand-rolled: entered in one task, closed from another ==
server process running after open(): True
close() raised RuntimeError: Attempted to exit cancel scope in a different task than it was entered in
server process still running after close(): True
```

Two bugs work together here.

**The wrong task closes it.** The transport and the session each contain a task group of the library `anyio`, a set of background tasks that start and end together. A task group must be exited by the task that entered it. But `close()` runs in whatever task happens to call it. In a real host that may be a signal handler or a shutdown hook.

**The second line never runs.** When the first `__aexit__` raises, Python leaves the method. The transport is not closed, and so the process lives on.

> **Find the mistake.** A colleague puts the second line into a `finally`. From then on the server's process is gone after every `close()`. "The `RuntimeError` is still in the log," they say, "but it is harmless now." What will the code that calls `close()` notice?

<details>
<summary>Show the mistake</summary>

**Everything after `close()` is skipped.** The error still comes, because the task is still the wrong one, and it goes on to the caller. A host that closes four connections in a loop stops at the first, and the other three stay open. The repair has to change who closes the connection.

</details>

The `Client` of version 2 stands where the colleague stands. Inside, the SDK keeps its layers on an **exit stack**, which goes on closing the rest when one layer raises. So its process is gone, even when the wrong task closes it: `server process still running after __aexit__: False`. But the caller gets the same `RuntimeError`.

We need the exit stack and the right task. `AsyncExitStack` comes with Python. It closes everything that it opened, in reverse order, also after an exception. And because we wrap it in a context manager, the task that opens the connection is the one that closes it. From [`connection.py`](codebox):

```python
@asynccontextmanager
async def open_connection(
    spec: ServerSpec,
    *,
    elicitation_callback: Any = None,
    read_timeout_seconds: float | None = None,
) -> AsyncIterator[ServerConnection]:
    """Connect, yield, and tear down in the same task.

    Use it as a context manager and the lifetime problem disappears:

        async with open_connection(spec) as conn:
            tools = await conn.list_tools()

    `read_timeout_seconds` is a float of seconds in v2, not a `timedelta`.
    """
    async with AsyncExitStack() as stack:
        transport = await _transport_for(spec, stack)
        client = await stack.enter_async_context(
            Client(
                transport,
                elicitation_callback=elicitation_callback,
                read_timeout_seconds=read_timeout_seconds,
            )
        )
        yield ServerConnection(spec, client)
```

> **Tip.** Give `read_timeout_seconds` a value: clients **should** "Implement timeouts for tool calls", says the Tools page. Without one, a call over stdio may wait for ever. Over HTTP the client gives up after 300 seconds of silence, and the whole connection goes. Our command line takes 60.

### The exception that arrives in a wrapper

What if your own code fails inside the block? The script raises a `ZeroDivisionError` there:

```
== open_connection, with a body that raises ==
escaped as ExceptionGroup, nested 2 deep; members: ['ZeroDivisionError']
server process running inside the block: True; after it: False
```

The process is gone, as promised. But the error has changed its shape. Each task group that it passes on the way out puts it into an `ExceptionGroup`. So an `except ZeroDivisionError` around the whole block does not fire, and neither does an `except ConnectionError` in your host.

Catch errors inside the block where you can. Outside it, use `except*`, which looks into groups and needs Python 3.11. Our project still supports 3.10, so it unpacks the group with a small function.

<details>
<summary>Show the function, and the test that uses it</summary>

From [`connection.py`](codebox):

```python
def flatten(exc: BaseException) -> list[BaseException]:
    """Unwrap nested ExceptionGroups.

    An exception raised inside `async with Client(...)` escapes through an
    anyio task group, which re-raises it wrapped in an `ExceptionGroup`. So
    `pytest.raises(ZeroDivisionError)` does not match, and neither does a
    plain `except ZeroDivisionError` in host code. Worth knowing before you
    spend an afternoon on it.
    """
    nested = getattr(exc, "exceptions", None)
    if nested is None:
        return [exc]
    return [inner for e in nested for inner in flatten(e)]
```

`test_the_connection_closes_cleanly_even_when_the_body_raises` raises the error, catches a `BaseException`, and finds the `ZeroDivisionError` in it with `flatten`. Then it calls a tool over the closed connection, and checks that the call fails with a message about a closed connection instead of hanging.

</details>

## 5. Discovery: what the server has

Once the connection is open, the client knows who it is talking to. `ServerConnection`, the project's thin wrapper around `Client`, passes on what a host needs:

```python
    @property
    def server_info(self) -> Any:
        return self.client.server_info

    @property
    def protocol_version(self) -> str | None:
        return self.client.protocol_version

    async def list_tools(self) -> list[Tool]:
        return await _all_pages(self.client.list_tools, "tools")

    async def list_resources(self) -> list[Any]:
        return await _all_pages(self.client.list_resources, "resources")

    async def list_prompts(self) -> list[Any]:
        return await _all_pages(self.client.list_prompts, "prompts")
```

`server_info` is the name and version that the server gives itself. In this revision it arrives in the `_meta` of a result, and a server may leave it out. Then the property is `None`, so do not build on it.

> **Find the mistake.** A colleague shortens `list_tools` to `return list((await self.client.list_tools()).tools)`. With our server it works. Remember how [post 07](mcp-007) described long lists. With which servers will it go wrong, and what will the model notice?

<details>
<summary>Show the mistake</summary>

**With servers that send their list in pages.** The line returns the `.tools` of the first page and throws away `nextCursor`. The model notices nothing, because nobody tells it that there are more tools. The server of post 05 cannot show it: it is built with `MCPServer`, which always sends a single page.

</details>

`_all_pages` goes on asking with `cursor=` until `next_cursor is None`. An empty string is still a cursor. After 100 pages it raises, because a broken server may never stop.

### What the client may remember

The four list methods and `read_resource` take a `cache_mode`, because their results say how long they stay fresh ([post 07](mcp-007)). `call_tool` and `get_prompt` do not, because theirs say nothing about it. The cache is on by default, and `cache=None` turns it off. Our server sends a `ttlMs` of 0 with every list, so the client asks again every time, and none of these lists is served from memory.

<details>
<summary>Show the caching fields of the four lists</summary>

From [`resources_prompts.py`](codebox):

```
tools/list                 ttlMs=0 cacheScope='private'
resources/list             ttlMs=0 cacheScope='private'
resources/templates/list   ttlMs=0 cacheScope='private'
prompts/list               ttlMs=0 cacheScope='private'
```

</details>

A list also need not keep its order. The [Tools page](https://modelcontextprotocol.io/specification/2026-07-28/server/tools) says only that servers **should** return tools in the same order each time. So find a tool by its name.

### The list on the screen

The project's command line prints what it has found. [`cli_run.py`](codebox) runs it:

```
$ mcp-host list
[ok] system-info: system-info 0.2.0 (protocol 2026-07-28)

system-info
  get_system_info  [read-only]
      Read current CPU, memory, and disk usage for this machine.
  find_process  [read-only]
      Find running processes whose name contains `name`, case-insensitively.
  terminate_process  [DESTRUCTIVE]
      Terminate a running process, after the user confirms.
  watch_cpu  [read-only]
      Sample CPU usage once a second and report the series.
```

The tags in brackets are the server's own claims, its annotations. A client **must** treat them as untrusted unless the server is trusted, so ours shows them and draws no conclusion. What follows from them is for the host to decide, in [post 11](mcp-011).

> **Watch out.** `system-info` appears twice in the second line, and the two are different things. The first is the key from your configuration file. The second is what the server calls itself, and another server may use the same name. If you have to tell servers apart, use the key.

## 6. Calling a tool, and reading the result properly

Now for the interpreter's missing sentence. [`wire_frames.py`](codebox) writes three calls by hand, and prints what comes back:

```
-> {"name": "find_process", "arguments": {"name": "zzz-no-such-process"}}
<- {"jsonrpc":"2.0","id":1,"result":{"content":[{"text":"{\n  \"query\": \"zzz-no-such-process\",\n  \"total_matches\": 0,\n  \"returned\": 0,\n  \"processes\": []\n}","type":"text"}],"isError":false,"resultType":"complete","structuredContent":{"query":"zzz-no-such-process","total_matches":0,"returned":0,"processes":[]},"_meta":{"io.modelcontextprotocol/serverInfo":{"name":"system-info","version":"0.2.0"}}}}
-> {"name": "get_sysinfo", "arguments": {}}
<- {"jsonrpc":"2.0","id":2,"result":{"content":[{"text":"Unknown tool: get_sysinfo","type":"text"}],"isError":true,"resultType":"complete","_meta":{"io.modelcontextprotocol/serverInfo":{"name":"system-info","version":"0.2.0"}}}}
-> {"name": "find_process", "arguments": "not-an-object"}
<- {"jsonrpc":"2.0","id":3,"error":{"code":-32602,"message":"Invalid request parameters","data":""}}
```

One success and two failures, and only the last looks like one. It has an `error` instead of a `result`, and the SDK raises an exception for it. The second is a normal result with a flag. Over HTTP it even travels with status 200: `find_process with a bad argument: HTTP 200, isError true, resultType 'complete'`.

[Post 03](mcp-003) explained the reason for the two channels, and [post 05](mcp-005) noted that the specification would put the unknown tool into the other one. For a client the lesson is short: **read both, and you need not care which one a server chose.**

### One outcome for both kinds of failure

You could try to remember the flag at every call. It is safer to need only one place that knows about it. In [`results.py`](codebox), this function turns a result into a `ToolOutcome`:

```python
def read_result(tool: str, result: CallToolResult) -> ToolOutcome:
    """Turn a `CallToolResult` into something a host can branch on.

    `result.is_error` is checked explicitly. It is optional on the wire and
    defaults to False, so absent and false mean the same thing. And it is
    *not* an exception, so nothing upstream of here will have caught it.
    """
    blocks = tuple(describe_block(b) for b in (result.content or []))
    return ToolOutcome(
        tool=tool,
        ok=not bool(result.is_error),
        blocks=blocks,
        structured=result.structured_content,
        failure=None if not result.is_error else "server reported isError",
    )
```

And in [`connection.py`](codebox), the exceptions join it:

```python
    async def call_tool(
        self, name: str, arguments: dict[str, Any] | None = None
    ) -> ToolOutcome:
        """Call a tool and come back with something safe to branch on.

        Two kinds of failure are folded into `ToolOutcome.ok`:

        - the call raised: a protocol error, a stdio server that died, a
          `read_timeout_seconds` that ran out, or an answer the SDK rejected;
        - the call returned with `is_error`: the server reports a failure.

        A lost HTTP connection is neither. The transport cancels the code
        inside `open_connection`, and the exception leaves that block. Handle
        it there.

        The broad `except Exception` is deliberate. A host that dies because
        one tool call blew up is worse than a host that tells the model the
        call blew up.
        """
        try:
            # A model can write half a character. UTF-8 cannot carry it, and
            # over stdio the attempt to send it would end the connection.
            json.dumps(arguments, ensure_ascii=False, default=str).encode()
            result = await self.client.call_tool(name, arguments or {})
        except Exception as exc:  # noqa: BLE001 - see docstring
            return ToolOutcome.failed(name, reasons(exc))
        return read_result(name, result)
```

Now a failed call gives the host `ok=False`, whether it raised or carried the flag. What goes to the model comes from `ToolOutcome.for_model`, which puts the missing sentence back in front:

```
TOOL FAILED (find_process): Error executing tool find_process: 2 validation errors for find_processArguments
```

A model that recognises a failure may correct the argument and call again.

<details>
<summary>Show the flag in Python, and the test that guards it</summary>

On the wire the field is `isError`, and in Python `is_error`. [`lying_client.py`](codebox) prints its definition, and what happens if you set it to `None`:

```
FieldInfo(annotation=bool, required=False, default=False, alias='isError', alias_priority=1)
1 validation error for CallToolResult
is_error
  Input should be a valid boolean [type=bool_type, input_value=None, input_type=NoneType]
```

So a missing flag means `False`, as the specification says. The comment on `isError` in the schema gives the reason for the whole design: "Any errors that originate from the tool SHOULD be reported inside the result object, with `isError` set to true, *not* as an MCP protocol-level error response. Otherwise, the LLM would not be able to see that an error occurred and self-correct."

This test in [`test_client.py`](codebox) looks at the result one level below our wrapper:

```python
async def test_the_raw_result_would_have_looked_successful():
    """Same call, one level lower, to show what `read_result` is protecting
    against: the response is a perfectly ordinary CallToolResult."""
    async with Client(system_info_server) as client:
        raw = await client.call_tool("find_process", {"limit": "not-a-number"})

        assert raw.is_error is True
        assert raw.result_type == "complete"  # a *successful* response
        assert read_result("find_process", raw).ok is False
```

</details>

**One failure gets past this function.** Over Streamable HTTP, the server can disappear, or stay silent for longer than the HTTP client allows. Then the transport's task group cancels the code inside the connection block, our `call_tool` with it. No outcome comes back. The whole `async with` ends with an `ExceptionGroup`, and in it is a `ConnectError` or a `ReadTimeout`.

So a host needs a handler around the block as well, one for each connection. A stdio server that dies does not need it: there the call itself raises, and we get `ok=False`. The same is true of a `read_timeout_seconds` that runs out first, and then the connection stays usable.

> **Predict first.** A server has a tool `move_file`. It moves the file, and then returns data that do not fit the tool's own output schema. Our client checks answers against that schema. What does `conn.call_tool` give us, and where is the file?
>
> - **A.** `ok=False`, and the file has moved.
> - **B.** `ok=False`, and the file is where it was.
> - **C.** `ok=True`, and the file has moved.

<details>
<summary>Check your prediction</summary>

**A.** By the time anybody looks at the answer, the tool has done its work. If the client finds the fault, the SDK raises an exception, as [post 06](mcp-006) showed, and our `except` makes `ok=False` of it. If the server finds it first, the result says `isError: true`, and the flag is the same. B reads "failed" as "did not happen".

</details>

So `ok=False` only means "we have no good answer". A timeout leaves the same doubt, and so does a block that ended because the connection was lost. Before a host repeats a call that changes something, it should look at what is there.

![A decision flow for one tool result. The first question is whether the call raised, and a yes becomes a failed outcome. Otherwise the flow asks whether is_error is true, before the content is used, and a yes becomes the same failed outcome. On the success path, structuredContent is expected when the tool declares an output schema, and each content block is dispatched by its type through five branches for text, image, audio, resource link, and embedded resource, plus a sixth branch for an unknown type. Images, audio, and binary resources are described and not inlined.](diagrams/02-result-handling.svg)

*Above the line, did it work? Below it, what did it bring?*

### Five kinds of block, and a sixth branch

The second defect was the join over `.text`. [Post 06](mcp-006) listed the five kinds of content block from the server's end. This is what a client does with them:

| `type` | Required fields | What to do with it |
|---|---|---|
| `text` | `text` | Use it. This is the common case. |
| `image` | `data` (Base64), `mimeType` | Show it or describe it. Never paste the Base64 into the model's text. |
| `audio` | `data` (Base64), `mimeType` | The same. |
| `resource_link` | `uri`, `name` | It is only a pointer. Decide whether to follow it. |
| `resource` | a nested `resource` with `uri`, plus `text` or `blob` | Pass on the text, describe the blob. |

`describe_block` in [`results.py`](codebox) makes a safe line of text from each, and keeps the original for the host. [`content_blocks.py`](codebox) tries all five, both forms of the last one, and a kind that does not exist. A line break is printed as ` | `:

```
TextContent      kind=text           12 processes
ImageContent     kind=image          image (image/png, 4096 bytes of base64, not inlined)
AudioContent     kind=audio          audio (audio/wav, 1024 bytes of base64, not inlined)
ResourceLink     kind=resource_link  resource link: top <system://processes/top>
EmbeddedResource kind=resource       resource config://app: | debug = false
EmbeddedResource kind=resource       resource file:///x.bin (application/octet-stream, 2048 bytes of base64, not inlined)
FutureContent    kind=unknown        unsupported content block: hologram
```

**Pictures are described.** A screenshot can be a megabyte of Base64. As text it would fill a large part of the model's context and tell it nothing. The line says that there is a picture, and `block.data` still holds it, so the host can show it to the user, or hand it to a model that reads images.

**An unknown kind gets a placeholder.** Release 2.3.0 of the SDK rejects a result with a kind that it does not know, so the call ends with `ok=False`. A newer SDK may know a kind that our reader does not. For that day, `describe_block` ends with these two lines:

```python
    kind = getattr(block, "type", None) or type(block).__name__
    return Block("unknown", f"unsupported content block: {kind}", {"type": kind})
```

Without them, the reader would have to drop the block or raise.

### `structuredContent` is a separate field

If a tool declares an `outputSchema`, the same answer also arrives as data, in `structuredContent` (in Python, `structured_content`). `ToolOutcome` keeps both forms. Since SEP-2106, a proposal that changed the specification, it can be any JSON value. So do not assume a dictionary.

> **Watch out.** A client that ignores this field seems to work, because a server **should** repeat the data as text for older clients. Should is not must. Our `for_model` uses the data only when no content block gives a line: `structuredContent and no text block: [3, 1, 2]`. A picture does give a line. So for a picture with data, the model reads the description and never learns of the data. The host has to look at `outcome.structured`.

### Several calls at once

You may start several calls on one client without a lock. Each request has its own `id`, and the client gives every answer to the caller that waits for it. Three calls through `asyncio.gather` over one stdio connection, from [`wire_frames.py`](codebox):

```
request ids on the wire: [2, 3, 4]
each result's query, in the order gather returned them: ['zzz-a', 'zzz-b', 'zzz-c']
every answer matched its call: True
```

[Post 11](mcp-011) uses this when a model asks for several tools in one turn.

## 7. Handling `input_required` from the client side

So far every call ended with an answer. [Post 08](mcp-008) showed the other possibility: the server returns `input_required`, the client collects what is missing, and calls the same tool again. That is a Multi Round-Trip Request (MRTR), and the asking is called elicitation. This time you are the one who has to answer.

[`mrtr_client.py`](codebox) plays it through over stdio, for a process that does not exist. The messages are the ones that Section 4 of post 08 prints. A client has to get four things right in the second call:

1. **The same tool with the same arguments.** Each call is complete in itself, and may reach another copy of the server.
2. **Each answer under the server's key.** Ours is `system_info.interactive:_confirm_terminate`. It looks like a module and a function, and another server's key may look like anything.
3. **The `requestState` untouched.** The [MRTR page](https://modelcontextprotocol.io/specification/2026-07-28/basic/patterns/mrtr) says that a client **must** send back the exact value, and **must not** inspect, parse, or modify it.
4. **A new `id`.**

The script checks the last two: `JSON-RPC ids of the two legs: 2 and 3; requestState echoed byte for byte: True`. Then it breaks the rules, once with one character of the state changed and once with other arguments. The server refuses both in the same words: `MCPError(-32602, 'Invalid or expired requestState', {'reason': 'invalid_request_state'})`.

<details>
<summary>Show the second call and its result</summary>

These are the `params` that the client wrote, without `_meta`. The script shortens the sealed state, which is about 400 characters long:

```json
{
  "inputResponses": {
    "system_info.interactive:_confirm_terminate": {
      "action": "accept",
      "content": {
        "confirm": false
      }
    }
  },
  "requestState": "v1.<sealed>",
  "name": "terminate_process",
  "arguments": {
    "pid": 999999
  }
}
```

And this is what came back:

```json
{
  "_meta": {
    "io.modelcontextprotocol/serverInfo": {
      "name": "system-info",
      "version": "0.2.0"
    }
  },
  "content": [
    {
      "type": "text",
      "text": "Not terminated. The user answered no for process 999999."
    }
  ],
  "structuredContent": {
    "result": "Not terminated. The user answered no for process 999999."
  },
  "isError": false,
  "resultType": "complete"
}
```

</details>

The user said no, and `isError` is `false`. A refusal is a normal outcome, so our reader reports `ok=True`. Whoever reads `ok` as "it was done" has misread it.

### Let the SDK do it

You rarely have to write that loop. Give `Client` an `elicitation_callback`, and the SDK calls it for each question, sends the second call, and hands you a normal result:

```
Client.input_required_max_rounds defaults to 10
accept, confirm false  isError=false  Not terminated. The user answered no for process 999999.
decline                isError=false  Not terminated. The user declined to confirm ending process 999999.
cancel                 isError=false  Not terminated. The confirmation was dismissed for process 999999.
```

What remains for you is the callback, and in a terminal it has to wait for a person.

> **Predict first.** Your host talks to two servers in one event loop, the single loop that takes turns between all its coroutines. One server asks a question, and your callback reads the answer with Python's `input()`. The user goes to make tea. Meanwhile the other server hangs, in a call with a timeout of five seconds. When do you hear of the timeout?
>
> - **A.** After five seconds.
> - **B.** When the user presses Enter.
> - **C.** Never, because `input()` cancels the other calls.

<details>
<summary>Check your prediction</summary>

**B.** `input()` does not give up its turn, so the loop stands still. The five seconds pass, but the code that would report it is waiting for its turn too. Nothing is cancelled, and every connection of the host is stuck until somebody presses a key.

</details>

So the `ConsoleResponder` in [`interactive.py`](codebox) reads each line with our `ask`, which runs `input` in a thread that nobody waits for at the end. With `asyncio.to_thread`, Ctrl+C would have no effect until somebody presses Enter. Around the whole form stands this:

```python
        async with self._terminal:
            try:
                return await self._ask_user(params, server)
            except EOFError:
                # Nobody can answer any more. Half a form is not a yes, and a
                # crash would be the wrong failure.
                return ElicitResult(action="cancel")
```

`_terminal` is a lock. Without it, two servers could ask at once, and a yes for one could reach the other. A mistyped number is asked for again, never guessed.

### Do it by hand

Sometimes you want the loop in your own hands. A host may want to put the questions of two servers into one form, or save a half-finished call and go on after a restart. The method on the session returns the question if you pass `allow_input_required=True`. This is the core of `call_with_input` in [`interactive.py`](codebox):

```python
    result = await session.call_tool(name, arguments, allow_input_required=True)

    for _ in range(max_rounds):
        if not isinstance(result, InputRequiredResult):
            return result

        responses: dict[str, Any] = {}
        for key, request in (result.input_requests or {}).items():
            responses[key] = await _fulfil(request, responder, server)

        result = await session.call_tool(
            name,
            arguments,
            allow_input_required=True,
            input_responses=responses,
            request_state=result.request_state,
        )
```

The first three rules are all in it, and the new `id` is the SDK's work.

The loop needs a limit. Post 08 showed a server that rewords its question each time, so that no answer ever counts. The SDK's client gives up after ten rounds, and ours after eight. With the limit set to 3, the script's callback says yes three times, and then the call ends in an `InputRequiredRoundsExceededError`.

<details>
<summary>Show the error, and the test on our own server</summary>

```
InputRequiredRoundsExceededError: Server returned InputRequiredResult for more than 3 rounds; raise input_required_max_rounds on the Client, or use client.session.<method>(..., allow_input_required=True) to drive the loop manually.
questions the callback answered: 3
```

Raising the limit, as the message suggests, does not help with such a server. For the server of post 05, a test in [`test_client.py`](codebox) counts the questions:

```python
async def test_the_question_is_asked_once_per_call():
    """A server that reworded its question between rounds would never
    converge; the loop would run to its cap. One question means the digest
    matched."""
    responder = ScriptedResponder("decline")
    async with open_connection(spec(), elicitation_callback=declining()) as conn:
        await call_with_input(conn, "terminate_process", {"pid": 4242}, responder)

    assert len(responder.seen) == 1
```

</details>

### The callback that is never called

The loop by hand never uses the callback. So it seems safe to leave it out, and then every question fails:

```
MCPError(-32021, "Client did not declare the form elicitation capability required by resolver 'system_info.interactive:_confirm_terminate'", {'requiredCapabilities': {'elicitation': {'form': {}}}})
```

**Passing a callback is what declares the capability.** Without one, the `_meta` of your requests does not say that you can ask a user, and a server **must not** send a question that the client has not declared. It refuses with `-32021` (`MissingRequiredClientCapability`) before it asks. Through `open_connection` this becomes `ok=False`, and your users will tell you that the tool is broken.

![Three lanes under a band stating that passing an elicitation callback is what puts the elicitation capability into the clientCapabilities carried on every request, and that the manual path never invokes the callback and still needs one. The first lane connects without a callback and dead-ends: the server refuses with -32021 before it ever asks. The second lane hands the SDK a callback and lets it drive the retry. The third lane drives the same loop by hand through allow_input_required, answering each key the server chose. Both converge on one CallToolResult, and a band across the bottom explains the round cap.](diagrams/03-two-ways-to-answer.svg)

*Two ways to write the loop. Both need the callback, and only one of them calls it.*

> **Good to know.** One callback declares both kinds of question, forms and links to a web page (`"url"` in the message of Section 3). So check `params.mode` before you draw a form. Our `ConsoleResponder` shows the address and asks whether the user is done.

Two other requests can stand in `inputRequests`, for sampling and for roots, and both are deprecated. Our client declares neither, so a server must not send them. If one does, our loop by hand answers roots with an empty list, and refuses sampling.

## 8. Resources and prompts

The other two things that a server offers ([post 07](mcp-007)) take a line each. From [`resources_prompts.py`](codebox):

```python
        read = await client.read_resource("system://processes/top")
        print(f"resources/read system://processes/top: first line {read.contents[0].text.splitlines()[0]!r}")
        prompt = await client.get_prompt("diagnose_performance", {"symptom": "slow"})
```

```
resources/read system://processes/top: first line '| PID | Name | Memory (MB) |'
prompts/get diagnose_performance: 1 message(s), role 'user'
```

**Both can ask questions too.** `resources/read` and `prompts/get` may return `input_required`, just like `tools/call`, and no other method may. The SDK runs the same loop for all three.

**Their failures do raise.** There is no `isError` here. A resource that does not exist is a protocol error:

```
MCPError(-32602, 'Unknown resource: system://does/not/exist', {'uri': 'system://does/not/exist'})
```

> **Tip.** Treat `-32002` as "not found" as well. A server **must** now send `-32602` for a missing resource, but earlier revisions used the other code. The [Resources page](https://modelcontextprotocol.io/specification/2026-07-28/server/resources) says that clients **should** still accept it.

## 9. When not to write a client

You can build one now. Here are four reasons not to:

- **You only want to test a server.** `Client(server_object)` in a test is three lines, and needs no wrapper ([post 12](mcp-012)).
- **An existing host will do.** If your users already work in an editor or a desktop application that speaks MCP, a server and a few lines of configuration are the smaller product.
- **Nobody has decided what the host is for.** Which model, which tools, when to ask the user: those decisions live in the host. A client is plumbing, and laying pipes first can hide that nobody has made them.
- **It has to work with every server.** A client that you give to other people meets servers that you have never seen. Then you need the conformance suite, to find the places where your client speaks a dialect.

## 10. Make it run: the project and the scripts behind this post

The project depends on the server of [post 05](mcp-005). It has 180 tests, shared with [post 11](mcp-011), and those that need a server open it in memory.

<details>
<summary>Show the test run</summary>

```
tests\test_catalog.py .....................                              [ 11%]
tests\test_cli.py ......................................                 [ 32%]
tests\test_client.py ..............................                      [ 49%]
tests\test_interactive.py ......................                         [ 61%]
tests\test_permissions.py .......................................        [ 83%]
tests\test_providers.py ...............                                  [ 91%]
tests\test_results.py ...............                                    [100%]

============================ 180 passed in 10.71s =============================
```

</details>

Eight scripts in the [code panel](codebox) print everything else that this post quotes. Press Run on any of them. Each needs a few seconds, or half a minute on a busy machine. It starts the servers that it needs, and stops them again.

- [`lying_client.py`](codebox): the naive client, the raw result, and the flag (Sections 1 and 6).
- [`wire_frames.py`](codebox): what a client writes, three calls by hand, and three at once (Sections 3 and 6).
- [`transports.py`](codebox): one server reached in three ways, and two wrong addresses (Sections 3 and 6).
- [`lifetimes.py`](codebox): the leaked process, and the connection that cleans up (Sections 3 and 4).
- [`resources_prompts.py`](codebox): caching fields, one resource, and one prompt (Sections 5 and 8).
- [`content_blocks.py`](codebox): five kinds of block and an unknown one (Section 6).
- [`mrtr_client.py`](codebox): both ways of answering, and what the server refuses (Section 7).
- [`cli_run.py`](codebox): the command line, listing tools and calling one (Sections 5 and 10).

<details>
<summary>Show a failed call on the command line</summary>

```
$ mcp-host call find_process --args '{"limit": "not-a-number"}'
[failed] TOOL FAILED (find_process): Error executing tool find_process: 2 validation errors for find_processArguments
name
  Field required [type=missing, input_value={'limit': 'not-a-number'}, input_type=dict]
    For further information visit https://errors.pydantic.dev/2.14/v/missing
limit
  Input should be a valid integer, unable to parse string as an integer [type=int_parsing, input_value='not-a-number', input_type=str]
    For further information visit https://errors.pydantic.dev/2.14/v/int_parsing
(exit code 1)
```

</details>

> **Good to know.** The project prints `[ok]` and `->` instead of a tick and an arrow. When output on Windows goes to a pipe or a file, Python often encodes it as cp1252, which has neither character. Then `print` raises a `UnicodeEncodeError`. A tool's answer may hold any character, so the command line prints `\u2705` where a tick does not fit.

## Case file: the dome that never opened

This observatory is invented. It is small, it is run by volunteers, and its telescope can work through a night alone. An assistant plans the night and calls the tools of a server that came with the telescope. The client between them was written by Ines, one of the volunteers. The committee asks you whether the assistant may go on observing without a person beside it.

After the first night, the assistant's report says: "The dome is open. The wind is 62 km/h, and the limit is 50." In the morning the dome was closed, and it had not moved all night. "My client caught no exception," says Ines, "so the server must have told us that the dome was open."

> **Case question 1.** What do you ask Ines for?
>
> - **A.** The result of `open_dome`, exactly as the server sent it.
> - **B.** The conversation of that night, exactly as the model saw it.
> - **C.** The client's log of exceptions, with the exact times.

<details>
<summary>Check your answer</summary>

**A.** A failed tool raises nothing, so an empty log fits a closed dome as well as an open one, and C cannot help. B shows what the client passed on. If the client left something out, it is missing there too. Only the raw result can show what the server said.

</details>

The raw result has `isError: true` and the text "Wind 62 km/h, limit 50." The server had said no. The client passed on the text without the flag, and the model made a cheerful sentence of it.

Ines adds the check, and failures now carry a label. The second night is calm. The assistant takes a test picture, reports "The test exposure is finished", and starts the series. By morning there are forty black pictures, because the lens cap was on. In the raw result of `take_test_picture`, `isError` is `false`, and `content` holds a text, "Exposure finished", and an image. After its check of the flag, the client still joins the `.text` of all blocks that have one.

> **Case question 2.** Forty pictures were black, and nobody was warned. Where was the warning lost?
>
> - **A.** At the server, which should have set `isError` for a black picture.
> - **B.** At the model, which read the text and paid no attention to the picture.
> - **C.** At the client, which dropped the picture and did not mention it.

<details>
<summary>Check your answer</summary>

**C.** The image block has no `.text`, so it vanished in the join. The model could not ignore a picture that it never heard of. The server was right as well: the camera had been told to take a picture, and it took one. A description such as `image (image/png, ...)` would have told the host that there is something to look at. Somebody still has to look, a person or a model that reads images.

</details>

For the third night, the client describes every block. In the evening the connection hangs, and Ines presses "Reconnect" in the running application, twice. Then `start_series` fails, properly labelled this time: `TOOL FAILED (start_series): The camera is in use by another program.` The list of processes shows three telescope servers, and all three were started by Ines's application. At each press of the button, its log says `RuntimeError: Attempted to exit cancel scope in a different task than it was entered in`.

> **Case question 3.** Which repair do you ask for?
>
> - **A.** At the start, the application ends every telescope server that it finds.
> - **B.** One task opens each connection and closes it, with a single `async with`.
> - **C.** `start_series` waits until the camera is free, and then tries again.

<details>
<summary>Check your answer</summary>

**B.** Each press ran a `close()` from another task. It raised, the old server lived on, and the first one still holds the camera. A comes too late, because the servers piled up while the application was running, and it could end a server that somebody else is using. C would wait for a process that nobody is going to end.

</details>

<details>
<summary>Close the case</summary>

Not yet. The server told the truth on all three nights, and each time the client lost a piece of it or left something behind. The flag and the blocks are repaired, and the connection has to follow. Even then the assistant should not start a series before somebody has looked at the test picture, because `ok=True` says only that the camera worked.

</details>

## Common pitfalls

A last look at the traps, each of which you have now met:

1. A `try`/`except` around `call_tool` as the only check, so that a failure with `isError: true` passes for an answer.
2. Joining the `.text` of all blocks, which drops pictures, sound, links, and embedded resources without a word.
3. Reading `ok=False` as "nothing happened", and repeating a call that has already changed something.
4. Closing a connection from another task, which can leave the server's process running.
5. Calling `input()` in a coroutine, where one slow answer stops every connection and every timeout.
6. Leaving out the `elicitation_callback` because you answer by hand, although it is also the declaration.

## Further reading

- Specification, [*"Tools"*](https://modelcontextprotocol.io/specification/2026-07-28/server/tools), revision 2026-07-28: the two kinds of error, the five content blocks, structured content, and annotations as untrusted.
- Specification, [*"Multi Round-Trip Requests"*](https://modelcontextprotocol.io/specification/2026-07-28/basic/patterns/mrtr), revision 2026-07-28, and SEP-2322: the rules for `inputRequests`, `requestState`, and the new `id`.
- Specification, [*"Base protocol"*](https://modelcontextprotocol.io/specification/2026-07-28/basic), revision 2026-07-28: the `_meta` on every request, and the error codes with `-32021` and its `requiredCapabilities`.
- Specification, [*"Streamable HTTP"*](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http), revision 2026-07-28, and SEP-2243: the headers `Mcp-Method` and `Mcp-Name`.
- Specification, [*"Resources"*](https://modelcontextprotocol.io/specification/2026-07-28/server/resources) and [*"Caching"*](https://modelcontextprotocol.io/specification/2026-07-28/server/utilities/caching), revision 2026-07-28: the code for a missing resource, and the meaning of `ttlMs` and `cacheScope`.
- [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk), release 2.3.0: `Client`, `StdioServerParameters`, `streamable_http_client`, and `CacheConfig`.
- MCP Python SDK, [*Migration Guide*](https://py.sdk.modelcontextprotocol.io/v2/migration/): every change from version 1 to version 2, with the code before and after.

## What to read next

- **[Post 11 - Building a host: the tool loop, many servers, and permissions](mcp-011):** the same project, four modules further. Several clients share one catalogue, a model drives them, and a gate decides which calls may happen.
- **[Post 12 - Testing and debugging MCP](mcp-012):** the pattern behind this project's tests, and how to read a trace like the ones above.
