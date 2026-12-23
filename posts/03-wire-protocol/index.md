# 03 - The wire protocol: JSON-RPC, discovery, and the stateless model

> **TL;DR.** A server that speaks the Model Context Protocol (MCP) has to answer clients that it has never met, and it may not infer anything from an earlier message. In this post we take the messages apart field by field and see what each one has to bring along. Then we write a client with nothing but a library for web requests, and send a real server twelve requests, ten of them broken on purpose. What comes back is not always what you would call an error.

![A tools/call request for get_system_info written out as JSON. Its _meta object holds six keys, and protocolVersion and clientCapabilities are marked as required. A line leads from each key to a card that says what the key tells the server.](diagrams/01-self-describing-request.svg)

*One request, with everything that the protocol needs to know about it. We go through these keys in Section 4.*

<details>
<summary>In a hurry? The whole post in one minute</summary>

Reading the full post? Leave this closed, because it gives away the answers.

- **There is no greeting any more.** Each request carries its revision and the client's capabilities in `_meta`. If one of the two is missing, the server must refuse with `-32602`.
- **Four shapes make up the whole format:** request, result, error, and notification. Only clients send requests.
- **`server/discover` replaced the handshake.** Every server must implement it, and no client has to call it.
- **Any copy of a server can answer.** A server may not infer anything from earlier requests, and the list of tools may not change because of them.
- **State travels as a handle.** The server makes up an identifier, and the client passes it back as an ordinary argument.
- **A failed tool is a successful response.** It arrives as a result with `isError: true`, so that the model can read the reason. A JSON-RPC `error` says that the request itself was wrong, or that the server broke.

