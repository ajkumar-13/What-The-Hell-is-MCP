# 21 - Deploying to production: containers, scaling, and observability

> **TL;DR.** Revision 2026-07-28 removed sessions from the Model Context Protocol (MCP), which turned deploying a server into an ordinary web-service problem: build a container, run several copies, put a round-robin load balancer in front, and configure no affinity. The interesting work moves to the parts nobody writes about: the one secret every replica must share, two edge cases that a container bind and a trailing slash create, tracing, caching, and cost. This post ships a Dockerfile and a compose file for the server built in [post 05](../05-first-server/index.md), and every response, header and span it quotes is printed by a script in `snippets/` against `mcp==2.3.0`.
>
> **Prerequisites:** [Post 05](../05-first-server/index.md), [Post 04](../04-transports/index.md).
> **Safe to skip?** Skip it if the reader can already containerize a Python web service as a non-root user, say why a stateless server needs no sticky sessions and which key its replicas still share, follow a World Wide Web Consortium (W3C) trace context across processes, and pick a cache scope that cannot leak one caller's data to another.
>
> **After reading, you will be able to:**
>
> - Containerize an MCP server with a pinned base image and a non-root user.
> - Explain to an infrastructure team why no sticky sessions are needed, what replaced them, and the one key every replica must share.
> - Propagate an OpenTelemetry trace across the host, the server, and its backend through `_meta`.
> - Set `ttlMs` and `cacheScope` on list results without leaking one user's catalog to another.
> - Reproduce the trailing-slash redirect and the `Origin` check that a `0.0.0.0` bind switches off, and close both.

![A deployment topology in four columns: three hosts each holding one client; an ingress that terminates Transport Layer Security, validates the Origin header and rate limits on the Mcp-Method and Mcp-Name headers, above a round-robin balancer; three identical replicas of one image; and a stateful backend beside an observability sink. Below the balancer, a dashed box for a session store, sticky routing and Mcp-Session-Id is struck through.](diagrams/01-deployment-topology.svg)

*The struck-through box is the change: the session store that used to make this hard is gone.*

---

## 1. The question: what is left of deployment once sessions are gone?

Under the old model a remote MCP server was a nuisance to operate. A client opened a connection with an `initialize` handshake, the server minted an `Mcp-Session-Id`, and every later request had to reach the process that remembered that session. The Specification Enhancement Proposal (SEP) that deleted the handshake, SEP-2575, says why plainly: "A simple stateless load balancer (e.g., L4/L7 round-robin) cannot be used" under those rules, and operators were "forced to implement complex and fragile solutions like sticky sessions."

Three removals compose into the change:

1. **No `Mcp-Session-Id`** (SEP-2567). There is no server-minted identifier for a balancer to pin on.
2. **No `initialize`** (SEP-2575). There is no earlier handshake whose outcome a later request depends on. Every request carries its own `io.modelcontextprotocol/protocolVersion` and `io.modelcontextprotocol/clientCapabilities` in `_meta`.
3. **No cross-request in-flight state** (SEP-2322). A Multi Round-Trip Request (MRTR) ends each round with a real result, and the retry re-sends everything, so the retry can land on any replica.

The release-candidate announcement puts the consequence in one sentence: "A remote MCP server that previously needed sticky sessions, a shared session store, and deep packet inspection at the gateway can now run behind a plain round-robin load balancer." Section 3 tests that sentence against two copies of the first server and finds the one thing a deployment still has to share.

A fourth piece serves the gateway. SEP-2243 mirrors the routing-relevant fields into Hypertext Transfer Protocol (HTTP) headers, so a proxy can route, log, or rate limit on `Mcp-Method` and `Mcp-Name` without parsing a JavaScript Object Notation (JSON) body, as the Streamable HTTP page's own example shows:

```http
POST /mcp HTTP/1.1
Content-Type: application/json
MCP-Protocol-Version: 2026-07-28
Mcp-Method: tools/call
Mcp-Name: get_weather
```

`Mcp-Method` mirrors `method` and is required on all requests. `Mcp-Name` mirrors `params.name` or `params.uri` and is required on `tools/call`, `resources/read` and `prompts/get`. The Streamable HTTP page calls both **REQUIRED** for compliance, and a server that processes the body **MUST** reject a request whose headers and body disagree, with `400 Bad Request` and the JSON-RPC (JSON Remote Procedure Call) error `-32020` (`HeaderMismatch`). The page gives the reason: a balancer routing on the header and a server executing on the body are two sources of truth, and a disagreement between them is a vulnerability. [Post 04](../04-transports/index.md) shows the refusal on the wire.

