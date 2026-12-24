# 12 - Testing and debugging MCP

> **TL;DR.** Your tests pass, and a user says that your server is broken. Both can be true, because a test sees only its own level. In this post we put a real client of the Model Context Protocol (MCP) next to a real server in one process, and test what a model is given: descriptions, results, and questions. Then we read the messages on the wire, and we meet tests that pass and prove almost nothing.

![Three stacked panels with the same two boxes in each, so that only what lies between the boxes changes. Level 1, unit tests: a test calls your function, with nothing between them. Level 2, in-memory protocol tests: a client and a server exchange messages across a dashed line, in one process and without a pipe. Level 3, a live host: the same exchange crosses a double line between two processes. Each panel lists two things that the level catches and two that it cannot see, and gives its cost: 23 tests in 1.35 seconds, 28 tests in 1.53 seconds, and minutes by hand.](diagrams/01-three-levels-of-test.svg)

*Three levels of test. What lies between the two boxes decides what each one can see.*

<details>
<summary>In a hurry? The whole post in one minute</summary>

Reading the full post? Leave this closed, because it gives away the answers.

- **Test at three levels.** Unit tests see your functions. `Client(server_object)` sees what the server publishes and returns. Only a real server process shows a stray `print()` or a wrong start command.
- **The protocol level is cheap.** 28 tests with a real client took about as long as 23 plain function tests.
- **Open the client inside the test.** With `pytest-asyncio`, a client from a yield fixture gives `2 passed, 2 errors`, because another task closes it.
- **Test what is published.** A missing output schema raises nothing, so assert that it is there. Compare the whole set of parameters, so that no hidden one leaks.
- **Play the user with a callback.** Test yes, no, decline, and cancel, and look at what happened. All four come back with `isError: false`.
- **A failed call hides in two places:** an `error` object, and an ordinary result with `isError: true`. Read `resultType` first, then `isError`.
- **Your tests share your misunderstandings.** The conformance suite was written by somebody else, and that is its value.