**Have ten minutes?** Read [Section 4](#4-the-_meta-contract-key-by-key) for the metadata, [Section 7](#7-what-statelessness-costs-and-the-handle-that-pays-it-back) for state, and [Section 8](#8-two-kinds-of-failure-and-only-one-is-an-error) for failures.

</details>

> **Before you start.**
>
> **Prerequisites:** [Post 02 - The architecture: hosts, clients, and servers](mcp-002).
>
> **Safe to skip?** You can skip this post if you can write a `tools/call` request with both required `_meta` keys by hand, read a `server/discover` result, and say which failures travel as a JSON-RPC `error` and which as a result with `isError: true`.
>
> **After reading, you will be able to:**
>
> - Write a valid MCP request by hand with nothing but an HTTP client.
> - Name every reserved `_meta` key and say which side of the connection sets it.
> - Carry state across two tool calls with a server-minted handle instead of a connection.
> - Decide whether a failure belongs in a JSON-RPC `error` object or in a result with `isError: true`.

---

## 1. The question: what does one request have to carry?

You play chess by post, forty games at once. On Monday a card arrives: *Knight takes bishop.* No name, no game, no move number. Forty boards stand on your shelf, and the card fits at least three of them.

Your more careful opponents write everything on every card: *Game 17, move 23, knight takes bishop.* It looks like wasted ink, because you both know which game it is. But anybody can read such a card. When you are ill, your neighbour can open the post, take board 17 off the shelf, and answer for you.

Until revision 2025-11-25, MCP relied on what both sides already knew. The client sent an `initialize` request, read the reply, and confirmed with `notifications/initialized`. It kept the `Mcp-Session-Id` header if the server had issued one, and only then asked its first real question. A `ping` now and then checked that the other side was still there.

Revision 2026-07-28 deleted all of it. Two Specification Enhancement Proposals (SEPs) did most of the work: SEP-2575 removed the handshake and, without a replacement, `ping`. SEP-2567 removed the sessions. The [Base protocol page](https://modelcontextprotocol.io/specification/2026-07-28/basic) now has one rule instead: "The Model Context Protocol (MCP) is a **stateless protocol**: all the information needed to process a request is contained in the request itself. A server processes each request independently; no state should be inferred from previous requests, even those on the same connection or stream."

So every request has to be the careful kind of card. What has to be on it? And what happens to the board on the shelf, which fits on no card at all?

## 2. JSON-RPC 2.0 in ten minutes

MCP writes its messages in JSON-RPC 2.0. RPC stands for remote procedure call: one program asks another to run something, by sending it an object in JavaScript Object Notation (JSON). JSON-RPC fixes the shape of the messages and says nothing about how the bytes travel. That is why the same messages fit both of MCP's transports, which come in [post 04](mcp-004).

There are four shapes.

**A request** asks for something and expects an answer.

```json
{
  "jsonrpc": "2.0",
  "id": 7,
  "method": "tools/call",
  "params": { "name": "get_weather" }
}
```

`jsonrpc` is `"2.0"` on every message. `method` names the operation, and `params` holds its input. We left out `_meta` to show the bare envelope, and Section 4 puts it back. The `id` is a string or an integer. MCP is stricter here than JSON-RPC: the `id` **must not** be `null`, and it **must not** equal the `id` of another request from the same sender that is still waiting for its answer.

Requests travel one way only. The [Patterns overview](https://modelcontextprotocol.io/specification/2026-07-28/basic/patterns) says: "Servers **MUST NOT** initiate JSON-RPC requests, and clients do not send JSON-RPC responses." A diagram in which the server calls the client is out of date.

**A result response** is a successful answer.

```json
{
  "jsonrpc": "2.0",
  "id": 7,
  "result": {
    "resultType": "complete",
    "content": [{ "type": "text", "text": "72F and partly cloudy." }]
  }
}
```

It repeats the `id` of the request. The `result` can be any JSON object, as long as it has a `resultType`, which we come to in Section 5.

**An error response** is an unsuccessful answer. This is the form that the [Tools page](https://modelcontextprotocol.io/specification/2026-07-28/server/tools) prints for a tool that the server does not have:

```json
{
  "jsonrpc": "2.0",
  "id": 7,
  "error": {
    "code": -32602,
    "message": "Unknown tool: get_wether"
  }
}
```

`code` is an integer, and `-32602` means `Invalid params`. `message` should be one concise sentence, and an optional `data` field may carry anything. A response has a `result` or an `error`, never both and never neither.

> **Predict first.** The error above repeats the `id` 7. Now a client sends a request that breaks off in the middle: `{"jsonrpc": "2.0", "id": 11,`. The server answers with an error. Which `id` does it carry?
>
> - **A.** `11`, because the number has arrived in full.
> - **B.** A new number, which the server makes up.
> - **C.** None, because the server cannot tell.

<details>
<summary>Check your prediction</summary>

**C.** You can see the 11, but the server has to parse the whole message before it can look inside, and this one does not parse. So it has no `id` to repeat, and this revision lets the error leave it out. JSON-RPC 2.0 writes `null` instead, and our server does that too.

</details>

We tried it. [`what_can_go_wrong.py`](codebox) sends such requests to the server that you will build in [post 05](mcp-005), and prints the status of the Hypertext Transfer Protocol (HTTP) and then the answer:

```text
unparseable JSON
  HTTP 400  error -32700  Parse error  id=null
```

**A notification** expects no answer.

```json
{
  "jsonrpc": "2.0",
  "method": "notifications/progress",
  "params": { "progressToken": "wx-7", "progress": 1, "total": 3 }
}
```

It has no `id`, and the receiver **must not** respond. Servers use notifications to report progress, or to announce that a list has changed.

> **Watch out.** Never reuse an `id` while its first request is still open. The answer then goes to the wrong question, and you get a puzzling result instead of an error. Any unused value will do, because an `id` is a label and not a counter: `"d-1"` is as good as `1`. It means something only between one client and its server, so client A's request `5` has nothing to do with client B's.

There is no batching either. Over HTTP the body of a POST **must** be a single request or notification, and over standard input and output (stdio) each line is one message.

That is the whole envelope. Ten requests of the core protocol go into it:

| Method | What it asks for |
|---|---|
| `server/discover` | Which revisions and capabilities this server has |
| `tools/list` | The tools, one page at a time |
| `tools/call` | Run a tool |
| `resources/list` | The concrete resources |
| `resources/templates/list` | The parameterised resource patterns |
| `resources/read` | The contents of one resource |
| `prompts/list` | The prompts |
| `prompts/get` | One prompt, rendered with arguments |
| `completion/complete` | Argument autocompletion |
| `subscriptions/listen` | A stream of change notifications |

[Post 06](mcp-006), [post 07](mcp-007), and [post 09](mcp-009) fill in what they carry. The first one took over the job of the old greeting.

## 3. `server/discover`, and what replaced negotiation

Client and server used to negotiate their capabilities. Now each makes a statement of its own, and nobody has to agree to anything. The client states its capabilities in every request (Section 4). The server states its own in the answer to one method, `server/discover`.

**Servers must implement `server/discover`. Clients may call it, and need not.** A client that knows what it is talking to can go straight to `tools/list`. The request has no parameters of its own, only `_meta`. The answer is the server's introduction, here from the [Discovery page](https://modelcontextprotocol.io/specification/2026-07-28/server/discover):

```json
{
  "jsonrpc": "2.0",
  "id": "discover-1",
  "result": {
    "resultType": "complete",
    "supportedVersions": ["2026-07-28"],
    "capabilities": {
      "tools": {},
      "resources": {}
    },
    "_meta": {
      "io.modelcontextprotocol/serverInfo": {
        "name": "ExampleServer",
        "version": "1.0.0"
      }
    },
    "instructions": "This server provides weather and resource utilities.",
    "ttlMs": 3600000,
    "cacheScope": "public"
  }
}
```

<details>
<summary>Show the request</summary>

```json
{
  "jsonrpc": "2.0",
  "id": "discover-1",
  "method": "server/discover",
  "params": {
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

</details>

Only `instructions` and `_meta` are optional here, and a server **should** still put its `serverInfo` into `_meta`. `supportedVersions` is a list, because a server may speak several revisions. `ttlMs` says for how many milliseconds the answer stays fresh, and `cacheScope` says who may share it. The final results of six methods must carry these two hints, and `server/discover` is one of the six.

The schema knows these fields of `capabilities`, and a server may add others:

| Field | Meaning |
|---|---|
| `tools` | The server has tools. `listChanged` says whether it announces changes. |
| `resources` | The server has resources. `subscribe` and `listChanged` are its sub-flags. |
| `prompts` | The server has prompts, with its own `listChanged`. |
| `completions` | The server answers `completion/complete`. |
| `experimental` | Non-standard capabilities, keyed freely. |
| `extensions` | Optional additions to the protocol, keyed by an identifier such as `io.modelcontextprotocol/tasks`. |
| `logging` | The server can send log messages. Deprecated in 2026-07-28: it still works, and new servers should not add it. |

> **Watch out.** `capabilities` is not a list of tools. `"tools": {}` says that this server has the feature, and only `tools/list` says which tools there are. A missing key does mean something: that capability is absent, and calling into it earns `-32601` (`Method not found`).

### When the revisions do not match

Each request names its revision. If the server does not implement it, it answers with `-32022` (`UnsupportedProtocolVersion`) and says what it does implement. We asked our server for a revision from the year 1900:

```text
unsupported revision 1900-01-01
  HTTP 400  error -32022  Unsupported protocol version  data={"supported":["2026-07-28"],"requested":"1900-01-01"}  id=3
```

The client **should** pick a revision from `supported` that it speaks too, and try again. If there is none, it should tell the user.

<details>
<summary>Show the same error as JSON, from the specification</summary>

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "error": {
    "code": -32022,
    "message": "Unsupported protocol version",
    "data": {
      "supported": ["2026-07-28", "2025-11-25"],
      "requested": "1900-01-01"
    }
  }
}
```

</details>

### Is this server old or new?

The [Versioning page](https://modelcontextprotocol.io/specification/2026-07-28/basic/versioning) has three words for this. A **modern** implementation sends its metadata with each request, from 2026-07-28 on. A **legacy** one opens a session with a handshake, up to 2025-11-25. A **dual-era** one does both.

Finding out is awkward, because a legacy server may refuse a modern request, may say nothing, or may quietly process it under the old rules. So over stdio, a client that speaks both sends `server/discover` first and reads the outcome in one of three ways:

- **A discovery result:** the server is modern.
- **An error that only a modern server sends,** such as `-32022`: it is modern too. The client retries with a listed revision and does not fall back to the handshake.
- **Anything else, or silence:** it is legacy.

The era belongs to the server and not to one request. So a client **should** remember it for as long as the server process runs or, over HTTP, for that origin (scheme, host, and port).

> **Find the mistake.** This code runs when the probe returns an error. A colleague has tested it against one legacy server, and it works:
>
> ```python
> if reply["error"]["code"] == -32601:   # method not found
>     return start_legacy_handshake()
> return retry_with_listed_revision(reply)
> ```
>
> What will happen with the next legacy server?

<details>
<summary>Show the mistake</summary>

**It may refuse with another code, or not answer at all.** Then this client looks for a list of revisions that is not there, or waits for ever. The specification says that the fallback **must not** be tied to one specific error code. Turn the test around: recognise the modern answers, and treat everything else as legacy, a timeout included.

</details>

[Post 04](mcp-004) returns to this probe.

## 4. The `_meta` contract, key by key

`_meta` is an object inside `params` on a request or a notification, and inside `result` on a response. The specification uses it, and so may you. To keep the two apart, a key has an optional **prefix** and a **name**, as in `com.example/colour`.

The prefix is a row of labels with dots between them and a slash at the end, and should be a reversed domain name. If the second label is `modelcontextprotocol` or `mcp`, the prefix is reserved for the protocol. So `io.modelcontextprotocol/`, `dev.mcp/`, and `com.mcp.tools/` are taken, and `com.example.mcp/` is free. The name begins and ends with a letter or a digit, unless it is empty, and may contain hyphens, underscores, and dots.

These are the keys that the core protocol reserves:

| Key | Type | Appears on | Required |
|---|---|---|---|
| `io.modelcontextprotocol/protocolVersion` | `string` | every client request | **Yes** |
| `io.modelcontextprotocol/clientCapabilities` | `ClientCapabilities` | every client request | **Yes** |
| `io.modelcontextprotocol/clientInfo` | `Implementation` | client requests | No, but **should** |
| `io.modelcontextprotocol/logLevel` | `LoggingLevel` | client requests | No |
| `io.modelcontextprotocol/serverInfo` | `Implementation` | results | No, but **should** |
| `io.modelcontextprotocol/subscriptionId` | `string` or `number` | messages on a `subscriptions/listen` stream | **Yes**, on those |
| `progressToken` | `string` or `number` | requests | No |
| `traceparent`, `tracestate`, `baggage` | `string` | any message | No |

The client sets what travels on a request. The server sets `serverInfo` and `subscriptionId`. The three trace keys may come from either side.

### The two that must be there

Without `protocolVersion` or `clientCapabilities`, a request is malformed. The server **must** reject it with `-32602`, and over HTTP with status `400`. An empty object, `"io.modelcontextprotocol/clientCapabilities": {}`, is fine and means "I support nothing optional". Leaving the key out is not.

> **Watch out.** Do not copy a request from the specification's feature pages and send it as it is. Those pages leave out `_meta` for brevity, and several say so in a note. On the wire, both required keys go on every request.

Our script sends one request without `_meta`, and one that lacks only `clientInfo`:

```text
_meta left out, as the feature pages print requests
  HTTP 400  error -32602  params._meta must be an object carrying the required 'io.modelcontextprotocol/protocolVersion' and 'io.modelcontextprotocol/clientCapabilities' envelope keys  id=1
clientInfo left out
  HTTP 200  result  4 tools
```

The second one is not broken at all. `clientInfo` is a *should*, and the server answers without it.

> **Predict first.** A client can show a form to its user, and its first request says so. Its second request, on the same connection, calls `terminate_process` with `clientCapabilities` set to `{}`. That tool has to ask the user before it ends a process. What does the server do?
>
> - **A.** It refuses the second request.
> - **B.** It asks the user, because it knows from the first request that this client can.
> - **C.** It ends the process without asking, because it has no way to ask.

<details>
<summary>Check your prediction</summary>

**A.** Only the second card counts, and it says that this client can do nothing optional. A server that remembers what the first one said breaks the rule of Section 1. It also breaks in practice, as soon as a load balancer sends the second request to another copy.

</details>

The refusal has a code of its own, `-32021` (`MissingRequiredClientCapability`), again with status `400`. Its `data.requiredCapabilities` names what was missing. Asking the user is called **elicitation** in MCP:

```text
elicitation needed but not declared
  HTTP 400  error -32021  Client did not declare the form elicitation capability required by resolver 'system_info.interactive:_confirm_terminate'  data={"requiredCapabilities":{"elicitation":{"form":{}}}}  id=10
```

### The ones that may be there

- **`clientInfo` and `serverInfo`** hold a name and a version. Each side makes up its own, and the protocol does not verify them. Implementations **should not** change their behaviour or make security decisions because of them. Send them anyway, because they make a log readable.
- **`logLevel`** asks for log messages about this one request. Without it, the server **must not** send any `notifications/message` for the request. It replaced a method, `logging/setLevel`, which is gone.
- **`progressToken`** asks for progress notifications, which carry the token and arrive only on this request's response stream.
- **`traceparent`, `tracestate`, and `baggage`** connect the request to a distributed trace, a record of one job across several services. Like `progressToken`, they have no prefix. For these three that is a named exception, so that they match the Trace Context of the World Wide Web Consortium (W3C) and the conventions of OpenTelemetry, an open standard for traces, metrics, and logs. [Post 21](mcp-021) uses them.

> **Good to know.** Logging as a whole is deprecated in this revision. The specification points to standard error output and to OpenTelemetry instead. So learn to recognise `logLevel`, and do not build on it.

<details>
<summary>Show a request with every key, and how a server reads it</summary>

The specification never prints all these keys together, so we composed this message from the single definitions.

```json
{
  "jsonrpc": "2.0",
  "id": 7,
  "method": "tools/call",
  "params": {
    "name": "get_weather",
    "arguments": {
      "location": "Seattle, WA"
    },
    "_meta": {
      "progressToken": "wx-7",
      "io.modelcontextprotocol/protocolVersion": "2026-07-28",
      "io.modelcontextprotocol/clientCapabilities": {
        "elicitation": { "form": {}, "url": {} },
        "extensions": { "io.modelcontextprotocol/tasks": {} }
      },
      "io.modelcontextprotocol/clientInfo": {
        "name": "ExampleClient",
        "version": "1.0.0",
        "title": "Example Desktop Client"
      },
      "io.modelcontextprotocol/logLevel": "info",
      "traceparent": "00-0af7651916cd43dd8448eb211c80319c-00f067aa0ba902b7-01",
      "tracestate": "congo=t61rcWkgMzE",
      "baggage": "userId=alice,serverNode=DF%2028"
    }
  }
}
```

- Both required keys are there, so the request is well formed.
- `elicitation` is declared with both modes, so the server may ask the user something.
- Log messages at `info` or above are welcome, for this request only. So are progress notifications.
- A trace is already under way, and the server should join it.

</details>

## 5. `resultType`, and why every result carries one

Not every result is a final one. That is why each carries a tag that says how to read it. The schema declares it like this:

```typescript
export type ResultType = "complete" | "input_required" | string;

export interface Result {
  _meta?: ResultMetaObject;
  resultType: ResultType;        // not optional
  [key: string]: unknown;
}
```

The core protocol defines two values. `"complete"` means that the request is finished and the result holds the final content. Almost every result is of this kind.

`"input_required"` means that the server needs something that only the client can supply, such as an answer from the user. It cannot call the client, so it returns this interim result instead. The pattern is called Multi Round-Trip Requests (MRTR), and [post 08](mcp-008) is all about it. One property matters here: the original request is **over**. Whatever the client does next is a new request with a new `id`. Only `tools/call`, `resources/read`, and `prompts/get` may be answered in this way.

The third entry in the type, `string`, leaves room for extensions. The tasks extension adds `"task"` ([post 09](mcp-009)). A client accepts the two core values and those of the extensions that it has advertised. It **must** treat any other value as invalid.

> **Tip.** If you write a client, read `resultType` with a default. Servers of earlier revisions do not send it, and a client **must** treat a missing `resultType` as `"complete"`. Without that one line, your client works only with new servers.

## 6. A complete annotated trace

A client asks a weather server for the weather in Seattle. Three identical copies of the server stand behind a load balancer that hands out requests in turn, which is called **round robin**. We assembled this trace from the specification's own examples. Section 9 runs a real one.

| Step | Message | Copy that handles it |
|---|---|---|
| 1 and 2 | `server/discover` and its result | A |
| 3 and 4 | `tools/list` and its result | C |
| 5 and 6 | `tools/call` and its result | B |

**Steps 1 and 2.** The client asks copy A what the server can do. The result lists 2025-11-25 as well, so this server is dual-era. It names `tools` and nothing else, so `prompts/list` would earn `-32601`. Its `ttlMs` is 3,600,000, so the client may reuse the answer for an hour. And because `cacheScope` is `"public"`, a shared gateway may serve the same answer to somebody else.

<details>
<summary>Show steps 1 and 2 in full</summary>

```http
POST /mcp HTTP/1.1
Content-Type: application/json
Accept: application/json, text/event-stream
MCP-Protocol-Version: 2026-07-28
Mcp-Method: server/discover
```

```json
{
  "jsonrpc": "2.0",
  "id": "d-1",
  "method": "server/discover",
  "params": {
    "_meta": {
      "io.modelcontextprotocol/protocolVersion": "2026-07-28",
      "io.modelcontextprotocol/clientInfo": { "name": "ExampleClient", "version": "1.0.0" },
      "io.modelcontextprotocol/clientCapabilities": { "elicitation": { "form": {} } }
    }
  }
}
```

```json
{
  "jsonrpc": "2.0",
  "id": "d-1",
  "result": {
    "resultType": "complete",
    "supportedVersions": ["2026-07-28", "2025-11-25"],
    "capabilities": { "tools": { "listChanged": true } },
    "instructions": "Weather lookup for United States locations.",
    "ttlMs": 3600000,
    "cacheScope": "public",
    "_meta": {
      "io.modelcontextprotocol/serverInfo": { "name": "ExampleServer", "version": "2.4.0" }
    }
  }
}
```

</details>

**Steps 3 and 4.** The list request lands on copy C, which has never seen this client. That does not matter, because both required keys are there again. The list has one tool and no `nextCursor`, so there is no further page. Copy A would have to give the same list. Only then can the client trust the `ttlMs` on it, here five minutes.

<details>
<summary>Show steps 3 and 4 in full</summary>

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "tools/list",
  "params": {
    "_meta": {
      "io.modelcontextprotocol/protocolVersion": "2026-07-28",
      "io.modelcontextprotocol/clientInfo": { "name": "ExampleClient", "version": "1.0.0" },
      "io.modelcontextprotocol/clientCapabilities": { "elicitation": { "form": {} } }
    }
  }
}
```

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "result": {
    "resultType": "complete",
    "tools": [
      {
        "name": "get_weather",
        "title": "Current weather",
        "description": "Current conditions for a United States city or zip code.",
        "inputSchema": {
          "type": "object",
          "properties": { "location": { "type": "string" } },
          "required": ["location"]
        }
      }
    ],
    "ttlMs": 300000,
    "cacheScope": "public",
    "_meta": {
      "io.modelcontextprotocol/serverInfo": { "name": "ExampleServer", "version": "2.4.0" }
    }
  }
}
```

</details>

**Step 5.** The call itself goes to copy B. Look at its headers:

```http
POST /mcp HTTP/1.1
Content-Type: application/json
Accept: application/json, text/event-stream
MCP-Protocol-Version: 2026-07-28
Mcp-Method: tools/call
Mcp-Name: get_weather
```

The last three repeat what the body already says: the revision, the method, and the name of the tool. With them, a load balancer can route the request without parsing the body. The server compares the two. If they disagree, or if `Mcp-Method` or a required `Mcp-Name` is missing, it refuses with `-32020` (`HeaderMismatch`):

```text
Mcp-Method header disagrees with the body
  HTTP 400  error -32020  mcp-method header does not match the request body's method  id=4
Mcp-Name left out of a tools/call
  HTTP 400  error -32020  mcp-name header does not match the request body's 'name' parameter  id=5
```

<details>
<summary>Show the body of step 5</summary>

```json
{
  "jsonrpc": "2.0",
  "id": 2,
  "method": "tools/call",
  "params": {
    "name": "get_weather",
    "arguments": { "location": "Seattle, WA" },
    "_meta": {
      "io.modelcontextprotocol/protocolVersion": "2026-07-28",
      "io.modelcontextprotocol/clientInfo": { "name": "ExampleClient", "version": "1.0.0" },
      "io.modelcontextprotocol/clientCapabilities": { "elicitation": { "form": {} } }
    }
  }
}
```

</details>

> **Watch out.** If you write a client by hand, `Mcp-Name` is the easy one to forget, because `server/discover` and `tools/list` work without it. Then the first `tools/call` fails, although its body is perfect.

**Step 6.** Back comes the weather:

```json
{
  "jsonrpc": "2.0",
  "id": 2,
  "result": {
    "resultType": "complete",
    "content": [
      { "type": "text", "text": "{\"temperatureF\": 54.1, \"conditions\": \"Rain\"}" }
    ],
    "structuredContent": { "temperatureF": 54.1, "conditions": "Rain" },
    "isError": false,
    "_meta": {
      "io.modelcontextprotocol/serverInfo": { "name": "ExampleServer", "version": "2.4.0" }
    }
  }
}
```

`structuredContent` holds the result as data for programs. The text repeats it as JSON, which the specification recommends for clients that do not read the field. There is no `ttlMs` here, because `tools/call` is not one of the six cacheable methods.

No copy had to know what another had done. Had the server needed an answer from the user, step 6 would have said `"input_required"`, and request `2` would still have been finished.

## 7. What statelessness costs, and the handle that pays it back

The price comes in three parts.

**Bytes.** Both required keys go on every request, and usually `clientInfo` too. The `_meta` of the client in Section 9 is 183 bytes of compact JSON each time. It is the same over stdio, where one process could easily remember, because SEP-2575 wanted both transports to behave alike.

**A design that no longer works.** Suppose that calling a `connect` tool makes a `query` tool appear in later lists. That is no longer allowed. A list **must not** vary per connection, or as a side effect of other requests on it. It **may** vary by the authorisation on the request, for example to show only the tools that a caller's permissions allow. So filter by credential, and not by history.

**State that you really need.** Some work spans two calls: open something, add to it, finish it. The board has to stand somewhere.

The chess players solved this long ago. The card does not describe the board. It says *Game 17*. MCP servers do the same with a **handle**: an identifier that the server makes up, returns in a result, and gets back as an ordinary argument. This example is adapted from the Tools page:

```jsonc
// tools/call
{ "name": "create_basket", "arguments": {} }

// result
{
  "content": [{ "type": "text", "text": "Created basket bsk_a1b2c3" }],
  "structuredContent": { "basket_id": "bsk_a1b2c3" }
}

// tools/call, some time later, quite possibly on another backend
{ "name": "add_item", "arguments": { "basket_id": "bsk_a1b2c3", "sku": "AX-9" } }
```

The protocol does not know that this string is special. The basket itself stands where every copy can reach it, for example in a shared database. And it is the *model* that carries `basket_id` from one call to the next.

> **Find the mistake.** A shop's server issues handles such as `bsk_anna_0041`. Its developer says: "Only our server makes these up, so whoever sends one must have received it from us." What could another customer do?

<details>
<summary>Show the mistake</summary>

**Ask for `bsk_anna_0040`, or `bsk_ben_0041`.** A handle that people can read is a handle that they can guess. Random characters make guessing hard, but they are not enough: the server also has to check whether this caller may use this basket.

</details>

The Tools page asks server authors to consider four things:

1. **Authorisation.** A handle is a name and not a permission, so check the caller on every call. Without any login, the handle is all the proof there is. Then it needs to be as random as a version 4 universally unique identifier (UUID), and to expire.
2. **Opacity.** It should mean nothing to anybody else. A database key, a path, or a user name inside it invites guessing and parsing.
3. **Lifetime.** Put it into the *description* of the creating tool, for example "baskets expire after 24 hours of inactivity". There the model can read it before it creates something.
4. **Expiry.** When a handle has expired, say so in a tool execution error, so that the model can create a new one. Section 8 explains what that is.

> **Watch out.** An `input_required` result may bring something else to carry, called `requestState`. The client sends it back exactly as it came, and does not look inside. The server **must** treat it as if an attacker had written it. If it influences access or business logic, the server **must** protect it against changes, for example with a hash-based message authentication code (HMAC) or authenticated encryption, and reject what fails the check. [Post 08](mcp-008) shows how.

And what do you get for it? Identical copies, a plain load balancer, and no session to look after:

![Two panels. On the left, until revision 2025-11-25, a balancer is pinned to the one replica that holds the session named by a struck-through Mcp-Session-Id header, and the other two do not know that session. On the right, from 2026-07-28, the client sends its version and capabilities in each request, and the balancer spreads the requests round robin over three identical replicas.](diagrams/02-stateful-vs-stateless.svg)

*Left, a session that lives in one replica's memory, so the client has to come back to that replica. Right, nothing to come back to.*

If one copy dies, the requests that it was working on are lost. The client sends them again under new ids, and another copy answers: the neighbour has opened the post. But a call that changes something may then run twice.

## 8. Two kinds of failure, and only one is an error

A card can be illegible, or it can be fine and ask for a move that is not possible. MCP keeps the two apart, and it is easy to look in the wrong place.

> **Predict first.** Your client writes "ok" into its log whenever a response has a `result`, and "failed" whenever it has an `error`. In one day it makes 1,000 valid calls to a weather tool. For 40 of them, the weather service behind the tool was down, and the server reported that correctly. How many "ok" lines are in the log?
>
> - **A.** 960
> - **B.** 1,000
> - **C.** 0, because the server was not healthy that day

<details>
<summary>Check your prediction</summary>

**B.** All 1,000 requests were valid, and the server answered each of them. In 40 answers the `result` itself says that the work failed, in a field called `isError`. A client that does not read this field reports a perfect day.

</details>

**MCP defines no error code for a tool that ran and failed, because at the level of the protocol nothing failed.** (An early edition of this series said otherwise, and was wrong.)

![Two columns. On the left, a protocol error, caused by an unknown method, a missing metadata key or arguments that are not an object. It is carried in a JSON-RPC error object with a numeric code and no result, and the client handles it. On the right, a tool execution error, caused by a missing row, a timeout or a departure date in the past. It is carried in a successful result with isError true, and is meant for the model.](diagrams/03-error-taxonomy.svg)

*Left, something is wrong with the request or the server. Right, the request was fine and the work did not succeed.*

### Protocol errors

A **protocol error** is a problem that a model is less likely to repair: a method that does not exist, a malformed request, a server that broke. It travels as a JSON-RPC `error`. An empty HTTP cell means that the specification names no status.

| Condition | Code | HTTP |
|---|---|---|
| Unparseable JSON | `-32700` (`Parse error`) | |
| Not a valid JSON-RPC request object | `-32600` (`Invalid Request`) | |
| Unknown method, or a method behind an undeclared server capability | `-32601` | `404` |
| Missing required `_meta` field | `-32602` | `400` |
| Unknown tool name, or a `tools/call` that breaks the `CallToolRequest` shape | `-32602` | |
| Unknown prompt name, bad pagination cursor, resource not found | `-32602` | |
| Internal failure | `-32603` (`Internal error`) | |
| Header value does not match the body, or a required header is missing | `-32020` (`HeaderMismatch`) | `400` |
| Server needs a client capability the request did not declare | `-32021` | `400` |
| Server does not implement the requested revision | `-32022` | `400` |

The last three are MCP's own, and new in this revision.

> **Watch out.** Older servers answer `-32002` when a resource does not exist. That code is retired. A server of this revision **must not** send it and uses `-32602` instead. A client **should** still understand it. The code `-32042`, which once asked for a question on a web page, is retired too.

<details>
<summary>Show how the range of codes is divided</summary>

JSON-RPC leaves `-32000` to `-32099` to implementations, and MCP splits that range in two:

- **`-32000` to `-32019`** is legacy. New codes **must not** be allocated there, and apart from `-32002`, receivers **must not** assume any meaning for these codes.
- **`-32020` to `-32099`** belongs to the specification. An implementation **must not** send a code from this part that the specification has not defined.

</details>

### Tool execution errors

A **tool execution error** is the other case. The request was valid, and the work did not succeed: another service failed, a value was out of range, a business rule said no. It travels as a **successful** response. The Tools page prints this one:

```json
{
  "jsonrpc": "2.0",
  "id": 4,
  "result": {
    "resultType": "complete",
    "content": [
      {
        "type": "text",
        "text": "Invalid departure date: must be in the future. Current date is 08/08/2025."
      }
    ],
    "isError": true
  }
}
```

`resultType` is `"complete"`, because the request is finished. `isError` is `true`, and if it is missing, it counts as `false`. The text is written for a reader who will try again, and that reader is the model. The schema gives the reason: otherwise the model could not see the error and correct itself. Clients **should** pass these errors on to the model. Protocol errors they **may** pass on, with less hope of a recovery.

### Where the line runs

"Invalid input" can fall on either side. Ask what exactly is invalid:

- **The shape of the request** is a protocol error. `"arguments": "python"` is a string where `tools/call` requires an object.
- **A value for this tool** is a tool execution error. That covers a table booked for zero guests, and also the number `42` where the tool's own schema wants a string.

The number `42` may surprise you, because it does break a schema. SEP-1303 settled it: the model can repair a wrong argument, if it gets to read about it. Our server follows this:

```text
argument of the wrong type
  HTTP 200  result  isError=true  Error executing tool find_process: 1 validation error for find_processArguments
arguments that are not an object
  HTTP 400  error -32602  Invalid request parameters  data=""  id=9
```

Now two typing errors that look alike:

```text
unknown method
  HTTP 404  error -32601  Method not found  data="tools/lsit"  id=6
unknown tool name
  HTTP 200  result  isError=true  Unknown tool: get_wether
```

The first is as in the table. Its JSON body tells this `404` from the bare one of an old server that has nothing at this address. The second is *not* as in the table. The specification prints `-32602` for an unknown tool, and the Python software development kit (SDK) in the version used here, `mcp==2.3.0`, sends a result with `isError: true`.

> **Tip.** Check both places in a client: first `error`, then `isError`. Then it does not matter on which side of the line a server puts an unknown tool.

## 9. Make it run: doing it by hand with `httpx`

You need no SDK for any of this. [`raw_discover.py`](codebox) speaks the protocol with `httpx`, a plain HTTP client for Python. Its heart is the function that builds every request:

```python
def build(request_id: int, method: str, params: dict | None = None) -> dict:
    """A JSON-RPC 2.0 request with the two mandatory _meta keys."""
    body = dict(params or {})
    body["_meta"] = {
        "io.modelcontextprotocol/protocolVersion": PROTOCOL_VERSION,
        "io.modelcontextprotocol/clientInfo": {"name": "raw-discover", "version": "1.0.0"},
        # Required even when empty. Leaving the key out entirely is malformed,
        # and a conformant server will reject the request with -32602.
        "io.modelcontextprotocol/clientCapabilities": {},
    }
    return {"jsonrpc": "2.0", "id": request_id, "method": method, "params": body}
```

That is the whole careful card. Around it, the file needs four small functions:

- `headers` adds `Content-Type`, `Accept`, `MCP-Protocol-Version`, and `Mcp-Method`, and for a `tools/call` also `Mcp-Name`.
- `read_result` reads the answer. It may be a single JSON object or a stream of Server-Sent Events (SSE), and a client has to cope with both.
- `call` sends one request and stops at an `error`.
- `server_info` finds out who answered.

Together, these five are a complete client for two methods. Press Run, and the script starts the server of [post 05](mcp-005) on this machine, sends `server/discover` and then `tools/list`, and stops the server again. That takes a few seconds:

```text
server        system-info, version ""
serverInfo    in result._meta of server/discover and of tools/list
versions      2026-07-28
capabilities  completions, prompts, resources, tools
cacheable     0 ms, scope private
_meta         183 bytes on every request

4 tools, cacheable 0 ms, scope private
  get_system_info          required: nothing
  find_process             required: name
  terminate_process        required: pid
  watch_cpu                required: nothing
```

You can now read all of it:

- **`versions` and `capabilities`** come from one ordinary request, and nothing was negotiated.
- **`cacheable`** shows `ttlMs` and `cacheScope`. A `ttlMs` of `0` means that the answer is stale at once.
- **`_meta`** is the price from Section 7.
- **`terminate_process`** requires only `pid`, although it does not run without a person's approval. The caller does not supply that approval, and [post 08](mcp-008) explains why.

> **Good to know.** The version in the first line is empty, although the project's own file says `0.2.0`. The server was created as `MCPServer("system-info")`, without a version, and the number in the project file never reaches the wire. If `serverInfo` should help you in a log, pass a version explicitly.

[`what_can_go_wrong.py`](codebox) is the other half. It takes the same requests and breaks each in one way. You have seen all its answers but the last, a `tools/list` with nothing missing. That one brings back `HTTP 200` and the four tools, so each failure came from its one change.

> **Tip.** Keep this client for later. Given the address of a running server, it queries that one instead, and quickly shows whether a failure lies with the server or with whoever is calling it.

<details>
<summary>Show which versions the scripts use</summary>

Both use `mcp[cli]==2.3.0` and `httpx<1`. The code is written for the 0.x interface of `httpx`, and a new major version could change it.

</details>

## Case file: the lift that was in the wrong valley

This company is invented. It runs ski lifts in two valleys, north and south, and the staff at its information desks work with an assistant. You wrote the server behind it, `lift-status`, which reports on the lifts and cannot move them. Its tool `select_valley` remembers a valley, and `list_lifts` then shows the lifts there.

All autumn, one copy of the server served one desk without a fault. For the opening weekend the company runs three copies behind a round-robin load balancer, for eight desks. On Saturday morning a few calls end with "No valley selected." Then the message disappears. But now and again a desk in the north is shown the lifts of the south.

> **Case question 1.** What do you repair?
>
> - **A.** The load balancer. It should always send a desk to the same copy.
> - **B.** `list_lifts`. It should take the valley as an argument.
> - **C.** The memory. The copies should share it in a database, under the name in `clientInfo`.

<details>
<summary>Check your answer</summary>

**B.** Each copy remembers the last valley that *anybody* selected there, and at first there was none. A valley is so small that it fits on the card, so you need neither a memory nor a handle. With A, two desks on one copy still overwrite each other. With C, all eight desks run the same program and send the same name, and `clientInfo` should not change what a server does.

</details>

> **Case question 2.** The new version goes live at 9:00. Its list no longer has `select_valley`. Your server has always sent a `ttlMs` of 3,600,000 with `tools/list`, and one desk's host last read the list at 8:50. How long may that host go on offering the old tools?
>
> - **A.** Until 9:00, when the old list stopped being true.
> - **B.** Until somebody restarts the host.
> - **C.** Until 9:50.

<details>
<summary>Check your answer</summary>

**C.** At 8:50 you promised an hour of freshness. Until 9:50 the model may still call `select_valley`, now an unknown tool, or `list_lifts` without a valley, which comes back with `isError: true`. Next time, shorten the `ttlMs` more than one old `ttlMs`, here an hour, before the change. And keep the old tool until the old lists have run out.

</details>

> **Case question 3.** The server can also draft a notice for guests. `start_notice` returns a handle, `add_lift` adds to the draft, and drafts expire after an hour. For an expired draft, `add_lift` answers with the JSON-RPC error `-32602`, and all the assistant says is that something went wrong. What do you change?
>
> - **A.** Return a result with `isError: true` and the text "This draft has expired. Start a new one with start_notice."
> - **B.** Keep the error, and put that same text into its `message`.
> - **C.** Let drafts live for ever, so that the case cannot come up.

<details>
<summary>Check your answer</summary>

**A.** The request was well formed, and the model can repair the situation in one step, once it can read what happened. B has the right words in the wrong place: clients *may* show a protocol error to the model, and this one evidently does not. C fills the database with forgotten drafts, and a mistyped handle would still need an answer.

</details>

<details>
<summary>Close the case</summary>

The valley becomes an argument, and `select_valley` goes. The drafts keep their handles, because a draft does not fit on a card, and they live in a database that all three copies share. An expired draft comes back as a tool execution error that says what to do.

</details>

## Common pitfalls

A last look at the traps, each of which you have now met:

1. Answering a failed tool with a JSON-RPC `error`, so that the model may never learn what to correct.
2. Remembering a client's capabilities, or anything else about it, from an earlier request.
3. Reusing an `id` while its first request is still open.
4. Reading a meaning into a handle or a `requestState`, which breaks when the server changes the format.
5. Taking `capabilities` for the list of tools, which only `tools/list` gives you.
6. Sending `-32002` for a missing resource, where this revision wants `-32602`.

## Further reading

- Specification, [*"Overview"*](https://modelcontextprotocol.io/specification/2026-07-28/basic) of the base protocol, revision 2026-07-28: the message shapes, statelessness, `resultType`, the error codes, and the `_meta` keys.
- Specification, [*"Discovery"*](https://modelcontextprotocol.io/specification/2026-07-28/server/discover) and [*"Versioning and Compatibility"*](https://modelcontextprotocol.io/specification/2026-07-28/basic/versioning), revision 2026-07-28: `server/discover`, `-32022`, and the three eras of Section 3.
- Specification, [*"Tools"*](https://modelcontextprotocol.io/specification/2026-07-28/server/tools), revision 2026-07-28: the two kinds of failure, and the basket of Section 7 with its four considerations.
- SEP-2575, [*"Make MCP Stateless"*](https://modelcontextprotocol.io/seps/2575-stateless-mcp), and SEP-2567, [*"Sessionless MCP via Explicit State Handles"*](https://modelcontextprotocol.io/seps/2567-sessionless-mcp): why the handshake and the session went, load balancers included.
- SEP-1303, [*"Input Validation Errors as Tool Execution Errors"*](https://modelcontextprotocol.io/seps/1303-input-validation-errors-as-tool-execution-errors): why a wrong argument is reported in the result.
- [*"JSON-RPC 2.0 Specification"*](https://www.jsonrpc.org/specification): the standard under MCP.
- [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk), release 2.3.0: it runs the server behind every output in this post.

## What to read next

- **[Post 04 - Transports: stdio and Streamable HTTP](mcp-004):** how the same messages physically travel, with every header that this post only touched.
- **[Post 08 - Elicitation and MRTR: asking the user mid-call](mcp-008):** what happens after `"input_required"`, and how a server asks a question when it cannot call anybody.