So what is left is an ordinary web service, and the work moves to configuration and secrets, two behaviors of the software development kit (SDK) that a container triggers, health checks, caching, tracing, logging, and cost, in that order.

## 2. Containerizing, configuration, and secrets

The container lives in [code/21-deploy/](../../code/21-deploy/) and adds two files, a `Dockerfile` and a `compose.yaml`. There is no second copy of the server: the build context is [code/05-first-server/](../../code/05-first-server/) itself. That is the claim the post makes: a stateless server needs no deployment-shaped rewrite.

The build has two stages. Stage one owns `uv` and the toolchain and resolves from the committed lockfile; stage two receives a virtual environment and nothing else. The Dockerfile, with its comments and blank lines removed:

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

Five decisions in there are worth naming.

**The base image is pinned to a Debian release**, not to the floating `python:3.12-slim` tag. The stronger form is a digest, and it can be produced rather than invented: `docker image inspect python:3.12-slim-bookworm --format '{{index .RepoDigests 0}}'` prints it, and the result goes after `FROM`.

**`uv` is pinned too.** An unpinned `:latest` copy of the resolver undoes the reproducibility the lockfile was there to provide.

**The user has a fixed numeric id.** `USER 10001` rather than `USER mcp`, so an orchestrator enforcing a run-as-non-root policy can check the id without resolving a name through `/etc/passwd` inside the image.

**`PYTHONUNBUFFERED=1` is about standard output.** In a container both streams are pipes, and Python buffers a piped standard output in blocks. `snippets/buffering.py` starts a child that prints one line, logs one line, and dies without flushing, as a killed process does:

```text
== PYTHONUNBUFFERED unset (exit code 1) ==
stdout pipe: (nothing)
stderr pipe: stdout line_buffering=False write_through=False; stderr line_buffering=True
stderr pipe: INFO logging to stderr, just before the crash

== PYTHONUNBUFFERED=1 (exit code 1) ==
stdout pipe: print() to stdout, just before the crash
stderr pipe: INFO logging to stderr, just before the crash
```

Standard error is line-buffered on Python 3.12 and the logging handler flushes every record, so the log line survives either way. The `print()` is what dies with the process unless the variable is set.

**Both stages use `/app`.** A virtual environment records its own absolute path, so copying `/src/.venv` into `/app/.venv` would leave every script in `.venv/bin` with a first line pointing at a directory that no longer exists. Building at the final path removes the whole class of problem.

The compose file adds the container's limits: a read-only root filesystem, every Linux capability dropped, no privilege escalation, 256 megabytes of memory and 128 processes.

Configuration should stay boring: read it from the environment at startup, fail loudly if something required is missing, never read it again. Secrets do not belong in the environment, because `docker inspect` prints it and every child process inherits it. The usual pattern puts the *path* in the environment and the secret in a mounted file, which has an owner and a mode. The compose file does that for this server's one secret, which section 3 finds.

## 3. Behind a load balancer, with nothing to pin

Running three replicas of the compose service is one flag:

```bash
docker compose up --build --scale system-info=3
```

