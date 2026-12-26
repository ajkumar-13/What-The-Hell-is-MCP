# 04 - Transports: stdio and Streamable HTTP

> **TL;DR.** A message of the Model Context Protocol (MCP) can travel in two ways: through the pipes of a program that the host starts, or as an ordinary web request to a server that listens. The message stays the same, and almost everything around it changes: who starts the server, who can reach it, and what breaks it. In this post we watch both ways at the level of single lines and headers, and break each of them on purpose. One forgotten `print()` is enough to confuse a client.

![Two panels of equal size. On the left, a host spawns a server as a child process, and three pipes run between them for standard input, standard output, and standard error, with two newline-terminated JSON objects beneath. On the right, the same host sends an ordinary POST with protocol and method headers to one HTTP endpoint, and the server answers with either one JSON object or an event stream.](diagrams/01-two-transports.svg)

*Left, stdio: pipes that belong to the host. Right, Streamable HTTP: one address that listens.*

<details>
<summary>In a hurry? The whole post in one minute</summary>

Reading the full post? Leave this closed, because it gives away the answers.

- **One question chooses the transport: who is allowed to run this process?** The person at the machine means stdio. One service for everybody means Streamable HTTP.
- **On stdio, standard output belongs to the protocol.** One message per line, and nothing else. Logs go to standard error.
- **MCP's Python library catches many stray writes, and not all.** A plain `print()` waited in Python's buffer and reached the client at shutdown.
- **On HTTP, every message is its own POST.** The answer is one JSON object or a stream that belongs to this one request. Closing the stream cancels the request.
- **Headers repeat part of the body, and both must agree.** Build them from the finished body. A server must refuse a mismatch, with error `-32020`.
- **Sessions are gone, so any copy of the server can answer.** Resuming a broken stream is gone too: send the request again with a new id.
- **A local HTTP server can be reached through your own browser.** Bind it to `127.0.0.1` *and* check the `Host` and `Origin` headers.

