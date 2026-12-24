# 09 - Tasks: work that outlives a single request

> **TL;DR.** Some tool calls take minutes, and a connection does not always last that long. The tasks extension of the Model Context Protocol (MCP) lets a server answer at once with a kind of ticket, and the client asks for the result later. In this post we follow a task from the first call to its end, and build a small version by hand, because the Python software development kit (SDK) does not ship one. The ticket is the easy part, and the case at the end is about what it does not promise.

![A state machine. A tools/call is answered with resultType task, and the task starts in a dashed box that holds the two open states, working and input_required. The server moves the task to input_required, and tasks/update moves it back. A rail on the right edge of the box carries three arrows to the final states completed, failed, and cancelled.](diagrams/01-task-state-machine.svg)

*The five states of a task. Two are open and three are final. A task can end from either of the open ones.*

<details>
<summary>In a hurry? The whole post in one minute</summary>

Reading the full post? Leave this closed, because it gives away the answers.

- **The server decides.** The client declares `io.modelcontextprotocol/tasks` on each request, which means "I can handle a task". The server may answer the same tool directly at ten and with a task at noon.
- **The per-tool field is gone.** `execution.taskSupport` belonged to revision 2025-11-25.
- **Only the first answer says `"task"`.** Each later `tasks/get` has `resultType: "complete"`, whatever the `status` of the task.
- **`failed` means a protocol fault.** A tool that reports an error leaves a `completed` task with `isError: true` inside.
- **Cancelling is a request.** The server has to acknowledge it, and it need not stop.
- **The `taskId` is all that the client has.** There is no list to look it up in. It must be hard to guess, and the client should store it.
- **A stored record is not a running job.** If the process dies and nobody updates the record, it says `working` for good.

