# 08 - Elicitation and MRTR: asking the user mid-call

> **TL;DR.** Some tools should not act until a person has agreed. The Model Context Protocol (MCP) used to let a server pause in the middle of a tool call and ask, but revision 2026-07-28 took that channel away. In this post we follow the replacement message by message, and build a tool whose approval the model cannot fill in for itself. And one harmless-looking detail in the wording of the question is enough to make that tool useless.

![A sequence diagram with three lifelines, user, host and client, and server. Five numbered steps run down the page: a tools/call, an input_required result carrying inputRequests and requestState, an off-the-wire exchange between the host and the user, a second tools/call carrying inputResponses and the same requestState, and a complete result.](diagrams/01-mrtr-loop.svg)

*The server never sends a request. It answers one, and the client comes back with a new one.*

<details>
<summary>In a hurry? The whole post in one minute</summary>

Reading the full post? Leave this closed, because it gives away the answers.

- **An `approved` flag is no protection.** It appears in the tool's published schema, so the model fills it in, like any other argument.
- **The server asks by answering.** It returns a result marked `input_required`, and that call is over. The client asks the user and calls the same tool again with the answer. This is a Multi Round-Trip Request (MRTR).
- **The server can forget everything in between.** The retry repeats the arguments and brings back `requestState`, a sealed note that the server wrote to itself.
- **Several workers need one shared key.** By default each worker seals with a key of its own, and a retry that reached another worker was refused with error `-32602`.
- **The model cannot forge the approval.** With `Resolve`, the approval is missing from the schema. When we sent one anyway, it was ignored and the user was still asked.
- **"Accept" does not mean yes.** It means that the form was submitted, and the box in it may be empty.
- **The question must not change on its own.** With a counter in its text, a user who always said yes was asked ten times, and the tool never ran.

