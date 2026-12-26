# 21 - Deploying to production: containers, scaling, and observability

> **TL;DR.** A server of the Model Context Protocol (MCP) that runs on your laptop has one process, one user and one version. In production it has several copies, strangers for users, and updates in the middle of the day. Revision 2026-07-28 made that much easier, because the protocol no longer remembers anything between two requests. In this post we put the server from [post 05](mcp-005) into a container, run copies of it behind a load balancer, and look for everything that still remembers.

![A deployment in four columns: three hosts with one client each; an ingress that ends Transport Layer Security, checks the Origin header and limits by the Mcp-Method and Mcp-Name headers, above a round-robin balancer; three replicas of one image; and a stateful backend beside a place for logs and spans. Below the balancer, a dashed box with a session store, sticky routing and Mcp-Session-Id is struck through.](diagrams/01-deployment-topology.svg)

*The struck-through box is the good news. One shared thing is still missing from this picture, and Section 3 finds it.*

<details>
<summary>In a hurry? The whole post in one minute</summary>

Reading the full post? Leave this closed, because it gives away the answers.

- **No sticky sessions.** Each request of this revision brings its version and capabilities with it, so any copy of the server can answer it.
- **One shared key.** All copies need the key that seals `requestState`. Otherwise a user's answer that reaches another copy fails with `-32602`.
- **What you remember yourself is still yours.** Variables, process numbers, used approvals, open streams and the sessions of older clients all belong to one copy.
- **A container binds `0.0.0.0`, and that switches two checks off.** The SDK then looks at neither `Host` nor `Origin`. Name the allowed values yourself.
- **A health check can pass while nobody gets an answer.** Ours only opens a connection.
- **`cacheScope: "public"` means that anybody may get this answer.** The SDK does not check whether that is true.
- **Traces travel in `_meta`, not in HTTP headers.** A test in memory does not show that they arrive.

