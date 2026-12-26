# 15 - Project 2: A DevOps first responder

> **TL;DR.** A service in a Kubernetes cluster is failing, and somebody has to find out why. That work is almost all reading, so we build a server for the Model Context Protocol (MCP) that lets a model do it: eight tools that look, and touch nothing. The hard part is that the cluster describes one failure in several places, and each of them is true and misleading. Then we ask what "read-only" is worth, and what the model gets to read.

![A pipeline in four numbered stages, left to right. A person asks the host why checkout is failing, and the host's model sends one tools/call request across a dashed protocol boundary. The second stage lists five read tools, whose blocking calls all go through one function onto a worker thread. The third holds four cards for one failing pod, each with a field and the question it answers: is the pod alive, what is it waiting for, how did the last one end, what happened lately. The fourth is the verdict, crash_loop at high confidence, with findings, next steps, and the pure function that produced them. A band below says that the tools that change the cluster live in another file, and that readOnlyHint enforces nothing.](diagrams/01-diagnostic-pipeline.svg)

*Four fields, four questions. The verdict comes from reading them together.*

<details>
<summary>In a hurry? The whole post in one minute</summary>

Reading the full post? Leave this closed, because it gives away the answers.

- **A pod whose container keeps crashing can be in phase `Running`.** The first clue to the cause is the exit code of the previous container, which no longer exists.
- **An empty list of events can mean "you may not look".** Without the right to list events, `describe_pod` returns an empty list and no error.
- **The usual Kubernetes client for Python blocks.** Called straight from an `async` tool, it freezes the whole server. One wrapper with `asyncio.to_thread` repairs that.
- **Limit a log in lines and in bytes.** Keep the newest end, and tell the model what was dropped: in our run on a fake cluster, 470 of 500 lines.
- **"Read-only" has three layers.** The annotation is a hint. The two reading modules contain no writing call, and a test looks for four of them. The role of the service account is the control.
- **Reading has a price.** A log can carry a password or an instruction from a stranger, and both reach the model.

**Have ten minutes?** Read [Section 4](#4-read-only-by-construction) for the test and what gets past it, [Section 5](#5-where-a-crash-loop-actually-shows-up) for the crash loop, and [Section 6](#6-logs-and-the-size-problem) for the logs.

</details>

> **Before you start.** Every result below comes from a fake cluster that belongs to the project's tests. No real cluster was used.
>
> **Prerequisites:** [Post 12 - Testing and debugging MCP](mcp-012).
>
> **Safe to skip?** You can skip this post if you can keep a synchronous client library off an `async` tool's event loop, read a failing pod's phase, container states and events together, and bound a tool's output in bytes as well as in lines.
>
> **After reading, you will be able to:**
>
> - Call a synchronous client library from an async tool through one wrapper that keeps the transport free and turns its errors into messages a model can read.
> - Correlate pod phase, container status, and events into one verdict a human can check.
> - Bound a log read in lines and in bytes, keep the end that matters, and report what was dropped.
> - Make a server's read-only claim structural instead of advisory.

---

## 1. The question: why is cluster debugging a job for a read-only server?

It is three in the morning, and the night porter of a hotel stands in front of the fire panel. One lamp is lit: second floor, east wing. Beside the panel hangs a card: "Night staff: please do not switch anything off."

The lamp says where. It does not say why: fire, burnt toast, a loose wire. If it may be a fire, the porter telephones before reading anything. Tonight a guard has already looked, and nothing burns. So the porter reads the logbook, looks at the plan of the floor, and calls the engineer with a clear report. That changes nothing in the building, and it is worth a lot.

But what keeps the porter from pressing the button? The card, or the fact that their key does not open the cover?

In a cluster, the panel looks like this. Kubernetes runs programs in **containers**, and groups them into **pods**. A service called `checkout` is failing, and an engineer types, in roughly this order:

```bash lesson
kubectl get pods
kubectl describe pod checkout-3c-aaa
kubectl logs checkout-3c-aaa --previous
kubectl get events --sort-by=.lastTimestamp
kubectl rollout history deployment/checkout
```

All five commands only read. The hard part is to hold five screens in your head and to notice where they disagree. A model with well-shaped tools can help with that.

So we build the reading half of a first responder, and [post 16](mcp-016) builds the half that can change something. **What does such a server have to read, and what makes "read-only" more than a card on the wall?**

The complete server is in the [code panel](codebox). It has eleven tools, and [`tool_surface.py`](codebox) counts them: `11 tools, 8 with readOnlyHint true, 11 with an outputSchema`. These are the eight:

| Tool | Arguments | What it answers |
|---|---|---|
| `list_pods` | `namespace` | What is running, and how many pods are unhappy |
| `describe_pod` | `pod_name`, `namespace` | Everything about one pod, from all sources at once |
| `get_events` | `namespace`, `event_type`, `limit` | What the cluster has been doing lately |
| `get_logs` | `pod_name`, `namespace`, `container`, `tail_lines`, `previous`, `max_bytes` | A limited slice of a container's output |
| `list_deployments` | `namespace` | Which deployments have fewer replicas ready than desired |
| `diagnose_pod` | `pod_name`, `namespace` | Why one pod is broken, with the evidence |
| `find_crash_loops` | `namespace`, `limit` | The unhealthy pods in a namespace, each diagnosed |
| `get_rollout_history` | `deployment_name`, `namespace` | The revisions that a rollback could go back to |

A **namespace** is a named section of the cluster, and a **deployment** keeps a set of equal pods running. Only `pod_name` and `deployment_name` are required. Everything else has a default.

`diagnose_pod` is `describe_pod` with the reasoning already done, in a function that we can test. `get_rollout_history` only reads, but it lives in the writing module, [`remediate.py`](codebox), because it shows what [post 16](mcp-016) can roll back to.

## 2. What goes over the wire, before any Python

A tool call in revision 2026-07-28 is a single JSON-RPC request. There is no handshake and no session, so `_meta` carries the revision and the client's capabilities every time ([post 03](mcp-003)). [`wire_by_hand.py`](codebox) starts the real package as a server over standard input and output (stdio), with the fake cluster in place of a real one. It writes this request as one line:

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "tools/call",
  "params": {
    "name": "list_pods",
    "arguments": { "namespace": "default" },
    "_meta": {
      "io.modelcontextprotocol/protocolVersion": "2026-07-28",
      "io.modelcontextprotocol/clientInfo": { "name": "ExampleClient", "version": "1.0.0" },
      "io.modelcontextprotocol/clientCapabilities": {}
    }
  }
}
```

The namespace holds four pods. The answer lists them and counts them by **phase**, the cluster's one-word summary of where a pod is in its life. A pod that waits to be set up is `Pending`. Later it is `Running`, and at the end `Succeeded` or `Failed`.

> **Predict first.** One of the four pods starts, crashes, and is started again. That has happened seven times, and at this moment it is waiting for the next attempt. The other three are fine. How many of the four are in phase `Running`?
>
> - **A.** Three.
> - **B.** Four.
> - **C.** Three now, and four whenever the container is up for a moment.

<details>
<summary>Check your prediction</summary>

**B.** The phase describes the pod. The container inside it has a state of its own. The pod has a node, its container has been created, and Kubernetes keeps starting it. That counts as `Running`, also between two attempts. C is true of the container.

</details>

This is the result's `structuredContent` (`structured_content` in Python's software development kit, the SDK), shortened here to one of the four pods:

```json
{
  "namespace": "default",
  "total": 4,
  "running": 4,
  "unhealthy": 1,
  "pods": [
    {
      "name": "checkout-3c-aaa",
      "namespace": "default",
      "phase": "Running",
      "ready": "0/1",
      "restarts": 7,
      "age": "74d",
      "node": "node-1",
      "reason": "CrashLoopBackOff"
    }
  ]
}
```

`running: 4` and `unhealthy: 1` are both true. A summary by phase alone would report a healthy namespace while a service is down. So `unhealthy` counts the pods that are not `Running`, and those that have restarted more than three times.

> **Watch out.** Know how a summary counts before you trust it. A crash loop that is still young is missing from `unhealthy`, and a job that finished properly, in phase `Succeeded`, is in it. The rows below the summary tell you more.

The data travels twice, because a tool that returns structured content should also send it as text for older clients, says the [Tools page](https://modelcontextprotocol.io/specification/2026-07-28/server/tools).

## 3. Talking to Kubernetes from Python

Now the code, and the first real trap. **The usual client, `kubernetes.client`, is synchronous.** (The package also has an asyncio one, `kubernetes.aio`, which we do not use.) Each call is a Hypertext Transfer Protocol (HTTP) request that blocks until the answer is there, and our tools are `async def`. [`event_loop.py`](codebox) puts the two together carelessly, on a throwaway server:

```python
@mcp.tool()
async def list_pods(namespace: str = "default") -> PodList:
    result = core_v1.list_namespaced_pod(namespace=namespace)
```

`async def` alone does not make calls overlap. Only an `await` gives the event loop a chance to do something else, and this line has none. So while it waits for the application programming interface (API) of the cluster, everything else stands still: other tools, progress notifications, cancellations. On a healthy cluster you would hardly notice. This server is made for the other days.

The repair is one function in [`cluster.py`](codebox):

```python
async def call(fn: Callable[..., Any], /, *args: Any, **kwargs: Any) -> Any:
    """Run one blocking Kubernetes API call on a worker thread.

    This is the single chokepoint. If a call to the cluster does not go through
    here it is running on the event loop, and the transport is frozen for as
    long as the API server takes to answer.
    """
    if "namespace" in kwargs:
        guard_name("namespace", kwargs["namespace"])
    if "name" in kwargs:
        guard_name("object", kwargs["name"])
    try:
        return await asyncio.to_thread(fn, *args, _request_timeout=_TIMEOUT, **kwargs)
    except ApiException as exc:
        raise ClusterError(
            f"Kubernetes API error {exc.status} {exc.reason}".strip(),
            status=exc.status or 0,
            reason=exc.reason or "",
        ) from exc
    except urllib3.exceptions.HTTPError as exc:
        if isinstance(getattr(exc, "reason", None), _NEVER_SENT):
            raise ClusterError(f"Could not reach the Kubernetes API: {exc}") from exc
        if fn.__name__.strip("_").startswith(("read", "list")):
            raise ClusterError(f"No answer from the Kubernetes API to a read: {exc}") from exc
        raise ClusterError(
            f"No answer from the Kubernetes API: {exc}. This was a change, and it may "
            "have been made. Look before you repeat it."
        ) from exc
```

Every tool in the package goes through it, so names are checked and errors translated in one place. A namespace called `..` would otherwise list the pods of the whole cluster. The client itself waits for ever, so `_TIMEOUT` ends an attempt after 15 silent seconds, and a read gets four attempts. The last branch matters for post 16: if no answer comes, nobody knows whether a change was made. Of an API error, `call` keeps only the status and the reason, so the API's own explanation of a 403 or a 400 is lost.

> **Predict first.** Python's global interpreter lock (GIL) lets only one thread at a time run Python code. A client sends two `list_pods` calls at the same moment. Each goes through `call` to a thread of its own, and the API takes half a second to answer each. When are both answered?
>
> - **A.** After about half a second.
> - **B.** After about one second, because of the lock.
> - **C.** After about one second, because the first `await` holds up the second call.

<details>
<summary>Check your prediction</summary>

**A.** A thread that waits for an answer runs no Python code, so it gives the lock back, and both can wait side by side. And an `await` holds up only the tool call in which it stands.

</details>

The script measures both versions, with a fake API that takes half a second. Beside them runs a heartbeat that wants to beat every 20 milliseconds:

```
1. two concurrent list_pods calls, fake API takes 0.5 s per call
   called on the event loop:       1.1 s in total, heartbeat waited up to 1147 ms
   through cluster.call (a thread): 0.5 s in total, heartbeat waited up to 33 ms
```

The milliseconds vary by machine, and the pattern stays.

### An error that the model can read

`ClusterError` is a subclass of the SDK's `ToolError`, whose message reaches the model. Any other exception counts as a crash, and its message does not ([post 06](mcp-006)). [`refusals.py`](codebox) shows what that is worth. It asks for a pod that does not exist, first with our class, and then with the same error as a plain `Exception`:

```
isError: true
text:   Error executing tool describe_pod: No pod named 'does-not-exist' in namespace 'default'.
```

```
== the same refusal raised as a plain Exception subclass ==
isError: true
text:   Error executing tool describe_pod
logged: ERROR mcp.server.mcpserver.server: Tool 'describe_pod' raised an unexpected exception (with a traceback)
```

After the first answer the model can correct the name. After the second it can only guess. So raise your own errors as `ClusterError` or `ToolError`, with the whole sentence in them.

### Credentials

The server looks first for a **service account**, the identity that a pod has inside the cluster. Only if there is none does it use a kubeconfig, the file with your own access.

The credentials are loaded at the first tool call. A server that refuses to start tells the host next to nothing. This one starts, and its first answer says what is missing: `No Kubernetes credentials. This server needs either an in-cluster service account or a kubeconfig file.`

> **Watch out.** The client looks in the file named by `KUBECONFIG`, or in `~/.kube/config`. A desktop host may not have the variables of your terminal ([post 05](mcp-005)), so the server may never see `KUBECONFIG`. A file in the default place, with `--context` to choose the cluster, avoids the question.

### A rule that is a test

The fake cluster in `tests/conftest.py` notes the thread of each call that it receives. So "never on the event loop" becomes a test in [`test_server.py`](codebox):

```python
async def test_kubernetes_calls_run_on_a_worker_thread(fake):
    """The kubernetes client is synchronous. On the loop it freezes the transport.

    `cluster.call` exists to prevent that, and this checks it for three tools.
    """
    async with Client(mcp) as c:
        await c.call_tool("list_pods", {})
        await c.call_tool("describe_pod", {"pod_name": "checkout-3c-aaa"})
        await c.call_tool("list_deployments", {})

    assert fake.recorder.calls, "the fake cluster was never called"
    assert "MainThread" not in fake.recorder.threads()
```

> **Tip.** The test sees only the tools that it calls. If somebody writes a new tool that calls the client directly, it stays green. So add each new tool to this test on the day you write it.

## 4. Read-only by construction

All eight tools are annotated with `read_only_hint=True`. That is the card beside the fire panel. The [Schema page](https://modelcontextprotocol.io/specification/2026-07-28/schema) says about annotations: "NOTE: all properties in `ToolAnnotations` are **hints**. They are not guaranteed to provide a faithful description of tool behavior (including descriptive properties like `title`). Clients should never make tool use decisions based on `ToolAnnotations` received from untrusted servers."

The Tools page adds that clients **must** treat them as untrusted unless they come from a trusted server. So the hint does not stop a tool from writing. Nor does it replace the user's consent, which hosts must obtain before they invoke any tool, says the specification's [overview](https://modelcontextprotocol.io/specification/2026-07-28), and MCP itself cannot enforce it.

What makes these tools read-only is that they contain no writing code. The package is split along that line:

| Module | Job | Can it write? |
|---|---|---|
| `app.py` | the `MCPServer` instance, and logging to standard error | no |
| `cluster.py` | credentials, the `to_thread` wrapper, limits | no |
| `inspect.py` | listing, describing, events, logs | no |
| `diagnose.py` | crash-loop analysis | no |
| `remediate.py` | restart, scale, rollback ([post 16](mcp-016)) | yes, and only here |

[`inspect.py`](codebox) and [`diagnose.py`](codebox) make only `list_namespaced_*` and `read_namespaced_*` calls. [`test_server.py`](codebox) watches over that by searching their source:

```python
def test_the_read_modules_contain_no_mutating_api_calls():
    """The read/write split is structural, and this test watches over it.

    It searches the source of both read modules for the four verbs that this
    project could write with.
    """
    for module in (inspect_module, diagnose_module):
        source = pyinspect.getsource(module)
        for verb in (
            "delete_namespaced",
            "patch_namespaced",
            "create_namespaced",
            "replace_namespaced",
        ):
            assert verb not in source, f"{module.__name__} can call {verb}"
```

[`tool_surface.py`](codebox) runs the same search over all three tool modules. The third line shows that the search can find something:

```
mutating API verbs in each module's source:
  inspect.py    none
  diagnose.py   none
  remediate.py  delete_namespaced, patch_namespaced
```

The search fails for any tool or helper in these two files that uses one of the four names.

There is no `--read-only` switch. The writing tools exist because [`__init__.py`](codebox) imports `remediate`. Without that line they are not there at all, which is stronger than a switch that some code has to obey.

> **Find the mistake.** A colleague reads the test and says: "It is green. So nothing in `inspect.py` can change the cluster, whoever edits it, and we can run the server with an administrator's account." What gets past the test?

<details>
<summary>Show the mistake</summary>

**The test knows four names, and the client has more.** `connect_get_namespaced_pod_exec` runs a command inside a container. `delete_collection_namespaced_pod` deletes many pods at once. Neither contains one of the four words. A helper in `cluster.py` would get past it too, because the test does not search that file. The test catches an honest slip, and no more.

</details>

The control that does not depend on our code is the cluster's own: **role-based access control** (RBAC). A role lists what an account may do, and there are no "deny" rules: what is not listed is refused. The eight reading tools need this much, and no more:

| Resource | Verbs |
|---|---|
| `pods` | `get`, `list` |
| `pods/log` | `get` |
| `events` | `list` |
| `deployments` (in `apps`) | `get`, `list` |
| `replicasets` (in `apps`) | `list` |

With only this role, a bug in our code cannot delete a pod through this account, because the API server refuses. This role is the key that does not fit. The tools of post 16 need more, and they run in the same process under the same account.

> **Watch out.** On your laptop there is no such role. With a kubeconfig, the server has every right that you have in that cluster, and that may be all of them. Make an account with this role, and give the server a kubeconfig context that uses it.

[Post 13](mcp-013) said the same about database roles, and [post 19](mcp-019) says it in general. But a role decides only what may be read, and not where the text goes afterwards (Section 6).

## 5. Where a crash loop actually shows up

One pod, three places to look, and none of them says what is wrong.

![Three stacked panels for one failing pod, checkout-3c-aaa, each pairing what a part of the Kubernetes API says with what that source alone lets you conclude. The pod status says phase Running, which is true and useless. The container status carries two rows: the waiting reason CrashLoopBackOff with a restart count of seven, which is the symptom, and the previous terminated state with exit code 1, the one row marked with a tick as the first hint at the cause. The events show a BackOff seen 42 times, the sequence and not the cause. An arrow joins all three into a verdict box: crash_loop at high confidence, and a next call that reads the previous instance's log.](diagrams/02-where-a-crashloop-shows-up.svg)

*If you stop after any one of the three, your report is true and does not help.*

- **The pod's phase says `Running`.** Kubernetes defines that generously. At least one container runs, "or is in the process of starting or restarting".
- **The container's state says `waiting`, with the reason `CrashLoopBackOff`.** The **kubelet**, the agent on each node that starts containers, pauses before it tries again. That is the symptom.
- **The container's previous state holds the exit code.** `lastState.terminated.exitCode` is the first field that says anything about the cause. It describes a container that is gone, and it is easy to miss.
- **The events tell what happened on the way:** scheduling, image pulls, failed probes, back-off. By default they expire after one hour. So an empty list does not mean that nothing ever happened.

> **Predict first.** A second pod is in phase `Pending`. Its main container is waiting, with the reason `PodInitializing`. Before that one may start, an **init container** has to finish its work. This one is called `wait-for-db`, and it has crashed eight times. Kubernetes keeps its state in a separate list, `initContainerStatuses`. A tool reads only `containerStatuses`. What will it tell you?
>
> - **A.** That a container is in a crash loop.
> - **B.** That the pod has failed.
> - **C.** That the pod is still starting, so you should wait.

<details>
<summary>Check your prediction</summary>

**C.** In the list that the tool knows, there is one container, and it waits politely for its turn. Nothing there mentions a crash.

</details>

[`diagnosis.py`](codebox) diagnoses that pod twice, with and without the second list:

```
   init container looping, read fully    crash_loop (high)
   the same pod, init statuses unread    pending (low)
```

The difference is the second of these two lines in [`inspect.py`](codebox). `test_init_containers_are_analyzed_too` fails if it is missing:

```python
    statuses = list(pod.status.container_statuses or []) if pod.status else []
    statuses += list(pod.status.init_container_statuses or []) if pod.status else []
```

### When the events are missing

In RBAC, events are a resource of their own. An account may be allowed to read pods and not events. That should not stop a diagnosis. So the helper that fetches a pod's events ends like this:

```python
    except ClusterError:
        # Events are a separate RBAC resource from pods. Losing them is a
        # degraded diagnosis, not a failed one.
        return []
```

The price is a silence that you cannot interpret. [`refusals.py`](codebox) takes the right away:

```
== describe_pod while the cluster forbids reading events (403) ==
isError: false
events: [], containers: 1
logged: (nothing at INFO or above)
```

> **Watch out.** This empty list means "the server was not allowed to look", and it reads like "nothing happened". Neither the result nor the server's log tells you which. If a diagnosis has no finding from the events, call `get_events` before you trust the silence. That tool passes the refusal on.

## 6. Logs, and the size problem

The exit code is a hint, and the log usually has the rest. But a container can write megabytes of it, and a naive tool hands all of that to the model. The API's own `tailLines` looks like the answer. It selects a number of lines from the end, and says nothing about their size. One line of structured logging can be several kilobytes long.

So `get_logs` in [`inspect.py`](codebox) has two limits:

- **`tail_lines`** limits how many lines the API server sends.
- **`max_bytes`** limits how many bytes of log text the result holds.

![On the left, the log of one container instance drawn as a tall column from oldest at the top to newest at the bottom, with two nested windows at its newest end: tail_lines, which limits how many lines the API server sends, and max_bytes, which limits how many bytes of log text are kept. On the right, two panels compare two ways of cutting that window down. The upper one keeps the oldest end, as the API's own limitBytes does when tailLines is set, and is marked wrong because the traceback at the newest end is dropped. The lower one keeps the newest end and moves the cut forward to the first newline, and is marked correct. A band at the bottom gives the counts of our run on the fake cluster: 1,979 bytes returned, 31,020 bytes and 470 lines dropped.](diagrams/03-log-truncation.svg)

*Two limits on the left. On the right, why it matters which end you keep.*

Both are held within configured limits:

```python
    cfg = limits()
    tail_lines = clamp(tail_lines, 1, cfg.max_tail_lines)
    max_bytes = clamp(max_bytes, 1_000, cfg.max_log_bytes)
```

A model that asks for a hundred thousand lines does not know the limit. So the tool does not refuse, but lowers the value, and the result says so. [`bounded_logs.py`](codebox) asks for `tail_lines=100000` and `max_bytes=1000000000`:

```
   lines_requested in the result: 500
   tail_lines the API received:   500
   configured maxima: max_tail_lines=500, max_log_bytes=40000
```

### Which end to keep

The API has a byte limit too, `limitBytes`. The Kubernetes client describes it like this: "If set, the number of bytes to read from the server before terminating the log output. This may not display a complete final line of logging, and may return slightly more or slightly less than the specified limit."

Together with `tailLines` it does the wrong thing. The log reader in the Kubernetes source first goes to the start of the tail, and then reads forward until the bytes are used up. What it drops is the newest part, where a crash usually explains itself. Our fake cluster does not implement `limitBytes`, so this comes from reading, and we have not measured it.

So `_tail_bytes` cuts the text itself:

```python
    encoded = text.encode("utf-8")
    if len(encoded) <= max_bytes:
        return text, 0, 0

    window = encoded[-max_bytes:]
    newline = window.find(b"\n")
    if newline != -1 and newline + 1 < len(window):
        window = window[newline + 1 :]
```

These lines hold three decisions:

- **The end is kept,** because that is usually where the failure is.
- **The cut moves forward to the first newline,** so that the first line is whole. Only a last line that is longer than the whole limit is still cut in the middle.
- **It counts bytes,** because a character in UTF-8 can take several. A cut just after a newline does not split one.

The script cuts a log of 10,948 bytes that ends in a traceback down to 2,000 bytes, both ways:

```
   oldest end kept: contains KeyError=False, last line kept='{"level": "i'
   newest end kept: contains KeyError=True, first line kept='{"level": "info", "seq": 165, "msg": "request served"}'
```

### Say what is missing

Now the whole tool, on the fake cluster, with a log of 500 lines and 32,999 bytes and a limit of 2,000 bytes:

```json
{
  "pod": "checkout-3c-aaa",
  "lines_requested": 500,
  "lines_returned": 30,
  "bytes_returned": 1979,
  "truncated": true,
  "dropped_bytes": 31020,
  "dropped_lines": 470,
  "note": "Truncated to the most recent 2000 bytes. 470 older line(s) and 31020 byte(s) were dropped from the start of this slice. Raise max_bytes or lower tail_lines to see a different window."
}
```

A model that gets a shortened log without a word is likely to treat it as complete. Told that 470 lines are missing, it can ask for another window.

> **Watch out.** A limit in lines needs lines. The client that we pin, `kubernetes` 36.0.3, returns a log as the text of a Python bytes literal: one long line, `b'first line\nsecond line\n'` ([issue 2596](https://github.com/kubernetes-client/python/issues/2596)). `_tail_bytes` would cut that in mid-line and report no dropped line.

So `_read_log` asks the client for the raw response, with `_preload_content=False`, and decodes it itself. Two tests send invented answers through the real client, because a fake returns only what its author expects.

The `note` carries two other answers. For a pod named `ghost` the tool returns no error, but an empty log and the note `No pod named 'ghost' in namespace 'default'.` And if you ask for the previous instance and the API answers 400, the note says: "No previous instance of this container has logs. The container has either never restarted, or its previous log was already rotated away."

> **Watch out.** That second note covers one case too many. The API also answers 400 when a pod has several containers and you name none, or when you mistype the name. With `previous=True`, our tool then talks of a missing log, although the log may be there. So pass `container`, and check its spelling.

### What else is in a log

What a program logs goes through the server to the host, and from there to the model and to whoever runs it. Kubernetes tells developers that an application "must avoid logging the secret data in the clear", and not every application listens. Our server removes nothing. So treat the right to read logs like the right to read what is in them, and grant it namespace by namespace.

> **Think like the adversary.** On paper only: you have no access to the cluster, the server, or the host. All you can do is send requests to the shop's public website. How could a sentence of yours still reach the model?

<details>
<summary>Show the way in</summary>

**Through the log.** Programs often log what they receive: a search word, a file name, the name of a browser. If the website logs your sentence, `get_logs` reads it to the model during the next incident. If it looks like an instruction, the model may follow it.

What the defender learns: no role stops this, because the read is allowed. Our eight tools can then at worst read more and report something wrong. But three more tools in this same server can change the cluster, and the host may have others. Treat log text as untrusted, and let a person approve what follows from it. [Post 11](mcp-011) follows such text through a host.

</details>

## 7. Diagnosing, as a pure function

The reasoning sits in [`diagnose.py`](codebox), in one function, `analyze(pod, events)`. It touches no network. The tools fetch the data and call it. So all twenty-four tests in [`test_diagnose.py`](codebox) hand it invented pods, and they need no cluster, no server, and no event loop.

The function runs ten checks and returns at the first match:

```python
    checks = (
        _check_terminating,
        _check_oom,
        _check_image,
        _check_config,
        _check_unschedulable,
        _check_crash_loop,
        _check_probe_failure,
        _check_failed_phase,
        _check_restarting,
        _check_pending,
    )
```

**The order goes from specific to general.** A container that is killed for using too much memory shows two signs: `CrashLoopBackOff` now, and `OOMKilled` (out of memory) in its previous state. "Crash loop" would send you to the application's log. "Out of memory" sends you to `resources.limits.memory`, the better place to start. So `_check_oom` comes first, and `test_oom_beats_crashloop` holds the order in place.

**Exit codes are translated.** A small table explains the common ones. Codes above 128 are often a signal number plus 128: 137 is signal 9, SIGKILL, often sent by the out-of-memory killer. 139 is a segmentation fault, and 127 usually means that a shell did not find the program. The table calls 128 "an invalid exit argument", but the runtime containerd also records it when a container cannot be started at all. For an unknown code the function says that the application defines it.

The most interesting entry is zero. The program has finished properly, and under `restartPolicy: Always` Kubernetes starts it again all the same. If that keeps happening, it is a crash loop too.

**Two failures look like something else.** Between two crashes, a container really is `running` for a moment. A second rule catches it by three or more restarts and a previous exit code other than zero, and lowers the confidence to `medium`. A pod in phase `Pending` is often just downloading its image. Only together with a `FailedScheduling` event is it a sure case:

```
   running again between back-offs       crash_loop (medium)
   Pending, no events                    pending (low)
   Pending plus FailedScheduling         unschedulable (high)
```

> **Watch out.** The second rule looks neither at the clock nor at readiness. A pod that crashed three times last month and has been healthy since is still a `crash_loop`. One old memory kill even gives `oom_killed`, with high confidence. And after exit code 0 the rule is blind: a pod that is up again after three restarts counts as `healthy`. So check `ready` and `started_at` in `describe_pod`.

### A verdict that you can check

This is the whole answer of `diagnose_pod` for our failing pod:

```json
{
  "pod": "checkout-3c-aaa",
  "namespace": "default",
  "healthy": false,
  "verdict": "crash_loop",
  "confidence": "high",
  "summary": "Container app is in a crash loop.",
  "likely_cause": "Container app has restarted 7 time(s). Its previous instance exited with code 1, which is a generic application error; the log tail almost always names it.",
  "restart_count": 7,
  "findings": [
    { "source": "status.phase", "signal": "phase", "detail": "Running" },
    { "source": "status.containerStatuses[app].state.waiting", "signal": "CrashLoopBackOff", "detail": "back-off 5m0s restarting" },
    { "source": "status.containerStatuses[app].lastState.terminated", "signal": "Error", "detail": "previous instance exited with code 1" },
    { "source": "status.containerStatuses[app].restartCount", "signal": "restarts", "detail": "7" },
    { "source": "events", "signal": "BackOff", "detail": "Back-off restarting failed container app in pod checkout-3c-aaa (seen 42 time(s))" }
  ],
  "next_steps": [
    "get_logs(pod_name='checkout-3c-aaa', container='app', previous=True) is the log that matters; the current instance has usually produced nothing yet",
    "get_events(namespace='default', event_type='Warning')",
    "If the exit code appeared right after a deploy, compare against get_rollout_history"
  ]
}
```

Each finding names its **source**, so that you can check it with one `kubectl` command. The project keeps this promise with one exception. For an init container it also writes `status.containerStatuses[...]`, and there you would look in vain. The entry is in `status.initContainerStatuses`.

> **Find the mistake.** In the namespace `payments`, the container `app` of the pod `ledger-1` is in a crash loop. The model diagnoses it, and then follows the first suggestion word for word: `get_logs(pod_name='ledger-1', container='app', previous=True)`. Compare that call with the table in Section 1. What will the model be told on a real cluster?

<details>
<summary>Show the mistake</summary>

**That there is no such pod.** The suggestion leaves out `namespace`, so `get_logs` looks in `default`. It answers without an error, with an empty log and a note that no pod `ledger-1` exists there. If `default` happens to hold a pod of the same name, it is worse: the model reads the wrong log. Our example above works because its pod lives in `default`.

</details>

And if no check matches? If the pod is in phase `Running` or `Succeeded` and each container is ready or finished, the verdict is `healthy`, with high confidence. Any other pod gets `unknown`, with low confidence and the sentence "Not determined from pod status, container status, or events."

## 8. When this is the wrong tool

**It is not monitoring.** Each tool looks once, when somebody asks. It has no history and raises no alarm. Ask it after your monitoring has said that something is wrong.

**It cannot see inside the application.** Metrics, traces and profiles live in other systems. Nor does any of our tools show the command that a container was started with. For that you need `kubectl`.

**It suits very large namespaces badly.** `list_pods` returns every pod, and four hundred rows fill a lot of context. `find_crash_loops` is made for that case: it looks at all pods and describes only unhealthy ones, ten by default. It also reads the namespace's events only once, so [`diagnosis.py`](codebox) prints `API calls: 2 (list_namespaced_pod, list_namespaced_event)`.

> **Watch out.** The `unhealthy` count of `find_crash_loops` is taken after that limit. With fourteen broken pods and the default limit, it says `unhealthy: 10`. If the count equals the limit, ask again with a higher one, up to 25. The tool also misses a pod that is `1/2` ready while its other container loops with at most three restarts, and it hides a refused request for events.

## 9. Make it run: the project and the scripts behind this post

The project serves stdio, which is what a desktop host starts, and `--context` chooses the cluster from your kubeconfig. Its 132 tests cover this post and post 16, take a few seconds, and need no Kubernetes.

`tests/conftest.py` holds the fake cluster, which `cluster.use()` puts in place of the real one. Two decisions above all make it worth having:

- **It returns real `kubernetes.client` objects,** such as `V1Pod` and `CoreV1Event`. With plain dictionaries, `pod["status"]["phase"]` would pass every test and fail on a real cluster.
- **It raises real `ApiException`s,** so the branches for 404 and 400 meet the exception that the real client throws.

It is still a fake, and it knows only the habits of the real client that we have noticed, such as the form of a log (Section 6). [Post 12](mcp-012) has the general pattern.

Six scripts print what this post quotes. They need no network:

- [`tool_surface.py`](codebox): tools, writing verbs, and versions (`mcp 2.3.0, kubernetes 36.0.3, Python 3.12.12`).
- [`wire_by_hand.py`](codebox): one call over stdio.
- [`event_loop.py`](codebox): the frozen loop, and the threads.
- [`refusals.py`](codebox): four answers that are not complete.
- [`bounded_logs.py`](codebox): the two limits.
- [`diagnosis.py`](codebox): the verdicts.

To try it for real, use a small cluster on your own machine. Create a pod whose command prints a few lines and ends with exit code 1, wait for `CrashLoopBackOff`, and ask a connected host to diagnose it. Then read its log with a small `max_bytes`.

## Case file: the catalogue that was quiet

Now you are the one with the telephone. The library, its people, and its numbers are invented.

It is half past two on the day before the exams. In a public library, two hundred students want books, and the online catalogue has been down for ten minutes. You look after the library's small cluster, with the server from this post and an assistant on a hosted model. You ask how the namespace `library` is doing. `list_pods` reports `total: 6`, `running: 6`, `unhealthy: 0`. In its rows, the pod `catalogue-7f-kq2` shows `ready: 0/1`, `restarts: 3`, and the reason `CrashLoopBackOff`.

> **Case question 1.** "Six running, none unhealthy," says Robin from the front desk. "So it must be the building's network." What do you answer?
>
> - **A.** Agreed. All six pods are running, so the cluster can be crossed off.
> - **B.** The assistant has read old data. We should ask again in an hour.
> - **C.** The catalogue is down in the cluster. Look at its row, not at the count.

<details>
<summary>Check your answer</summary>

**C.** No container of this pod is ready, and it is waiting for its next start. Its phase is `Running` all the same. The count includes a running pod only after more than three restarts, and this one has exactly three.

</details>

You call `diagnose_pod`. The verdict is `crash_loop`, with high confidence. The previous instance ended with exit code 0.

> **Case question 2.** Where do you look now?
>
> - **A.** At which program the container runs. It did its work and stopped, and a catalogue should not stop.
> - **B.** At its memory limit. Something must have killed it.
> - **C.** At the diagnosis itself. A program that ends without an error cannot be in a crash loop.

<details>
<summary>Check your answer</summary>

**A.** Code 0 says that the program finished properly. A web server has no reason to finish, so perhaps this is another program. A kill for memory would show `OOMKilled`, and usually code 137. And C is wrong because Kubernetes restarts a container that keeps finishing like one that keeps failing (Section 7).

</details>

At the end of the previous instance's log stands `import finished, 48210 records`. And `get_rollout_history` shows a new revision, fifteen minutes old. It looks as if somebody has given the catalogue the start command of the nightly import. None of our tools shows that command, so you check it with `kubectl describe pod`, and there it is. You also see no readiness check, so the new pod replaced the working one at once. But further up, the log also says `connecting as catalogue, password=...`, with the real password in it.

> **Case question 3.** What do you do about that password?
>
> - **A.** Lower `max_bytes`, so that the model gets less of the log from now on.
> - **B.** Change the password today, and have the import stop logging it.
> - **C.** Take the right to read `pods/log` out of the role, and the password is safe again.

<details>
<summary>Check your answer</summary>

**B.** The password has already been through the host and to the provider of the model. No setting brings it back, so it counts as known. A changes only how much is read next time. C may protect the next secret. It comes too late for this one.

</details>

<details>
<summary>Close the case</summary>

You ring the person who may deploy, with a report they can check: the pod, the exit code, the end of the log, the new revision, and its start command. They put the old start command back, and the students get their books. Your server has changed nothing, and it did not have to. The password is new before closing time.

</details>

## Common pitfalls

A last look at the traps, each of which you have now met:

1. Calling a synchronous client straight from an `async` tool.
2. Reading the phase, or a summary, and stopping there.
3. Forgetting the init containers.
4. Taking an empty list of events for a quiet hour.
5. Limiting a log by lines only, or with `limitBytes`.
6. Believing the hint or the test, and running the server with more rights than it needs.

## Further reading

- Specification, [*"Tools"*](https://modelcontextprotocol.io/specification/2026-07-28/server/tools), revision 2026-07-28: untrusted annotations, and the text beside structured content. The note quoted in Section 4 is on the [*"Schema"*](https://modelcontextprotocol.io/specification/2026-07-28/schema) page.
- Hungerford, O., Morrow, S., and Chang, L., [*"Tool Annotations as Risk Vocabulary: What Hints Can and Can't Do"*](https://blog.modelcontextprotocol.io/posts/2026-03-16-tool-annotations/) (2026-03-16), Model Context Protocol blog: the theme of Section 4.
- Kubernetes, [*"Pod Lifecycle"*](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/): the phases, the container states, and the restart policy.
- Kubernetes, [*"Debug Running Pods"*](https://kubernetes.io/docs/tasks/debug/debug-application/debug-running-pod/): Section 5 by hand, including `--previous`.
- Kubernetes, [*"Using RBAC Authorization"*](https://kubernetes.io/docs/reference/access-authn-authz/rbac/): roles, and how to name `pods/log` in one.
- Kubernetes, [*"Good practices for Kubernetes Secrets"*](https://kubernetes.io/docs/concepts/security/secrets-good-practices/): the sentence about logging quoted in Section 6.
- [Kubernetes Python client](https://github.com/kubernetes-client/python): the synchronous API that this project wraps, its asyncio sibling `kubernetes.aio`, and the description of `limitBytes`.
- [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk), release 2.3.0: `MCPServer`, `ToolError`, and the in-memory `Client`.

## What to read next

- **[Post 16 - Project 2: Safe remediation with approval](mcp-016):** the other half of this server, where three tools can change the cluster, and none does so before a person has seen the exact change.
- **[Post 14 - Project 1: Writes, transactions, and an audit trail](mcp-014):** the same step from reading to writing on a database, with the audit trail that this project does not have.