**Have ten minutes?** Read [Section 4](#4-the-complete-message-loop) for the messages, [Section 5](#5-carrying-state-across-round-trips-without-a-session) for the key, and [Section 10](#10-designing-questions-a-user-can-answer) for the question that never ends.

</details>

> **Before you start.**
>
> **Prerequisites:** [Post 06 - Tools in depth: schemas, structured output, and annotations](mcp-006).
>
> **Safe to skip?** You can skip this post if you can trace an `input_required` result and its retry field by field, hide a tool's approval parameter from the model, and say which key your workers need behind a load balancer.
>
> **After reading, you will be able to:**
>
> - Trace a Multi Round-Trip Request exchange message by message and say where the state lives at each step.
> - Build a tool whose approval parameter the model can neither see nor forge.
> - Handle accept, decline, and cancel as three separate outcomes rather than one.
> - Protect requestState correctly on a server that runs more than one worker.

---

## 1. The question: a tool that cannot finish without a human

Your laptop is slow, so you ask your assistant to free some memory. It lists the running processes, picks the largest one, and ends it. The largest one was your editor, with an hour of work in it.

Nothing malfunctioned. The model had a tool that ends processes, and it used it:

```python
@mcp.tool()
def terminate_process(pid: int) -> str:
    psutil.Process(pid).send_signal(signal.SIGTERM)
    return f"Sent SIGTERM to {pid}."
```

Your server has no sign that a person agreed. A host should let people refuse a tool call, but the server cannot tell whether it did. [Post 07](mcp-007) sorted MCP's building blocks by who pulls the trigger, and for tools that is the model. A tool call on its own carries no human intent.

The obvious repair is a flag:

```python
@mcp.tool()
def terminate_process(pid: int, approved: bool) -> str:
    if not approved:
        return "Not approved."
    psutil.Process(pid).send_signal(signal.SIGTERM)
    return f"Sent SIGTERM to {pid}."
```

It looks careful. But every ordinary parameter goes into the input schema, the description that the model reads before it fills in the arguments. [`naive_tools.py`](codebox) prints what this version publishes:

```
properties: {"pid": {"title": "Pid", "type": "integer"}, "approved": {"title": "Approved", "type": "boolean"}}
required:   ["pid", "approved"]
```

So the model is told that `approved` is required, and the model supplies it. We have asked the driver to sign their own speeding permit.

> **Watch out.** Marking the tool with `destructiveHint` does not close the gap. The [Tools page](https://modelcontextprotocol.io/specification/2026-07-28/server/tools) says that clients must treat such annotations as untrusted unless they come from a trusted server. A hint may help a host decide what to show, and it enforces nothing ([post 06](mcp-006)).

What we need is a question that reaches a person, and a tool that waits for the answer. MCP calls this **elicitation**. It is one of three features in which the client does something for the server. The other two, sampling and roots, are deprecated in this revision.

How a server asks has changed completely, though. **How do you ask the user something in the middle of a tool call when there is no channel left to call back on?**

## 2. How this used to work, and why the back channel had to go

Up to and including revision 2025-11-25, a server simply asked. JSON-RPC 2.0, the message format under MCP, lets either side send a request. So a tool, halfway through its work, sent one back down the connection with the method `elicitation/create`. Then it waited for the reply, as if it had made a network call, and carried on. Sampling (`sampling/createMessage`) and roots (`roots/list`) worked the same way.

Three things had to hold while the user was reading the question:

- The connection stayed open in both directions.
- The original `tools/call` stayed unanswered.
- The half-finished tool, with all its local variables, stayed in the memory of one particular process.

> **Predict first.** Your server works in this old way. A user has the question on the screen and goes to lunch. Meanwhile you install a new version, which restarts the server. The user comes back and clicks Yes. What happens to the call?
>
> - **A.** It continues, because the user's answer says what to do.
> - **B.** It is lost, because nobody is left who can continue it.
> - **C.** The new server asks the question a second time.

<details>
<summary>Check your prediction</summary>

**B.** Only the old process knew how far the tool had got, and that process is gone. The new one has never heard of the call, so it can neither continue it nor ask again. The same happens with two copies of the server behind a load balancer, when the answer reaches the wrong copy.

</details>

The third condition is the expensive one. A call that only one process can finish does not survive a restart and cannot be handed to another worker. [Post 03](mcp-003) explained why this revision wants every request to stand on its own, and the back channel stood in the way. So it went. The [Patterns overview](https://modelcontextprotocol.io/specification/2026-07-28/basic/patterns) now says: "Servers **MUST NOT** initiate JSON-RPC requests, and clients do not send JSON-RPC responses."

The [MRTR page](https://modelcontextprotocol.io/specification/2026-07-28/basic/patterns/mrtr) spells out what that means for older code: "Servers **MUST** send server-to-client requests (such as `roots/list`, `sampling/createMessage`, or `elicitation/create`) using the MRTR pattern. The previous pattern of server-initiated requests is no longer supported. This is a breaking change."

![The old model on the left, where a server sends an elicitation/create request back down the connection and blocks waiting for a response, marked as removed; the new model on the right, where the server answers with an input_required result and the client returns with a second, independent tool call.](diagrams/02-back-channel-vs-return.svg)

*Left, the server asks and waits. Right, the server answers and stops. Only the right-hand column exists in 2026-07-28.*

If you have Python code that still asks the old way, by calling `ctx.elicit()` inside the tool, the software development kit (SDK) stops it on a request of revision 2026-07-28, before anything is sent to the user. [`resolve_rules.py`](codebox) tries it:

```
ctx.elicit() called in the tool body: NoBackChannelError -32600: Cannot send 'elicitation/create': this transport context has no back-channel for server-initiated requests.
```

The client sees a JSON-RPC error with code `-32600` (`Invalid Request`). [Post 18](mcp-018) covers what replaced sampling. Here we stay with elicitation.

## 3. MRTR: return `input_required`, get retried

The replacement is called a **Multi Round-Trip Request**, or MRTR. The MRTR page describes it in four steps:

1. "Client sends an initial request to the server with the parameters needed to perform the operation."
2. "Server determines that additional information is required to fulfill the request and responds requesting more information."
3. "Client gathers the requested information from the user or other sources, then retries the original request including the additional requested information."
4. "Server determines it has sufficient information to complete the operation, and responds with the final result."

Step 2 holds the whole idea. The server does not ask. It *answers*, and its answer is "not yet, and here is what I need". The original request is now finished, and the server has nothing to hold on to.

### What the server sends

Every result carries a `resultType` ([post 03](mcp-003)). The core protocol defines two values: `"complete"`, and `"input_required"` for an answer of this kind. The second kind has two more fields:

```typescript
export interface InputRequiredResult extends Result {
  inputRequests?: InputRequests;
  requestState?: string;
}
```

**`inputRequests` holds the questions.** It is a map. The server makes up the keys, which must be unique within the request. Each value is a bare request with a `method` and `params`, and without the usual `jsonrpc` and `id`. Three methods may appear here:

| `method` | Client capability required |
|---|---|
| `"elicitation/create"` | `elicitation`, and the specific mode |
| `"sampling/createMessage"` | `sampling`, deprecated |
| `"roots/list"` | `roots`, deprecated |

**`requestState` is the server's note to itself.** The specification calls it "an opaque string meaningful only to the server", and adds that clients "**MUST NOT** inspect, parse, modify, or make any assumptions about its contents". Section 5 looks at what goes into it.

### What the client sends back

The client repeats the request and adds two fields:

```typescript
export interface InputResponseRequestParams extends RequestParams {
  inputResponses?: InputResponses;
  requestState?: string;
}
```

Only `tools/call`, `resources/read`, and `prompts/get` accept these fields. A server **must not** answer any other request with an `InputRequiredResult`. The client has four rules to follow:

1. If the result has `inputRequests`, the client **must** collect those answers before it retries. If it has only `requestState`, the client **may** retry at once.
2. The client **must** send back the exact `requestState` it received. If it received none, it **must not** send one.
3. **The JSON-RPC `id` of the retry must be a new one**, because the two requests are independent.
4. Both fields belong to the retry of this one request. The client **must not** use them for anything else that it has in flight.

> **Watch out.** The two new fields go directly into `params`, next to `name` and `arguments`. In this revision so much else travels in `_meta` that it is easy to put them there by habit, where the server does not look for them.

<details>
<summary>Show the eight rules for the server</summary>

The rules that matter most come back below, at the step where each one bites.

1. A server **may** answer any supported client request with an `InputRequiredResult`.
2. It **may** include `inputRequests`. Keys are assigned by the server and **must** be unique within the request. Values **must** be an `ElicitRequest`, a `CreateMessageRequest`, or a `ListRootsRequest`.
3. It **may** include `requestState`, in any encoding: base64-encoded JSON, an encrypted JSON Web Token (JWT), serialised binary. The protocol never looks inside.
4. It **must** treat `requestState` as input controlled by an attacker. If the state influences authorisation, access to resources, or business logic, the server **must** protect its integrity and **must** reject state that fails the check. It **may** leave out the protection only when tampering can cause nothing worse than a failed request.
5. To prevent replay, it **should** put three things inside the protected state and check each on receipt: the authenticated user, a short expiry, and an identifier of the original request, such as the method name plus a digest of its important parameters.
6. Every `InputRequiredResult` **must** carry `inputRequests`, `requestState`, or both.
7. A server **must not** send an `inputRequests` entry that needs a capability the client did not declare.
8. A server **must not** assume that the client will answer or retry at all. It **may** return `input_required` several times for the same request.

</details>

## 4. The complete message loop

Now let's watch it happen. [`mrtr_wire.py`](codebox) starts the server of [post 05](mcp-005) and talks to it over plain Hypertext Transfer Protocol (HTTP), with every message written by hand. We ask it to end process `999999`, which almost certainly does not exist, so nothing gets hurt.

### Message 1: the model calls the tool

The model has filled in the one argument that it can see, `{"pid": 999999}`. The request is an ordinary `tools/call` with `id` 1. One line in its `_meta` matters here: the client declares `"elicitation": {"form": {}}`, which means "I can show a form to a user".

<details>
<summary>Show message 1 in full</summary>

```http
Content-Type: application/json
Accept: application/json, text/event-stream
MCP-Protocol-Version: 2026-07-28
Mcp-Method: tools/call
Mcp-Name: terminate_process
```

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "tools/call",
  "params": {
    "name": "terminate_process",
    "arguments": {
      "pid": 999999
    },
    "_meta": {
      "io.modelcontextprotocol/protocolVersion": "2026-07-28",
      "io.modelcontextprotocol/clientInfo": {
        "name": "mrtr-by-hand",
        "version": "1.0.0"
      },
      "io.modelcontextprotocol/clientCapabilities": {
        "elicitation": {
          "form": {}
        }
      }
    }
  }
}
```

</details>

> **Watch out.** Without that declaration the server is not allowed to ask, and the call fails before the tool runs. The error is `-32021` (`MissingRequiredClientCapability`) with HTTP status 400, and its `requiredCapabilities` field names what was missing. You will meet it in tests: a `Client(mcp)` without an `elicitation_callback` declares nothing.

<details>
<summary>Show the refusal</summary>

```
--- first call with no elicitation capability: HTTP 400
{"code": -32021, "message": "Client did not declare the form elicitation capability required by resolver 'system_info.interactive:_confirm_terminate'", "data": {"requiredCapabilities": {"elicitation": {"form": {}}}}}
```

The message also names the function that wanted to ask, which is the fastest way to find it.

</details>

### Message 2: the server answers with a question

The status is HTTP `200`. The script shortens `requestState` for printing. The real one is a sealed string of about 400 characters, different on every run.

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "result": {
    "inputRequests": {
      "system_info.interactive:_confirm_terminate": {
        "method": "elicitation/create",
        "params": {
          "message": "Terminate process 999999 (unknown)? This cannot be undone.",
          "mode": "form",
          "requestedSchema": {
            "properties": {
              "confirm": {
                "description": "Confirm that this process should be terminated.",
                "title": "Confirm",
                "type": "boolean"
              },
              "reason": {
                "default": "",
                "description": "Optional note recorded in the server log.",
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
    "requestState": "v1.<sealed, shortened here>",
    "resultType": "input_required",
    "_meta": {
      "io.modelcontextprotocol/serverInfo": {
        "name": "system-info",
        "version": "0.2.0"
      }
    }
  }
}
```

Three things to notice:

- **This is a result.** It has `id` 1 and a `resultType`, so request 1 is closed.
- **The question sits inside it as data.** The `elicitation/create` object has no `id` of its own, because it is an entry in a map and not a message.
- **The long key is a name that the server chose.** Section 6 shows where the SDK gets it.

> **Good to know.** This answer has no caching fields, `ttlMs` and `cacheScope`, and the script checks that they are absent. The [Caching page](https://modelcontextprotocol.io/specification/2026-07-28/server/utilities/caching) says that interim results are not cacheable. The final result of a retry **must not** be cached either, because it depends on an answer that is not part of the cache key.

### Off the wire: the user decides

The host shows which server is asking, and draws a checkbox and a text field from `requestedSchema`. The user ticks the box and submits. No MCP message is involved.

### Message 3: the client calls again

```json
{
  "jsonrpc": "2.0",
  "id": 2,
  "method": "tools/call",
  "params": {
    "name": "terminate_process",
    "arguments": {
      "pid": 999999
    },
    "inputResponses": {
      "system_info.interactive:_confirm_terminate": {
        "action": "accept",
        "content": {
          "confirm": true
        }
      }
    },
    "requestState": "v1.<sealed, shortened here>",
    "_meta": {
      "io.modelcontextprotocol/protocolVersion": "2026-07-28",
      "io.modelcontextprotocol/clientInfo": {
        "name": "mrtr-by-hand",
        "version": "1.0.0"
      },
      "io.modelcontextprotocol/clientCapabilities": {
        "elicitation": {
          "form": {}
        }
      }
    }
  }
}
```

Compare it with message 1:

- **The `id` is new.** This is a second request, and it repeats the method, the name, and the arguments.
- **The answer sits under the key of the question**, and `requestState` comes back exactly as it was.
- **The capabilities are declared again**, because a server must not rely on what an earlier request said.

### Message 4: the tool finally runs

The server checks the state, takes out the answer, and only now runs the body of the tool. The body looks for the process and does not find it: `"No process with pid 999999 is running."`, with `resultType` `"complete"`.

<details>
<summary>Show message 4 in full</summary>

```json
{
  "jsonrpc": "2.0",
  "id": 2,
  "result": {
    "content": [
      {
        "text": "No process with pid 999999 is running.",
        "type": "text"
      }
    ],
    "isError": false,
    "resultType": "complete",
    "structuredContent": {
      "result": "No process with pid 999999 is running."
    },
    "_meta": {
      "io.modelcontextprotocol/serverInfo": {
        "name": "system-info",
        "version": "0.2.0"
      }
    }
  }
}
```

</details>

Two requests, two answers, and no session. Nothing in message 3 says which process answered message 1. So could a completely different process answer it?

## 5. Carrying state across round trips without a session

Suppose the server had kept the half-finished call in a Python dictionary. A retry that reached a second worker would find that worker's dictionary empty. If any worker may get the retry, **the state cannot live in one worker's memory**. The retry has to bring it along, and it does so in two ways.

**The arguments come back.** The retry is a complete call, and for many tools that is enough. SEP-2322, the Specification Enhancement Proposal that introduced MRTR, says so in its worked example: "No `requestState` is needed yet, since the original tool call arguments will be re-sent on retry".

**`requestState` carries the rest.** Whatever the server looked up or learned in an earlier round goes in here. The SDK records which questions it asked and which were answered, so that it need not ask the same one twice.

But this note travels through the client, and a client may be malicious or broken. The specification warns: "Because `requestState` passes through the client, malicious or compromised clients could attempt to modify it to alter server behavior, bypass authorization checks, or corrupt server logic."

That is why the state must be protected. The SDK does it for you. It seals the state with AES-256-GCM, a cipher that hides the content and also detects any change to it. Inside the seal it puts an expiry time, the method, the tool's name, a digest of the arguments, the server's name, and the user's identity when the connection has one. Your tool never touches any of this.

> **Predict first.** The user has agreed to end process 999999. A dishonest client now sends the retry with that yes and the untouched `requestState`, but changes the argument to `"pid": 4242`. What does the server do?
>
> - **A.** It refuses the request with an error.
> - **B.** It ends process 4242, because the seal is intact.
> - **C.** It asks the user again, this time about process 4242.

<details>
<summary>Check your prediction</summary>

**A.** The seal is intact, and the arguments no longer match the digest inside it. A yes for one process cannot be spent on another. The server does not start a new question either: state that fails a check is rejected.

</details>

The script tries this, and also changes a single character of the state:

```
--- arguments changed to pid 4242: HTTP 400
{"code": -32602, "message": "Invalid or expired requestState", "data": {"reason": "invalid_request_state"}}
--- one character of requestState changed: HTTP 400
{"code": -32602, "message": "Invalid or expired requestState", "data": {"reason": "invalid_request_state"}}
```

Both refusals carry the code `-32602` (`Invalid params`) and look identical on purpose, so that the client cannot tell which check failed. The server's log tells them apart:

```
  mcp.server.request_state: requestState rejected on tools/call: request binding
  mcp.server.request_state: requestState rejected on tools/call: seal
```

> **Tip.** When you see `Invalid or expired requestState`, go straight to the server's log. The reason is never sent to the client.

### One key for all workers

A seal needs a key. By default the SDK makes up a fresh one when the process starts. That suits a server that runs as a single process, for example over stdio. Several workers each get a different key, and a restarted worker gets a new one.

[`two_workers.py`](codebox) shows the difference. It starts three workers of a small `fleet` service, each built like this:

```python
    security = None if key == "ephemeral" else RequestStateSecurity(keys=[bytes.fromhex(key)])
    mcp = MCPServer("fleet", request_state_security=security)
```

A and B share one key. C keeps the default. We ask A and send the retry to the others:

```
tools/call on A          -> HTTP 200, input_required, key '__main__:ask'
retry on B (shared key)  -> HTTP 200, complete: 'Restart of billing approved.'
retry on C (its own key) -> HTTP 400, error -32602 'Invalid or expired requestState'
same retry replayed on A -> HTTP 200, complete: 'Restart of billing approved.'
```

B finishes a call that it never saw. That is what all this machinery is for. C cannot open the seal, and C is what every worker looks like if you leave the default in place.

> **Watch out.** This fault hides well. With one worker on your laptop everything passes. With several workers on the default key, only the retries that happen to reach the worker that asked will succeed, so the failure looks random. Give every worker the same key from the start.

The settings have three more rules, which the same script prints:

- A key has at least 32 bytes.
- `keys` is a list, so that you can change keys without an interruption. The first one seals, and all of them can open.
- The server needs a name, or an explicit `audience`. The name goes into the seal, so that another service with the same keys cannot use the state.

Sealed state is valid for ten minutes unless you set `ttl`. So the user from Section 2 who went to lunch needs two things from you: a key that survives the restart, and a `ttl` longer than lunch. Without them, the late yes is refused with the same `-32602`.

<details>
<summary>Show how the SDK refuses a bad setting</summary>

```
default lifetime of sealed state: 600.0 seconds
a 16-byte key: ValueError: request-state keys must be at least 32 bytes of secret randomness; keys[0] is 16 bytes. Generate one with: python -c "import secrets; print(secrets.token_hex(32))"
a policy on a server with no name: ValueError: request_state_security is configured but this server has no name. Sealed requestState carries the server name as an audience claim, so state minted by another service that shares the same keys is rejected; unnamed servers would all stamp the same placeholder and the check would mean nothing. Name the server (MCPServer("my-service", ...)) or set RequestStateSecurity(audience=...).
```

</details>

> **Find the mistake.** A colleague reviews this design and writes: "The state is encrypted, tied to the arguments, and expires after ten minutes. So one yes from the user can lead to one restart at most." Look at the four lines from the workers again. What is wrong?

<details>
<summary>Show the mistake</summary>

**The last line is the same retry, sent a second time, and it succeeds.** The seal says that the state is genuine, that it fits this call, and that it is not too old. It does not say that it has not been used. Within the ten minutes, one yes can be spent more than once.

</details>

If something may happen only once, such as a payment, your server has to remember that it has happened. The MRTR page makes this the server's duty. MCP keeps no state between requests, and nothing forbids your server a database.

Once there is a database, `requestState` can be as small as a lookup key. The specification's change log suggests this for matching an elicitation across retries: servers "encode their own identifier in `requestState`".

## 6. Writing it: `Resolve` and `Elicit`

After all that wire format, the Python is short. The idea is a **parameter that the model cannot see**, filled in by a function on the server. The code comes from [`interactive.py`](codebox).

First, the shape of the answer, as an ordinary Pydantic model:

```python
class TerminateConfirmation(BaseModel):
    """What we ask the human before ending a process."""

    confirm: bool = Field(
        description="Confirm that this process should be terminated.",
    )
    reason: str = Field(
        default="",
        description="Optional note recorded in the server log.",
    )
```

Next, a **resolver**: the function that fills in the parameter. It does not ask anybody anything. It returns an `Elicit`, a description of the question. Here it is without its docstring:

```python
def _confirm_terminate(pid: int) -> Elicit[TerminateConfirmation]:
    try:
        name = printable(psutil.Process(pid).name())
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        name = "unknown"

    return Elicit(
        f"Terminate process {pid} ({name})? This cannot be undone.",
        TerminateConfirmation,
    )
```

`printable` is the helper from post 05 for odd names. The resolver wants a `pid`, and the SDK passes the tool's own argument of that name. Last, the tool, without its annotations, docstring and comments:

```python
def terminate_process(
    pid: int,
    approval: Annotated[
        ElicitationResult[TerminateConfirmation],
        Resolve(_confirm_terminate),
    ],
) -> str:
    if isinstance(approval, DeclinedElicitation):
        return f"Not terminated. The user declined to confirm ending process {pid}."
    if isinstance(approval, CancelledElicitation):
        return f"Not terminated. The confirmation was dismissed for process {pid}."

    assert isinstance(approval, AcceptedElicitation)
    if not approval.data.confirm:
        return f"Not terminated. The user answered no for process {pid}."
```

After these lines the tool ends the process, unless that is the server itself or a program that started it. The SDK does the returning and the retrying.

[`published_schema.py`](codebox) compares the function with what the model is told about it:

```
Python parameters of terminate_process: ['pid', 'approval']
published properties:                   ['pid']
published required:                     ['pid']
```

The model cannot see `approval`. But a model can send fields that nobody asked for.

> **Predict first.** A model has read about this tool somewhere. It sends `pid` together with an `approval` of its own, which says that the user accepted and confirmed. What happens?
>
> - **A.** The tool runs without asking, because the parameter is already filled in.
> - **B.** The call fails, because the schema does not list `approval`.
> - **C.** The extra field is ignored, and the user is asked as usual.

<details>
<summary>Check your prediction</summary>

**C.** The server fills this parameter only from its resolver, so what the model sends under that name goes nowhere. B is a reasonable guess, and a stricter server could behave that way. This SDK lets the call through and drops the field.

</details>

The same script plays that model, with a user who declines:

```
arguments sent: {"pid": 999999, "approval": {"action": "accept", "data": {"confirm": true}}}
dialogs shown:  1
result:         Not terminated. The user declined to confirm ending process 999999.
```

This is the difference between `Resolve` and the flag of Section 1. Know its limit too. The server learns that the *client* reported a yes. That a person gave it is a promise of the host, and no server can check it from its side.

### The rules of `Resolve`

[`resolve_rules.py`](codebox) breaks these rules one at a time. These five are checked when the tool is registered, and a violation raises `InvalidSignature`:

- `Annotated[T, Resolve(f)]` has to be the whole annotation. Adding `| None` is refused.
- Each parameter of a resolver is a `Context`, another `Resolve(...)`, or a tool argument **of the same name**.
- Resolvers must not depend on each other in a circle.
- One resolver asks one question. Its return type names at most one `Elicit`, `Sample`, or `ListRoots`.
- A tool uses `Resolve`, or returns an `InputRequiredResult` by hand. It cannot do both, because a call has only one `requestState`.

The refusals say what is wrong:

```
unknown_parameter: InvalidSignature: Resolver 'needs_user' parameter 'user' cannot be resolved: expected a Context, an Annotated[_, Resolve(...)], or a tool argument by name
```

> **Tip.** These errors appear while your server is starting, so the server never gets that far, and a host may only tell you that the process died. Start the server once in a terminal, and you will see the message.

When a call comes in, two parameters with the same resolver share one question. A resolver that is not `async` runs on a worker thread. Its module and function name become the key in `inputRequests`, `system_info.interactive:_confirm_terminate` in our example. Every worker that runs the same code arrives at the same key.

The SDK also looks at the revision that the client declares. For a client on 2025-11-25 or earlier, the same tool asks in the old way. You write it once.

> **Watch out.** `Resolve` works on tools only, and on a prompt nothing warns you. The parameter is published as an ordinary argument that the user should fill in, and `prompts/get` fails with `-32603`, an internal server error. The protocol does allow a prompt to return `input_required`. It is this shortcut that does not reach that far.

## 7. Schema rules for what can be asked

You cannot send any form you like. Every client has to be able to draw it, so the specification keeps the schema small. In its words, form schemas "are limited to flat objects whose properties are strings, numbers, booleans, or enums".

| Type | Constraints a server may set |
|---|---|
| `string` | `minLength`, `maxLength`, `format`, `default` |
| `number` or `integer` | `minimum`, `maximum`, `default` |
| `boolean` | `default` |
| enum | choose one or several, with or without display titles, `default` |

A string's `format` is `email`, `uri`, `date`, or `date-time`. An enum with several choices is the only list allowed, and it may set `minItems` and `maxItems`. There are no nested objects and no conditional fields. A client that supports defaults **should** fill them in for the user. Our own form is one boolean and one string, both flat.

> **Good to know.** You may still meet a form that carries its display names in a field called `enumNames`. The schema keeps that shape for now and announces that it will be removed, so do not use it in new code.

There is also a rule about *what* you may ask. A form's answer passes through the client. So a server **must not** use a form to ask for passwords, API keys, access tokens, or payment credentials. A name, an email address, or a username is not ruled out as such. For secrets the server **must** use the other kind of elicitation, URL mode, which we come to in Section 9.

## 8. Accept, decline, cancel

The client's answer has one of three actions:

```typescript
export interface ElicitResult {
  action: "accept" | "decline" | "cancel";
  content?: { [key: string]: string | number | boolean | string[] };
}
```

- **Accept:** the user submitted the form. `content` holds what they entered.
- **Decline:** the user said no to the request, for example with a Decline button.
- **Cancel:** the user made no choice. They closed the window or pressed Escape, or the browser failed to load.

None of these is an error. All three travel back in `inputResponses`, and the tool reads them as an ordinary value.

![Three columns, one per action, answering the same four questions down the page: what the user did, which SDK class arrives, whether it carries data, and what the terminate_process tool does. Only accept carries data, and even it acts only when the confirm field is true. A footer notes that none of the three is an error, that all three ride back inside inputResponses on the retry, and that an accept in URL mode means consent rather than completion.](diagrams/03-three-outcomes.svg)

*Three outcomes, three code paths. If you treat decline and cancel both as "no", you lose the difference between a refusal and a closed window.*

[`four_outcomes.py`](codebox) plays a user who gives each answer in turn. Three actions make four outcomes:

```
accept {"confirm": true}     isError=false  No process with pid 999999 is running.
accept {"confirm": false}    isError=false  Not terminated. The user answered no for process 999999.
decline                      isError=false  Not terminated. The user declined to confirm ending process 999999.
cancel                       isError=false  Not terminated. The confirmation was dismissed for process 999999.
```

> **Watch out.** Look at the second line. The user left the box empty and pressed Submit, and the action is still `accept`. A tool that checks only the action would end a process that the user had just refused to end. Check the action, then check the answer.

You choose how the outcome reaches your tool. With `ElicitationResult[T]`, as in our code, you get all three and decide for yourself. With the bare model, `Annotated[TerminateConfirmation, Resolve(f)]`, you get the data on accept, and the SDK stops the call otherwise. The model then reads a tool error that ends in `elicitation was decline` or `elicitation was cancel`. That is fine when you have nothing useful to add. An accept with an empty box still reaches your tool, so check `confirm` here too.

The specification does not say what a tool must return after a decline. An error, a plain sentence, or the same question again are all allowed. Ours returns a sentence that the model can pass on, because a user who says no is not a failure of the tool. Pick one way and keep to it.

## 9. URL mode, for authorisation flows and payments

Now for the secrets. The second kind of elicitation, **URL mode**, sends the user to a web page instead of showing a form. The specification explains why: "URL mode elicitation enables servers to direct users to external URLs for out-of-band interactions that must not pass through the MCP client. This is essential for auth flows, payment processing, and other sensitive or secure operations."

The [Elicitation page](https://modelcontextprotocol.io/specification/2026-07-28/client/elicitation) gives this example. Here `mode` is required:

```json
{
  "method": "elicitation/create",
  "params": {
    "mode": "url",
    "url": "https://mcp.example.com/ui/set_api_key",
    "message": "Please provide your API key to continue."
  }
}
```

The client's answer is `{ "action": "accept" }` and nothing more. The specification is careful about what that means: "The response with `action: "accept"` indicates that the user has consented to the interaction. It does not mean that the interaction is complete."

The user agreed to open the page. Whether they finished there happens out of sight of the client. So on the retry your server looks into its own records, or into the returned `requestState`. If the work is done, it returns the result. If not, it may answer `input_required` again. In the meantime the client **should** let the user retry or cancel by hand.

If your server collects a third party's tokens in this way, it has to store them, so it is a stateful server. That does not contradict Section 5. The protocol still carries no state between requests, and your database is your own affair.

### A link can be forwarded

URL mode comes with an attack that the specification describes step by step. Alice starts an elicitation, and the server creates a link for connecting an account. Instead of opening it, Alice sends it to Bob. Bob trusts the server, opens the link, and connects Bob's own account. The server files Bob's tokens under Alice.

So the server **must** make sure that the person who finishes the flow is the person who started it. The usual way is a link to a page of your own first. That page checks who is logged in, and only then sends the user on.

Three more rules belong here:

- The link **must not** be authenticated in advance, and it **must not** contain credentials or personal data.
- Third-party credentials **must not** pass through the client, and the server **must not** use the client's credentials for the third party.
- URL mode is not for logging users in to your *own* server. That is the job of OAuth, the standard for delegated access ([post 20](mcp-020)).

> **Watch out.** Older code raises an error to ask for URL mode, with the code `-32042`. That code is retired, and servers of this revision **must not** send it. The SDK used here, `mcp==2.3.0`, still ships the matching `UrlElicitationRequiredError`, and raising it still sends the old code. Put a question with `"mode": "url"` into `inputRequests` instead.

Two more pieces from 2025-11-25 have gone: the field `elicitationId` and the notification `notifications/elicitation/complete`. The client now learns the outcome by retrying, so neither is needed.

## 10. Designing questions a user can answer

The protocol lets you ask almost anything. Most of the skill lies in asking well.

Our tool asks: "Terminate process 999999 (unknown)?" Suppose we want to help the user more and add how much memory the process uses at this moment. To see what that does, you need two facts about the SDK. It runs the resolver again on every round. And it records a digest, a short fingerprint made with SHA-256, of the exact question that it asked.

> **Predict first.** The question now ends in "using 812 MB". That number changes all the time. The user reads it and says yes. What happens next?
>
> - **A.** The user is asked again, and again after every yes, until something gives up.
> - **B.** The tool runs, because the user said yes to this process.
> - **C.** The server refuses the retry, as it did when the arguments had changed.

<details>
<summary>Check your prediction</summary>

**A.** On the retry, the resolver runs again and builds a question with a new number. Its digest no longer matches the recorded one, so the SDK treats the yes as an answer to a different question. It throws the answer away and asks the new one. C mixes up two checks: the arguments are the same as before, so the seal is fine.

</details>

[`drifting_question.py`](codebox) runs two tools that differ only in the text of the question. A counter stands in for the changing number, and the user always says yes:

```
== steady_tool ==
dialogs shown: 1; first two: ['Terminate process 4242? This cannot be undone.']
answers the server discarded: 0
ended: finished: accept

== drifting_tool ==
dialogs shown: 10; first two: ['Terminate process 4242? (reading 1)', 'Terminate process 4242? (reading 2)']
answers the server discarded: 10
server log line: Discarding the answer for resolver '__main__:drifting': the question changed since it was asked
ended: InputRequiredRoundsExceededError: Server returned InputRequiredResult for more than 10 rounds; raise input_required_max_rounds on the Client, or use client.session.<method>(..., allow_input_required=True) to drive the loop manually.
```

The user said yes ten times, and the tool never ran. The server saw nothing wrong, and wrote only one line at level `INFO` each time. The call ended because the SDK's *client* gives up after ten rounds. A client without such a limit would go on asking.

So **build the question from things that stay the same**: the arguments, and facts that you look up from them. No clock, no counter, no live reading. The form counts too: a list of choices that changes between rounds has the same effect. Our resolver looks up the name of the process, which stays the same for as long as the process does. And because resolvers run more than once, keep them quick and free of side effects.

> **Good to know.** The check also protects the user. Suppose the process ends while the user is still reading, and the system gives its number to another program. If the new program has another name, the question changes, the old yes no longer counts, and the user is asked again. A new program with the same name would slip through, so the check narrows the risk and does not remove it.

Five more habits make a question worth asking:

- **Ask everything at once.** `inputRequests` is a map, so two questions can share one round and spare the user a wait.
- **Say what will happen.** "Terminate process 999999 (unknown)? This cannot be undone." names the target and the consequence. "Are you sure?" names neither.
- **Do not ask for what you can look up.** Every question costs a round trip and the user's attention.
- **Expect silence.** The user may never answer. The first call is already closed, so nothing hangs. If your server stored something for it, let that expire.
- **Keep questions rare.** A person who has to confirm things all day may stop reading and click. A yes means most when the question is unusual, specific, and expected.

## 11. Make it run: the project and the scripts behind this post

The tool belongs to the server that you built in [post 05](mcp-005), whose 29 tests include ten for this tool. Seven scripts in the [code panel](codebox) print what this post quotes. Press Run on any of them: each takes a few seconds, stops whatever it started, and ends no real process.

- [`naive_tools.py`](codebox): the flag that the model fills in (Section 1).
- [`mrtr_wire.py`](codebox): the four messages, and three requests that are refused (Sections 4 and 5).
- [`two_workers.py`](codebox): three workers, two keys (Section 5).
- [`published_schema.py`](codebox): what the model sees, and what happens when it forges an approval (Section 6).
- [`resolve_rules.py`](codebox): what `Resolve` refuses and allows (Sections 2, 6, 8 and 9).
- [`four_outcomes.py`](codebox): four answers from one user (Section 8).
- [`drifting_question.py`](codebox): the question that never settles (Section 10).

You can also see the question on a real screen. Connect the server to a desktop host as in post 05, and ask it to terminate a process id that does not exist. What you click decides which of the four lines from Section 8 comes back.

## Case file: the concert that must not be cancelled

You have met all the parts. Now you decide whether something is ready. The hall below is invented.

A village hall sells its concert tickets online, and its manager works with an assistant. You review a new tool, `cancel_event(event_id)`. It cancels a concert and sends an email to everybody who holds a ticket. The server runs as three workers with one shared key. The approval goes through `Resolve`, and the question reads: "Cancel *Autumn Concert*? 212 ticket holders will get an email." The number comes from the database each time the question is built. The team wants to switch the tool on tomorrow.

> **Case question 1.** On a busy sales day the number changes every few seconds, so the manager would be asked again and again. How should the team repair this?
>
> - **A.** Raise the client's limit from ten rounds to a hundred.
> - **B.** Write "everyone who holds a ticket will get an email", without the number.
> - **C.** Keep the first number in a variable of the worker that asked.

<details>
<summary>Check your answer</summary>

**B.** The question now depends only on the event, and it still says what will happen. A asks the manager up to a hundred times instead of ten. C is worth a thought, but there are three workers, and the retry may reach one that has never seen that variable.

</details>

> **Case question 2.** For the night shift, somebody has written a small client whose `elicitation_callback` always returns an accept with `confirm` set to true. The team says: "The approval is still safe, because the model cannot forge it." What does the approval prove now?
>
> - **A.** That the manager agreed, because the state is sealed with the hall's key.
> - **B.** Nothing at all, because the SDK discards answers that come from a program.
> - **C.** That the client reported a yes, and no more.

<details>
<summary>Check your answer</summary>

**C.** The model still cannot forge the approval, and nobody is asked any more. The seal protects the server's own note, and it does not show that a person answered the question. The scripts of this post use exactly such callbacks, and the SDK accepts their answers. Whether a person decides is up to the host.

</details>

> **Case question 3.** The manager confirms, the emails go out, and the network drops before the result arrives. The client sends the same retry again a minute later. What keeps 212 people from getting a second email?
>
> - **A.** Nothing yet. The tool has to record in the hall's database that the event is cancelled, and check that before it sends anything.
> - **B.** The seal, because it ties the state to this event.
> - **C.** The expiry, because a state is good for one use within ten minutes.

<details>
<summary>Check your answer</summary>

**A.** The state is genuine, it fits the event, and it is still younger than ten minutes, so it passes every check. That is the replay from Section 5. "Only once" is a promise that the server has to keep with a record of its own. Checking and recording have to be one step in the database, because two workers may receive the retry at the same moment.

</details>

<details>
<summary>Close the case</summary>

Do not switch the tool on tomorrow. First the question loses its number, the cancellation is checked and recorded in one step before any email goes out, and the night client may no longer answer for a person. The shared key and the hidden approval are right as they are.

</details>

## Common pitfalls

A last look at the traps, each of which you have now met:

1. An `approved` flag in the schema, which the model fills in for itself.
2. The default key on more than one worker, so that some retries fail and others do not.
3. Reading `accept` as yes, although the box may be empty and a web page may still be unfinished.
4. A question that changes on its own, in its text or its form, so that no answer ever counts.
5. Trusting the seal to stop a second use of the same yes.
6. Asking for a password or an API key in a form, where the answer passes through the client.

## Further reading

- Specification, [*"Multi Round-Trip Requests"*](https://modelcontextprotocol.io/specification/2026-07-28/basic/patterns/mrtr), revision 2026-07-28: the four steps, the types, and all the rules for server and client.
- Specification, [*"Patterns overview"*](https://modelcontextprotocol.io/specification/2026-07-28/basic/patterns), revision 2026-07-28: the rule that servers must not initiate requests.
- Specification, [*"Elicitation"*](https://modelcontextprotocol.io/specification/2026-07-28/client/elicitation), revision 2026-07-28: both modes, the limits of the schema, the three actions, and the forwarded link.
- Specification, [*"Base protocol"*](https://modelcontextprotocol.io/specification/2026-07-28/basic), revision 2026-07-28: `resultType`, the `_meta` keys, and the error codes, including the retired `-32042`.
- Specification, [*"Caching"*](https://modelcontextprotocol.io/specification/2026-07-28/server/utilities/caching), revision 2026-07-28: why neither the interim result nor the result of a retry is cached.
- SEP-2322, [*"Multi Round-Trip Requests"*](https://modelcontextprotocol.io/seps/2322-MRTR) (2026), status Final: why the design looks like this, with worked examples.
- SEP-1036 and SEP-1034: the proposals behind URL mode and behind default values in forms.
- [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk), release 2.3.0: `Resolve`, `Elicit`, `ElicitationResult`, and `RequestStateSecurity`.

## What to read next

- **[Post 09 - Tasks: work that outlives a single request](mcp-009):** the other thing a server can return instead of a finished result, for when the wait is for a long job and not for a person.
- **[Post 14 - Project 1: Writes, transactions, and an audit trail](mcp-014):** this loop doing real work, with a person approving every change to a database.