**Have ten minutes?** Read [Section 4](#4-two-rules-that-make-async-tests-work) for the errors after a pass, [Section 5](#5-assert-on-the-schema-not-just-the-result) for the tests to copy, and [Section 7](#7-reading-a-wire-trace) for the trace.

</details>

> **Before you start.**
>
> **Prerequisites:** [Post 10 - Building your own MCP client](mcp-010).
>
> **Safe to skip?** You can skip this post if you can test a server in memory with the Python SDK's `Client`, assert on what `tools/list` publishes, answer a server's question from a test in every possible way, and tell an `isError` result from a JSON-RPC error in a trace.
>
> **After reading, you will be able to:**
>
> - Write in-memory protocol tests that drive a real client against a server object, with no subprocess, socket, or host.
> - Assert on the published schema so that a tool publishing no output schema fails a test.
> - Drive an elicitation round trip through accept, decline, and cancel with no human in the loop.
> - Read a wire trace and find the two places a failed tool call hides.

---

## 1. The question: the server works and the host says it does not

It is the morning of a concert, and a piano tuner sits alone in the hall. One key is struck, then the next, then the next. By noon, every one of the 88 notes is right.

In the evening the pianist plays the first loud chord, and somewhere a lamp begins to buzz.

The tuner made no mistake. The buzz is in none of the keys. It is in the hall, and you cannot hear it while you strike one key at a time.

The author of a server gets the same kind of news, and it rarely comes with a stack trace. "The server is broken." Or: "The model keeps saying it can't find the tool." Yet the server runs on the author's machine, and the unit tests of its functions pass.

A tool is more than its function. It is a function, a published schema, and the shape of a result, and the software development kit (SDK) makes the last two for you. Both can be wrong without a sound. [Post 06](mcp-006) had the sharpest example: a tool that published `outputSchema: null` and sent the model the memory address of an object as its answer.

Many authors never test that part, because the obvious way looks expensive: start the server as a child process, speak JSON-RPC to it over standard input and output (stdio), wait, and clean up. There is a cheaper way, and this post rests on it. From [`test_server.py`](codebox) in the project of [post 05](mcp-005):

```python
    async with Client(mcp) as c:
        tools = (await c.list_tools()).tools
```

`Client(mcp)` connects a real client straight to the server object. The request still goes through the server's own handlers, so the schemas, the checks, the results, and the questions to the user are all real. **How far can we test a server like any other library, and what do we still not hear?**

## 2. Three levels, and what each one catches

For each level, ask what it cannot see.

| Level | What it drives | Catches | Cannot see |
|---|---|---|---|
| **1. Unit** | your own functions, without MCP | ranking, parsing, clamping, validation, every branch of your logic | the schema, the shape of the result, anything the SDK generates |
| **2. In-memory protocol** | `Client(server_object)` | published schemas, annotations, `isError`, structured content, matching of resource addresses, questions to the user, capability errors | the transport, stray writes to standard output, packaging, the host's configuration |
| **3. Live host** | the real server process in a real host | stray writes, the start command, the configuration file, packaging, what a model does with your descriptions | whatever you did not try: it is manual, slow, and not repeatable |

Level 2 is the easiest to skip, and it costs less than it looks. In the knowledge-base project of [post 23](mcp-023), the search code does not import the SDK. So [`test_index.py`](codebox) is pure level 1, and [`test_server.py`](codebox) is pure level 2:

```text
tests/test_index.py    23 passed in 1.35s
tests/test_server.py   28 passed in 1.53s
```

The seconds change from run to run and from machine to machine. What matters is that they are close: no process has to start, so the protocol adds little.

Level 3 remains, because some bugs live between two processes. Levels 1 and 2 have only one.

> **Watch out.** Under stdio, standard output belongs to the protocol, and a server must not write anything else to it. While it serves, the SDK diverts other writes. Two kinds slip through: text written out before the start, such as a flushed banner, and text left in Python's buffer, as a plain `print()` often is, which arrives at the exit. The SDK's client then logs `Failed to parse JSONRPC message from server` ([post 04](mcp-004)). An in-memory client reads no pipe, so your tests stay green.

So run the server in a real host before you publish it, and do not try to make that your regression suite.

## 3. In memory, with `Client(server_object)`

What does the client send? [`wire_trace.py`](codebox) starts the server of post 05 over HTTP and records the messages of the SDK's own `Client`. This is the body of one call:

```json
{
  "jsonrpc": "2.0",
  "id": 2,
  "method": "tools/call",
  "params": {
    "name": "find_process",
    "arguments": {
      "name": "zzz-no-such-process",
      "limit": 1
    },
    "_meta": {
      "io.modelcontextprotocol/protocolVersion": "2026-07-28",
      "io.modelcontextprotocol/clientInfo": {
        "name": "mcp",
        "version": "0.1.0"
      },
      "io.modelcontextprotocol/clientCapabilities": {}
    }
  }
}
```

It has `id` 2 because `server/discover` came first. There is no handshake and no session, so each request carries its revision and its capabilities. `clientCapabilities` is empty here, because this client was built without a callback for questions. That will matter in Section 6.

In memory, `Client` builds the same requests and hands them straight to the server's handler. It skips the serialisation, the JSON-RPC framing, and the pipe. As in [post 10](mcp-010), the type of the argument decides which connection you get. [`targets.py`](codebox) opens one server in three ways:

```python
    targets = [
        ("in memory", Client(mcp)),                                     # the server object, level 2
        ("stdio", Client(StdioServerParameters(                         # a subprocess, level 3
            command=sys.executable, args=["-m", "system_info"], cwd=str(SRC), env=QUIET))),
        ("HTTP", Client(url)),                                          # a running HTTP server
    ]
```

```
in memory  server='system-info' revision=2026-07-28 tools=['find_process', 'get_system_info', 'terminate_process', 'watch_cpu']
stdio      server='system-info' revision=2026-07-28 tools=['find_process', 'get_system_info', 'terminate_process', 'watch_cpu']
HTTP       server='system-info' revision=2026-07-28 tools=['find_process', 'get_system_info', 'terminate_process', 'watch_cpu']
```

### A complete test

The test files need one setting, in `pyproject.toml`:

```toml
[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["tests"]
```

It belongs to the plugin `pytest-asyncio`, and lets a bare `async def test_...` run without a decorator. After that, a protocol test is a few lines:

```python
async def test_system_snapshot_is_structured():
    async with Client(mcp) as c:
        result = await c.call_tool("get_system_info", {})
        assert result.result_type == "complete"
        data = result.structured_content
        assert 0 <= data["cpu_percent"] <= 100
        assert 0 <= data["memory_percent"] <= 100
        assert data["memory_total_gb"] > 0
```

A unit test could not check any of this: the call was finished and did not ask a question, the result carried data, and the data has the promised keys.

> **Tip.** Write `Client(mcp, raise_exceptions=True)` in your tests, as the SDK's [testing guide](https://py.sdk.modelcontextprotocol.io/v2/get-started/testing/) does. When a prompt function crashed in our trial, the test saw only `Internal server error`. With the flag it saw `Error rendering prompt broken`. A crash inside a tool looks the same either way: a result with `isError: true`.

### Where the seconds go

> **Predict first.** The server of post 05 has 22 tests, and they take 5.38 seconds. The 28 tests of the knowledge base took 1.53. Neither suite starts a process. Where do the extra seconds go?
>
> - **A.** Into opening connections, each with a discovery.
> - **B.** Into the server's own tools.
> - **C.** Into JSON-RPC, because this server sends longer messages.

<details>
<summary>Check your prediction</summary>

**B.** `pytest --durations=3` puts `test_watch_cpu_returns_one_sample_per_second` first, at about two seconds. `watch_cpu` takes one sample per second, and `get_system_info` measures for half a second. It cannot be A, because the other suite opened 28 connections in 1.53 seconds. Nor can it be C, because an in-memory client skips the JSON-RPC framing.

</details>

So if an in-memory suite is slow, look at your own code first. Each project runs its suite with `uv run --extra dev pytest -q`. The server's:

```text
......................                                                   [100%]
22 passed in 5.38s
```

The 93 tests of the client and host from [post 10](mcp-010):

```text
........................................................................ [ 77%]
.....................                                                    [100%]
93 passed in 16.91s
```

Those that open a connection use the real server of post 05, in memory. The project depends on it, because a server made up for the test would share the author's assumptions about servers.

## 4. Two rules that make async tests work

Both rules come from one fact that you know from post 10: a client contains task groups of the library `anyio`, and **a task group has to be left by the task that entered it.**

### Do not hand the client over from a yield fixture

Every protocol test starts with the same line, `async with Client(mcp) as c:`. An experienced tester moves such a line into a fixture. [`yield_fixture.py`](codebox) writes a test file that does so:

```python
@pytest.fixture
async def client():
    async with Client(mcp) as c:
        yield c          # every test in the file now errors
```

> **Predict first.** Two ordinary tests use this fixture. One lists the tools, the other calls one, and both do everything right. `pytest-asyncio` runs the set-up of a fixture, the test, and the clean-up as three separate tasks. What does pytest report?
>
> - **A.** `2 passed`
> - **B.** `2 failed`
> - **C.** `2 passed, 2 errors`

<details>
<summary>Check your prediction</summary>

**C.** During the tests the connection is open and works, so both pass. The trouble comes afterwards, when the clean-up leaves the client's block in another task than the one that entered it. B would mean that the test bodies failed, and they did not.

</details>

```
ERROR test_yield_fixture.py::test_list_tools - RuntimeError: Attempted to exi...
ERROR test_yield_fixture.py::test_call_a_tool - RuntimeError: Attempted to ex...
2 passed, 2 errors
first teardown error: RuntimeError: Attempted to exit cancel scope in a different task than it was entered in
```

The message names neither MCP nor your server, so you start searching in the wrong file. Read the last line of pytest's summary first: "errors" beside "passed" points at set-up or clean-up.

![Two panels with two lanes each, one for the fixture and one for the test. Left, a yield fixture: task 1 enters the client in the fixture lane, task 2 runs the test body in the test lane, and task 3 leaves the client in the fixture lane, which raises an error. Right, the client is opened in the test body: one task enters it, runs the test, and leaves it, and the fixture lane is empty. Below, an error that is raised inside the client block arrives as three nested boxes: the original error inside an ExceptionGroup inside another ExceptionGroup.](diagrams/03-one-task-group.svg)

*Above, who closes the client. Below, what happens to an error on its way out.*

The repair is to open the client in the test body. The same two tests, written that way, print `2 passed`. In the project it looks like this:

```python
async def test_every_tool_declares_annotations():
    async with Client(mcp) as c:
        for tool in (await c.list_tools()).tools:
            assert tool.annotations is not None, f"{tool.name} has no annotations"
            assert tool.annotations.read_only_hint is not None
```

It is repetitive, and worth it. The three protocol suites of this series explain the reason at the top of the file, for the next person who wants to tidy up. What a fixture can share is anything that is not an open connection: a loaded document collection, a temporary directory, a stand-in for a web service.

> **Good to know.** The SDK's testing guide does use a yield fixture, and there it works. Its tests are marked `@pytest.mark.anyio` and run under anyio's own pytest plugin, which kept set-up, test, and clean-up in one task when we tried it. So the rule belongs to `pytest-asyncio`. If you copy a fixture, check which plugin runs it.

### An error that leaves the block arrives wrapped

[Post 10](mcp-010) showed the second effect: an error that leaves the client block is packed into an `ExceptionGroup`. In a test this means that `pytest.raises(ZeroDivisionError)` around the block does not match. [`exception_group.py`](codebox) shows that the group holds another group. One level of unpacking is not enough, which is why post 10's helper `flatten` goes all the way down.

<details>
<summary>Show the script, its output, and a test that unpacks the group</summary>

```python
    try:
        async with Client(mcp) as c:
            await c.list_tools()
            raise ZeroDivisionError("boom")
    except ZeroDivisionError:
        print("A: caught as ZeroDivisionError")
    except BaseException as exc:
        print(f"A: caught as {type(exc).__name__}: {exc}")
        print(f"A: .exceptions -> {getattr(exc, 'exceptions', None)}")
```

```
A: caught as ExceptionGroup: unhandled errors in a TaskGroup (1 sub-exception)
A: .exceptions -> (ExceptionGroup('unhandled errors in a TaskGroup', [ZeroDivisionError('boom')]),)
B: group layers above the error: 2
```

From [`test_client.py`](codebox) in the client project:

```python
    with pytest.raises(BaseException) as excinfo:
        async with open_connection(spec()) as conn:
            captured = conn
            await conn.list_tools()
            raise ZeroDivisionError("boom")

    assert any(isinstance(e, ZeroDivisionError) for e in flatten(excinfo.value))
```

From Python 3.11 on, `except*` looks into the group, and the script prints `D: except* ZeroDivisionError matched; leaves: [ZeroDivisionError('boom')]`. The projects also support Python 3.10, which has no `except*`, so their tests use `flatten`.

</details>

A plain `assert` that fails inside the block is wrapped too, and there it does no harm. pytest still names the real failure: `FAILED test_failing.py::test_a_tool_that_is_not_there - AssertionError("reboo...`. Only code that catches one type of error has to unpack. That includes your host, where an `except ConnectionError` around the block does not run.

## 5. Assert on the schema, not just the result

A test that calls a tool and checks the answer shows that the function works. It does not show that a model can find the tool, fill it in, or read what comes back. That depends on what the server publishes. The next four tests are worth having in almost every server.

### Every tool publishes an output schema

This test exists because of the silent failure in [post 06](mcp-006). The SDK builds the output schema from the annotations in the body of the return class. A class that assigns its attributes only in `__init__` has none, and annotating the parameters of `__init__` does not help. The schema becomes `null`, without an exception, a warning, or a line in the log.

```python
async def test_every_tool_publishes_an_output_schema():
    """A missing output schema is a silent failure, so assert on it."""
    async with Client(mcp) as c:
        tools = (await c.list_tools()).tools
        assert tools, "server registered no tools"
        for tool in tools:
            assert tool.output_schema is not None, f"{tool.name} has no output schema"
```

[`schema_assertions.py`](codebox) runs this check on our server and on three small bad ones:

```
the post 05 server (system-info)     passed
a server that registered nothing     FAILED  AssertionError: server registered no tools  (2 group layers)
a return class with no annotations   FAILED  AssertionError: snapshot has no output schema  (2 group layers)
a tool returning a content block     FAILED  AssertionError: summary has no output schema  (2 group layers)
```

The second line is why `assert tools` stands before the loop: a loop over an empty list passes. The third is the bug itself. To repair it, return a dataclass, a `TypedDict`, or a Pydantic model. With `structured_output=True` on the tool, such a class fails at registration.

The fourth line is a choice, not a bug. Since SDK release 2.1.0, a tool that is annotated to return a content block publishes no output schema unless you pass `structured_output=True`. If your tool returns prose on purpose, put its name on a list of exceptions, and keep the test strict for all others.

### Every tool declares its annotations

A host may read them when it decides whether to ask the user. A client must treat them as untrusted unless the server is trusted, says the [Tools page](https://modelcontextprotocol.io/specification/2026-07-28/server/tools). So this test protects nobody. It catches your own omission.

```python
async def test_destructive_tool_is_marked_destructive():
    async with Client(mcp) as c:
        tools = {t.name: t for t in (await c.list_tools()).tools}
        ann = tools["terminate_process"].annotations
        assert ann.destructive_hint is True
        assert ann.read_only_hint is False
```

### The user's approval stays out of the schema

This is the security test. `terminate_process` has a parameter `approval`, which the server fills in by asking the user ([post 08](mcp-008)). If it reached the published schema, a model would be invited to supply an approval of its own.

```python
async def test_resolved_parameter_is_hidden_from_the_model():
    """The approval parameter must not appear in the published schema.

    If it did, a model could supply its own approval and the confirmation step
    would be decorative.
    """
    async with Client(mcp) as c:
        tools = {t.name: t for t in (await c.list_tools()).tools}
        props = tools["terminate_process"].input_schema["properties"]
        assert set(props) == {"pid"}
```

The script prints `published properties: ['pid']` and `set(props) == {'pid'}: True`.

> **Watch out.** Do not shorten this to `assert "approval" not in props`. That line passes today. It will also pass next year, when somebody adds a second hidden parameter and that one leaks. Name everything that may be published, and whatever is new has to get past the test.

### A client that only knows tools loses nothing

Some hosts show tools and no resources. The knowledge base claims to work with them too, so the claim is a test. For each resource it reads the text, fetches the same thing through a tool, and compares. If you add a resource without a tool that reaches it, the suite fails.

<details>
<summary>Show the test</summary>

From [`test_server.py`](codebox) in the project of post 23:

```python
    async with Client(mcp) as c:
        for resource in (await c.list_resources()).resources:
            uri = str(resource.uri)
            via_resource = (await c.read_resource(uri)).contents[0].text

            if uri == "knowledge://index":
                # Covered by list_topics, which returns the same facts as data
                # rather than as Markdown, so compare on content not on bytes.
                topics = (await c.call_tool("list_topics", {})).structured_content
                for topic in topics["topics"]:
                    assert f"knowledge://doc/{topic['slug']}" in via_resource
                continue

            slug = uri.rsplit("/", 1)[-1]
            via_tool = (
                await c.call_tool("get_doc", {"slug": slug})
            ).structured_content["text"]
            assert via_tool == via_resource, f"{uri} is not reachable through get_doc"
```

</details>

### One test about the files

> **Predict first.** The knowledge base reads its handbook from a directory when it starts. You install it on a new machine and forget to copy that directory. A model searches for "failover". What does it get?
>
> - **A.** An ordinary result that found nothing.
> - **B.** A result with `isError: true`.
> - **C.** Nothing, because the server does not start.

<details>
<summary>Check your prediction</summary>

**A.** The server indexes zero documents and starts. It does write a warning to its log, which the model never sees. The search works perfectly on an empty collection: `isError` is `false`, and there are no hits. B and C would be kinder, because somebody would notice.

</details>

From outside, this looks like bad ranking, and you could lose an afternoon in the search code. The most useful test in [`test_index.py`](codebox) has nothing to do with the protocol:

```python
def test_the_corpus_is_actually_committed(corpus):
    """The corpus is part of the deliverable, not a thing the reader supplies.

    A server that starts cleanly and answers every search with nothing looks
    exactly like a ranking bug and is usually a missing directory. This test is
    here so that failure mode can never reach a reader.
    """
    assert len(corpus) >= 5, "knowledge/ should contain the committed handbook"
    slugs = {d.slug for d in corpus}
    assert {"onboarding", "runbooks", "architecture", "faq", "snippets"} <= slugs
```

## 6. Testing the multi-round trip without a human

Some tools ask the user before they act. The server answers with `input_required`, and the client collects the answer and calls again. [Post 08](mcp-008) calls this a Multi Round-Trip Request (MRTR). In a test, the user is a callback. The tests of post 05 wrap it in a helper:

```python
def answering(action: str, content: dict | None = None, seen: list | None = None):
    """A client whose user always responds to elicitation the same way."""

    async def callback(context, params):
        if seen is not None:
            seen.append(params.message)
        return ElicitResult(action=action, content=content)

    return Client(mcp, elicitation_callback=callback)
```

> **Find the mistake.** With this helper, a colleague tests that a "no" is respected:
>
> ```python
> async def test_a_no_is_respected():
>     async with answering("decline") as c:
>         result = await c.call_tool("terminate_process", {"pid": 4242})
>         assert result.is_error is False
> ```
>
> It passes. Which broken server would pass it too?

<details>
<summary>Show the mistake</summary>

**A server that ignores the "no" and ends the process.** The flag says that the call did not fail. It does not say what was done. Assert on what the tool reports, or better, on what it did: replace the part that acts with a stand-in, and check that nothing reached it.

</details>

The project's tests look at the text of the result:

```python
async def test_declining_does_not_terminate():
    async with answering("decline") as c:
        result = await c.call_tool("terminate_process", {"pid": 999999})
        assert "declined" in result.content[0].text.lower()


async def test_cancelling_does_not_terminate():
    async with answering("cancel") as c:
        result = await c.call_tool("terminate_process", {"pid": 999999})
        assert "dismissed" in result.content[0].text.lower()


async def test_answering_no_does_not_terminate():
    async with answering("accept", {"confirm": False}) as c:
        result = await c.call_tool("terminate_process", {"pid": 999999})
        assert "answered no" in result.content[0].text.lower()
```

A fourth test accepts with `{"confirm": True}`. Process `999999` does not exist, so even the yes harms nobody. [`mrtr_without_human.py`](codebox) prints all four:

```
accept {"confirm": true}   complete  isError=false  No process with pid 999999 is running.
accept {"confirm": false}  complete  isError=false  Not terminated. The user answered no for process 999999.
decline                    complete  isError=false  Not terminated. The user declined to confirm ending process 999999.
cancel                     complete  isError=false  Not terminated. The confirmation was dismissed for process 999999.
```

By hand, most people try only the first. The other three are where a server ends something that it should not, or crashes because `content` is missing. Guard the second row above all: `accept` means that the form came back, and here the answer in it is no.

### The client that cannot be asked

As post 10 explained, passing a callback is also what declares that a user can be asked. Without one, the server refuses before it asks:

```
arrived inside 2 ExceptionGroup layer(s)
MCPError: Client did not declare the form elicitation capability required by resolver 'system_info.interactive:_confirm_terminate'
code -32021, data {"requiredCapabilities": {"elicitation": {"form": {}}}}
```

It deserves a test, because users will report it as "the tool is broken". The client project has one. Its connection wrapper turns the error into a failed outcome:

```python
async def test_without_an_elicitation_callback_the_call_fails_cleanly():
    """Passing a callback is what declares the capability.

    Connect without one and the server refuses before it ever asks, with
    -32021. That surfaces here as a raised MCPError, which the connection
    wrapper turns into a failed outcome rather than a crash.
    """
    async with open_connection(spec()) as conn:
        outcome = await conn.call_tool("terminate_process", {"pid": 999999})

        assert outcome.ok is False
        assert "elicitation" in outcome.for_model().lower()
```

### Count the questions

The function that builds the question is called a resolver, and the SDK runs it again in every round. If the text has changed, for example because it contains the time, the answer no longer counts and the user is asked again. Post 08 ran into the end of that: after ten rounds the client gives up with `InputRequiredRoundsExceededError`. To the user it looks as if the answer was ignored. A test finds it by counting:

```python
async def test_the_question_is_asked_once_and_names_the_process():
    """The elicitation message must be derived only from the arguments.

    A question that varied between rounds would never match its recorded
    answer, and the call would never converge.
    """
    seen: list[str] = []
    async with answering("decline", seen=seen) as c:
        await c.call_tool("terminate_process", {"pid": 4242})

    assert len(seen) == 1
    assert "4242" in seen[0]
```

One question means that the answer was accepted. For process `999999`, the script prints `questions: 1` and `text: Terminate process 999999 (unknown)? This cannot be undone.` Everything in that text comes from the arguments, or from a lookup with them. The script also prints the limit, `input_required_max_rounds: 10`.

## 7. Reading a wire trace

Sometimes the tests pass and the host still misbehaves. Then somebody has to read the messages. It goes faster if you read the fields in a fixed order.

![A client sends one tools/call request to a server. The request is printed with its headers and its body, and four numbered notes name the checks in order: the protocol version in the header and in the body, the client capabilities, the name in the header and in the body, and the arguments against the published schema. Below are three possible responses: a success with isError false, a failure with isError true, on which nothing raises, and a JSON-RPC error object without a result, on which the client raises.](diagrams/02-annotated-wire-trace.svg)

*One request, and three responses. Two are failures, and only one of them looks like one. The figure uses an example tool of the specification.*

### The request: four checks

[`wire_trace.py`](codebox) also prints the headers of the call from Section 3. Their names are case-insensitive, and the SDK writes them in lower case:

```http
accept: application/json, text/event-stream
content-type: application/json
mcp-protocol-version: 2026-07-28
mcp-method: tools/call
mcp-name: find_process
```

Then the script posts five requests by hand, each wrong in one way. Every answer is HTTP `400` or `404`, without a `result`. Check these four things in order:

1. **The revision, in the header and in `_meta`.** The two must match, says the [Streamable HTTP page](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http), and a server must reject a mismatch with `400 Bad Request` and `HeaderMismatch`. With `2025-11-25` in `_meta` only, ours answers `{"code": -32020, "message": "mcp-protocol-version header does not match the request envelope's protocol version"}`.
2. **The capabilities in `_meta`.** They are sent again with every request, because a server must not infer them from an earlier one. If `elicitation` is missing, a tool that asks fails with `-32021`.
3. **The name, in `Mcp-Name` and in `params.name`.** A load balancer can route by the header without reading the body, so the server has to compare the two. A header with `get_system_info` over a call to `find_process` gets `{"code": -32020, "message": "mcp-name header does not match the request body's 'name' parameter"}`. If a tool marks a property with `x-mcp-header`, the client repeats it as `Mcp-Param-{Name}`, and the same rule holds. Our server marks none.
4. **The arguments, against `inputSchema`.** Do not compare them with your Python function. The model saw only the schema.

Two more answers are worth recognising. A request without `_meta` gets `-32602` and `params._meta must be an object carrying the required 'io.modelcontextprotocol/protocolVersion' and 'io.modelcontextprotocol/clientCapabilities' envelope keys`. An unknown method gets HTTP `404` and `{"code": -32601, "message": "Method not found", "data": "tools/run"}`.

> **Find the mistake.** A colleague writes a client by hand. Its header says `MCP-Protocol-Version: 2025-11-25`, and its `_meta` says `2026-07-28`. Our server answers HTTP `400` with `{"code": -32600, "message": "Bad Request: Missing session ID"}`. "So the server wants a session," they say, and start to build one. What should they repair?

<details>
<summary>Show the mistake</summary>

**The header, which is the first check.** The error names a session, and the fault is the revision. `mcp==2.3.0` believes the header, and passes the request to its support for older clients, which expects a session. By the specification you would expect `-32020` here. So when a message sends you somewhere odd, go through the four checks before you follow it.

</details>

### The response: `resultType`, then `isError`

`"input_required"` means that this request is finished and the server waits for a new one with the answers. `"complete"` means that the call is over, and says nothing about success. This is the answer to the call from Section 3, with HTTP `200`:

```json
{
  "jsonrpc": "2.0",
  "id": 2,
  "result": {
    "content": [
      {
        "text": "{\n  \"query\": \"zzz-no-such-process\",\n  \"total_matches\": 0,\n  \"returned\": 0,\n  \"processes\": []\n}",
        "type": "text"
      }
    ],
    "isError": false,
    "resultType": "complete",
    "structuredContent": {
      "query": "zzz-no-such-process",
      "total_matches": 0,
      "returned": 0,
      "processes": []
    },
    "_meta": {
      "io.modelcontextprotocol/serverInfo": {
        "name": "system-info",
        "version": ""
      }
    }
  }
}
```

The text repeats `structuredContent` for clients that do not read data. The `version` is empty because the project never sets one.

**A failure hides in one of two places.** The first is easy to see: an `error` object with a numeric `code`, and no `result` at all. All five requests by hand ended there, and the SDK's client raises an exception for it.

The second is the one from post 10: a normal result with `isError: true`. Here the client sent a text where `find_process` takes a whole number, and the answer came with HTTP `200`:

```json
{
  "jsonrpc": "2.0",
  "id": 4,
  "result": {
    "content": [
      {
        "text": "Error executing tool find_process: 1 validation error for find_processArguments\nlimit\n  Input should be a valid integer, unable to parse string as an integer [type=int_parsing, input_value='not-a-number', input_type=str]\n    For further information visit https://errors.pydantic.dev/2.14/v/int_parsing",
        "type": "text"
      }
    ],
    "isError": true,
    "resultType": "complete",
    "_meta": {
      "io.modelcontextprotocol/serverInfo": {
        "name": "system-info",
        "version": ""
      }
    }
  }
}
```

That is as the Tools page wants it, so that the model can read the reason and correct itself. But a client that only catches exceptions notices nothing, and hands the error text to the model as the answer. The client project folds both places into one outcome with `read_result`. The test `test_the_raw_result_would_have_looked_successful` guards it, and post 10 shows both.

> **Watch out.** Do not write your tests from the specification alone. The Tools page lists an unknown tool among the protocol errors, with the code `-32602`. This SDK returns a result: `no_such_tool: raised nothing; result_type='complete' is_error=True`, with the text `Unknown tool: no_such_tool`. A test that waits for an exception fails here ([post 06](mcp-006)).

<details>
<summary>Show what the flag accepts in Python</summary>

[`result_flags.py`](codebox) prints `field annotation: <class 'bool'>`. The default is `False`. Passing `None` raises a `ValidationError` with `Input should be a valid boolean`. A result that arrives without `isError` reads as `is_error=False`, and the specification treats a missing flag as `false` too.

</details>

## 8. The Inspector

The Inspector is the MCP project's own developer client. It lists what a server offers, calls tools with typed arguments, and shows the messages. By default it opens a page in your browser. It needs a recent Node.js, and runs through `npx`:

```bash lesson
npx @modelcontextprotocol/inspector
```

The Python SDK can start it for a server in a single file. Its help describes the command as "Run an MCP server with the MCP Inspector.":

```bash lesson
uv run mcp dev server.py
```

We did not run either command for this post, because nothing else in the series needs Node.js. Flags and screens change quickly, so look at the [Inspector's documentation](https://modelcontextprotocol.io/docs/tools/inspector) before you follow a tutorial, this one included.

Use it for what a test suite is bad at: reading a description the way a model would, noticing a typo in a list of choices, watching a form appear. That is level 3 work, by hand.

Part of level 3 can also be scripted. With `--cli`, the Inspector sends one request, such as `--method tools/list`, prints the answer, and ends with an exit code that says what went wrong. It can start your server as a real process, so a wrong start command shows up, which no in-memory test can see.

> **Watch out.** The Inspector starts programs on request. In versions before 0.14.1, anybody who could get a request to it could, without a login, run commands on the developer's machine (CVE-2025-49596, rated 9.4, critical). Today it listens on your own machine only, and wants a token that is new at each start. Keep it up to date, leave both protections on, and do not expose it to a network.

## 9. The conformance suite

Your tests check that the server does what you meant. They cannot check that you understood the specification, because you wrote both the server and the tests. A tuner whose tuning fork is wrong tunes every key to the wrong note, and hears nothing odd.

The [conformance suite](https://github.com/modelcontextprotocol/conformance) is somebody else's tuning fork. The MCP project maintains it. It plays the other side, for a server or for a client, and checks the behaviour and the messages against the specification. This checks a server that is already running over HTTP:

```bash lesson
npx @modelcontextprotocol/conformance server --url http://localhost:3000/mcp
```

It needs Node.js too, so we did not run it either. It matters most if you write a client or a host. A server has to be right about its own tools. A client has to be right about whatever the servers that it meets may do.

The suite keeps growing, so a newer version can fail a server that you did not change. That makes it a check for a release more than for every commit. The option `--requirements 2026-07-28` fixes the set to what that revision required when it came out.

## 10. Continuous integration, and ground truth

### Run the suites on every push

Levels 1 and 2 need no services, no containers, and no network. So continuous integration (CI) can run them each time. This workflow is a sketch for a repository with one folder per project under `code/`. The series does not ship it, and we have not run it:

```yaml
# .github/workflows/test.yml
name: test
on: [push, pull_request]
jobs:
  pytest:
    runs-on: ${{ matrix.os }}
    strategy:
      matrix:
        os: [ubuntu-latest, windows-latest]
        python: ["3.10", "3.13"]
        project: [05-first-server, 10-mcp-client]
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v5
      - run: uv run --extra dev --python ${{ matrix.python }} pytest -q
        working-directory: code/${{ matrix.project }}
```

`uv run` creates each project's environment by itself, so there is no separate install step and no `PYTHONPATH`. The two versions are the oldest that the projects support (`requires-python = ">=3.10"`) and a later one.

> **Tip.** Put Windows into the matrix even if nobody on your team uses it. Paths, console encodings, line endings, and the way a process ends all differ there. Sooner or later a server that has only run on Linux meets a Windows user. The `\r` at the end of the stray line in [post 04](mcp-004) is one small example.

### Let a script write the numbers

Whatever a document says about your server should come from a script. [`capture.py`](codebox) lists what the server publishes, and prints it as Markdown. This is its core:

```python
    async with Client(mcp) as c:
        for t in (await c.list_tools()).tools:
            props = ", ".join((t.input_schema or {}).get("properties", {})) or "none"
            out = "yes" if t.output_schema else "**null**"
            ann = t.annotations
            read_only = hint(ann.read_only_hint if ann else None)
            destructive = hint(ann.destructive_hint if ann else None)
            print(f"| `{t.name}` | {props} | {out} | {read_only} | {destructive} |")
```

For the server of post 05 it prints:

```
| Tool | Input properties | Output schema | readOnlyHint | destructiveHint |
|---|---|---|---|---|
| `get_system_info` | none | yes | true | false |
| `find_process` | name, limit | yes | true | false |
| `terminate_process` | pid | yes | false | true |
| `watch_cpu` | seconds | yes | true | false |

Resources: `system://processes/top`
Resource templates: `system://disk/{disk}`
Prompts: `diagnose_performance`
```

None of it depends on what the machine is doing, so you can save the output in a file such as `surface.md`, and commit it. If an output schema disappears, a reviewer sees `**null**` in the pull request. If `approval` leaks, the `pid` cell changes. And if a document and this file disagree, the document is wrong.

## 11. Make it run: the suites and the scripts behind this post

The three suites are in the [code panel](codebox): 22 tests for the server of [post 05](mcp-005), 93 for the client and host of [post 10](mcp-010), and 51 for the knowledge base of [post 23](mcp-023), 23 in [`test_index.py`](codebox) and 28 in [`test_server.py`](codebox).

Eight scripts print the other output in this post. Press Run on any of them. Each took less than twenty seconds, stops whatever it started, and ends no real process. None needs a host, or a network beyond your own machine.

- [`targets.py`](codebox): one `Client`, three ways to connect (Section 3).
- [`wire_trace.py`](codebox): the recorded messages, and five wrong requests (Sections 3 and 7).
- [`yield_fixture.py`](codebox): the fixture, its repair, and a failing `assert` (Section 4). It runs pytest in a temporary directory, so your own settings play no part.
- [`exception_group.py`](codebox): what leaves the client block (Section 4).
- [`schema_assertions.py`](codebox): one good server, three bad ones (Section 5).
- [`mrtr_without_human.py`](codebox): four answers, no callback, one question (Section 6).
- [`result_flags.py`](codebox): failures that raise nothing (Section 7).
- [`capture.py`](codebox): what the server publishes, as Markdown (Section 10).

They ran with `mcp[cli]==2.3.0`, `psutil`, `httpx<1`, `pytest`, and `pytest-asyncio`. If you build the server of post 05 yourself, give a copy of it a tool whose return class has no annotations in its body, and watch the schema test fail.

## Case file: the rays that were fed twice

The aquarium in this case is invented. It belongs to a city, and its keepers feed the fish with the help of an assistant. The tool `feed_tank(tank)` asks the keeper first: "Feed the ray tank 300 g?" After a yes, a machine above the tank drops one portion. The machine is set to 300 g.

The team is proud of its tests. Unit tests check the machine's code. In-memory tests give all four answers, and a stand-in for the machine reports the same 300 g. There was also a rehearsal in the real host, with the machine's food container empty. Everything passed. A week later the rays leave half of their food, and the machine's scale shows 600 g gone at each feeding. The tool is switched off, and you decide when it may go on again.

The team shows you the trace of Monday's feeding. There are two `tools/call` requests for `feed_tank`, 20 seconds apart, with ids 7 and 8 and the same arguments. The response to 7 has `resultType` `"input_required"`. Request 8 carries `inputResponses`, and its result is "Fed the ray tank."

> **Case question 1.** "There it is," says the team. "Two calls, two portions." What does the trace show?
>
> - **A.** The model called the tool twice, so the host has to stop the second call.
> - **B.** The client lost the first answer and repeated the call.
> - **C.** One call in two rounds, exactly as it should look.

<details>
<summary>Check your answer</summary>

**C.** Request 7 was answered with a question, and request 8 brought the keeper's answer. Every confirmed call to a tool that asks looks like this. A new call by the model, or request 7 sent again, would not carry `inputResponses`, and it would have led to another question. So on Monday the client's side is in order, and the second portion fell on the server's side.

</details>

On Tuesday the keeper pressed No. The assistant reported "Not fed.", and the scale still showed 600 g less. So you read the resolver, the function that builds the question:

```python
def confirm_feeding(tank: str) -> Elicit[Confirm]:
    grams = feeder.drop_portion(tank)   # drops one portion, returns its set weight
    return Elicit(f"Feed the {tank} tank {grams} g?", Confirm)
```

Somebody wanted the machine's own setting in the question, and the only function that returned it also dropped the food. The SDK runs a resolver in every round, and a confirmed or refused call has two.

> **Case question 2.** Which test would have caught this before the rays did?
>
> - **A.** A stand-in machine that counts portions, and a test for each of the four answers.
> - **B.** The test from Section 6, which counts the questions.
> - **C.** A second rehearsal in the real host, with the container empty again.

<details>
<summary>Check your answer</summary>

**A.** It would have counted two portions after a yes and two after a no. B passes: the set weight is 300 g in both rounds, so the question does not change and is asked once. C looks at the right level, but nothing can fall from an empty container. The team's tests ran the faulty line many times. Nobody had asked them how much food fell.

</details>

The team moves the drop into the tool, behind the check for a yes. The weight in the question now comes from the feeding plan. With the counting stand-in, a yes drops one portion, and a no, a decline, and a cancel drop none.

> **Case question 3.** Which sentence may the team put into its report?
>
> - **A.** "After the repair, the rays can no longer be fed twice."
> - **B.** "In our tests, one confirmed call dropped one portion, and an unconfirmed one dropped none."
> - **C.** "The assistant feeds each tank once a day."

<details>
<summary>Check your answer</summary>

**B.** That is what the tests saw, with one call at a time and a stand-in. Two keepers could each confirm a feeding, and a retry could arrive twice ([post 08](mcp-008)), so A promises too much. C is about what a model does, and a callback in a test says nothing about that.

</details>

<details>
<summary>Close the case</summary>

The repair is right, and the counting tests run on every push from now on. Two steps are left before the tool goes on again. First, the server records each feeding, and checks and writes that record in one step, so that a second call on the same day is refused. Then comes one feeding in the real host with food in the container, and a keeper beside the tank.

</details>

## Common pitfalls

A last look at the traps, each of which you have now met:

1. Testing the function and never what the server publishes, so that a missing schema reaches the model.
2. Handing over an open client from a yield fixture under `pytest-asyncio`, and searching for the error in the tests.
3. Asserting that `approval` is absent, when only the whole set of parameters shows that nothing leaked.
4. Taking `isError: false` as proof that a "no" was respected.
5. Following an error message before you have compared the header with the body.
6. Trusting a green suite about things that it never looked at, such as a pipe, or the food that fell.

## Further reading

- Specification, [*"Tools"*](https://modelcontextprotocol.io/specification/2026-07-28/server/tools), revision 2026-07-28: the two kinds of error, why a failed call is a successful response, and annotations as untrusted.
- Specification, [*"Base protocol"*](https://modelcontextprotocol.io/specification/2026-07-28/basic), revision 2026-07-28: the error codes `-32020`, `-32021`, and `-32022`, and `-32602` in place of `-32002` for a missing resource.
- Specification, [*"Transports: Streamable HTTP"*](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http), revision 2026-07-28: the headers `MCP-Protocol-Version`, `Mcp-Method`, `Mcp-Name`, and `Mcp-Param-{Name}`, and the rule for a mismatch.
- [MCP Inspector](https://github.com/modelcontextprotocol/inspector): the source, and the current release.
- [CVE-2025-49596](https://nvd.nist.gov/vuln/detail/CVE-2025-49596) in the US National Vulnerability Database: the flaw in the Inspector before 0.14.1.
- [Conformance suite](https://github.com/modelcontextprotocol/conformance): its options, and how to keep a list of known failures.
- [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk), release 2.3.0: `Client`, `raise_exceptions`, `elicitation_callback`, `input_required_max_rounds`, and `mcp dev`.

## What to read next

- **[Post 13 - Project 1: A secure database analyst](mcp-013):** the first project, where the in-memory tests of this post become the security tests that decide whether a model may touch a production database.
- **[Post 15 - Project 2: A DevOps first responder](mcp-015):** the same pattern against a fake cluster, where tests hold the refusals that a model must never get past, without any Kubernetes.