**Have ten minutes?** Read [Section 3](#3-declaring-the-extension-and-why-creation-is-server-directed) for who decides, [Section 7](#7-tasksupdate-and-taskscancel) for questions and cancelling, and [Section 10](#10-what-the-software-development-kit-gives-today) for the code.

</details>

> **Before you start.**
>
> **Prerequisites:** [Post 08 - Elicitation and MRTR: asking the user mid-call](mcp-008).
>
> **Safe to skip?** You can skip this post if you can say who decides that a `tools/call` becomes a task, which `resultType` a `tasks/get` result carries, and why a task's input requests are not multi round-trip requests.
>
> **After reading, you will be able to:**
>
> - Declare an extension in per-request capabilities and read a server's extensions from its `server/discover` result.
> - Drive a task by hand from `tools/call` through `tasks/get` polling to a terminal status, including a cancellation.
> - Tell a task apart from a multi round-trip request and choose the one an interaction needs.
> - Report progress from a slow tool with `notifications/progress`, and stand up the tasks extension on the seams the Python SDK ships.

---

## 1. The question: where did the per-tool task field go?

On Monday morning you take a winter coat to the dry cleaner's. Nobody asks you to stand at the counter until it is clean. You get a ticket with a number on it, and you go to work. On Thursday you hold up the ticket and ask: "Is this one ready?"

A tool call without a ticket is a customer who waits at the counter. That is fine for a button, and not for a coat. Suppose your tool renders a video, and you want to hand out tickets too. You search the web, find this line, and put it into the tool's definition:

```json
"execution": { "taskSupport": "required" }
```

In Python you do not get far. [`what_can_go_wrong.py`](codebox) tries it with the SDK used in this series, `mcp==2.3.0`:

```text
== a per-tool execution setting, pasted from a 2025-11-25 tutorial ==
TypeError: MCPServer.tool() got an unexpected keyword argument 'execution'
```

It is not a typing mistake. **That field does not exist in revision 2026-07-28.** The SDK carries two sets of message types, one for 2025-11-25 and one for 2026-07-28. The name `taskSupport` appears once in the first, and not at all in the second. Tasks were taken out of the core protocol, redesigned, and brought back as an extension. So **how does a slow tool hand out a ticket now?**

### What an extension is

SEP-2133, the Specification Enhancement Proposal behind extensions, defines one as "an optional addition to the specification that defines capabilities beyond the core protocol". It can add new methods, new fields, or a new kind of result.

Each has an identifier of the form `{vendor-prefix}/{extension-name}`, such as `io.modelcontextprotocol/tasks`. The prefix is a domain name written backwards. If your company owns `example.com`, you would write `com.example/my-extension`. The rules are those for keys in `_meta`, except that here the prefix is **mandatory**.

> **Watch out.** Any prefix whose *second* label is `modelcontextprotocol` or `mcp` is reserved for MCP. So `io.modelcontextprotocol/` and `com.mcp.tools/` are both taken. `com.example.mcp/` is free, because its second label is `example`.

Three rules hold for all extensions:

- **They are off by default.** The developer has to switch one on.
- **Support may be one-sided.** Then the side that has the extension "**MUST** either revert to core protocol behavior or reject the request with an appropriate error", says the [Versioning page](https://modelcontextprotocol.io/specification/2026-07-28/basic/versioning).
- **What an extension adds is not trusted.** SEP-2133 says that both sides **should** treat its new fields as untrusted, and validate them.

### How settled is this one?

Each extension is at one of three stages. They are new, and come from [SEP-3392](https://modelcontextprotocol.io/seps/3392-extension-lifecycle), written in autumn 2026:

| Stage | What may change | What you can expect |
|---|---|---|
| Experimental | Anything, at any time, without notice | Nothing |
| Beta | Anything, but breaking changes should be rare | Real use is welcome, and breaking changes are documented |
| Stable | Only together with a new core revision | Behaviour is fixed within a revision |

Official extensions live in the project's GitHub organisation, in repositories that start with `ext-`, under the Apache 2.0 licence. Experimental ones may also have a repository that starts with `experimental-ext-`, and the core maintainers may archive those. Anybody else can publish an extension under a prefix of their own.

**Tasks is an official extension in Beta, and its intended destination is the core protocol.** So the [extensions page](https://modelcontextprotocol.io/extensions/overview) said in December 2026. Its proposal, SEP-2663, is Final, and its [repository](https://github.com/modelcontextprotocol/ext-tasks) holds a specification dated 2026-07-28. You can build on it, and you should read its change log before you upgrade.

> **Good to know.** Older pages disagree with this and with each other. The repository once called itself "not an official extension", and it now labels its dated schema "Stable". SEP-3392 mentions that label as an example of words that had no agreed meaning. For the stage, trust the table on the extensions page.

## 2. What a task is for, and the thing that is not a task

Here is a tool that nobody can make fast, because taking time is its purpose. `watch_cpu` belongs to the server of [post 05](mcp-005). It measures how busy the processor (CPU) is, once a second, for up to thirty seconds. This is its loop, in [`progress.py`](codebox):

```python
    for i in range(seconds):
        # interval=None returns usage since the previous call, which is what we
        # want for a series. asyncio.sleep, not time.sleep: blocking the event
        # loop would stall the transport reader alongside it.
        percent = psutil.cpu_percent(interval=None)
        await asyncio.sleep(1)
        percent = psutil.cpu_percent(interval=None)
        samples.append(CpuSample(second=i + 1, percent=round(percent, 1)))

        if ctx is not None:
            await ctx.report_progress(
                progress=i + 1,
                total=seconds,
                message=f"sampled {i + 1} of {seconds} seconds",
            )
```

You can wait thirty seconds. Now imagine a video, the index of a large code base, or a night's batch of reports. The request stays open the whole time, and one particular process has to live until the end. Every machine on the way has its own idea of how long a request may last.

![Two timelines of equal length. In the upper one, a single wide bar shows one request that stays open for the whole job. In the lower one, a short tools/call is followed by five short tasks/get polls and a last one that reports the status completed.](diagrams/02-sync-vs-task.svg)

*Neither row is faster. In the lower one, once you hold the ticket, a broken connection costs you one short poll.*

### Progress: news while you wait

The last lines of the loop call `ctx.report_progress`. This is **not** a task. It is core protocol, and it needs no extension. If the client puts a `progressToken` into the `_meta` of its request, the server may send `notifications/progress` on the response stream of that request. [`progress_today.py`](codebox) calls the tool for three seconds:

```text
tools/call watch_cpu seconds=3, with a progress callback:
  notifications/progress  1 of 3  sampled 1 of 3 seconds
  notifications/progress  2 of 3  sampled 2 of 3 seconds
  notifications/progress  3 of 3  sampled 3 of 3 seconds
result: resultType complete, isError false, 3 samples, after about 3 seconds
```

<details>
<summary>Show the first half of the output: what the tool publishes</summary>

```text
mcp 2.3.0, Python 3.12.12
tools/list: get_system_info, find_process, terminate_process, watch_cpu
watch_cpu inputSchema properties: {"seconds": {"default": 5, "title": "Seconds", "type": "integer"}}
watch_cpu outputSchema properties: seconds, average_percent, peak_percent, samples
```

With the SDK, the client sends a token as soon as you pass a `progress_callback`.

</details>

Progress is the clerk who calls "nearly done!" while you stand at the counter. It is kind, and you are still standing there. If the connection breaks, the request is lost ([post 04](mcp-004)). A task changes the exchange itself: you leave with a ticket.

> **Watch out.** You cannot have both. On a task, `notifications/progress` and `notifications/message` are not supported, and they **must not** be sent on its notification stream. In 2025-11-25, the original `progressToken` went on working inside the task. That is gone. What remains is `statusMessage`, a line of text that the client reads when it polls.

## 3. Declaring the extension, and why creation is server-directed

There is no opening handshake in this revision ([post 03](mcp-003)). So the client declares the extension in the `_meta` of **every request**, in a map called `extensions`:

```jsonc
// client to server, in the _meta of every request
{
  "params": {
    "_meta": {
      "io.modelcontextprotocol/clientCapabilities": {
        "extensions": {
          "io.modelcontextprotocol/tasks": {}
        }
      }
    }
  }
}
```

The server lists the same identifier in its answer to `server/discover`:

```jsonc
// server to client, in response to server/discover
{
  "result": {
    "capabilities": {
      "extensions": {
        "io.modelcontextprotocol/tasks": {}
      }
    }
  }
}
```

The value holds an extension's settings. Tasks defines none, so `{}` means "supported". After a breaking change the identifier stays, and by SEP-3392 a `revision` in these settings should tell the versions apart.

![On the left, a client with the block of capabilities that it repeats on each request. Two arrows, request A and request B, lead to a server that answers one with resultType complete and the other with resultType task. Below, a tool definition from an older revision whose execution field with taskSupport is struck through and marked as removed.](diagrams/03-extension-negotiation.svg)

*Both requests carry the same declaration. The server gives two different answers.*

In 2025-11-25 this took three parts. The server announced which methods could become tasks (`tasks.requests.tools.call`). Each tool said `required`, `optional`, or `forbidden` in `execution.taskSupport`. And the client added a `task` object to the call. [SEP-2663](https://modelcontextprotocol.io/seps/2663-tasks-extension) removed all three, because a client had to fetch the tool list before it could know whether a call was allowed to ask for a task. "This is confusing, implicit, and easy to get wrong", it says.

The [extension's specification](https://github.com/modelcontextprotocol/ext-tasks/blob/main/specification/2026-07-28/tasks.md) needs one sentence for the replacement: "Task creation is server-directed: the client signals support by including the extension in its per-request capabilities, and the server decides on a per-request basis whether to materialize a task."

At the dry cleaner's, too, it is the shop that decides. A button is sewn on while you wait, and a coat gets a ticket. Four things follow:

- **A declaration is not a wish.** It says "I can handle a task if one comes back".
- **The server is "the sole decider".** It may answer the same tool directly at ten in the morning, and with a task at noon, when the queue is long.
- **There is no place for a promise.** A tool cannot announce that it will become a task. If the server can only serve the call as a task, and the client has not declared the extension, it **must** refuse with the error `-32021`.
- **Only `tools/call` can become a task.** `resources/read` and `prompts/get` cannot, though later revisions may add more methods.

And each request counts alone. "A server **MUST NOT** return `CreateTaskResult` to a client that did not include the extension capability on its request, regardless of prior declarations."

> **Watch out.** It is tempting to keep the client's capabilities in a dictionary, one entry for each connection. That is what the last four words forbid. The next request on the same connection may come from another program behind the same proxy, and it may never have heard of tasks. Read `_meta` every time.

## 4. Either shape, on any tool call

A client that declares the extension **must** be ready for both answers to any `tools/call`. The field `resultType` tells them apart, and the extension adds one value to it:

```typescript
// "task" is introduced by this extension.
type ResultType = "complete" | "input_required" | "task" | string;
```

Here is an exchange from the specification. The request is an ordinary one, with `_meta` left out:

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "tools/call",
  "params": { "name": "get_weather", "arguments": { "city": "New York" } }
}
```

The answer is a `CreateTaskResult`. This is the ticket:

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "result": {
    "resultType": "task",
    "taskId": "786512e2-9e0d-44bd-8f29-789f320fe840",
    "status": "working",
    "statusMessage": "The operation is now in progress.",
    "createdAt": "2025-11-25T10:30:00Z",
    "lastUpdatedAt": "2025-11-25T10:40:00Z",
    "ttlMs": 60000,
    "pollIntervalMs": 5000
  }
}
```

The fields of the task stand directly in the result, and not under a key called `task`. Request 1 is now answered and closed, and the work goes on without it. (The dates in the specification's examples are left over from 2025 and mean nothing.)

> **Watch out.** In 2025-11-25 the last two fields were called `ttl` and `pollInterval`. If you port a client and miss `pollIntervalMs`, nothing complains. The field is optional, so your client will think that the server did not suggest an interval, and will use its own.

The answer raises a question of timing: when exactly may the server hand out this ticket?

> **Predict first.** A server starts a job and sends the ticket straight away. "The job takes ten minutes," says the developer, "so we write the task to the database a second later, when things are calm." What can happen in that second?
>
> - **A.** Nothing, because no client expects a result so soon.
> - **B.** The client polls, and is told that there is no such task.
> - **C.** The server starts the same job a second time.

<details>
<summary>Check your prediction</summary>

**B.** The client may poll as soon as it has the `taskId`. If the server looks into the database and finds nothing, it reports an unknown task, and the client may give up on a job that is running perfectly well. Nothing in this story starts the job again, so C is out.

</details>

So a server **must not** return a `CreateTaskResult` until the task is durably created, which means that a `tasks/get` for this `taskId` would find it. If a database takes time to show new entries everywhere, the server **must** wait for that. Store first, then hand out the ticket.

One more rule belongs to this moment. If the server has to ask the user something before it creates the task, it **should** finish those multi round-trip requests (MRTR, [post 08](mcp-008)) first. Section 8 compares the two.

## 5. The lifecycle

A task is in one of five states:

| Status | Meaning |
|---|---|
| `working` | The request is being processed. |
| `input_required` | The server needs an answer. `tasks/get` carries `inputRequests`, and the client answers with `tasks/update`. |
| `completed` | The request has finished. `result` holds what the call would have returned. |
| `failed` | A JSON-RPC error occurred. `error` holds it. |
| `cancelled` | The task was cancelled before it was complete. |

A task usually starts as `working`, though any status is allowed. It can go back and forth between the first two. The last three are **terminal**: the task has ended, and its state no longer changes. The object is small:

```typescript
interface Task {
  taskId: string;
  status: "working" | "input_required" | "completed" | "cancelled" | "failed";
  statusMessage?: string;    // MAY be shown to the end user or the model
  createdAt: string;         // ISO 8601
  lastUpdatedAt: string;     // ISO 8601
  ttlMs: number | null;      // null means unlimited; MAY change over the task's life
  pollIntervalMs?: number;   // clients SHOULD honor it; MAY change over the task's life
}
```

**One meaning has changed since 2025-11-25.** A tool that returned `isError: true` used to turn its task into `failed`. Now the task is `completed`, and the error sits inside `result`. The specification wants "a strong separation between protocol-level faults (which use the `failed` status) and other faults".

You know this border from [post 06](mcp-006). `failed` means that the machinery broke. `completed` with `isError: true` means that the machinery worked, and the tool has bad news. The shop can tell you "your coat is ready to collect, and the stain did not come out". So a client that shows an error only for `failed` will show nothing for an ordinary failure of a tool.

## 6. Polling with `tasks/get`, and being told instead

Asking after a coat takes one line. The request carries the `taskId` and, as always, the `_meta`, which is left out here:

```json
{
  "jsonrpc": "2.0",
  "id": 3,
  "method": "tasks/get",
  "params": { "taskId": "786512e2-9e0d-44bd-8f29-789f320fe840" }
}
```

The answer is the whole task. Depending on the status, one field is added: `inputRequests`, `result`, or `error`. For `working` and `cancelled` there is none.

```json
{
  "jsonrpc": "2.0",
  "id": 3,
  "result": {
    "resultType": "complete",
    "taskId": "786512e2-9e0d-44bd-8f29-789f320fe840",
    "status": "working",
    "createdAt": "2025-11-25T10:30:00Z",
    "lastUpdatedAt": "2025-11-25T10:50:00Z",
    "ttlMs": 3600000,
    "pollIntervalMs": 5000
  }
}
```

Look at two fields that seem to contradict each other: `"complete"` and `"working"`. `resultType` is about this answer, and `status` is about the job. "Is it ready?" "No." That is a complete answer. Servers **must** set `"task"` on a `CreateTaskResult`, and **must not** set it on anything else.

The client's side of polling is a matter of manners, and the last of them matters most:

- It **should** respect `pollIntervalMs`. A server **may** slow down a client that asks more often.
- It **should** go on until the task has ended, or until it cancels.
- It **should** keep the `taskId` in durable storage, so that a crash or restart does not separate it from the work.

Here is the answer to what [post 04](mcp-004) left open. A stream still cannot be resumed. But what breaks now is a short poll, and the job does not hang on it. The client asks again with a new request and the same `taskId`. One exchange is still delicate. If the answer to the `tools/call` itself is lost, you never get the ticket, and Section 9 shows that there is no list to look it up in.

### How long a ticket is valid

`ttlMs` is the time to live, counted from `createdAt`. After it has passed, the client **may** give up on the task. The server **may** mark it `failed`, and may delete it at any time after that. Both sides have to live with a `ttlMs` that changes on the way. A poll for a task that is gone gets the same error code as a poll for one that never existed:

```json
{ "jsonrpc": "2.0", "id": 70,
  "error": { "code": -32602, "message": "Failed to retrieve task: Task not found" } }
```

> **Tip.** Choose `ttlMs` from the longest job plus the time that a user may need to come back for the result. A cleaner who gives away coats on Thursday, when you were told Thursday, will not keep many customers. With `null` a task never expires, and then you have to clean up yourself.

### Being told instead

A client can also ask to be told. It names its tasks in the filter of `subscriptions/listen`, the notification stream from [post 07](mcp-007), and declares the extension on that request too:

```typescript
export interface SubscriptionsListenRequest extends Request {
  method: "subscriptions/listen";
  params: { notifications: { taskIds?: string[] } };
}
```

The server confirms the tasks that it agrees to report on, and **may** then send `notifications/tasks`. Each one carries the complete task, exactly as `tasks/get` would return it at that moment, so no extra poll is needed. (In 2025-11-25 the notification was called `notifications/tasks/status`.)

A slow poll is still a good safety net. This stream cannot be resumed either, and nothing that was sent while it was broken arrives later.

## 7. `tasks/update` and `tasks/cancel`

Halfway through the job, the server may need to know something. The cleaner finds a second stain and rings you up. The task moves to `input_required`, and the answer to `tasks/get` contains the question. Its shape is the one from post 08: a map with keys that the server chose, and a bare request under each.

```json
"inputRequests": {
  "name": {
    "method": "elicitation/create",
    "params": {
      "mode": "form",
      "message": "Please enter your name.",
      "requestedSchema": {
        "type": "object",
        "properties": { "name": { "type": "string" } },
        "required": ["name"]
      }
    }
  }
}
```

The client shows the form to the user, and sends the answer with `tasks/update`:

```json
{
  "jsonrpc": "2.0",
  "id": 6,
  "method": "tasks/update",
  "params": {
    "taskId": "786512e2-9e0d-44bd-8f29-789f320fe840",
    "inputResponses": {
      "name": { "action": "accept", "content": { "name": "octocat" } }
    }
  }
}
```

The server acknowledges with an empty result, `resultType: "complete"`.

> **Good to know.** In its own version of this example, the specification of the extension sends `"content": {"input": "Luca"}`, although the form has a field called `name` and none called `input`. That looks like a slip. The [MRTR page](https://modelcontextprotocol.io/specification/2026-07-28/basic/patterns/mrtr) names the content after the fields of the form, and so do we.

Until that answer arrives, the client goes on polling. That has a side effect.

> **Predict first.** A task asks its question at 12:00:00, and `pollIntervalMs` is 5000. A simple client polls at 12:00:00 and every five seconds after that. It opens a window for each entry that it finds in `inputRequests`. The user answers after 22 seconds. How many windows are on the screen by then?
>
> - **A.** One, because the server asked one question.
> - **B.** None, because a poll only reports the status.
> - **C.** Five, because each poll carries the open question again.

<details>
<summary>Check your prediction</summary>

**C.** The polls at 0, 5, 10, 15, and 20 seconds all return the whole task, and the question is part of it until it has been answered. A is what the user would like. The client has to remember which keys it has already shown.

</details>

`inputRequests` is a snapshot of all open questions, and not a queue of new ones. The other rules follow from that:

- Clients **should** use the key to avoid showing a question twice.
- A key **must** be unique for the whole life of the task. A server **must not** reuse one for another question, even after the first has been answered.
- A server **may** accept some of the answers. The task then stays in `input_required` until the rest arrive.
- A server **should** ignore answers to keys that it never issued, or that have been answered or replaced.
- The acknowledgement may come before the status changes. The next poll can still show the old question.

And the user deserves the same care as in post 08. Clients **must** treat each entry like the same request outside a task, with the same consent and the same suspicion. "A task is not a higher-trust channel," says the specification.

### Cancelling

`tasks/cancel` takes a `taskId` and returns an empty acknowledgement. The core notification `notifications/cancelled`, which stops an ordinary request, **must not** be used for tasks.

> **Predict first.** A task prints and posts 500 letters. After about 200 of them, the client sends `tasks/cancel`, and the server acknowledges it. What do you know now?
>
> - **A.** The server has received your request, and nothing more.
> - **B.** The task is `cancelled`, and about 300 letters are saved.
> - **C.** The task is `cancelled`, and the 200 letters are undone.

<details>
<summary>Check your prediction</summary>

**A.** The acknowledgement says "I have heard you". The server may stop now, stop later, or finish the job. B is what you hope for, and you have to poll to find out. C asks for something that no protocol can do with a letter in the post.

</details>

Cancellation is **cooperative**. The server **must** acknowledge the request, and it is not obliged to stop. The status may stay `working` for a while, and the task may even end as `completed`. The client **may** forget the task as soon as it has sent the request.

If cancelling should really stop something, you have to build that. Let the work check a flag between two steps, or end the job from outside, as our server does in Section 10. What has already been done stays done.

## 8. Tasks against MRTR, and the distinction that trips people up

You now know two ways for a server to say "not yet, I have a question". They use the same maps, and they are easy to confuse. The specification calls them "a distinct mechanism", and the difference is time:

|  | MRTR, core | Task `inputRequests`, extension |
|---|---|---|
| When | Before the task exists | While the task is running |
| The question arrives in | The result of the original request, with `resultType: "input_required"` | A `tasks/get` result, with `status: "input_required"` |
| The client answers by | **Repeating the original request** with a new `id`, `inputResponses`, and the returned `requestState` | **Sending `tasks/update`** with the `taskId` and `inputResponses` |
| The state lives | In `requestState`, which travels with the messages | On the server, filed under the `taskId` |
| A key is unique | Within one request | For the life of the task |
| It may come again | The server may answer the retry with `input_required` | Every poll repeats the open questions |

So ask yourself one thing: **could the work start without this answer?**

If it could not, use MRTR. The cleaner asks "Normal or express?" while you are still at the counter, and only then writes the ticket. If the work is already running and meets something that it cannot decide alone, it is a question of the task. Repeating the original call would not help there. That call was answered long ago.

## 9. `taskId` is the state handle

[Post 03](mcp-003) described how a server without sessions remembers something: it makes up a handle, and the client passes the handle back. The `taskId` is such a handle, and four things follow from it.

**There is no list.** `tasks/list` existed in 2025-11-25 and was removed. "My tasks" would need a "me", and without sessions "there is no other natural scope a server can define unilaterally", as SEP-2663 puts it. The loss has a good side: without a list, a server cannot reveal by accident that another caller's tasks exist. `tasks/result` went as well. It held a stream open so that the server could send questions down it, and servers may no longer send requests.

**The id must be hard to guess.** A ticket is honoured for whoever holds it. The specification allows a server to use the `taskId` in just that way, as a **bearer token**, and says that servers **must** make ids random enough that nobody can guess or enumerate them. With numbered tickets, a stranger can ask for coat 418. A good id is not enough: the server **must** also check, on each task request, that this client may have this task. Where nobody logs in, the id is all there is to check.

**The id goes into a header.** Over Streamable HTTP, the client **must** copy it into `Mcp-Name` for `tasks/get`, `tasks/update`, and `tasks/cancel`:

```http
POST /mcp HTTP/1.1
MCP-Protocol-Version: 2026-07-28
Mcp-Method: tasks/get
Mcp-Name: 786512e2-9e0d-44bd-8f29-789f320fe840
```

If each copy of your server keeps its own tasks, only one of them knows this ticket. A load balancer can read the header, without opening the body, and send the poll to the right copy. The specification adds that this "is typically required for correctness". If all copies share one database, any of them can answer.

**The declaration belongs on every one of these requests.** A client that declares the extension on its `tools/call` and forgets it on the poll is refused. [`tasks_by_hand.py`](codebox) tries it:

```text
== tasks/get from a client that did not declare the extension ==
error -32021: Client did not declare required extension 'io.modelcontextprotocol/tasks'
data: {"requiredCapabilities": {"extensions": {"io.modelcontextprotocol/tasks": {}}}}
```

> **Good to know.** Before the final revision, this error had the number `-32003`, and you may still meet a server that sends it. The range from `-32000` to `-32019` is now reserved for old uses, and a number from it has no agreed meaning. Look at `requiredCapabilities` in `data`, which says what is missing in words.

## 10. What the software development kit gives today

**The Python SDK used here has no tasks.** Nothing in `mcp==2.3.0` answers `tasks/get`, `tasks/update`, or `tasks/cancel`. The confusing part is that you will find classes with the right names. [`sdk_surface.py`](codebox) prints what they say about themselves:

```text
  Task                   Data associated with a task (2025-11-25 only).
  CreateTaskResult       A response to a task-augmented request (2025-11-25 only).
```

They are there for talking to older servers. Used with a peer of this revision, they produce the wrong messages: `ttl` instead of `ttlMs`, and a `task` wrapper around the fields.

<details>
<summary>Show everything that the SDK has under the name of tasks</summary>

```text
MCPServer.tool parameters: ['self', 'name', 'title', 'description', 'annotations', 'icons', 'meta', 'structured_output']

Task types in mcp_types:
  Task                   Data associated with a task (2025-11-25 only).
  CreateTaskResult       A response to a task-augmented request (2025-11-25 only).
  ToolExecution          Execution-related properties for a tool (2025-11-25 only).
  GetTaskRequest         A request to retrieve the state of a task (2025-11-25 only).
  CancelTaskRequest      A request to cancel a task (2025-11-25 only).
  GetTaskPayloadRequest  A request to retrieve the result of a completed task (2025-11-25 only).
  ListTasksRequest       A request to retrieve a list of tasks (2025-11-25 only).
  UpdateTaskRequest      absent
Task fields: ['task_id', 'status', 'status_message', 'created_at', 'last_updated_at', 'ttl', 'poll_interval']
CreateTaskResult fields: ['meta', 'task']
ClientCapabilities fields: ['experimental', 'sampling', 'elicitation', 'roots', 'extensions', 'tasks']
```

`GetTaskPayloadRequest` is the removed `tasks/result`, and `ListTasksRequest` is the removed `tasks/list`. `ClientCapabilities` has the fields of both revisions: `extensions` for this one, and `tasks` for the last.

</details>

What the SDK does have is a set of hooks for building an extension, and its authors had tasks in mind:

| Hook | What it does |
|---|---|
| `MCPServer(extensions=[...])` with the class `Extension` | Lists your identifier in `server/discover` |
| `Extension.methods()`, returning `MethodBinding` | Serves a method that the SDK does not know |
| `Extension.intercept_tool_call` | Sees each `tools/call` first, and may answer it |
| `require_client_extension(ctx, identifier)` | Refuses with `-32021` if the client did not declare it |
| `Client(extensions=[...])` with `ClientExtension` | Declares the identifier on each request |
| `ClientExtension.claims()`, returning `ResultClaim` | Accepts a new `resultType`, and says how to finish it |
| `Request.name_param` | Copies a field of `params` into `Mcp-Name` |

<details>
<summary>Show three lines from the SDK's own documentation</summary>

```text
MethodBinding: A new request method an extension serves, e.g. `tasks/get`.
Request.name_param: Wire-params key mirrored into the `Mcp-Name` header on sends; SEP-2663 requires it for tasks/*.
advertise: Advertising an extension you do not implement asserts wire support you do not have; for behavioral extensions construct the real extension instead.
```

The third line warns about `advertise(identifier)`, a shortcut that declares an extension without implementing it.

</details>

### The decision in code

[`tasks_extension.py`](codebox) uses these hooks. It puts `watch_cpu` on a small server that can hand out tasks. The heart of it is the interceptor:

```python
    async def intercept_tool_call(self, params: Any, ctx: Any, call_next: Any) -> Any:
        if not declared_tasks(ctx):
            return await call_next(ctx)  # no declaration, so an ordinary call
        if params.name != "watch_cpu":
            return await call_next(ctx)  # only the slow tool becomes a task
        arguments = dict(params.arguments or {})
        if arguments.get("seconds", 5) < 2:
            return await call_next(ctx)  # our choice: short work is answered directly

        task_id = str(uuid.uuid4())  # random, so that nobody can guess it
        stamp = now()
        STORE[task_id] = {
            "taskId": task_id,
            "status": "working",
            "createdAt": stamp,
            "lastUpdatedAt": stamp,
            "ttlMs": 60000,
            "pollIntervalMs": 500,
        }
        RUNNING[task_id] = asyncio.create_task(run(task_id, arguments))
        return {"resultType": "task", **STORE[task_id]}
```

`call_next(ctx)` runs the tool in the ordinary way. `declared_tasks` looks into `ctx.session.client_capabilities`, the capabilities of the present request. The last two lines start the job in the background and send the ticket, and the task has been stored just before.

> **Predict first.** One client that declares the extension calls `watch_cpu` for 1 second, and then for 3 seconds. Another client, which does not declare it, also asks for 3 seconds. How many tasks does this server create?
>
> - **A.** Three, because `watch_cpu` is the slow tool.
> - **B.** One.
> - **C.** Two, because two of the calls take 3 seconds.

<details>
<summary>Check your prediction</summary>

**B.** Follow each call through the three `if` lines. The one-second call stops at the third, because the server finds it too short. The other client stops at the first. Only the 3-second call from the declaring client gets past all of them.

</details>

The script confirms it:

```text
server advertises: {'io.modelcontextprotocol/tasks': {}}
tasks client, watch_cpu seconds=1:
  got resultType complete, 1 samples (answered directly)
tasks client, watch_cpu seconds=3:
  statuses seen while polling: working -> completed
  got resultType complete, 3 samples
plain client, watch_cpu seconds=3:
  got resultType complete, 3 samples (no task involved)
```

It is one server with one tool, and nothing was set up differently for the two clients. In the second call, the client's `ResultClaim` did the polling. The code that called the tool received an ordinary result and never saw a ticket.

> **Watch out.** The SDK also offers `ctx.session.client_params`, and its name sounds right. Under this revision it is `None` whenever the client sends no `clientInfo`, which is only a **should**. A check that uses it would quietly never give such a client a task. Use `client_capabilities`.

### The job in the background

The function `run` calls `watch_cpu` directly, without a `ctx`, so no progress is reported. The obvious alternative is the server's own `call_tool`, and for this tool it fails:

```text
== watch_cpu run through MCPServer.call_tool with no request behind it ==
UnexpectedToolError: Error executing tool watch_cpu
  caused by ValueError: Context is not available outside of a request
```

The tool wants to report progress on its request, and the request was answered long ago. The reason stays on the server, so a client would read only the first of the two sentences.

> **Find the mistake.** A colleague shortens `run` to three lines: call `watch_cpu`, store the result, set the status to `completed`. "If the tool crashes, the job ends," they say, "and the client will see that the task has ended too." What will the client see?

<details>
<summary>Show the mistake</summary>

**`working`, on every poll.** The job is gone, and nobody has told the record. The status is a note that the code writes, and it does not follow what happens to the job. A client that polls to the end goes on until `ttlMs` has passed, or for ever if that is `null`.

</details>

So `run` catches every exception and always writes down an ending. Which one depends on what broke. If the *tool* crashes, an ordinary call would return a result with `isError: true`, so the task **must** be `completed` with that same result. Only a fault outside the tool ends as `failed`, here with the code `-32603` for an internal error.

### What is missing

The file is a demonstration, and it says so. Its store is a dictionary, and the job runs inside the server's process, so a restart loses both. It has no `tasks/update`, no notifications, no `statusMessage`, no expiry, and no check of who is asking. It shows that the SDK does not stand in your way.

Who could use such a server? In December 2026, the [support matrix](https://modelcontextprotocol.io/extensions/client-matrix), which the community maintains, marked tasks for six hosts: Claude on the web, Claude Code, Kiro, Glean, Paperclip, and Docker Agent. Claude Desktop, ChatGPT, and GitHub Copilot in VS Code had no mark. Among the official SDKs, those for TypeScript, C#, Rust, Ruby, and Swift had one, and the one for Python did not.

So build the slow tool now, and report progress as in Section 2. Keep its state under a handle that your server makes up. Then hand out tasks to the clients that declare them. [Post 24](mcp-024) returns to extensions.

## 11. When a task is the wrong answer

A cleaner who writes a ticket for every loose button is not a better cleaner. Choose something else in these cases:

- **The work is short.** A task costs a creation, at least one poll, and a place in the store. For a few seconds of work, answer directly.
- **You only want to say "still going".** Progress does that today, without an extension. The same holds if you need a bar with a percentage, because tasks do not support progress.
- **The conversation cannot go on without the answer.** No protocol makes four minutes shorter for the user. It may be better to return the id of a job and offer its state as a resource ([post 07](mcp-007)). That needs no extension.
- **You cannot store the task durably.** Then you may not return a `CreateTaskResult` at all.
- **You need an answer before the work starts.** That is MRTR.

## 12. Make it run: a task by hand, and the SDK's surface

Five scripts in the [code panel](codebox) print what this post quotes. Press Run on any of them. Most take a few seconds, because every sample of `watch_cpu` takes a real one. They use the server of [post 05](mcp-005) in memory, except `sdk_surface.py`, which only reads the installed packages.

- [`progress_today.py`](codebox): progress on an ordinary call (Section 2).
- [`sdk_surface.py`](codebox): what the SDK has and lacks (Sections 1 and 10).
- [`tasks_extension.py`](codebox): one server and two clients (Section 10).
- [`what_can_go_wrong.py`](codebox): the old field, and the job without a request (Sections 1 and 10).
- [`tasks_by_hand.py`](codebox): each message of a task, sent by hand.

The last one brings the post together. Its loop is the client's side of Section 6:

```python
        statuses: list[str] = []
        while True:
            got = await poll(session, created.task_id)
            if not statuses or statuses[-1] != got.status:
                statuses.append(got.status)
            if got.status not in ("working", "input_required"):
                break
            await asyncio.sleep(got.poll_interval_ms / 1000)
```

And this is what it prints, with the random id and the times replaced:

```text
== tools/call watch_cpu seconds=2, as a task ==
result: {"resultType": "task", "taskId": "<uuid4>", "status": "working", "createdAt": "<UTC timestamp>", "lastUpdatedAt": "<UTC timestamp>", "ttlMs": 60000, "pollIntervalMs": 500}
statuses: working -> completed
final tasks/get: {"resultType": "complete", "taskId": "<uuid4>", "status": "completed", "createdAt": "<UTC timestamp>", "lastUpdatedAt": "<UTC timestamp>", "ttlMs": 60000, "pollIntervalMs": 500}
result inside it: isError false with 2 samples

== tools/call watch_cpu seconds=30, cancelled mid-flight ==
poll before cancel: working
tasks/cancel result: {"resultType": "complete"}
poll after cancel: cancelled

== tasks/get for a taskId the server never minted ==
error -32602: Failed to retrieve task: Task not found
```

Compare `resultType` in the first and the third line of the output: `"task"` once, and `"complete"` from then on. The second part ends in `cancelled` because *our* server really stops the job. Another server could acknowledge in the same words and carry on.

<details>
<summary>Show the lines that count the old field</summary>

[`sdk_surface.py`](codebox) prints the two numbers from Section 1:

```text
mcp 2.3.0, mcp-types 2.3.0
'taskSupport' in the 2025-11-25 wire models: 1
'taskSupport' in the 2026-07-28 wire models: 0
```

</details>

## Case file: the sheets that never finished

Now somebody else's tickets. The archive below is invented.

A map archive digitises its huge old sheets. The tool `digitise_sheet` moves a scanner over the paper strip by strip and joins the pictures, which takes about 40 minutes. The team has built the tasks extension on its server. The server is a single process. It stores each task in a database, and only then sends the ticket. The work itself runs as a background job inside the server's process. `ttlMs` is one hour. The archivists say: "Our jobs get lost." You look at two of them.

**Sheet 17** was started at 13:50. At 14:05 the team restarted the server to install an update. It is now 17:00. The client has polled every ten seconds all afternoon. Apart from a moment at 14:05, when it could not connect, it has never seen an error, and it gets `working` each time. The scanner stands still.

> **Case question 1.** What happened to sheet 17?
>
> - **A.** The polls go to a copy of the server that does not have the task.
> - **B.** The client polls too often, and the server has slowed it down.
> - **C.** The job ended with the old process, and its record was never told.

<details>
<summary>Check your answer</summary>

**C.** The record is in the database, so it survived the restart. The job was in the memory of the process, so it did not. Since then the new process has read out an old note. A is out, because there is one process, and because a copy without the task would answer "not found". B is out, because the polls are answered normally, and slow polls would not stop a scanner.

</details>

The team stored the ticket durably and concluded that the work was safe. The rule in Section 4 promises less: a poll will find the task.

**Sheet 22** is another matter. The archivist's laptop ran out of battery at 15:10. When it was switched on again, its client knew nothing about any task. In the database, the record of sheet 22 says `completed`, with the finished picture.

> **Case question 2.** How can the archivist get the picture without scanning the sheet again?
>
> - **A.** Somebody with access to the database looks up the `taskId`, and the client polls with it.
> - **B.** The client opens `subscriptions/listen`, and the server reports the finished task.
> - **C.** The client calls `tasks/list` and picks out the task for sheet 22.

<details>
<summary>Check your answer</summary>

**A.** The coat is ready, and the ticket is lost. B sounds modern, but the filter wants the `taskIds`, and those are just what the client no longer has. C was removed with this extension. A is a favour from a colleague and not a design, so the client has to change too: it should write down each `taskId` before it does anything else. And hurry: its hour is over, so the server may delete the record at any time.

</details>

Tomorrow at 14:00 there is another update, and a sheet will be on the scanner. The server saves each finished strip on disk.

> **Case question 3.** Which change do you ask for?
>
> - **A.** Set `ttlMs` to `null`, so that no task can expire during an update.
> - **B.** When the server starts, it looks for open tasks whose job is gone. It continues each from the saved strips, or marks it `failed` with an internal error.
> - **C.** Before the update, the server sends `working` to all clients once more, so that they know that it is alive.

<details>
<summary>Check your answer</summary>

**B.** It brings the note and the work back together, which is what was missing on sheet 17. With A, clients would lose their last reason to stop asking, and the scanner would stand still as before. C repeats the wrong note a little louder.

</details>

<details>
<summary>Close the case</summary>

Sheet 17 can go on from its saved strips, under a new task, because its hour is over. Sheet 22 can be fetched with an id from the database. Tomorrow's update brings the check, which runs as soon as the new version starts, and the client stores each `taskId`. The client should also stop asking when `ttlMs` has passed: for sheet 17 that was at 14:50, and it would have told somebody two hours earlier. The one hour itself is worth another look, since an archivist may well come back the next morning.

</details>

## Common pitfalls

A last look at the traps, each of which you have now met:

1. Writing `execution.taskSupport` into a tool, where this revision no longer has such a field.
2. Remembering a client's declaration, instead of reading it from each request, polls included.
3. Looking only for `failed`, and missing the tool errors inside `completed` tasks.
4. Showing the same question again on every poll.
5. Taking the acknowledgement of `tasks/cancel` for the end of the work.
6. Storing the task and not the work, so that a dead job goes on saying `working`.

## Further reading

- Tasks extension, [*specification 2026-07-28*](https://github.com/modelcontextprotocol/ext-tasks/blob/main/specification/2026-07-28/tasks.md), in the `ext-tasks` repository: all the rules of Sections 3 to 9, and the security considerations.
- SEP-2663, [*Tasks Extension*](https://modelcontextprotocol.io/seps/2663-tasks-extension), status Final: why the old design was replaced, and why `tasks/result` and `tasks/list` went.
- SEP-2133, [*Extensions*](https://modelcontextprotocol.io/seps/2133-extensions), and SEP-3392, [*Extension Lifecycle*](https://modelcontextprotocol.io/seps/3392-extension-lifecycle), both Final: what an extension is, and its three stages. The second one updates the first.
- SEP-2567, [*Sessionless MCP via Explicit State Handles*](https://modelcontextprotocol.io/seps/2567-sessionless-mcp): the design behind handles such as the `taskId`.
- Specification, [*"Versioning and compatibility"*](https://modelcontextprotocol.io/specification/2026-07-28/basic/versioning), revision 2026-07-28: how the two sides declare their extensions.
- Specification, [*"Progress"*](https://modelcontextprotocol.io/specification/2026-07-28/basic/patterns/progress) and [*"Subscriptions"*](https://modelcontextprotocol.io/specification/2026-07-28/basic/patterns/subscriptions), revision 2026-07-28: the `progressToken`, and the stream that carries `notifications/tasks`.
- [*Extensions overview*](https://modelcontextprotocol.io/extensions/overview) and [*Extension support matrix*](https://modelcontextprotocol.io/extensions/client-matrix): the present stage of each extension, and who supports it.
- [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk), release 2.3.0: the hooks of Section 10.

## What to read next

- **[Post 10 - Building your own MCP client](mcp-010):** the other side of these exchanges, where a client reads results, answers questions, and would do its polling.
- **[Post 24 - MCP Apps, extensions, and where the protocol goes next](mcp-024):** the other extensions, and what it takes for one to become part of the core.