**Have ten minutes?** Read [Section 3](#3-behind-a-load-balancer-with-nothing-to-pin), [Section 4](#4-two-edge-cases-measured-while-writing-this) and [Section 6](#6-caching-list-results).

</details>

> **Before you start.**
>
> **Prerequisites:** [Post 05 - Your first MCP server](mcp-005), [Post 04 - Transports: stdio and Streamable HTTP](mcp-004).
>
> **Safe to skip?** You can skip this post if you can put a Python web service into a container as a non-root user, say which key the copies of an MCP server share, follow a trace across processes, and choose a cache scope that leaks nothing.
>
> **After reading, you will be able to:**
>
> - Containerise an MCP server with a pinned base image and a non-root user.
> - Explain to an infrastructure team why no sticky sessions are needed, what replaced them, and the one key every replica must share.
> - Propagate an OpenTelemetry trace across the host, the server, and its backend through `_meta`.
> - Set `ttlMs` and `cacheScope` on list results without leaking one user's catalogue to another.
> - Reproduce the trailing-slash redirect and the `Origin` check that a `0.0.0.0` bind switches off, and close both.

---

## 1. The question: what is left of deployment once sessions are gone?

For years, a baker has sold bread through the kitchen window. There is one baker and one window, and all orders are in the baker's head: a rye loaf is put aside for the neighbour, and the school has not paid yet.

Now there is a real shop with three counters. On the first morning the neighbour goes to the left one, and nobody there has heard of a rye loaf.

The baker could tell all customers to come back to "their" counter for ever. That is a **sticky session**: a load balancer sends each client to the same copy of the server every time. SEP-2575, a Specification Enhancement Proposal, calls such solutions "complex and fragile".

Or the order goes onto a slip that the customer carries. That is revision 2026-07-28, and [post 04](mcp-004) showed how: no session header, no handshake, and no half-finished call that waits for the user. So a **round-robin** balancer, which hands out requests in turn, is enough.

Is that all? Let's follow one request, a call of `get_system_info`. These stations touch it, in the order of this post:

| Station | What it does | Section |
|---|---|---|
| Container | Runs the process that answers | 2 |
| Balancer | Picks a copy | 3 |
| Ingress, the entrance from the internet | Ends the encryption, checks the sender | 4 |
| Health check | Decides whether a copy may stay | 5 |
| Cache | Answers in our place | 6 |
| Traces and logs | Record what happened | 7, 8 |
| Limits and the bill | How often, and at what price | 9, 10 |

Most of this is ordinary web work. We stay where MCP, or its software development kit (SDK) for Python, adds a twist.

## 2. Containerising, configuration, and secrets

A **container image** is a package with your program and all that it needs, and a container is a running copy of it. Ours takes two new files, a `Dockerfile` and a [`compose.yaml`](codebox). The project of [post 05](mcp-005) is used as it is.

The build has two stages. The first has `uv`, a package tool for Python, and installs what the lockfile lists. The second gets only the finished virtual environment. Here it is without comments and blank lines:

```dockerfile
FROM python:3.12-slim-bookworm AS build
COPY --from=ghcr.io/astral-sh/uv:0.11.7 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project --no-editable
COPY README.md ./
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable
FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"
RUN useradd --system --no-create-home --shell /usr/sbin/nologin --uid 10001 mcp
WORKDIR /app
COPY --from=build --chown=mcp:mcp /app/.venv /app/.venv
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import socket; socket.create_connection(('127.0.0.1', 8000), 2).close()"]
CMD ["python", "-m", "system_info", "--http", "--host", "0.0.0.0", "--port", "8000"]
```

Five decisions prevent trouble later:

| Line | What it prevents |
|---|---|
| `python:3.12-slim-bookworm`, not `3.12-slim` | A jump to the next Debian release under the same name |
| `uv:0.11.7`, not `latest` | A newer `uv` that behaves differently (0.14.0 was current in December 2026) |
| `USER 10001`, not `USER mcp` | A refused start. An orchestrator, the program that runs your containers, may forbid root, and a name does not tell it who that is |
| `PYTHONUNBUFFERED=1` | Lost output when the process is killed |
| `/app` in both stages | Broken scripts. A virtual environment records its own absolute path |

Take the fourth. In a container, standard output is a pipe, and Python then collects text before it writes. [`buffering.py`](codebox) starts a program that prints one line, logs one line, and dies at once:

```text
== PYTHONUNBUFFERED unset (exit code 1) ==
stdout pipe: (nothing)
stderr pipe: stdout line_buffering=False write_through=False; stderr line_buffering=True
stderr pipe: INFO logging to stderr, just before the crash

== PYTHONUNBUFFERED=1 (exit code 1) ==
stdout pipe: print() to stdout, just before the crash
stderr pipe: stdout line_buffering=False write_through=True; stderr line_buffering=False
stderr pipe: INFO logging to stderr, just before the crash
```

Standard error never waits longer than one line, so the log line arrives either way. The `print()` dies with the process unless the variable is set.

> **Find the mistake.** A colleague writes: "Our Dockerfile names its two images exactly, `python:3.12-slim-bookworm` and `uv:0.11.7`. So a build in March starts from the same two images as today." What is wrong with that?

<details>
<summary>Show the mistake</summary>

**A tag is a label that its owner may move.** The tag of `python` moves on purpose, to bring in repairs, and was last pushed on 19 December 2026. Only a **digest**, a fingerprint of the content, names one exact image. The images are not all that can change: our package is built with `hatchling`, which has no fixed version and is not in the lockfile.

</details>

You can put a digest after `FROM`. Run `docker pull` first, and `docker image inspect python:3.12-slim-bookworm --format '{{index .RepoDigests 0}}'` prints it. Security repairs then wait until somebody renews it.

The compose file adds limits that a plain `docker run` lacks: a read-only file system, no special Linux rights (capabilities) and no way to gain any, 256 megabytes of memory, and at most 128 processes.

### Settings in the environment, secrets in a file

Read the settings once, at startup, and stop with a clear message if one is missing. Environment variables suit that well, except for secrets: `docker inspect` prints them, and child processes inherit them. So the variable holds a path, and the secret lies in a mounted file. Section 3 shows what ours is for.

> **Watch out.** For a secret from a file, Compose's settings `uid`, `gid` and `mode` "are silently ignored", says its [reference](https://docs.docker.com/reference/compose-file/container-spec/#secrets). So on Linux, a key file that only you may read stays closed to user 10001. The server stops at startup, and `restart: unless-stopped` starts it again and again. The remedy: make user 10001 the owner of the file, with mode 400.

## 3. Behind a load balancer, with nothing to pin

One flag gives you three copies, called **replicas**:

```bash lesson
docker compose up --build --scale system-info=3
```

The file has ports for three and no more. The balancer is up to you. [`round_robin.py`](codebox) plays it without a container: it starts the server twice and sends requests to each in turn. Ours is the third:

```text
server/discover                    -> A  HTTP 200  complete, revisions ['2026-07-28']
tools/list                         -> B  HTTP 200  complete, 4 tools
tools/call get_system_info         -> A  HTTP 200  complete, fields ['cpu_percent', 'memory_percent', 'memory_used_gb']
tools/call find_process            -> B  HTTP 200  complete, fields ['query', 'total_matches', 'returned']
```

No replica needs to know what the other did. Now `terminate_process`, the tool from [post 08](mcp-008) that asks the user first. The user declines:

```text
tools/call terminate_process       -> A  HTTP 200  input_required, asks ['system_info.interactive:_confirm_terminate'], requestState v1....
tools/call terminate_process       -> B  HTTP 400  error -32602 'Invalid or expired requestState'
tools/call terminate_process       -> A  HTTP 200  complete: 'Not terminated. The user declined to confirm ending process <pid>.'
```

### The one thing to share

You know this failure from post 08. The slip is sealed, and by default each process makes its own key at startup. B cannot open what A has closed, and neither can A after a restart.

So all replicas get the same key. Ours read it at startup from the file named in `SYSTEM_INFO_REQUEST_STATE_KEY_FILE` ([`request_state.py`](codebox)), and one line in [`app.py`](codebox) passes it on:

```python
mcp = MCPServer("system-info", version="0.2.0", request_state_security=request_state_security())
```

With one file for both, the same retry succeeds on B:

```text
tools/call terminate_process       -> B  HTTP 200  complete: 'Not terminated. The user declined to confirm ending process <pid>.'
```

If the file is missing, empty, or shorter than 32 bytes, the server refuses to start. But 32 times the letter `a` is accepted, so generate the key with `secrets.token_hex(32)`. And if the *variable* is missing, there is no warning: each replica quietly makes its own key.

> **Predict first.** You want to replace the key without spoiling questions that are still open on somebody's screen. The SDK takes a list of keys: the first one seals, and each of them opens. You restart the replicas one by one with `[new, old]`. A is done, and B still has `[old]`. What goes wrong?
>
> - **A.** Nothing, because both replicas know the old key.
> - **B.** If A asks the question, B cannot open the state.
> - **C.** If B asks the question, A cannot open the state.

<details>
<summary>Check your prediction</summary>

**B.** A already seals with the new key, and B has never heard of it. C works, because A still has the old key in its list.

</details>

So first everybody learns the new key, and only then does anybody use it. The SDK describes three steps, each finished on all replicas before the next:

1. `[old, new]`: all can open both, and still seal with the old key.
2. `[new, old]`: all seal with the new key.
3. `[new]`: once the last old state has expired, ten minutes later by default.

Our server reads a single key, so it cannot do this. After a restart with a new file, it refused the open question.

### What still belongs to one replica

"No sticky sessions" is a promise of the protocol. Four things lie outside it:

| What | Why it goes wrong | What helps |
|---|---|---|
| **Your own memory**: a variable, a local file, a process number | Each replica has its own | A shared store, or a value in the arguments |
| **A used approval** | The seal does not record use. With a shared key, two replicas both ran the same approved call | A record in a database, checked and written in one step (post 08) |
| **An open stream** | It ends with its replica, and cannot be resumed | A new request, with a new id |
| **Clients of older revisions** | This SDK still opens a session for them, in one replica | `stateless_http=True` |

The last row surprised us. When we sent an old `initialize` to one replica and the next request to another, we got `404` and "Session not found". With `stateless_http=True` both answered. Our server does not set it, and it has a price: a tool can then no longer ask an older client for a confirmation. Such a call ended with `-32600`.

> **Watch out.** Our example breaks the first row itself. A process number from replica A means another process in B's container. If both processes have the same name, the approval can end the wrong one. Such a server belongs beside its machine, and here it is only for practice.

The third row reaches into your tools. After a broken stream, clients **MUST** send the request again as a new one, so the same action may arrive twice. A tool that charges a card should take a key from the caller, and charge only once for each key.

### Taking a replica away

In an update, replicas stop one at a time. Docker sends a signal, waits ten seconds by default, and then kills the process. On the signal, our server takes no new connections and lets the open responses finish.

> **Predict first.** One client has a `subscriptions/listen` stream open on this replica, to hear about changed tools. Nothing else is running. You stop the container. When does it end?
>
> - **A.** At once, because no tool is at work.
> - **B.** As soon as the next change has been reported.
> - **C.** After ten seconds, when Docker kills it.

<details>
<summary>Check your prediction</summary>

**C.** To the server, the stream is one more response that has to finish, and this one has no end of its own. In our test the server was still waiting after 14 seconds. A running tool call, however, was finished properly before the process ended.

</details>

We tested this on Windows with Ctrl+Break, which the web server uvicorn handles like Docker's signal. A server that ends such a stream **MUST** send `notifications/cancelled` for it, and **SHOULD** send a final result. Ours never got that far. Set Compose's `stop_grace_period` a little above your longest ordinary call, and expect clients to open their streams again.

While a stream runs, the proxy must not hold its events back. The SDK asks for that with the header `x-accel-buffering: no` (post 04). On a quiet stream it sends a comment every 15 seconds, so the proxy's idle timeout must be longer.

## 4. Two edge cases measured while writing this

Before the balancer, our request passed the **ingress**, the entrance from the internet. There the encryption, Transport Layer Security (TLS), usually ends, and plain HTTP goes on to the server. [`edge_cases.py`](codebox) shows two things that go wrong here.

### The trailing slash

The endpoint is `/mcp`. Somebody copies it as `/mcp/`:

```text
POST /mcp                                            200 OK                     (JSON-RPC result)
POST /mcp/                                           307 Temporary Redirect
                                                     location: http://127.0.0.1:8000/mcp
POST /mcp/, following redirects                      307 -> 200, 2 requests
POST /mcp/, X-Forwarded-Proto: https                 307 location: http://mcp.example.com/mcp
```

A client that follows the redirect sends every call twice, and one that does not follow it fails. In the last line the address begins with `http`, although the client came with `https`: behind the ingress the server sees plain HTTP.

The header `X-Forwarded-Proto` is meant to tell it. Nothing in the script reads it. In a real deployment uvicorn does, but by default only from a proxy at `127.0.0.1` or `::1` (version 0.54.0). Name any other in `FORWARDED_ALLOW_IPS`, and avoid `*`, which believes everybody.

The SDK's own client refuses to go from encrypted to plain (its error goes on with two lines of advice):

```text
SDK Client(http://127.0.0.1:8000/mcp/)               connected, 4 tools
SDK Client(https://mcp.example.com/mcp/)             MCPError:
    Redirect to http://mcp.example.com/mcp not followed: it would downgrade this HTTPS endpoint to plain HTTP.
```

So publish the address without the slash, and let the ingress rewrite `/mcp/` to `/mcp`.

### The two checks that disappear

Post 04 explained **DNS rebinding**: a web page makes a name lead to `127.0.0.1`, and so talks to a server on the visitor's own machine. Servers "**MUST** validate the `Origin` header on all incoming connections to prevent DNS rebinding attacks". The SDK checks `Host` and `Origin` for you if you bind to `127.0.0.1`, `localhost` or `::1`.

A container has to bind `0.0.0.0`, or nobody outside it could connect. Here is the same foreign request with both addresses:

```text
streamable_http_app(host='127.0.0.1')                403 Forbidden              Invalid Origin header
streamable_http_app(host='0.0.0.0')                  200 OK                     (JSON-RPC result)
  and Host: attacker.example as well                 200 OK                     (JSON-RPC result)
```

Both checks are gone, without a warning. Our image starts exactly like this.

> **Watch out.** Our compose file publishes the ports only on `127.0.0.1`. From Docker 28.0.0 on, that keeps other machines out, but it is only half of the protection. DNS rebinding comes from a browser on this machine, and it aims at exactly such a port.

You can check at the ingress, or name the allowed values in the server (`TransportSecuritySettings` comes from `mcp.server.transport_security`):

```python
HARDENED = TransportSecuritySettings(
    enable_dns_rebinding_protection=True,
    allowed_hosts=["mcp.example.com"],
    allowed_origins=["https://mcp.example.com"],
)
```

They go into `mcp.run("streamable-http", host="0.0.0.0", port=8000, transport_security=HARDENED)`. The effect:

```text
Host mcp.example.com, Origin https://mcp.example.com 200 OK                     (JSON-RPC result)
Host mcp.example.com, no Origin                      200 OK                     (JSON-RPC result)
Host mcp.example.com, Origin https://evil.example    403 Forbidden              Invalid Origin header
Host 10.0.0.7:8000, as a balancer might forward it   421 Misdirected Request    Invalid Host header
```

The second line passes, because programs other than browsers usually send no `Origin`. So this is no login, and a server on the internet needs one as well ([post 20](mcp-020)). The last line is the mistake to expect: the list must hold what your balancer really forwards. With a port, as in `mcp.example.com:443`, the name was refused too. For that, add `mcp.example.com:*`.

## 5. Health and readiness

Who notices when a replica is broken? The protocol defines no health check, so this is up to you. Two questions are easily mixed up:

- **Liveness:** should this process be restarted? The check touches nothing outside the process.
- **Readiness:** should it get requests now? The check includes what the server cannot work without, such as its database.

Suppose the database is away for a minute. A liveness check that asks it would restart every replica, and heal nothing.

Our image has the simplest liveness check: it opens a connection to port 8000 and closes it.

> **Predict first.** A tool contains a bug and blocks the whole server for eight seconds. No request is answered in that time. The health check comes by in the middle. What does it report?
>
> - **A.** Healthy, because the connection opens.
> - **B.** Unhealthy, because the server does not react.
> - **C.** Nothing, because it waits until the server is free.

<details>
<summary>Check your prediction</summary>

**A.** The operating system accepts the connection, even while the program is busy. We tried it: the check passed at once, and a `tools/list` in the same moment got no answer within two seconds.

</details>

So this check knows that something listens on the port, and no more. A route that the server itself must answer says more. [`health_route.py`](codebox) adds one to the protected server of post 20:

```python
@mcp.custom_route("/healthz", methods=["GET"])
async def healthz(request: Request) -> Response:
    return JSONResponse({"status": "ok"})
```

```text
POST /mcp     no Authorization header    401  Bearer error="invalid_token"
GET /healthz  no Authorization header    200  {"status":"ok"}
```

Such routes "will not require authorization", says the SDK. The checks of `Host` and `Origin` from Section 4 do not cover them either, as we found. So say "ok" there and nothing more: no version, no database name, no configuration.

And what follows from a failed check? Docker's `restart` setting reacts when a container *ends*, and being marked "unhealthy" does not end it. Kubernetes does restart on a failed liveness check. But it ignores the `HEALTHCHECK` of a Dockerfile, so you describe the check in its own configuration.

> **Tip.** If you probe by hand with a bare `tools/list`, you get HTTP `400`, and the server is fine. Without the header `MCP-Protocol-Version`, the error is `-32600`, "Missing session ID". With the header it is `-32602`, until you add `params._meta` with the keys `io.modelcontextprotocol/protocolVersion` and `io.modelcontextprotocol/clientCapabilities`.

## 6. Caching list results

The cheapest request never arrives. In this revision (SEP-2549) an answer says how long it may be reused, and by whom:

```typescript
export interface CacheableResult extends Result {
  ttlMs: number;                        // REQUIRED, minimum 0
  cacheScope: "public" | "private";     // REQUIRED
}
```

The [Caching page](https://modelcontextprotocol.io/specification/2026-07-28/server/utilities/caching) says that servers **MUST** send both with complete results of six methods: `server/discover`, `tools/list`, `prompts/list`, `resources/list`, `resources/templates/list` and `resources/read`. `tools/call`, `prompts/get` and `completion/complete` have neither.

**`ttlMs`** is the time to live in milliseconds. The client **SHOULD** treat the answer as fresh for that long. Zero means stale at once, and a change notification ends the freshness early.

**`cacheScope`** says who may get the stored answer. If it is `"public"`, a cache **MAY** give it to any user. If it is `"private"`, caches **MUST NOT** be shared across authorisation contexts, so another access token needs another cache.

[`list_caching.py`](codebox) shows what our server sends without any setting:

```text
server/discover              ttlMs=0         cacheScope=private
tools/list                   ttlMs=0         cacheScope=private
tools/call get_system_info   ttlMs=(absent)  cacheScope=(absent)
```

That is safe and saves nothing. You can set better values for each method:

```python
catalog = MCPServer("catalog", cache_hints={"tools/list": CacheHint(ttl_ms=300_000, scope="public")})
```

This is right for `catalog`, because every caller gets the same list. If the list depends on who is asking, it is `"private"`. A cache finds an answer by its method and parameters, and the caller is not among them. So under `"public"` the next user gets the list of the one before.

> **Watch out.** Nothing warns you about a wrong scope, and a login does not help: "Servers MUST be aware that responses with a `"public"` `cacheScope` may be shared between callers even if the Result is coming from an authenticated endpoint." The scope is no access control either. Servers "MUST NOT rely on `cacheScope` alone to prevent unauthorized access to primitives".

Two rules remain. The result of a retry with a user's answer **MUST NOT** be cached. And `ttlMs` is no rhythm for polling: a client that polls anyway **MUST** add some randomness and back off. As a rule of thumb, choose the longest time for which an old list would do no harm.

## 7. Tracing: three unprefixed keys in `_meta`

A user says: "It was slow just now." Was it the host, our server, or the database behind it? A **trace** helps to answer that. It records one job across several programs, as a tree of **spans**, one for each piece of work. OpenTelemetry is an open standard for collecting them.

![Four nested bars, for host, client, MCP server and backend, all with the same 32-character trace identifier and each with its own span identifier. Beside them, the _meta block of the request with traceparent, tracestate and baggage under the two required protocol keys. Below, the traceparent value split into its four parts.](diagrams/02-trace-across-hops.svg)

*One trace identifier, four spans. What connects them travels inside the message.*

Each program has to tell the next one which trace it belongs to. On the web, HTTP headers do that. On stdio there are none, so MCP puts the same values into `_meta` (SEP-414):

| Key | What it holds | Format |
|---|---|---|
| `traceparent` | The trace, and the span that is calling | [W3C Trace Context](https://www.w3.org/TR/trace-context/) |
| `tracestate` | Extra data for tracing products | the same |
| `baggage` | Your own names and values | [W3C Baggage](https://www.w3.org/TR/baggage/) |

W3C is the World Wide Web Consortium. Most reserved keys in `_meta` start with `io.modelcontextprotocol/`, and these do not: "This exception exists to maintain compatibility with existing implementations and OpenTelemetry semantic conventions for MCP."

> **Good to know.** A gateway that looks for `traceparent` among the HTTP headers finds nothing there, because the client of the Python SDK writes it only into the body. Unless the gateway opens the body, its own span is missing from the trace.

### Following our request

`traceparent` has four parts: a version, the trace identifier with 32 characters, the identifier of the calling span with 16, and flags. The first identifier stays the same all the way, and the second changes at each hop.

In `mcp==2.3.0`, the client writes the keys, and the server opens a span under the one named there. [`trace_meta.py`](codebox) records one call, with a stand-in for a database query:

```text
  server received tools/call, trace keys in _meta: {'traceparent': '00-eeca8c285efcea76039d74ed00d0722d-25199d6011bb55f8-01', 'baggage': 'tenant=acme'}
    INTERNAL host turn                             trace eeca8c285efcea76039d74ed00d0722d  span 6d9deeee95da5109  parent (none: a root)
    CLIENT   MCP send tools/call get_system_info   trace eeca8c285efcea76039d74ed00d0722d  span 25199d6011bb55f8  parent 6d9deeee95da5109
    SERVER   tools/call get_system_info            trace eeca8c285efcea76039d74ed00d0722d  span c056855fcb33444b  parent 25199d6011bb55f8
    CLIENT   backend query (stand-in)              trace eeca8c285efcea76039d74ed00d0722d  span ebe718df3b74e9fb  parent c056855fcb33444b
```

Follow `25199d6011bb55f8`. It is the client's span, it travels in `traceparent`, and the server's span names it as its parent. The keys are optional. A request without them succeeds, and starts a trace of its own. (Two later spans are left out here.)

> **Watch out.** Our image exports no spans. It contains the OpenTelemetry interface, but no provider, which records spans, and no exporter, which sends them away. The script brings a tiny provider of its own.

Test this over a real transport. With the in-memory `Client(mcp)`, the spans are nested just as nicely, and yet the server prints `trace keys in _meta: none`. Both sides share one process there.

And put nothing into `baggage` that you would not put in a log, because it is made to be passed on to the services behind you.

## 8. Logging to standard error

MCP has its own way to send log messages to the client, and it is deprecated in this revision (SEP-2577). The [registry of deprecated features](https://modelcontextprotocol.io/specification/2026-07-28/deprecated) names the way forward: "Log to `stderr` for stdio transports; use OpenTelemetry for observability."

In older code you will still meet `notifications/message`. A server **MUST NOT** send it unless the request asked for it with `io.modelcontextprotocol/logLevel` in its `_meta`.

So the server writes to standard error, and the platform collects the lines. Ours has done so since post 05, with `logging.basicConfig(stream=sys.stderr, ...)` in [`app.py`](codebox). On stdio this is essential, because standard output belongs to the protocol ([post 04](mcp-004)). On HTTP, uvicorn writes its list of requests to standard output, so collect both streams.

> **Tip.** Put the trace identifier, the method and the name of the tool into each log line. "`tools/call` of `run_query` failed" says more than "a request failed". Leave out arguments and results, because they may hold private data.

## 9. Rate limiting and abuse

A model can send ten calls in one turn, and repeat a failing one many times. So a public server needs limits, and the gateway in front is a good place for them. Each request has the header `Mcp-Method` (SEP-2243), and `tools/call`, `resources/read` and `prompts/get` also have `Mcp-Name`:

```http
POST /mcp HTTP/1.1
Content-Type: application/json
MCP-Protocol-Version: 2026-07-28
Mcp-Method: tools/call
Mcp-Name: get_weather
```

So an expensive tool can have a small budget and `tools/list` a large one, and the gateway need not parse the body. If a caller lies in the header, the server **MUST** refuse with `400` and error `-32020` (post 04). Older revisions have no such rule. A gateway that relies on these headers **SHOULD** therefore refuse requests without a recent `MCP-Protocol-Version`.

> **Predict first.** You have no gateway, so each replica counts in memory, and allows a client 60 calls a minute. Three replicas run behind round robin. How many calls a minute can one client make?
>
> - **A.** 20
> - **B.** 60
> - **C.** 180

<details>
<summary>Check your prediction</summary>

**C.** Each replica sees a third of the calls and counts only those. Count at the gateway, or in a shared store.

</details>

The SDK has one limit of its own: a body over 4 mebibytes (MiB). [`edge_cases.py`](codebox) sends 5 and gets `413 Content Too Large`.

A gateway says no with an HTTP status. If a *tool* reaches a limit, let it raise `ToolError`. The model then reads a result with `isError: true` and can react.

## 10. Where the cost actually goes

![Four cards of equal width along the path of one request. Each names what drives a cost, and what you can do about it: tool descriptions and tool results at the host, both counted as model tokens, the server's own compute in the middle, and backend and network traffic at the far end. A banner says that the equal widths claim no proportions.](diagrams/03-where-cost-goes.svg)

*Not to scale. We have not measured the four against each other.*

The bill for your server is for computing. Look elsewhere first.

**Descriptions count often.** Many hosts send the model the whole list of tools on every turn, so three hundred words on an unused tool are paid for again and again. The precise descriptions of [post 06](mcp-006) also save money.

**Results count at their full length,** and again on each turn while they stay in the conversation. [Post 17](mcp-017) returns only the article from a web page. A resource link, which the host may follow or not, is an alternative.

**Order matters.** A model provider can reuse text that it has just seen, if it is the same byte for byte. Servers **SHOULD** therefore return their tools in a fixed order. `ttlMs` helps elsewhere: it saves requests to your server, and no tokens.

## 11. Make it run: the container and the scripts behind this post

The scripts need no Docker. For the container you need Docker and the repository. **We did not build the image or start a container for this post.** The outputs come from the same server without one, and the statements about Docker from its documentation. From the root of the repository:

```bash lesson
docker build -f posts/21-deploying/snippets/project/deploy/Dockerfile -t mcp-system-info:0.2.0 posts/05-first-server/snippets/project/first-server
docker run --rm -p 127.0.0.1:8000:8000 mcp-system-info:0.2.0
```

For Compose, first write `request_state.key` as the comment at the top of [`compose.yaml`](codebox) shows.

> **Good to know.** The key cannot get into the image, because it lies outside the **build context**, the directory that a build may read. In your own project it may lie beside the Dockerfile. Then name it in a `.dockerignore`, or `COPY . .` takes it along.

## Case file: the marathon with somebody else's time

This marathon is invented. Its server `race-results` offers two things. The resource `results://my-time` shows runners their own time, chosen by their access token. The tool `set_time` corrects a wrong time, after an official has confirmed it through `Resolve`.

In spring, one copy passed every test. For race day the organisers run three replicas with one shared key, behind a round-robin balancer and a gateway that caches. You are on call.

> **Case question 1.** At 9:00 the commentators' app begins to fail. About two of three requests end with `404` and "Session not found". The other clients and the corrections work. What do you conclude?
>
> - **A.** The replicas do not have the same key.
> - **B.** The app speaks an older revision, and its session lives in one replica.
> - **C.** Two of the three replicas are overloaded and drop requests.

<details>
<summary>Check your answer</summary>

**B.** The SDK opens a session for older clients, and round robin takes two of three requests to replicas that do not know it. With a wrong key, only confirmations would fail, with `-32602`. An overload would hit everybody. For today, send that app to a single replica. Later, update it, or set `stateless_http=True`. The app only reads, so it loses nothing, but an official with an old client could no longer confirm.

</details>

> **Case question 2.** At 11:20 a runner opens `results://my-time` and sees a stranger's time. The server checks every token correctly. The result carries `ttlMs: 60000` and `cacheScope: "public"`. What do you change?
>
> - **A.** Set `ttlMs` to 0, so that nothing stays in the cache.
> - **B.** Put the runner's token into the address, so that each address is different.
> - **C.** Set `cacheScope` to `"private"`.

<details>
<summary>Check your answer</summary>

**C.** The address is the same for all runners, so the gateway found a stored answer and never asked the server. A still says that anybody may have it. B puts a secret where logs keep it. And until the last old replica is gone, `"public"` keeps coming. So switch the gateway's cache off at once, empty it, and leave it off until then.

</details>

> **Case question 3.** The repair is ready at 11:30, and the gateway's cache has been off since 11:20. Several officials have a confirmation open on their screens. The team's script writes a new `request_state.key` on every deployment, "for safety". How do you install the new version?
>
> - **A.** Keep the key file, and restart one replica after another.
> - **B.** Take the new key file, and restart one replica after another.
> - **C.** Take the new key file, and restart all three together.

<details>
<summary>Check your answer</summary>

**A.** Every replica, old or new, can then open every question, and two of them serve while the third restarts. With B, two keys are in use for a while, and answers fail when they meet the wrong one. With C, all open questions are refused, and nobody serves the runners in between.

</details>

<details>
<summary>Close the case</summary>

The tests had one replica, one user and one kind of client, so none of this could show. The new version goes out with the old key. When the last old replica is gone, the cache comes back. The runners whose times were seen by others are told. Next year's test needs two replicas, two runners, and one old client.

</details>

## Common pitfalls

A last look at the traps, each of which you have now met:

1. Publishing the endpoint with a slash at the end, which costs a second request or breaks the client.
2. Binding `0.0.0.0` and believing that `Host` and `Origin` are still checked.
3. Adding replicas without a shared key, or with a counter, a session or a process number in the memory of one of them.
4. Marking an answer `"public"` that is different for each caller.
5. Trusting a health check that only knocks, or telling secrets on a route without a login.
6. Testing the trace in memory, where nothing has to cross the wire.

## Further reading

- Specification, revision 2026-07-28: [*"Transports: Streamable HTTP"*](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http) (headers, `Origin`, older clients), [*"Caching"*](https://modelcontextprotocol.io/specification/2026-07-28/server/utilities/caching), [*"Base protocol"*](https://modelcontextprotocol.io/specification/2026-07-28/basic) (`_meta` and error codes), [*"Subscriptions"*](https://modelcontextprotocol.io/specification/2026-07-28/basic/patterns/subscriptions) and [*"Cancellation"*](https://modelcontextprotocol.io/specification/2026-07-28/basic/patterns/cancellation) (how a stream ends), and the [*"Changelog"*](https://modelcontextprotocol.io/specification/2026-07-28/changelog).
- Model Context Protocol, [*"The 2026-07-28 MCP Specification Release Candidate"*](https://blog.modelcontextprotocol.io/posts/2026-07-28-release-candidate/) (2026): the announcement, with the promise of a plain round-robin balancer.
- The proposals: SEP-2567, SEP-2575 and SEP-2322 (the three removals), SEP-2243 (headers), SEP-2549 (caching), SEP-414 (trace context), and SEP-2577 (logging).
- W3C, [*Trace Context*](https://www.w3.org/TR/trace-context/) and [*Baggage*](https://www.w3.org/TR/baggage/), and the [OpenTelemetry documentation for Python](https://opentelemetry.io/docs/languages/python/), for a provider and an exporter.
- Docker, the [reference for Compose secrets](https://docs.docker.com/reference/compose-file/container-spec/#secrets), and Astral, [*"Using uv in Docker"*](https://docs.astral.sh/uv/guides/integration/docker/), both read in December 2026.
- Kubernetes, [*"Liveness, Readiness, and Startup Probes"*](https://kubernetes.io/docs/concepts/configuration/liveness-readiness-startup-probes/): the two questions of Section 5.
- [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk), release 2.3.0.

## What to read next

- **[Post 22 - Publishing: the registry, server.json, and MCPB bundles](mcp-022):** the server runs somewhere, and now strangers should be able to find and install it.
- **[Post 08 - Elicitation and MRTR: asking the user mid-call](mcp-008):** what is inside the sealed `requestState`, and why a seal does not make an approval count once.