**Have ten minutes?** Read [Section 3](#3-the-stdout-rule) for the stray line, [Section 5](#5-the-headers-one-by-one) for the headers, and [Section 9](#9-choosing-between-them) for the choice.

</details>

> **Before you start.**
>
> **Prerequisites:** [Post 03 - The wire protocol: JSON-RPC, discovery, and the stateless model](mcp-003).
>
> **Safe to skip?** You can skip this post if you can list every header that a Streamable HTTP POST needs, say why one `print()` can break a stdio server, and tell a modern server from a legacy one with a single probe.
>
> **After reading, you will be able to:**
>
> - Choose between stdio and Streamable HTTP from the shape of a deployment rather than from habit.
> - Compose a conformant Streamable HTTP request by hand, with every required header derived from its body.
> - Diagnose stdout corruption in a stdio server, including the stray text that output buffering delays until the server exits.
> - Probe an unfamiliar server for its era instead of guessing which revision it speaks.

---

## 1. The question: one message, two ways to move it

In a small restaurant there is a hatch between the kitchen and the dining room. The waiter pushes an order slip through. A little later a plate comes back, with the slip on it, and the waiter carries it to the right table. Nobody needs to talk.

Then, in the middle of the rush, the cook shouts through the hatch: *we're out of parsley*. The waiter serves whatever comes out of that hatch, and now looks for the table that ordered it.

The following year the restaurant opens a counter to the street. Strangers cannot share one hatch, so every order now comes in its own envelope, with a note on the outside that says what is in it.

MCP has both. **stdio**, short for standard input and output, is the hatch: the host starts the server, and the two exchange messages through pipes. **Streamable HTTP** is the counter: the server listens at one web address, and every message is a request of the Hypertext Transfer Protocol (HTTP). Each is a **transport**, the way in which a message gets from one process to the other.

[Post 03](mcp-003) covered the messages. Here we follow the bytes. Take one server file and two wishes:

- On a laptop, a desktop host such as Claude Desktop runs a command, and the server is its child process. There is no network anywhere.
- A colleague wants the same server for a whole team, used from a host in a browser on another continent. That takes an address, a certificate, and a load balancer.

The file and its tools stay the same. The [Transports page](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports) promises it: "Protocol semantics are identical on every transport." On HTTP, part of a message is repeated in headers, but "The body remains the source of truth".

> **Good to know.** You may build a transport of your own. For a channel such as a Unix domain socket or a Transmission Control Protocol (TCP) connection, the specification says that you should reuse the line format of stdio. A host supports only the transports that its makers built in, though, so a transport of your own needs a host of your own.

If you would rather build a server first, go to [post 05](mcp-005) and come back. Neither post needs the other.

## 2. stdio: the host spawns the process

Every process is born with three streams: standard input, standard output, and standard error. When the host starts your server, it keeps the other end of the first two, and usually of the third. Requests go in through standard input, answers come out through standard output, and logs may go to standard error.

The rest is one rule about format: **one message per line, and no line break inside a message.** We call such a line a **frame**.

<details>
<summary>Show all the rules of the stdio page</summary>

From the [stdio page](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/stdio):

- The server reads JSON-RPC messages from `stdin` and writes JSON-RPC messages to `stdout`.
- Each message is a single request, notification, or response.
- Messages are separated by newlines and **must not** contain embedded newlines.
- The server **must not** write anything to `stdout` that is not a valid MCP message.
- The client **must not** write anything to the server's `stdin` that is not a valid MCP message.
- The server **may** write UTF-8 text to `stderr` for any logging purpose. The client **may** capture, forward, or ignore it, and **should not** assume that it indicates an error.
- The client **must not** write JSON-RPC responses, and the server **must not** write JSON-RPC requests.

So a server writes three kinds of message: responses, matched by `id`; notifications about a request that is still running, such as `notifications/progress` and `notifications/message`; and notifications for an active `subscriptions/listen` request, which the client matches by `io.modelcontextprotocol/subscriptionId` in `_meta`.

There are no headers here. In the page's words, "All request metadata for the stdio transport is carried inline in the JSON-RPC message body." Nothing in Section 5 applies to stdio.

</details>

Here is a whole server, the top of [`stdio_hello.py`](codebox):

```python
import argparse
import logging
import platform
import sys

from mcp.server.mcpserver import MCPServer

logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger("hello")

mcp = MCPServer("hello")


@mcp.tool()
def whoami() -> str:
    """Report the operating system this server is running on."""
    log.info("whoami called")
    return f"{platform.system()} {platform.release()}"
```

A bare `mcp.run()` then serves it, because stdio is the default in MCP's software development kit (SDK) for Python. The same script plays the host, with nothing but Python's own `subprocess` and `json`. Lines with `>>>` went into the server and lines with `<<<` came back. The script shortens the first two answers and breaks the third for width:

```text
=== by hand: subprocess and json, one frame per line
>>> {"jsonrpc": "2.0", "id": 1, "method": "server/discover", "params": {"_meta": {...}}}
<<< {"jsonrpc":"2.0","id":1,"result":{"cacheScope":"private","capabilities":{"prompts":{"...
>>> {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {"_meta": {...}}}
<<< {"jsonrpc":"2.0","id":2,"result":{"cacheScope":"private","resultType":"complete","too...
>>> {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "whoami", "arg...
<<< {"jsonrpc":"2.0","id":3,"result":{"content":[{"text":"Windows 10","type":"text"}],
    "isError":false,"resultType":"complete","structuredContent":{"result":"Windows 10"},
    "_meta":{"io.modelcontextprotocol/serverInfo":{"name":"hello","version":""}}}}
exit code 0 after stdin was closed
stderr carried: ['INFO whoami called']
```

That is the entire transport. `Windows 10` is the machine on which we ran it. Look at the last line: the log record took the other pipe, and no frame was disturbed.

> **Good to know.** If you start such a server by hand in a terminal, nothing happens. It prints nothing and seems to hang. It is waiting for a frame on standard input, and that is correct. End of file stops it: Ctrl+D, or Ctrl+Z and Enter on Windows.

<details>
<summary>Show how the file starts, and what the SDK's own client sees</summary>

`run()` takes the transport as its first argument. It is synchronous. Inside an event loop that is already running, `await mcp.run_stdio_async()` does the same job. With `--serve` the file is the server that a host starts, and without arguments it runs the demonstration:

```python
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--serve", action="store_true", help="run as a stdio server, as a host spawns it")
    args = parser.parse_args()
    if args.serve:
        mcp.run()
    else:
        demo()
```

The second half of the demonstration gives the same file to the client of the SDK:

```text
=== with the SDK's stdio client
protocol_version 2026-07-28
server_info      name='hello' version=''
tools            ['whoami']
whoami           Windows 10
server stderr    INFO whoami called
```

This client sent `server/discover` first and found revision 2026-07-28. The server's name comes from the `_meta` of a result, as in the third frame above. Its version is empty because the file passes no `version=` to `MCPServer`.

</details>

### Stopping one call, and stopping the server

All calls share the one pipe, so a client cannot hang up on a single call. To cancel one, it **must** send a `notifications/cancelled` that names the request's `id`. The server **should** then stop working on it soon, and **must not** send anything more for it. This is the only notification that a client sends in the core protocol, and it is used on stdio alone.

To stop the server, the client **should** close its standard input and wait. The server **should** then exit promptly, and ours did, with exit code 0. Only if that fails does the client use force: `SIGTERM` and then `SIGKILL` on systems that follow the Portable Operating System Interface (POSIX), and `TerminateProcess` or a Job Object on Windows.

If the server crashes, the requests in flight are lost. The client **should** start it again, and it can then retry them, because no request depends on an earlier one. Any `subscriptions/listen` stream has to be opened again as well.

> **Watch out.** Do not treat the process as a conversation. The specification says that clients **should not** use a task, a thread, or a conversation as its lifetime. One process may serve many conversations, one after another or at once. A variable that you fill in for one of them is still there for the next.

## 3. The stdout rule

Back to the cook. The rule that the shout breaks is a single line of the stdio page: "The server **MUST NOT** write anything to its `stdout` that is not a valid MCP message."

It sounds easy to keep. But what does a Python developer do to see what the code is doing?

![On the left, a server calling print writes a bare word onto the same standard output pipe that carries JSON-RPC frames, and the client parser reports a JSON parse failure at line 1 column 1. On the right, the same server logs to standard error, so standard output carries only frames and the log line reaches the host log on a separate arrow.](diagrams/02-stdout-trap.svg)

*Left, one line of prose where only JSON may be. Right, the same words on the pipe that was made for them.*

[`stdout_trap.py`](codebox) is our server with two bugs, one in each tool:

```python
@mcp.tool()
def whoami() -> str:
    """Report the operating system this server is running on."""
    print("whoami called")          # the bug
    return f"{platform.system()} {platform.release()}"


@mcp.tool()
def python_version() -> str:
    """Report the Python version, as a child interpreter states it."""
    subprocess.run([sys.executable, "--version"])  # the child inherits stdout
    return platform.python_version()
```

The figure shows a server without any protection. The Python SDK has some. While `mcp.run()` is serving, the SDK sends its frames through a private copy of the pipe, and points the process's own standard output at standard error. When it stops serving, it points standard output back at the pipe.

One more fact, about Python. When standard output is a pipe, `print()` does not write at once. The text waits in a buffer until that is full or the program ends. A child process has its own buffer, which it empties when *it* ends.

> **Predict first.** The client calls both tools once, and then shuts the server down. Which of the two stray texts reaches the client?
>
> - **A.** Neither, because the SDK has redirected standard output.
> - **B.** Only "whoami called", from the `print()`.
> - **C.** Only the version, from the child process.

<details>
<summary>Check your prediction</summary>

**B.** The child ran and finished while standard output pointed at standard error, so its text went to the log. The `print()` was still sitting in the buffer. Python emptied that buffer at the very end, when standard output was the real pipe again. A would be right if everything were written at once.

</details>

Here is what the SDK's client saw:

```text
=== SDK client, server stdout block-buffered (the default for a pipe)
at connect      client logged nothing
whoami          result 'Windows 10'
                client logged nothing
python_version  result '3.12.12'
                client logged nothing
after shutdown  client logged: Failed to parse JSONRPC message from server
                  1 validation error for union[JSONRPCRequest,JSONRPCNotification,JSONRPCResponse,JSONRPCError]
                  Invalid JSON: expected value at line 1 column 1 [type=json_invalid, input_value='whoami called\r', input_type=str]
server stderr   ['Python 3.12.12']
```

Both calls succeeded. The complaint came later. It shows the text, and says nothing about `print`, or about the place in the code where the text came from. A host with a graphical interface may hide even that much in a log file.

**So the moment of a stray write decides where it lands.** The script tries two more moments. With the output emptied after every line, as `print(..., flush=True)` does for one call, both texts went to the log and the client noticed nothing. With a greeting printed and flushed *before* `mcp.run()`, as a chatty library might do on import, the client met it as the very first line.

<details>
<summary>Show the other two runs</summary>

```text
=== SDK client, server stdout line-buffered
at connect      client logged nothing
whoami          result 'Windows 10'
                client logged nothing
python_version  result '3.12.12'
                client logged nothing
after shutdown  client logged nothing
server stderr   ['whoami called', 'Python 3.12.12']
```

```text
=== SDK client, server stdout block-buffered, a banner flushed before mcp.run()
at connect      client logged: Failed to parse JSONRPC message from server
                  1 validation error for union[JSONRPCRequest,JSONRPCNotification,JSONRPCResponse,JSONRPCError]
                  Invalid JSON: expected value at line 1 column 1 [type=json_invalid, input_value='somelib 1.0 ready\r', input_type=str]
```

The `\r` is a detail of Windows. Python turns each `\n` on standard output into a carriage return and a line feed there, and the client removes only the line feed.

</details>

> **Watch out.** Do not count on being saved. The SDK's source calls this redirection best-effort, and where it is not possible, the frames go through the ordinary pipe, as they always did in version 1. Other SDKs may do nothing of the kind. Our client logged the bad line, skipped it, and carried on. That was generous, and another client may treat the same line as a broken connection.

It need not be your own `print()` either. A library's start-up greeting, a debugging line left in a dependency, or a forgotten `breakpoint()` writes to the same place. So does a child process that you start without a `stdout=` argument.

### The repair, and a cheap check

The repair is the two logging lines at the top of our first server. Python's `logging` uses standard error anyway, but naming the stream tells the next reader why. Then three habits:

- Write `log.info(...)` instead of `print(...)`.
- Print nothing before `mcp.run()`.
- Give every child process `stdout=subprocess.DEVNULL`, or `stdout=subprocess.PIPE` if you want its output.

None of them relies on the SDK, so they hold everywhere. Standard error is a proper place for logs, and a desktop host can collect it in a file for each server ([post 05](mcp-005)). It is not a way to deliver a message, though, because the client may ignore it.

Before you ship, run the check that would have caught our bug. Start the server, call each tool once, and wait for the answers. Then close its standard input, and parse every line that it wrote, to end of file. Do not skip the waiting: a server that loses its input may exit before it has finished.

> **Find the mistake.** A colleague reports: "I started the server with `python -u`, which turns buffering off, so that I would miss nothing. Then I did the check. Every line was valid JSON, so the server is clean." It was the server with our two bugs. What went wrong?

<details>
<summary>Show the mistake</summary>

**The check tested a different server.** Without buffering, the `print()` is written at once, while the SDK is redirecting it, so it goes to the log. The host starts the server without `-u`, and then the text waits and reaches the pipe at the end. Use the exact command from the host's configuration.

</details>

The script checks both ways, with one call of `whoami`. Only the first way finds the bug:

```text
cheap check, python stdout_trap.py --serve       2 stdout line(s), not JSON: ['whoami called']
cheap check, python -u stdout_trap.py --serve    1 stdout line(s), not JSON: []
```

> **Tip.** Read to end of file, and do not stop at the answer. The stray line came *after* it, once standard input was closed. A check that is satisfied with a correct answer passes this server too.

On HTTP, standard output carries nothing, and a stray `print()` is only untidy. Keep the habit anyway, because the same file may run on both transports one day.

## 4. Streamable HTTP: one endpoint, ordinary POSTs

Now the counter to the street. No host starts this server. It runs on its own, listens at one address, and any number of clients can talk to it. That address is the **MCP endpoint**, for example `https://example.com/mcp`. There is one for all methods, and no second one for streaming. Out in the world there is often a **reverse proxy** in front of it, a server that takes the requests and passes them on to yours.

[`http_hello.py`](codebox) is our server on this transport. The tool is the same. The start is different:

```python
        mcp.run("streamable-http", host="127.0.0.1", port=args.port, streamable_http_path="/mcp")
```

`host` and `port` belong to `run()`, and not to the constructor of `MCPServer`.

### What the client sends

Every message is its own HTTP POST, and the body is exactly one JSON-RPC request or notification. There is no batching. The client says that it accepts two kinds of answer, and adds the headers of Section 5.

### What the server answers

For each request, the server chooses one of two forms, and the client has to understand both:

- **One JSON object**, with `Content-Type: application/json`. The SDK does this when a call finishes without sending a notification.
- **A stream**, with `Content-Type: text/event-stream`. This format is called Server-Sent Events (SSE). It lets a server send several messages, one after another, in a single HTTP response.

The stream belongs to one request. It may carry notifications about that request, and the final response **should** end it. [`progress_stream.py`](codebox) calls a tool that counts to three and reports each step. Its stream has four events: three notifications about the progress, and then the result, which ends the stream.

<details>
<summary>Show the whole stream, with its headers</summary>

The script leaves out the headers `date` and `server`, and breaks the long `data:` lines after commas:

```text
HTTP 200
  content-type: text/event-stream
  cache-control: no-cache, no-transform
  connection: keep-alive
  x-accel-buffering: no
  transfer-encoding: chunked

event: message
data: {"jsonrpc":"2.0","method":"notifications/progress","params":{"progressToken":"count-1",
       "progress":1,"total":3,"message":"counted 1 of 3"}}

event: message
data: {"jsonrpc":"2.0","method":"notifications/progress","params":{"progressToken":"count-1",
       "progress":2,"total":3,"message":"counted 2 of 3"}}

event: message
data: {"jsonrpc":"2.0","method":"notifications/progress","params":{"progressToken":"count-1",
       "progress":3,"total":3,"message":"counted 3 of 3"}}

event: message
data: {"jsonrpc":"2.0","id":1,"result":{"content":[{"text":"3","type":"text"}],
       "isError":false,"resultType":"complete","structuredContent":{"result":3},
       "_meta":{"io.modelcontextprotocol/serverInfo":{"name":"progress","version":""}}}}

4 events; SSE id: fields 0; the last carries id 1 and ends the stream
```

- The notifications have no JSON-RPC `id`, and they name the `progressToken` of the request that opened the stream.
- The last message has `"id":1` and ends the stream.
- No event has an SSE `id:` field, because a stream cannot be resumed (Section 7).
- `x-accel-buffering: no` asks a reverse proxy not to hold the events back. Servers **should** send it.

</details>

> **Good to know.** Silence is a risk on a long call, because a proxy may close a connection on which nothing moves. If a tool runs for 15 seconds without a word, the SDK opens the stream anyway and sends `: ping`. A line that begins with a colon is a comment, and clients must ignore it. The specification encourages such lines on long streams, above all for `subscriptions/listen`.

### Stopping a call

On this transport each request has its own stream, so the client can hang up on one call. Closing the stream *is* the cancellation. The server **must** treat it as such, **should** stop working soon, and **must not** send anything more for that request.

A POST that carries a notification follows a rule of its own. If the server accepts it, the answer is `202 Accepted` with an empty body.

> **Predict first.** You move a client from stdio to HTTP. To stop a long call, it still sends `notifications/cancelled`, now as a POST. Our server answers `202 Accepted`. What happens to the long call?
>
> - **A.** It runs on as if nothing had happened.
> - **B.** It stops, because the server accepted the notification.
> - **C.** It stops as soon as the tool reports its next progress.

<details>
<summary>Check your prediction</summary>

**A.** The core protocol defines no notification from client to server on HTTP. The SDK takes the POST, answers politely, and throws the message away, as its source says. The `202` proves only that something arrived. To stop the call, close its response stream.

</details>

### The status codes worth knowing

Three patterns cover most of what you will see:

- **`200` means that the request was handled**, with one object or with a stream.
- **`400` with a JSON-RPC error** means that the request itself is wrong, and the code in the body says how.
- **`404` with a JSON-RPC error** means "right address, unknown method". A plain `404` without such a body means what it usually means: there is no MCP endpoint here.

<details>
<summary>Show the full table, the rules, and three answers</summary>

From the [Streamable HTTP page](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http) and, for the two rows on `_meta`, the [Base protocol page](https://modelcontextprotocol.io/specification/2026-07-28/basic):

| Situation | Status | Body |
|---|---|---|
| Request handled, single JSON reply | `200 OK` | `application/json`, one JSON-RPC response |
| Request handled, streamed reply | `200 OK` | `text/event-stream`, notifications and then the response |
| Notification accepted | `202 Accepted` | none |
| Notification not accepted | HTTP error, for example `400` | **may** be a JSON-RPC error with no `id` |
| `Origin` present and invalid | `403 Forbidden` | **may** be a JSON-RPC error with no `id` |
| Header and body disagree, or a required header is missing or malformed | `400 Bad Request` | JSON-RPC `-32020` (`HeaderMismatch`) |
| Protocol revision not implemented | `400 Bad Request` | JSON-RPC `-32022` (`UnsupportedProtocolVersion`), with `data.supported` and `data.requested` |
| Required client capability not declared in `_meta` | `400 Bad Request` | JSON-RPC `-32021`, with `data.requiredCapabilities` |
| Required `_meta` field missing | `400 Bad Request` | JSON-RPC `-32602` (`Invalid params`) |
| Method not implemented | `404 Not Found` | JSON-RPC `-32601` (`Method not found`) |
| `GET` or `DELETE` to the MCP endpoint | `405 Method Not Allowed` (a **should**) | not specified |

For sending, the client **must**:

1. use POST for every message;
2. list both `application/json` and `text/event-stream` in `Accept`;
3. add the metadata headers to every POST;
4. put a single request or notification into the body, and never a JSON-RPC response;
5. support both kinds of answer.

On the stream, the server **must not** send JSON-RPC requests of its own. In revisions 2025-03-26 to 2025-11-25 it could. When it needs something from the client, it answers with an input request instead, as a Multi Round-Trip Request (MRTR, [post 08](mcp-008)).

Three rows of the table, sent on purpose:

```text
--- unknown method
HTTP 404  application/json
{"jsonrpc":"2.0","id":4,"error":{"code":-32601,"message":"Method not found",
 "data":"does/notexist"}}

--- unsupported protocol revision
HTTP 400  application/json
{"jsonrpc":"2.0","id":5,"error":{"code":-32022,"message":"Unsupported protocol version",
 "data":{"supported":["2026-07-28"],"requested":"1900-01-01"}}}
```

```text
--- a notification body
HTTP 202  (no content-type)
(empty body)
```

</details>

## 5. The headers, one by one

This is the note on the outside of the envelope. On HTTP, a few facts from the body are repeated in headers, so that a load balancer or a gateway can sort requests without opening them. Here is a `tools/call` as the Streamable HTTP page prints it:

```http
POST /mcp HTTP/1.1
Host: example.com
Content-Type: application/json
Accept: application/json, text/event-stream
MCP-Protocol-Version: 2026-07-28
Mcp-Method: tools/call
Mcp-Name: get_weather

{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "tools/call",
  "params": {
    "name": "get_weather",
    "arguments": {
      "location": "Seattle, WA"
    },
    "_meta": {
      "io.modelcontextprotocol/protocolVersion": "2026-07-28",
      "io.modelcontextprotocol/clientInfo": {
        "name": "ExampleClient",
        "version": "1.0.0"
      },
      "io.modelcontextprotocol/clientCapabilities": {}
    }
  }
}
```

`Host` and `Content-Type` belong to any such POST. MCP asks for these four:

| Header | Copied from | Required on |
|---|---|---|
| `Accept` | nothing: always both content types | every POST |
| `MCP-Protocol-Version` | `io.modelcontextprotocol/protocolVersion` in `_meta` | every POST |
| `Mcp-Method` | `method` | all requests |
| `Mcp-Name` | `params.name`, or `params.uri` for `resources/read` | `tools/call`, `prompts/get`, `resources/read` |

`Mcp-Method` and `Mcp-Name` came with SEP-2243, a Specification Enhancement Proposal whose status is Final. The names of headers may be written in upper or lower case. Their *values* are case-sensitive, method names included.

> **Watch out.** A client that wants plain JSON is tempted to accept only `application/json`. The SDK then answers `406 Not Acceptable`, with an empty body, to *every* request, before it even reads what you want. The status is not in the specification's list, so you will not find it there. List both types.

<details>
<summary>Show the 406, a leniency for old clients, and an open point about notifications</summary>

What the SDK says to a request that accepts JSON only:

```text
--- Accept lists application/json only
HTTP 406  (no content-type)
(empty body)
```

`MCP-Protocol-Version` was defined in revision 2025-06-18. A server that also supports older clients **may** treat a request without the header as revision 2025-03-26. Every other server **must** refuse it.

The table in SEP-2243 requires `Mcp-Method` on "All requests and notifications". The published page says "All requests", and adds that "header requirements for notification POSTs are not defined by this revision". The page is what counts.

</details>

### When the envelope lies

Saying things twice is convenient, until the two copies differ.

A request arrives with `Mcp-Name: get_weather` in the header and `"name": "whoami"` in the body. As post 03 said, a server that reads the body **must** refuse it, with `400 Bad Request` and the code `-32020` (`HeaderMismatch`).

> **Predict first.** That looks strict. The body is the source of truth, and both tools exist. What could go wrong if the server ran `whoami` anyway?
>
> - **A.** Nothing. The rule only keeps the traffic tidy.
> - **B.** The answer could go to the wrong client, because headers decide where it is sent.
> - **C.** A gateway may have let the request through because of the other name.

<details>
<summary>Check your prediction</summary>

**C.** Suppose that the gateway checks who may use which tool, and that this client may use `get_weather` and not `whoami`. The gateway reads the header and is satisfied. If the server then runs the body, nobody has checked the tool that really runs. B is not how HTTP works: the answer goes back on the connection that brought the request.

</details>

The specification gives the same reason: different components must not rely on different sources of truth. A missing `Mcp-Method` or `Mcp-Name` gets the same answer. So should a missing `MCP-Protocol-Version`, and Section 7 shows what our SDK does instead. We sent one mismatch and one gap:

```text
--- Mcp-Name does not match the body
HTTP 400  application/json
{"jsonrpc":"2.0","id":6,"error":{"code":-32020,
 "message":"mcp-name header does not match the request body's 'name' parameter"}}

--- Mcp-Method omitted
HTTP 400  application/json
{"jsonrpc":"2.0","id":7,"error":{"code":-32020,
 "message":"mcp-method header does not match the request body's method"}}
```

Most mismatches will not be attacks. They will be a variable that somebody forgot to update. You avoid them if you **write the body first and derive every header from it**, as `http_hello.py` does:

```python
def headers_for(body: dict) -> dict[str, str]:
    """Every header a 2026-07-28 POST needs, derived from the body it carries."""
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "MCP-Protocol-Version": body["params"]["_meta"]["io.modelcontextprotocol/protocolVersion"],
        "Mcp-Method": body["method"],
    }
    if body["method"] in NAME_BEARING:
        headers["Mcp-Name"] = encode(body["params"][NAME_BEARING[body["method"]]])
    return headers
```

`NAME_BEARING` maps the three methods with a name to the field that holds it. We come to `encode` in a moment.

### A header for one of your arguments

Suppose that your database lives in several regions, and the gateway should send each call to the right one. The region is an argument, deep in the body. A server can ask for a copy of it in a header, with an entry in the tool's `inputSchema`. The specification's example:

```json
{
  "name": "execute_sql",
  "description": "Execute SQL on Google Cloud Spanner",
  "inputSchema": {
    "type": "object",
    "properties": {
      "region": {
        "type": "string",
        "description": "The region to execute the query in",
        "x-mcp-header": "Region"
      },
      "query": {
        "type": "string",
        "description": "The SQL query to execute"
      }
    },
    "required": ["region", "query"]
  }
}
```

A call with `"region": "us-west1"` then carries one more header, `Mcp-Param-Region: us-west1`. The argument also stays in the body. The header exists exactly when the argument has a value: if it is `null` or left out, the client **must** leave the header out too.

> **Watch out.** Despite its name, `x-mcp-header` is not a header, and it never travels as one. It is a note in the schema, and its value is the last part of the real header's name, `Mcp-Param-{Name}`. If you search your traffic for `x-mcp-header`, you will find it only inside the answer to `tools/list`.

Servers may use this feature or not. Clients on Streamable HTTP **must** support it, and on other transports they **may** ignore it. Do not put it on passwords, keys, tokens, or personal data: every proxy or gateway that handles the request can read its headers.

<details>
<summary>Show the rules for the annotation, and what to do when it changes</summary>

The value of `x-mcp-header`:

- **must not** be empty, and **must not** contain control characters, including carriage return and line feed;
- **must** be a valid token for a field name, by [Request for Comments (RFC) 9110](https://www.rfc-editor.org/rfc/rfc9110), [section 5.1](https://datatracker.ietf.org/doc/html/rfc9110#section-5.1);
- **must** be unique in the `inputSchema`, with upper and lower case counted as equal.

It may stand only on an integer, a string, or a boolean. The type `number` is not permitted, and integers **must** lie within $\pm(2^{53}-1)$. The property must be reachable from the root of the schema through `properties` keys alone. Nested objects are fine. A path through `items` or another array keyword, `oneOf`, `anyOf`, `allOf`, `not`, `if`, `then`, `else`, or `$ref` is not.

If a tool breaks one of these rules, the client **must** leave that tool out of the result of `tools/list`, and **should** log a warning with its name and the reason. The other tools stay usable.

Servers **must** check an `Mcp-Param-{Name}` header against the body, and **must** reject a call whose argument has a value while the header is missing. When the argument is `null` or absent, they **must not** expect the header. They **should** compare integers as numbers, so that `42.0` equals `42`. An intermediary, any machine between client and server, **must** forward such a header if it does not recognise it. If an intermediary finds a mismatch itself, it **must** return an HTTP error status, and need not add a JSON-RPC body.

A `HeaderMismatch` about an `Mcp-Param-*` header often means that the schema has changed since the client last read it. The client **should** call `tools/list` again, and then retry with the right headers.

</details>

### When a value does not fit into a header

Headers are safe for plain characters of the American Standard Code for Information Interchange (ASCII). A tool name with an accent, or an argument with a line break, is not. Such a value **must** be sent as the Base64 form of its UTF-8 bytes, between two markers:

```text
Mcp-Param-{Name}: =?base64?{Base64EncodedValue}?=
```

`Mcp-Name` follows the same rule, and whoever compares the header with the body **must** decode it first. That is the job of `encode` in our script.

<details>
<summary>Show five values, encoded</summary>

A string is used as it is, an integer in decimal form, and a boolean as lowercase `true` or `false`. The markers must be written exactly as shown, in lower case. The specification gives these examples:

| Value | Why | Header |
|---|---|---|
| `us-west1` | plain ASCII | `Mcp-Param-Region: us-west1` |
| `Hello, 世界` | not ASCII | `Mcp-Param-Greeting: =?base64?SGVsbG8sIOS4lueVjA==?=` |
| `" padded "` | spaces at the start and the end | `Mcp-Param-Text: =?base64?IHBhZGRlZCA=?=` |
| `"line1\nline2"` | contains a newline | `Mcp-Param-Text: =?base64?bGluZTEKbGluZTI=?=` |
| `=?base64?literal?=` | looks like the markers | `Mcp-Param-Val: =?base64?PT9iYXNlNjQ/bGl0ZXJhbD89?=` |

The last row is there so that nobody has to guess: a plain value that happens to look encoded is encoded once more. `encode` in [`http_hello.py`](codebox) gives the same five results:

```text
--- header values through the Base64 sentinel rule
'us-west1'             -> us-west1
'Hello, 世界'            -> =?base64?SGVsbG8sIOS4lueVjA==?=
' padded '             -> =?base64?IHBhZGRlZCA=?=
'line1\nline2'         -> =?base64?bGluZTEKbGluZTI=?=
'=?base64?literal?='   -> =?base64?PT9iYXNlNjQ/bGl0ZXJhbD89?=
```

</details>

## 6. Why round-robin load balancing works now

If many people order at the counter, you open a second one, and a third. In the same way, a load balancer can hand out requests to several copies of your server, round robin, as in post 03.

With older revisions this did not work, because the next request might reach a copy that had never heard of the client. Operators needed what SEP-2575 calls "sticky sessions, which bind a client to a specific server". Three changes removed the obstacle:

- **No session header.** SEP-2567 removed `Mcp-Session-Id`, so there is nothing that ties a client to one copy.
- **No handshake.** SEP-2575 removed `initialize`. Every request brings its revision and the client's capabilities with it.
- **No half-finished call that waits.** When a server needs an answer from the user, it ends the call, and the client sends everything again (SEP-2322). The retry can go anywhere, if all copies share the key that seals their state ([post 08](mcp-008)).

A fourth change makes finer sorting cheap. A balancer that wants to treat some calls differently can go by `Mcp-Method` and `Mcp-Name` (SEP-2243), and need not parse JSON at every hop.

![One client sends three requests to a round-robin load balancer, which forwards one to each of three identical replicas. A panel shows the three headers a balancer can route on, and a second panel shows the session identifier header struck out as removed.](diagrams/03-behind-a-load-balancer.svg)

*Three requests, three replicas, which is the usual word for such copies. None of them needs to know the others.*

The [announcement of the release candidate](https://blog.modelcontextprotocol.io/posts/2026-07-28-release-candidate/) says that a remote server of this revision "can now run behind a plain round-robin load balancer".

> **Watch out.** The protocol has forgotten its sessions. Your application has not forgotten its data. If your tool keeps a list in a variable or in a file beside the program, each replica has a list of its own, and round robin will show your users all of them in turn. Shared data belongs in a store that every replica can reach.

[Post 21](mcp-021) turns this into a real deployment.

## 7. What was removed, and how to meet an older server

Revisions 2025-03-26 to 2025-11-25 also had a transport called Streamable HTTP, and it was a different thing. If you read a tutorial or a server from that time, this table translates:

| Removed | What to use now |
|---|---|
| `Mcp-Session-Id`, and `DELETE` to end a session | A handle that your server makes up, passed as an ordinary tool argument |
| A `GET` stream for messages from the server | `subscriptions/listen`, a POST whose response stays open |
| Requests from the server on a stream | An answer that asks for input (MRTR) |
| `Last-Event-ID` and SSE event ids, to resume a stream | Nothing. Send the request again, with a new id |

The specification is short about them: "None of these mechanisms are part of this revision." A server that supports only this revision **should** answer a `GET` or a `DELETE` with `405 Method Not Allowed`. It **should** ignore the headers `Mcp-Session-Id` and `Last-Event-ID`, and neither create nor repeat a session id. Ours does all of that when the request names revision 2026-07-28 in its header.

<details>
<summary>Show how our server answers an older client's habits</summary>

```text
--- GET to the MCP endpoint
HTTP 405  (no content-type)
(empty body)

--- DELETE to the MCP endpoint
HTTP 405  (no content-type)
(empty body)

--- Mcp-Session-Id: a91f and Last-Event-ID: 7 sent on a tools/list
HTTP 200  application/json
tools                 ['whoami']
mcp-session-id echoed False
```

All three requests carried `MCP-Protocol-Version: 2026-07-28`. Without that header, this SDK treats them as traffic from an older client, as the end of this section shows.

</details>

**The last row is the one you will feel: a stream cannot be resumed.** If the connection breaks, the request is lost, and its answer with it. What the tool has already changed stays changed. In the words of the [changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog), clients "**MUST** re-issue it as a new request with a new request ID". A long call over a bad connection starts again from the beginning. When that is too expensive, turn the work into a task that the client can ask about later ([post 09](mcp-009)).

**The `GET` stream became a POST.** News such as a changed list of tools now arrives on the response stream of `subscriptions/listen` ([post 07](mcp-007)). Progress never appears there. It stays on the stream of the request that it is about.

> **Good to know.** One older transport is deprecated and not removed. HTTP+SSE, from revision 2024-11-05, had two endpoints, one for a `GET` stream and one for POSTs. Streamable HTTP replaced it in revision 2025-03-26. It stands in the [registry of deprecated features](https://modelcontextprotocol.io/specification/2026-07-28/deprecated): new code **should not** adopt it, and you will still meet it, because servers outlive specifications.

### Which era is this server from?

[Post 03](mcp-003) sorted servers into modern, legacy (up to 2025-11-25, with a session opened by `initialize`), and dual-era, which means both. It also gave us the probe for **stdio**: send `server/discover` first, and read the outcome.

- A `DiscoverResult` means that the server is modern.
- An error that only a modern server sends, such as `-32022`, means modern too: try again with a revision from `data.supported`, and do **not** fall back.
- Anything else, or no answer in reasonable time, means legacy: send `initialize`.

The fallback "**MUST NOT** be keyed to one specific error code", because legacy servers fail in many ways, and some say nothing.

**On HTTP**, send an ordinary modern request. If the answer is `400 Bad Request`, read the body before you decide. A modern error means a modern server, and it tells you what to correct. An empty or unknown body means that you should fall back to `initialize`.

<details>
<summary>Show which pairs work together, and how to find an HTTP+SSE server</summary>

Condensed from the [Versioning page](https://modelcontextprotocol.io/specification/2026-07-28/basic/versioning):

| Client | Server | Outcome |
|---|---|---|
| modern | modern or dual-era | Works |
| modern | legacy | **Fails.** The server may reject the request, stay silent, or process an ambiguous method under its old rules |
| dual-era | modern | Works, and stays modern |
| dual-era | legacy | Works, after falling back to `initialize` and possibly to HTTP+SSE |
| legacy | modern | **Fails.** A legacy client has no way to move forward |
| legacy | dual-era | Works, under the legacy revision that they agree on |

Because of the fifth row, a server that supports only modern revisions **should** name them in any error that it returns to `initialize`. It may be the only hint that the user of the old client ever sees.

To find an HTTP+SSE server, go one step at a time. The modern request fails without a modern error in the body, so the client tries `initialize`. If that POST fails too, with `400`, `404`, or `405`, the client sends a `GET` to the same address. Only an event called `endpoint` confirms the old transport.

</details>

### The SDK is dual-era

The server in this post, built on `mcp==2.3.0`, serves both eras. We sent it an old `initialize`, without the version header, and it opened a session as a legacy server would:

```text
--- a legacy initialize naming 2025-06-18
HTTP 200  text/event-stream
protocolVersion answered  2025-06-18
mcp-session-id minted     True
```

This SDK decides which era a request belongs to by looking at the `MCP-Protocol-Version` header alone, and a request without that header counts as old. That leads to a confusing error when the header is left over from an old configuration and the body is new:

```text
--- header names 2025-06-18, body _meta names 2026-07-28
HTTP 400  application/json
{"jsonrpc":"2.0","id":null,"error":{"code":-32600,
 "message":"Bad Request: Missing session ID"}}
```

The specification asks for `-32020` here. The SDK took the old path instead, looked for a session, and complained that there was none. A modern request that leaves the header out gets the same error. A comment in its source says that it works this way "for now". The `"id":null` is another habit of the SDK: in this revision an error may leave out its `id`, and the schema does not allow `null` there.

> **Tip.** When a server of this revision complains about a missing session, do not go looking for a session. Check that the `MCP-Protocol-Version` header is there, and that it names the same revision as the body.

## 8. Security that lives at this layer

Most of MCP's security comes in later posts. Three things belong here, because they are settings of the transport. For a server that listens, the Streamable HTTP page has a short list:

- "Servers **MUST** validate the `Origin` header on all incoming connections to prevent DNS rebinding attacks."
- "When running locally, servers **SHOULD** bind only to localhost (127.0.0.1) rather than all network interfaces (0.0.0.0)."
- "Servers **SHOULD** implement proper authentication for all connections."

The second is the easiest to understand. `127.0.0.1` is the **loopback** address: only programs on the same machine can reach it. With `0.0.0.0` the server also listens to everybody who can reach your machine, for example in the café where you are sitting. And a local server often has access to your files and your credentials.

> **Predict first.** Your server listens on `127.0.0.1` only, so nobody else in the café can connect to it. It checks nothing else. You open a stranger's web page in your browser. Can that page send requests to your server?
>
> - **A.** No, because the page comes from another machine.
> - **B.** Yes, because your browser runs on your machine.
> - **C.** Only if the stranger is in the same network.

<details>
<summary>Check your prediction</summary>

**B.** The page comes from far away, and its code runs in your browser, which is a program on your machine. Browsers do limit what a page may do with other sites, and there is a trick to get around that.

</details>

The trick is called **DNS rebinding**. The Domain Name System (DNS) turns a name such as `evil.example` into an address. The attacker owns that name. First it leads to the attacker's page, and a moment later it leads to `127.0.0.1`. Your browser believes that the page is still talking to its own site, and it is talking to your server. The specification warns: "Without these protections, attackers could use DNS rebinding to interact with local MCP servers from remote websites."

Two headers give the page away, because both still carry the attacker's name: `Host`, the site that the browser thinks it is talking to, and `Origin`, the site that the page came from. If `Origin` is present and invalid, the server **must** answer `403 Forbidden`. Here only `Origin` was wrong:

```text
--- Origin: http://evil.example
HTTP 403  (no content-type)
Invalid Origin header
```

The SDK looks at `Host` first, so a rebound page, with both names wrong, gets `421` instead. A request without `Origin` passes, because programs other than browsers usually send none. So this check stops web pages, and it is no login.

**The SDK does both checks for you, as long as you bind to loopback.** That means `127.0.0.1`, `localhost`, or `::1`. With any other address and no `transport_security=` argument, it switches both checks off.

The same check can stop you later. Suppose that your loopback server moves behind a reverse proxy, which forwards the public name in `Host`. The check does not know that name, and every request fails with `421`. The repair is `transport_security=TransportSecuritySettings(...)`, with two lists:

- `allowed_hosts` names the public host.
- `allowed_origins` names every web origin that may call you, for example the site of a host that runs in a browser. It starts empty.

Your lists replace the loopback ones, and [post 21](mcp-021) shows both.

<details>
<summary>Show the 421</summary>

```text
--- Host: mcp.example.com, as a reverse proxy might forward it
HTTP 421  (no content-type)
Invalid Host header
```

Both refusals are plain text and not JSON-RPC. For the `403` the specification allows that, because a JSON-RPC body is a **may**.

</details>

**Keep credentials out of the address.** They belong in the `Authorization` header. The specification's [page on authorisation](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization) says that access tokens "**MUST NOT** be included in the URI query string". Query strings are often written to access logs and browser history, and can leak through the `Referer` header. A token in a header is not encrypted by that alone, but far fewer machines write it down. [Post 20](mcp-020) covers OAuth 2.1, the framework behind those tokens.

**And stdio?** It has no network to protect, and it is not a sandbox. The server runs as you, with your files, your environment, and your credentials. And its code runs as soon as the host starts it, before you have approved a single call. So the decision that counts is whether you install it. [Post 19](mcp-019) shows what the host's permission check can still stop after that.

## 9. Choosing between them

Neither transport is the grown-up version of the other. One question settles the common cases: **who is allowed to run this process?** If it is the person at the machine, let the host start it, and use stdio. If it is one service that runs for everybody, let it listen, and use Streamable HTTP.

| Situation | Transport |
|---|---|
| A desktop host on the user's own machine | stdio |
| The server needs local files, local processes, or local credentials | stdio |
| You distribute it as an MCP Bundle (MCPB), or a host starts it with `uvx`, the tool runner of `uv` | stdio |
| One deployment for a team or the public | Streamable HTTP |
| The host runs in a browser | Streamable HTTP |
| You need OAuth 2.1, rate limits, or an audit trail in front of the server | Streamable HTTP |
| You add replicas, or deploy without restarting hosts | Streamable HTTP |
| Tests | Neither. Connect in memory ([post 12](mcp-012)) |

Two habits of thought deserve a correction:

- **"HTTP is for remote servers."** On `127.0.0.1` it is an excellent choice during development. You can restart the server without restarting the host, and send it requests by hand while the host is connected.
- **"stdio is safer."** It removes the network, and with it one class of attacks. It does not limit the process: a server that you start on your machine runs with your rights on either transport. HTTP on loopback, with the checks of Section 8, is a defensible choice too.

And the choice is not for life. The two hello servers differ in one call, `mcp.run()` or `mcp.run("streamable-http", ...)`, and the server of [post 05](mcp-005) holds both in one file and lets a flag, `--http`, decide.

## 10. Make it run: four scripts

The four scripts linked above are in the [code panel](codebox), and they print what this post quotes. Press Run on any of them. Each starts the servers that it needs, on pipes or on a free loopback port, and stops them again. That takes a few seconds, and longer for [`stdout_trap.py`](codebox), which starts five servers.

<details>
<summary>Using the two hello files as real servers</summary>

On your own machine the scripts need only `mcp[cli]==2.3.0` and `httpx`. Each of the two hello files is also the server itself when you add `--serve`. A host would start `stdio_hello.py --serve` ([post 05](mcp-005)). `http_hello.py --serve` listens until Ctrl+C, and says so on standard error:

```text
INFO:     Application startup complete.
INFO:     Uvicorn running on http://127.0.0.1:8000 (Press CTRL+C to quit)
```

`raw_discover.py`, the client without an SDK from [post 03](mcp-003), can read this server's discovery result and its tools at `http://127.0.0.1:8000/mcp`.

</details>

## Case file: the dragon in the wrong van

Now decide something. This theatre is invented. Nine people tour the country with a puppet show, in three vans. Their stage manager has written an MCP server that knows where every puppet is, and in which van it travels to the next town. The server runs on the stage manager's laptop, where the desktop host starts it, and it keeps its list in a file beside the program. So the other eight have to telephone whenever they want to know where the dragon is.

> **Case question 1.** All nine should be able to look up and change the list, from their own machines and from three different towns. What do you propose?
>
> - **A.** Keep stdio, and copy the server and its file to all nine laptops.
> - **B.** Keep stdio, and leave the stage manager's laptop switched on.
> - **C.** Run one server for everybody, over Streamable HTTP.

<details>
<summary>Check your answer</summary>

**C.** One service that runs for everybody has to listen. A keeps the transport and breaks the list: after the first change there are nine versions of it. B does not help, because a server on stdio can be reached only by the host that started it. The tools need no change. The call of `run()` does, and now the company also has to check who is asking.

</details>

> **Case question 2.** The server moves to a rented machine. It listens on `127.0.0.1` behind a reverse proxy, at `puppets.example.com`. Now everybody gets `421 Invalid Host header`. What do you do?
>
> - **A.** Put `puppets.example.com` into `allowed_hosts` in the server's settings.
> - **B.** Put `https://puppets.example.com` into `allowed_origins` in the server's settings.
> - **C.** Have all nine clients send `Host: 127.0.0.1` instead.

<details>
<summary>Check your answer</summary>

**A.** The check is doing its job, and does not know the new name yet. B is a setting that you may need as well, if somebody uses a host in a browser. But the refusal is about `Host`, and that check comes first. With C, the proxy may no longer know which site is meant, and nine clients would be bent to suit one server.

</details>

> **Case question 3.** The tool `swap_vans` exchanges the loads of two vans in the list, puppet by puppet, and that takes a while. A volunteer calls it for vans 2 and 3 from the road. Halfway through a tunnel the connection breaks, and no answer arrives. What should happen next?
>
> - **A.** The client sends the request again with the same id, so that the server can go on where it stopped.
> - **B.** The volunteer looks at the list first. If a swap is still needed, it is a new request with a new id.
> - **C.** The client sends the request again at once, with a new id, because the first one is lost.

<details>
<summary>Check your answer</summary>

**B.** Nothing can be resumed, and a request that is sent again needs a new id, so A is out. C follows the protocol and may still go wrong. What was lost for certain is the answer. If the swap had been made, a second one puts everything back, and the dragon is in the wrong van again. If it had stopped halfway, the list needs a careful look anyway. For the next version, build a tool that says where things should be, such as "dragon to van 3". Calling that twice does no harm.

</details>

<details>
<summary>Close the case</summary>

One server over Streamable HTTP, with the public name in `allowed_hosts` and proper authentication. The transport was one line. The questions that came with it were who may reach the server, and what a repeated call does to the list. And if the company ever runs a second copy, the list has to move out of its file, into a store that both copies share.

</details>

## Common pitfalls

A last look at the traps, each of which you have now met:

1. A `print()` in a stdio server, which may surface only at shutdown, in an error that does not say where it came from.
2. A child process without a `stdout=` argument, which writes wherever its parent's output points.
3. Headers that are written separately from the body, until one day the two disagree.
4. Taking a `202 Accepted` for proof that a call was cancelled.
5. Sending a request again with its old id after the stream broke, or hoping to resume it.
6. Binding to `0.0.0.0` without settings of your own, which opens the server to others and switches off the checks of `Host` and `Origin`.

## Further reading

- Specification, [*"Transports"*](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports), revision 2026-07-28, with a page for [*"stdio"*](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/stdio) (framing, shutdown, and the probe) and one for [*"Streamable HTTP"*](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http) (sending, receiving, headers, validation, and what older revisions had).
- Specification, [*"Versioning and Compatibility"*](https://modelcontextprotocol.io/specification/2026-07-28/basic/versioning), revision 2026-07-28: the three eras, and the full table of pairs from Section 7.
- Specification, [*"Deprecated Features"*](https://modelcontextprotocol.io/specification/2026-07-28/deprecated), revision 2026-07-28: where HTTP+SSE stands now.
- SEP-2243, [*"HTTP Header Standardization for Streamable HTTP Transport"*](https://modelcontextprotocol.io/seps/2243-http-standardization): the reasons behind Section 5, and why a server must compare header and body.
- SEP-2575, [*"Make MCP Stateless"*](https://modelcontextprotocol.io/seps/2575-stateless-mcp), and SEP-2567, [*"Sessionless MCP via Explicit State Handles"*](https://modelcontextprotocol.io/seps/2567-sessionless-mcp): why the handshake and the session went, and the load balancer of Section 6.
- Model Context Protocol, [*"The 2026-07-28 MCP Specification Release Candidate"*](https://blog.modelcontextprotocol.io/posts/2026-07-28-release-candidate/) (2026): the source of the words about round robin in Section 6.
- [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk), release 2.3.0: the redirected standard output of Section 3, and the HTTP answers of Sections 4 to 8.

## What to read next

- **[Post 05 - Your first MCP server](mcp-005):** both calls of `run()` on a server that does something useful, connected to a real host.
- **[Post 21 - Deploying to production: containers, scaling, and observability](mcp-021):** the load balancer of Section 6 for real, with containers and health checks.