That publishes three containers on loopback ports 8000 to 8002. The compose file configures no balancer; the round robin in front is whatever the deployment already uses. `snippets/round_robin.py` reproduces the arrangement without a container: it starts the server twice, as `python -m system_info --http --port <free port>` (the container's command with a loopback bind), and sends each request to the next replica in turn. Ordinary requests do not notice:

```text
server/discover                    -> A  HTTP 200  complete, revisions ['2026-07-28']
tools/list                         -> B  HTTP 200  complete, 4 tools
tools/call get_system_info         -> A  HTTP 200  complete, fields ['cpu_percent', 'memory_percent', 'memory_used_gb']
tools/call find_process            -> B  HTTP 200  complete, fields ['query', 'total_matches', 'returned']
```

No reply carries an `Mcp-Session-Id`. Then the script calls `terminate_process`, the tool from [post 08](../08-elicitation-and-mrtr/index.md) that asks the user to confirm through MRTR, and answers "decline" so that nothing is terminated:

```text
tools/call terminate_process       -> A  HTTP 200  input_required, asks ['system_info.interactive:_confirm_terminate'], requestState v1....
tools/call terminate_process       -> B  HTTP 400  error -32602 'Invalid or expired requestState'
tools/call terminate_process       -> A  HTTP 200  complete: 'Not terminated. The user declined to confirm ending process <pid>.'
```

The retry that reaches the other replica fails. The protocol is not at fault: the retry is self-contained, as SEP-2322 promises. The SDK seals the `requestState` it mints, and by default the key is generated inside each process at startup, so replica B cannot open what replica A sealed. Post 08 measures the same failure with three workers and gives the fix, one key of at least 32 random bytes on every replica. The first server reads it at startup from the file that `SYSTEM_INFO_REQUEST_STATE_KEY_FILE` names, in `code/05-first-server/src/system_info/request_state.py`; unset, the function returns `None` and the SDK keeps its per-process key. The last line of `app.py` passes the result:

```python
mcp = MCPServer("system-info", request_state_security=request_state_security())
```

That key is the secret section 2 promised, and the compose file mounts it as one and points the variable at it. With one key file for both replicas, the script's second run completes the same retry on B:

```text
tools/call terminate_process       -> B  HTTP 200  complete: 'Not terminated. The user declined to confirm ending process <pid>.'
```

So the infrastructure team's version is two sentences. There is nothing to pin, because no request depends on which process served the last one. There is one thing to share, the `requestState` key.

Old clients will still knock. The Streamable HTTP page says what a server supporting only this revision **SHOULD** do with each of their habits:

| A pre-2026-07-28 client sends | The server should |
|---|---|
| `Mcp-Session-Id` on a request | Ignore it, and neither mint nor echo session identifiers |
| `Last-Event-ID` | Ignore it; streams are not resumable |
| HTTP `GET` or `DELETE` to the MCP endpoint | Respond `405 Method Not Allowed` |

`snippets/edge_cases.py` sends a `GET` to the first server and gets `405 Method Not Allowed` with `allow: POST`.

Dropping resumability has a consequence the changelog states outright: "A broken response stream loses the in-flight request; clients **MUST** re-issue it as a new request with a new request ID." Idempotency is the tool's problem: a tool that charges a card should take a caller-supplied key, because the same call may arrive twice.

Two details concern whoever owns the proxy. Servers **SHOULD** send `X-Accel-Buffering: no` when they open a Server-Sent Events (SSE) stream, or a reverse proxy may buffer the events and progress notifications arrive in one lump at the end. The SDK does: the same script calls `watch_cpu` with a progress token, and the response carries `content-type: text/event-stream`, `cache-control: no-cache, no-transform` and `x-accel-buffering: no`, with one `notifications/progress` event before the result. And long-lived streams such as `subscriptions/listen` are kept alive with SSE comment lines, which begin with a colon and which clients must ignore; the SDK's source writes `: ping` every 15 seconds once a stream has committed.

## 4. Two edge cases measured while writing this

Both are printed by `snippets/edge_cases.py`, which builds the first server's HTTP application with `streamable_http_app()`, the call `mcp.run("streamable-http", host=...)` makes before starting uvicorn, and sends it requests in process over an Asynchronous Server Gateway Interface (ASGI) transport.

**The trailing slash costs a round trip, or breaks the client.** The endpoint is `/mcp`. Add a slash and the server redirects rather than serves, because its router treats the two paths as different routes:

```text
POST /mcp                                            200 OK                     (JSON-RPC result)
POST /mcp/                                           307 Temporary Redirect
                                                     location: http://127.0.0.1:8000/mcp
POST /mcp/, following redirects                      307 -> 200, 2 requests
POST /mcp/, X-Forwarded-Proto: https                 307 location: http://mcp.example.com/mcp
```

A client that follows redirects pays an extra request on every call; one that does not follow a redirect on a `POST`, a defensible default, simply fails. And the `Location` carries the scheme the application saw, which behind a proxy that ends Transport Layer Security (TLS) is `http`. The last line sends `X-Forwarded-Proto: https` to the application, which ignores it; only uvicorn's proxy-headers middleware reads that header, `run()` starts uvicorn with its defaults, and uvicorn 0.54.0 trusts forwarded headers only from `127.0.0.1` and `::1` unless `FORWARDED_ALLOW_IPS` names the proxy (read from its source). A proxy in another container is neither.

The SDK's own client shows the cost from the other side. With a small wrapper standing in for a TLS-terminating proxy:

```text
SDK Client(http://127.0.0.1:8000/mcp/)               connected, 4 tools
SDK Client(https://mcp.example.com/mcp/)             MCPError:
    Redirect to http://mcp.example.com/mcp not followed: it would downgrade this HTTPS endpoint to plain HTTP.
```

Publish the path without the slash, and rewrite `/mcp/` to `/mcp` at the ingress where possible.

**Binding to `0.0.0.0` silently turns off `Origin` validation.** The Streamable HTTP page is unambiguous: servers "**MUST** validate the `Origin` header on all incoming connections to prevent DNS rebinding attacks", where DNS is the Domain Name System, and where `Origin` is present and invalid, "servers **MUST** respond `403 Forbidden`". The Python SDK arms that protection automatically only when the bind address is `127.0.0.1`, `localhost` or `::1`; for any other address, with no `transport_security=` argument, the middleware is constructed with protection disabled, and the source comment says why: "for backwards compatibility". A container has to bind `0.0.0.0`. Same request, same `Origin: https://evil.example`:

```text
streamable_http_app(host='127.0.0.1')                403 Forbidden              Invalid Origin header
streamable_http_app(host='0.0.0.0')                  200 OK                     (JSON-RPC result)
  and Host: attacker.example as well                 200 OK                     (JSON-RPC result)
```

The `Host` check goes with it, and that matters even for the compose file, which publishes only on loopback: a DNS rebinding attack is aimed at exactly that, a page in the user's browser, a hostname made to resolve to `127.0.0.1`, and a local port that checks neither header.

Close it at the ingress, where TLS already ends, or in the server. The script builds the settings once (`TransportSecuritySettings` comes from `mcp.server.transport_security`):

```python
HARDENED = TransportSecuritySettings(
    enable_dns_rebinding_protection=True,
    allowed_hosts=["mcp.example.com"],
    allowed_origins=["https://mcp.example.com"],
)
```

and passes them with the `0.0.0.0` bind, as `mcp.run("streamable-http", host="0.0.0.0", port=8000, transport_security=HARDENED)` would:

```text
Host mcp.example.com, Origin https://mcp.example.com 200 OK                     (JSON-RPC result)
Host mcp.example.com, no Origin                      200 OK                     (JSON-RPC result)
Host mcp.example.com, Origin https://evil.example    403 Forbidden              Invalid Origin header
Host 10.0.0.7:8000, as a balancer might forward it   421 Misdirected Request    Invalid Host header
```

A request without `Origin` passes, because a client that is not a browser sends none. The last line is the mistake to expect: a balancer that forwards its own address as `Host` gets `421 Misdirected Request` on every request, a loud failure and therefore the good kind. `allowed_hosts` lists the `Host` values the ingress actually forwards.

## 5. Health and readiness

The protocol defines no health check, and it should not: liveness is a deployment concern. The SDK offers a route outside the protocol instead. `snippets/health_route.py` adds one to post 20's protected server from `code/20-auth/`:

```python
@mcp.custom_route("/healthz", methods=["GET"])
async def healthz(request: Request) -> Response:
    return JSONResponse({"status": "ok"})
```

The SDK documents that routes added this way "will not require authorization", and the script shows it on a server whose MCP endpoint does:

```text
POST /mcp     no Authorization header    401  Bearer error="invalid_token"
GET /healthz  no Authorization header    200  {"status":"ok"}
```

That suits a liveness probe and nothing else, so only "the process is up" goes behind it.

Liveness and readiness are different questions, and conflating them causes restart loops. Liveness asks whether the process should be killed; readiness asks whether it should receive traffic. A server whose database is briefly unreachable is not dead, it is not ready, and restarting it will not help. Liveness gets a check that touches nothing external; readiness gets one that touches the dependency the server cannot serve without.

The container in [code/21-deploy/](../../code/21-deploy/) has no health route because the server it wraps defines none, so its `HEALTHCHECK` opens a socket to port 8000 and closes it. That proves only that something is listening, and says so.

## 6. Caching list results

New in this revision, and easy to miss because it does not look like a protocol feature. `CacheableResult` (SEP-2549) adds two required fields; as the schema defines them:

```typescript
export interface CacheableResult extends Result {
  ttlMs: number;                        // REQUIRED, minimum 0
  cacheScope: "public" | "private";     // REQUIRED
}
```

The Caching page says servers **MUST** include them on results with `resultType: "complete"` from exactly six methods: `server/discover`, `tools/list`, `prompts/list`, `resources/list`, `resources/templates/list`, and `resources/read`. `tools/call`, `prompts/get`, and `completion/complete` carry neither. `snippets/list_caching.py` reads them off the first server, which sets no hints:

```text
server/discover              ttlMs=0         cacheScope=private
tools/list                   ttlMs=0         cacheScope=private
tools/call get_system_info   ttlMs=(absent)  cacheScope=(absent)
```

Zero and private is the SDK's conservative default: every result is immediately stale and none may be shared. A real time to live (TTL) is set per method on the server. The script builds a small `catalog` server with one hint:

```python
catalog = MCPServer("catalog", cache_hints={"tools/list": CacheHint(ttl_ms=300_000, scope="public")})
```

and its `tools/list` result crosses the wire with the two keys (the script shortens the tool entry and leaves out the result's `_meta`):

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "result": {
    "cacheScope": "public",
    "resultType": "complete",
    "tools": [
      {
        "name": "get_weather",
        "...": "..."
      }
    ],
    "ttlMs": 300000
  }
}
```

The constructors refuse what the specification forbids: `CacheHint(ttl_ms=-1)` raises `ValueError: ttl_ms must be >= 0, got -1`, and a hint for `tools/call` raises `cache_hints keys must be cacheable methods (see CacheableMethod); got: 'tools/call'`.

`ttlMs` has the semantics of `Cache-Control: max-age`. Zero means immediately stale; a positive value means the client **SHOULD** treat the result as fresh for that many milliseconds; a negative or absent value is treated as zero.

`cacheScope` is the field that can hurt. `"public"` says the response holds nothing user-specific and any shared gateway may serve it to anybody. `"private"` says caches **MUST NOT** be shared across authorization contexts, so a different access token requires a different cache entry. The specification adds a warning worth reading twice: "Servers MUST be aware that responses with a `public` `cacheScope` may be shared between callers even if the Result is coming from an authenticated endpoint", and servers "MUST apply appropriate per-primitive access controls, and MUST NOT rely on `cacheScope` alone to prevent unauthorized access". A `tools/list` filtered by the caller's scopes is `"private"`, and marking it `"public"` hands one user's catalog to the next. The `catalog` server returns the same list to every caller, which is the only case `"public"` describes.

Three more rules. Cache keys are the method plus the parameters that affect the result. Results from an MRTR retry, anything carrying `inputResponses` or `requestState`, **MUST NOT** be cached at all. And a notification invalidates a fresh cached response immediately, so caching and `subscriptions/listen` are complementary. Clients are told not to treat `ttlMs` as a polling interval, and one that polls anyway **MUST** apply jitter and backoff; a five-minute TTL on a catalog that changes twice a day is a reasonable number, and five seconds is an invitation.

## 7. Tracing: three unprefixed keys in `_meta`

![A span waterfall in four lanes, host, client, MCP server and backend, every bar labeled with the same 32-character trace identifier and its own span identifier. Beside it, the request's _meta block with traceparent, tracestate and baggage under the two required protocol keys, marked as the reserved keys with no reverse-domain prefix, and the traceparent value split into its four parts.](diagrams/02-trace-across-hops.svg)

*One trace identifier, four spans, and a carrier that survives a transport with no headers.*

Six of the ten reserved `_meta` keys in MCP carry a reverse-domain prefix, `io.modelcontextprotocol/something`. The other four are `progressToken` and three tracing keys, and the tracing keys are bare on purpose. SEP-414 puts W3C Trace Context into `_meta` under its own standard names:

| Key | Format | Carried on |
|---|---|---|
| `traceparent` | W3C Trace Context | any message |
| `tracestate` | W3C Trace Context | any message |
| `baggage` | W3C Baggage | any message |

The Base protocol page explains the exception in one line: "This exception exists to maintain compatibility with existing implementations and OpenTelemetry semantic conventions for MCP." A prefixed spelling such as `io.modelcontextprotocol/traceparent` is a key no instrumentation library reads.

The `traceparent` value has four dash-separated parts: the version, a 32-character trace identifier, a 16-character parent span identifier, and flags. The trace identifier is the same across every hop; the parent span identifier changes at each one. That is what lets one waterfall show the host's turn, the server's handling, and the backend call underneath.

`mcp==2.3.0` does the propagation itself: its server opens a span for every message, parented on the `traceparent` in that message's `_meta`, and its client writes `traceparent`, and `baggage` when there is any, into the requests it sends over a transport (section 12 shows the in-memory client sending none). With no tracer provider installed both are silent. The root environment has the OpenTelemetry API but no exporter, so `snippets/trace_meta.py` installs a minimal provider that records spans, with seeded identifiers so every run prints the same values, and adds in its own process one middleware that prints the trace keys each request arrived with and opens a span standing in for a tool's backend call. The SDK's client, over HTTP, inside a span for the host's turn, with one baggage entry:

```text
  server received tools/call, trace keys in _meta: {'traceparent': '00-eeca8c285efcea76039d74ed00d0722d-25199d6011bb55f8-01', 'baggage': 'tenant=acme'}
    INTERNAL host turn                             trace eeca8c285efcea76039d74ed00d0722d  span 6d9deeee95da5109  parent (none: a root)
    CLIENT   MCP send tools/call get_system_info   trace eeca8c285efcea76039d74ed00d0722d  span 25199d6011bb55f8  parent 6d9deeee95da5109
    SERVER   tools/call get_system_info            trace eeca8c285efcea76039d74ed00d0722d  span c056855fcb33444b  parent 25199d6011bb55f8
    CLIENT   backend query (stand-in)              trace eeca8c285efcea76039d74ed00d0722d  span ebe718df3b74e9fb  parent c056855fcb33444b
```

Four spans, one trace identifier (the full output has two more in that trace, for the `tools/list` the client sends after the call to fetch the output schema it checks the result against). The `traceparent` the client wrote carries its own span identifier, `25199d6011bb55f8`, which is exactly the parent the server's span records. The `baggage` entry crossed the process boundary unasked.

Sent by hand with the Base protocol page's example `traceparent`, a request gets a server span with trace `0af7651916cd43dd8448eb211c80319c` and parent `00f067aa0ba902b7`, so a caller that is not this SDK joins the same way; sent with no trace keys, it still succeeds and its span starts a new trace.

Because the keys ride in `_meta` and not in an HTTP header, the same mechanism works on stdio (standard input and output), which has no header layer, so a locally spawned server can join the host's trace too.

Two cautions. `baggage` propagates across service boundaries by design, so whatever goes in it ends up in every downstream system; it is no place for anything that would not go in a log line. And the keys are optional, so instrumentation must expect their absence.

## 8. Logging to standard error

Protocol logging is deprecated as of 2026-07-28 (SEP-2577), and the deprecated features registry names the replacement: "Log to `stderr` for stdio transports; use OpenTelemetry for observability." The `logging/setLevel` method is not deprecated but removed outright, with no window.

What survives is narrow. A server may only emit `notifications/message` for a request whose `_meta` carried `io.modelcontextprotocol/logLevel`, and if the key is absent the server **MUST NOT** emit any. Both carry deprecation markers: the protocol log channel is something to meet in older code, not something to build on.

So the server writes structured lines to standard error and the platform collects them. The first server already does the important half, in [code/05-first-server/src/system_info/app.py](../../code/05-first-server/src/system_info/app.py):

```python
logging.basicConfig(
    stream=sys.stderr,
    level=logging.INFO,
    format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
)
```

Under stdio, standard output is the protocol channel, and [post 04](../04-transports/index.md) shows what a stray line there does to a JSON-RPC frame. Configuring the root logger onto standard error at import time keeps every library that logs through the standard module off that channel. Over HTTP the stakes are lower, and one logging setup then works on both transports.

Two fields make those lines worth collecting. Log the trace identifier from `traceparent`, so a log line and a span can be joined. Log `Mcp-Method` and `Mcp-Name`, because "a request failed" is useless and "`tools/call` of `run_query` failed" is a bug report.

## 9. Rate limiting and abuse

A remote MCP server is a public interface driven by a model, and its traffic is unlike a human user interface's: one conversation turn can produce a burst of parallel tool calls, and a model in a retry loop can produce a lot of them.

Limit in the layer that already sees the request. Thanks to SEP-2243 the gateway can read `Mcp-Method` and `Mcp-Name` without touching the body, so per-tool limits need no application-aware proxy. `tools/call` on an expensive tool gets a different budget from `tools/list`, and discovery a generous one, because `server/discover` and the list methods are cacheable and a well-behaved client does not ask often.

The SDK enforces one limit of its own: `snippets/edge_cases.py` sends a 5 mebibyte (MiB) body and gets `413 Content Too Large` with `Request body too large`, because the default ceiling is 4 MiB. A gateway in front can refuse earlier and cheaper.

Two protocol-shaped notes. An over-limit response is an HTTP concern, not a JSON-RPC one. The specification reserves `-32020` to `-32099` for codes it defines and forbids emitting any other code from that range, and the Base protocol page says new codes for purposes it does not define **SHOULD** sit outside the JSON-RPC reserved range (`-32768` to `-32000`) altogether. And a tool that fails because of a limit the server imposed is an execution error rather than a protocol error: a result with `isError: true` and a message the model can act on, which the SDK produces when the tool raises `ToolError`.

## 10. Where the cost actually goes

![Four equal cards along the path of one request, each naming what drives a cost and the lever the server author holds: tool descriptions and tool results at the host end, both billed as model tokens, the server's compute in the middle, and backend and egress at the far end. A banner says the cards are the same width on purpose and no proportions are claimed.](diagrams/03-where-cost-goes.svg)

*Not to scale, deliberately. The point is the ordering of the levers, not a pie chart.*

The instinct is to look at compute, because that line item carries the server's name. Nothing in this series measures it against the other three, and there are reasons to look elsewhere first.

**Every tool description is billed on every turn.** A host sends the model the tool catalog with each request, so a three-hundred-word description on a tool the model never picks is a tax paid continuously; that is an argument about money for the schema discipline of [post 06](../06-tools-in-depth/index.md).

**Every tool result is billed at whatever size it was returned.** [Post 17](../17-research-browser/index.md) is about this lever: a resource link the host can choose to follow costs almost nothing, and the same content inlined costs its full length every turn it stays in context.

**Caching moves work off both.** A `tools/list` with a sensible `ttlMs` and a `"public"` scope stops a shared gateway asking again, and it stabilizes the bytes the host sends the model, which matters for prompt caching: a catalog that is byte-for-byte identical between turns can be cached by the model provider, and one that reorders itself cannot.

**Compute is mostly waiting** on network calls, so size the container for concurrency and set a memory limit, as the compose file does.

The token counts the host reports, next to the span durations of section 7, give the real ranking for one workload.

## 11. Make it run: the container and the scripts behind this post

The container needs Docker; nothing in this post's scripts does. From the repository root:

```bash
docker build -f code/21-deploy/Dockerfile -t mcp-system-info:0.2.0 code/05-first-server
docker run --rm -p 127.0.0.1:8000:8000 mcp-system-info:0.2.0
```

or, inside `code/21-deploy/`, after writing `request_state.key` as the first comment of `compose.yaml` shows, `docker compose up --build`, with `--scale system-info=3` for three replicas. The lab is to run two replicas behind a round-robin proxy and repeat section 3: the stateless calls succeed on either replica, and so does the confirmation retry of `terminate_process`, because compose mounts that key file into every replica. Neither the build nor the lab was run for this post, because the machine it was written on has no container runtime; every result quoted above comes from the scripts below, which run the same server without one.

Six scripts under `snippets/` produce everything quoted above. Each runs from the series root with no arguments in a few seconds under the root environment (`mcp[cli]==2.3.0`); `round_robin.py` twice starts two servers on free loopback ports and stops them, and the others open no port:

```bash
uv run python posts/21-deploying/snippets/buffering.py     # section 2: what PYTHONUNBUFFERED=1 changes in a pipe
uv run python posts/21-deploying/snippets/round_robin.py   # section 3: two replicas, the confirmation retry without and with a shared key
uv run python posts/21-deploying/snippets/edge_cases.py    # sections 3, 4, 9 and 12: redirect, Origin, 405, 413, SSE headers, a probe without _meta
uv run python posts/21-deploying/snippets/health_route.py  # section 5: a custom route on a protected server
uv run python posts/21-deploying/snippets/list_caching.py  # section 6: ttlMs and cacheScope, by default and with a hint
uv run python posts/21-deploying/snippets/trace_meta.py    # section 7: trace keys in _meta, from host to backend
```

The server's own suite covers the key file: `uv run --extra dev pytest` inside `code/05-first-server/` reports 22 passed.

## 12. What can go wrong?

**A confirmation that works on a laptop and fails behind the balancer.** With one process every MRTR retry returns to the process that sealed the state. Behind a balancer it does not, and without the shared key the retry fails with `HTTP 400  error -32602 'Invalid or expired requestState'` while every other call works. A restart does the same to a single replica without the key, because its new key cannot open state sealed before. The fix is the same key file on every replica (section 3); a replica whose file is missing or empty refuses to start.

**A hand-written probe that leaves out `_meta`.** Debugging a deployed server with `curl` and a minimal body earns a `400` before any tool runs. `snippets/edge_cases.py` sends `tools/list` with empty `params`:

```text
HTTP 400  code -32602
message: params._meta must be an object carrying the required 'io.modelcontextprotocol/protocolVersion' and 'io.modelcontextprotocol/clientCapabilities' envelope keys
```

Those two keys are the only required ones; `io.modelcontextprotocol/clientInfo` is a **SHOULD** in the specification, and `mcp==2.3.0` serves a request without it.

**A tracing test that passes in memory and proves nothing.** `snippets/trace_meta.py` repeats the call through the in-memory `Client(mcp)` that the project's tests use, and the server prints `trace keys in _meta: none` for every request. The spans still nest, because client and server share one process and its context, so the test looks right while nothing crossed the wire. A test of propagation has to run over a real transport, as the HTTP case does.

## Common pitfalls

1. **Publishing the endpoint with a trailing slash.** `POST /mcp/` answers `307`, not `200`; a client that follows it pays a request on every call, and behind TLS the `Location` names plain `http`, which the SDK client refuses.
2. **Assuming the container validates `Origin`.** Binding `0.0.0.0`, which a container must, switches off the SDK's `Host` and `Origin` checks; validate at the ingress or pass `TransportSecuritySettings` explicitly.
3. **Scaling out without a shared `requestState` key.** Every stateless call keeps working, and every confirmation retry that lands on another replica fails with `-32602`.
4. **Marking a filtered list `"public"`.** If `tools/list` differs per caller it is `"private"`, and the specification says `cacheScope` was never an access control in the first place.
5. **Exposing more than liveness on a custom route.** `@mcp.custom_route` is never authenticated, which is right for "the process is up" and wrong for anything that reveals configuration, dependency names, or versions.

## Further reading

- Specification, *"Transports: Streamable HTTP"*, revision 2026-07-28. The routing headers, the `Origin` rule, `X-Accel-Buffering`, and an older client's habits (sections 1, 3 and 4). <https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http>
- Specification, *"Caching"*, revision 2026-07-28. `ttlMs`, `cacheScope`, and the six methods (section 6). <https://modelcontextprotocol.io/specification/2026-07-28/server/utilities/caching>
- Specification, *"Base protocol"*, revision 2026-07-28. The reserved `_meta` keys, the trace-context exception, and the error-code ranges (sections 7 and 9). <https://modelcontextprotocol.io/specification/2026-07-28/basic>
- Specification, deprecated features registry, revision 2026-07-28. Logging and its replacement (section 8). <https://modelcontextprotocol.io/specification/2026-07-28/deprecated>
- Model Context Protocol, *"The 2026-07-28 MCP Specification Release Candidate"* (2026). The round-robin sentence of section 1.
- SEP-2567 (*Sessionless MCP*), SEP-2575 (*Stateless MCP*), SEP-2322 (MRTR), SEP-2243 (routing headers), SEP-2549 (`CacheableResult`), SEP-414 (trace context in `_meta`), SEP-2577 (deprecate roots, sampling, and logging).
- W3C, *Trace Context* and *Baggage*; OpenTelemetry Python documentation.
- `uv` documentation, for the lockfile and `uv sync --frozen`.
- MCP Python SDK, release 2.3.0. <https://github.com/modelcontextprotocol/python-sdk>
- [code/21-deploy/](../../code/21-deploy/) and [code/05-first-server/](../../code/05-first-server/). The container and the server it runs.

Full citations are in [REFERENCES.md](../../REFERENCES.md).

## What to read next

- **[Post 22 - Publishing: the registry, server.json, and MCPB bundles](../22-publishing/index.md):** now that the server runs somewhere, make it something a stranger can install.
- **[Post 08 - Elicitation and MRTR: asking the user mid-call](../08-elicitation-and-mrtr/index.md):** the `requestState` seal behind section 3's failed retry, and the key policy that makes it work across replicas.
