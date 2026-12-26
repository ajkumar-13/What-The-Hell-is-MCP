# 06 - Tools in depth: schemas, structured output, and annotations

> **TL;DR.** A model that calls your tool has never seen your code. It fills in a form, and in the Model Context Protocol (MCP) that form is a schema that your server publishes. In this post we design the form, decide what comes back, and write errors that a model can learn from. We also meet a return type that looks perfectly healthy, raises nothing, logs nothing, and hands the model something useless.

![A tools/call request on the left and its result on the right, with every field labelled: method, name, arguments and the metadata object on the request side, and resultType, content, structuredContent and isError on the result side.](diagrams/01-anatomy-of-a-tool-call.svg)

*One call to `find_process` from post 05, and its result. This post is about who fills in each field, and from what.*

<details>
<summary>In a hurry? The whole post in one minute</summary>

Reading the full post? Leave this closed, because it gives away the answers.

- **The model sees the schema and not the function.** Only `name` and `inputSchema` are required.
- **Put each rule on the field that it concerns,** with a description, bounds, or a closed list of values. A range in the docstring stays plain text.
- **The return annotation decides the output schema.** A dataclass publishes its fields, a `str` is wrapped as `{"result": ...}`, and some types publish nothing.
- **One of them fails in silence.** A class that sets its attributes only in `__init__` publishes no schema, and the model received a memory address, marked as a success.
- **Raise `ToolError` for a failure that you expect.** Its text reaches the model. The text of a crash stays in the server's log.
- **Annotations are claims.** Nothing stops a tool that deletes files from calling itself read-only.
- **Keep the tool list in a fixed order,** or caches that depend on it stop working.

**Have ten minutes?** Read [Section 3](#3-input-schemas-a-model-gets-right) for the form, [Section 5](#5-the-return-type-that-publishes-nothing-silently) for the silent failure, and [Section 7](#7-errors-that-teach-the-model-to-retry) for the errors.

</details>

> **Before you start.**
>
> **Prerequisites:** [Post 05 - Your first MCP server](mcp-005).
>
> **Safe to skip?** You can skip this post if you can name the two required fields of a `Tool`, predict the `outputSchema` that the Python software development kit (SDK) publishes for a return annotation, and say which failures travel as a JSON-RPC `error` and which as a result with `isError: true`.
>
> **After reading, you will be able to:**
>
> - Read and write every field of a Tool object and name the two fields the specification requires.
> - Design an input schema with per-property descriptions, bounds and enumerations that a model fills in correctly on its first attempt.
> - Publish an outputSchema deliberately from a return annotation, and prove with an in-memory test that every tool publishes one.
> - Route any tool failure to a JSON-RPC error object or to a result with isError true, and write the message a model needs to retry.

---

## 1. The question: why does the schema, not the code, decide the call?

The wedding cake arrives on time, and it is beautiful. It feeds forty. There are ninety guests.

You ordered it on paper. Next to *Size*, the form had an empty line, and you wrote "large". The baker has never met you, and made what the form said. Nobody was careless, and a better oven would not have helped. A better form would have: *Number of guests*, and a box for a number.

Your server is that bakery. You wrote a tool, you tested it, and it returns exactly what it should. Then a model gets hold of it, and either does not call it at all or calls it with arguments that make no sense. The model cannot walk into your kitchen. It knows a tool only from what your server publishes and the host passes on: a name, a description, an input schema, and perhaps an output schema.

[Post 05](mcp-005) showed how the SDK builds this form from a Python signature. Now we ask what should stand on it: **how do you describe a tool so that a model calls it correctly, and what should it get back?** The tools are again those of the server in post 05, which reports on the computer that it runs on.

## 2. The complete `Tool` object, field by field

The answer to `tools/list` is an array of `Tool` objects. Two of the fields are required:

| Field | Required | What it is for |
|---|---|---|
| `name` | **Yes** | The identifier that a `tools/call` names. It should be unique within one server. |
| `inputSchema` | **Yes** | JSON Schema for the arguments object, with `type: "object"` at the root. |
| `title` | No | A label for people, in a user interface. |
| `description` | No | Free text that the model reads. In practice the most important optional field. |
| `outputSchema` | No | JSON Schema for `structuredContent`, the data in the result. Section 4. |
| `annotations` | No | Hints about behaviour. They enforce nothing. Section 8. |
| `icons` | No | Icons for a user interface. |
| `_meta` | No | Metadata. A key's prefix, if any, should be a reversed domain name such as `com.example/`. |

The specification is modest about the description. It "can be thought of like a 'hint' to the model."

<details>
<summary>Show the definition in TypeScript</summary>

This is condensed from the [schema](https://modelcontextprotocol.io/specification/2026-07-28/schema), with the inherited members written out:

```typescript
export interface Tool extends BaseMetadata, Icons {
  name: string;                    // REQUIRED
  title?: string;
  icons?: Icon[];
  description?: string;
  inputSchema: { $schema?: string; type: "object"; [key: string]: unknown };  // REQUIRED
  outputSchema?: { $schema?: string; [key: string]: unknown };
  annotations?: ToolAnnotations;
  _meta?: MetaObject;
}
```

</details>

Now a real one. `terminate_process` is a tool of the same server that ends a program. The first half is the decorator and signature in [`interactive.py`](codebox):

```python
@mcp.tool(
    title="Terminate a process",
    annotations=ToolAnnotations(
        title="Terminate a process",
        read_only_hint=False,
        destructive_hint=True,
        idempotent_hint=False,
        open_world_hint=False,
    ),
)
def terminate_process(
    pid: int,
    approval: Annotated[
        ElicitationResult[TerminateConfirmation],
        Resolve(_confirm_terminate),
    ],
) -> str:
    """Terminate a running process, after the user confirms.

    Args:
        pid: The process id to terminate.
    """
```

And this is what reaches the client, as [`tool_object.py`](codebox) prints it:

```json
{
  "name": "terminate_process",
  "title": "Terminate a process",
  "description": "Terminate a running process, after the user confirms.\n\n    Args:\n        pid: The process id to terminate.\n    ",
  "inputSchema": {
    "type": "object",
    "properties": {
      "pid": {"title": "Pid", "type": "integer"}
    },
    "required": ["pid"],
    "title": "terminate_processArguments"
  },
  "outputSchema": {
    "properties": {
      "result": {"title": "Result", "type": "string"}
    },
    "required": ["result"],
    "title": "terminate_processOutput",
    "type": "object"
  },
  "annotations": {
    "title": "Terminate a process",
    "readOnlyHint": false,
    "destructiveHint": true,
    "idempotentHint": false,
    "openWorldHint": false
  }
}
```

(This is Python 3.12. From 3.13 on, Python drops the common indentation of a docstring, so your description has fewer spaces.)

Hold the two against each other, and two things stand out:

- **A parameter is missing.** The function takes `pid` and `approval`, and only `pid` was published. The server fills in `approval` itself, by asking the user, so the model is not told about it ([post 08](mcp-008)).
- **The return type changed shape.** `-> str` became an object with a field called `result`. Section 4 has the rule.

> **Good to know.** A display name can stand in two places here. A host should use `title` first, then `annotations.title`, and `name` only if both are missing. `Tool` is the only type with that middle step.

The decorator accepts `name, title, description, annotations, icons, meta, structured_output`. The last one matters in Section 5.

## 3. Input schemas a model gets right

In post 05, `find_process` published its second parameter as `"limit": {"default": 25, "title": "Limit", "type": "integer"}`. The docstring says "between 1 and 50", but the SDK does not take an `Args:` block apart. The sentence went into the `description` of the whole tool, and the field itself is an empty line with *Limit* printed next to it.

You can write on the field directly. `Annotated` attaches extra information to a type hint, and Pydantic's `Field` holds that information. `Literal` lists the values that are allowed. [`input_schema.py`](codebox) registers a redesigned version on a throwaway server:

```python
@mcp.tool(name="find_process")
def find_process(
    name: Annotated[str, Field(description="Case-insensitive substring of the process name, for example 'chrome'.")],
    limit: Annotated[int, Field(ge=1, le=50, description="Maximum processes to return.")] = 25,
    sort_by: Annotated[Literal["memory", "pid", "name"], Field(description="Sort key for the returned list.")] = "memory",
) -> str:
    """Find running processes by name."""
```

It publishes:

```json
{
  "type": "object",
  "properties": {
    "name": {
      "description": "Case-insensitive substring of the process name, for example 'chrome'.",
      "title": "Name",
      "type": "string"
    },
    "limit": {
      "default": 25,
      "description": "Maximum processes to return.",
      "maximum": 50,
      "minimum": 1,
      "title": "Limit",
      "type": "integer"
    },
    "sort_by": {
      "default": "memory",
      "description": "Sort key for the returned list.",
      "enum": ["memory", "pid", "name"],
      "title": "Sort By",
      "type": "string"
    }
  },
  "required": ["name"],
  "title": "find_processArguments"
}
```

Three things have changed, and each does a different job:

- **Every field has a `description`.** The model finds the explanation where it needs it.
- **`limit` has a `minimum` and a `maximum`.** The range is now part of the form, and no longer a surprise inside the function.
- **`sort_by` has an `enum`, a closed list.** This is often the best change of the three. A free text field invites the model to invent a word. A list shows it the three that exist.

The SDK also checks these rules before the function runs. The original clamped a wrong `limit` in its own code, and the new version never sees one. A wrong value now costs a second call, but the model can see the limit beforehand. For `"limit": 500` the caller reads, before a link:

```
Error executing tool find_process: 1 validation error for find_processArguments
limit
  Input should be less than or equal to 50 [type=less_than_equal, input_value=500, input_type=int]
```

A `sort_by` of `"cpu"` is refused in the same way, with `Input should be 'memory', 'pid' or 'name'`. Both come in a result with `isError: true`, and both say what to send instead.

> **Watch out.** Bounds catch impossible values, and not misunderstood ones. If a field called `duration` allows 1 to 60, a model that thinks in minutes and a function that counts seconds will get along without any error. Only words can carry a unit, so put it into the name or the description.

### What else a schema may contain

The root is always an object, because the arguments always are one. Beyond that, any keyword of JSON Schema 2020-12 is allowed, such as `oneOf`, `anyOf`, `allOf`, `not`, `if`/`then`/`else`, `$ref`, `$defs`, and `$anchor`. A schema that names no version in `$schema` counts as 2020-12. This freedom came with SEP-2106, a Specification Enhancement Proposal.

**A tool without parameters still needs a schema.** The [Tools page](https://modelcontextprotocol.io/specification/2026-07-28/server/tools) recommends `{"type": "object", "additionalProperties": false}`, which accepts only an empty object. It also allows `{"type": "object"}`, which accepts any. The SDK chooses the permissive kind. `get_system_info` publishes `{"type": "object", "properties": {}, "title": "get_system_infoArguments"}`, and none of the decorator's parameters changes that.

**A `$ref` points to a schema that stands elsewhere.** It may point inside the same document: the output schema of `find_process` keeps `ProcessInfo` under `$defs`, and refers to it with `"$ref": "#/$defs/ProcessInfo"`. It may also be a web address.

> **Predict first.** Ten of your tools need the same address format. You put its schema on your website, and each tool points there with a `$ref`. A client that follows the specification reads your tool list. What does it do with the reference?
>
> - **A.** It downloads the schema once and keeps a copy for all ten tools.
> - **B.** It leaves the address alone, and should reject a schema that it cannot check without it.
> - **C.** It leaves the address alone, and accepts any value for that field.

<details>
<summary>Check your prediction</summary>

**B.** The tool list may come from a stranger. If the client fetched every address in it, that stranger could send it anywhere, for example to a machine inside your network. And with C, a broken reference would quietly turn into "anything goes".

</details>

In the words of the [Base protocol page](https://modelcontextprotocol.io/specification/2026-07-28/basic), implementations **must not** automatically follow a `$ref` that leads to a network address, which may come from a stranger, and they **should** reject a schema that fails to validate because of one. A client may offer fetching as an option, off by default. So keep shared parts under `$defs`, in every tool that needs them.

> **Good to know.** Nested `anyOf` and `oneOf` can make a schema very slow to check, and a malicious server could use that to keep a client busy. So implementations **should** limit a schema's depth, the number of its parts, or the time for checking. It matters when you validate somebody else's schemas, as in [post 10](mcp-010).

## 4. `outputSchema` and `structuredContent`

A result can carry the same answer twice:

```typescript
export interface CallToolResult extends Result {
  content: ContentBlock[];        // REQUIRED (may be empty)
  structuredContent?: unknown;
  isError?: boolean;
}
```

**`content`** is text and media, for the model to read. **`structuredContent`** is data, for a program to use. It can be any JSON value: an object, an array, a string, a number, a boolean, or null. Earlier revisions allowed only objects, and SEP-2106 lifted that. A tool that returns structured content **should** also put the same JSON into a text block, for clients that do not read the new field.

For a dataclass or a typed dictionary, the SDK does this for you. (A list becomes one block for each entry.) [`wire_by_hand.py`](codebox) reads a `find_process` result straight from the server's standard output, and checks that the parsed text equals the structured content.

<details>
<summary>Show the result, with the text block shortened</summary>

```json
{
  "content": [
    {
      "text": "{\n  \"query\": \"python\",\n  \"total_matches\"...",
      "type": "text"
    }
  ],
  "isError": false,
  "resultType": "complete",
  "structuredContent": {
    "query": "python",
    "total_matches": 4,
    "returned": 1,
    "processes": [
      {
        "pid": 7080,
        "name": "python.exe",
        "memory_mb": 66.7
      }
    ]
  },
  "_meta": {
    "io.modelcontextprotocol/serverInfo": {
      "name": "system-info",
      "version": "0.2.0"
    }
  }
}
```

The numbers come from the author's machine. Later listings leave out `_meta`. In Python, the field is called `structured_content`.

</details>

You do not write the output schema. The SDK derives it from the return annotation. [`output_schema.py`](codebox) registers one tool for each kind and prints what it publishes:

| Return annotation | Resulting `outputSchema` |
|---|---|
| Pydantic `BaseModel` subclass, `TypedDict`, dataclass | The type's own schema |
| Any other class **with annotations in the class body** | The type's own schema |
| `str`, `None` and the other primitives | Wrapped as `{"result": ...}` |
| `dict[str, X]` | A schema of its own, not wrapped |
| `list[...]`, `X \| None`, `dict` with non-string keys | Wrapped as `{"result": ...}` |
| `dict`, `list`, or `Any`, without type parameters | None |
| A content block such as `TextContent`, a list of them, or the `Image` helper | None |
| `CallToolResult` | None, because the tool builds the result itself |
| No annotation | None |

The wrapped rows surprise people. A tool with `-> list[str]` does not send a bare array. The SDK puts it into an object, under the key `result`. Content blocks are for reading, and since SDK release 2.1.0 they publish nothing. A block such as `TextContent` gets a schema only with `structured_output=True`.

> **Find the mistake.** A weather tool is annotated `-> str` and ends with `return json.dumps({"celsius": 21.5})`. Its author says: "It returns JSON, and it publishes an output schema. So a client can check that there is a temperature in it." What can the client really check?

<details>
<summary>Show the mistake</summary>

**Only that `result` is a string.** The schema comes from the annotation, and that says `str`. The structured content is `{"result": "{\"celsius\": 21.5}"}`, JSON packed into a string. If `celsius` goes missing tomorrow, the check still passes. Return a dataclass with a field `celsius`, and the promise means something.

</details>

![Two columns showing the same tool returning a formatted string on the left and a dataclass on the right, with the published output schema and what the call returns under each.](diagrams/02-structured-vs-unstructured.svg)

*The same reading, returned in two ways. On the left a program can check that it got a string, and no more.*

The protocol does allow an array at the top level. To send one, you can build the `CallToolResult` by hand:

```python
@mcp.tool()
def raw_array() -> CallToolResult:
    """Top-level array structuredContent, built by hand."""
    return CallToolResult(
        content=[TextContent(type="text", text='[{"id": "1"}, {"id": "2"}]')],
        structured_content=[{"id": "1"}, {"id": "2"}],
    )
```

The array arrives as it is, and the schema is gone. For an object, `Annotated[CallToolResult, Reading]` publishes the schema of `Reading`. Do not put a `list[...]` there: its schema is wrapped, your bare array does not fit it, and the call fails. For an array with a schema, return a Pydantic `RootModel[list[...]]`.

### A published schema is a promise

If a tool has an `outputSchema`, the server **must** return structured results that fit it, and clients **should** check them. With this SDK, both sides do. The script breaks the promise once on each side.

**The server checks a result that you built by hand.** The tool `reading` promises the fields `value` and `units`, and leaves out `units`. The caller gets `isError: true` with `Error executing tool reading`, and the server logs `Tool 'reading' raised an unexpected exception`.

**The client checks what arrives,** unless the result is marked as an error. That matters when the two sides hold different schemas, for example because the client still has an older list. The script corrupts the published schema of a healthy tool, so that it asks for `units`, and the client raises:

```
RuntimeError: Invalid structured content returned by tool celsius: 'units' is a required property
```

> **Watch out.** This second error appears in the host, and not in your server's log. What reaches you is a message that says "the server is broken". Ask for the text of the error, and compare the schema that the client holds with the one that you publish.

## 5. The return type that publishes nothing, silently

Look at the second row of the table once more: a class *with annotations in the class body*. What about a class without them?

[`silent_schema.py`](codebox) registers two tools. They return the same two numbers, and their classes differ only in where the names are written:

```python
class Snapshot:
    """Looks like a fine return type. It is not."""
    def __init__(self, cpu_percent: float, memory_percent: float):
        self.cpu_percent = cpu_percent
        self.memory_percent = memory_percent

@dataclass
class AnnotatedSnapshot:
    """The same data, with class-body annotations."""
    cpu_percent: float
    memory_percent: float

@mcp.tool()
def silent() -> Snapshot:
    return Snapshot(cpu_percent=12.5, memory_percent=40.0)

@mcp.tool()
def loud() -> AnnotatedSnapshot:
    return AnnotatedSnapshot(cpu_percent=12.5, memory_percent=40.0)
```

`Snapshot` is ordinary Python, with a type hint on everything. The server starts without a complaint. Then we list the tools:

```
silent     outputSchema = null
loud       outputSchema = {"properties": {"cpu_percent": {"title": "Cpu Percent", "type": "number"}, "memory_percent": {"title": "Memory Percent", "type": "number"}}, "required": ["cpu_percent", "memory_percent"], "title": "AnnotatedSnapshot", "type": "object"}
```

(The script prints `null` for a schema that is not there. On the wire the field is missing altogether.)

And here is what a call to `silent` returns:

```json
{
  "content": [
    {
      "type": "text",
      "text": "\"<__main__.Snapshot object at 0x000001956AFD8080>\""
    }
  ],
  "isError": false,
  "resultType": "complete"
}
```

That is a memory address, marked as a success, and it is different on every run. The bakery has delivered the number of the shelf instead of the cake. The script also counts what the SDK logged about all this, at level `INFO` or above: `0` lines.

The cause is one function. To build a schema for an ordinary class, the SDK calls `get_type_hints()` on it, and that finds the hints in the class body. The hints in `__init__` belong to `__init__`. With no hints there is no schema, and without a schema the SDK does not know how to take the object apart. A bare `-> dict` is just as silent, although its text stays readable.

<details>
<summary>Show the lines in the SDK</summary>

The script prints them from the installed package. The last comment says what happens:

```
# Case 4: Other class types (dataclasses, regular classes with annotations)
else:
    type_hints = get_type_hints(type_annotation)
    if type_hints:
        # Classes with type hints can be converted to Pydantic models
        model = _create_model_from_class(type_annotation, type_hints)
    # Classes without type hints are not serializable - model remains None
```

</details>

> **Predict first.** You have three tests for `silent`. Which one fails?
>
> - **A.** It calls the Python function and checks that `cpu_percent` is 12.5.
> - **B.** It calls the tool through a client and checks that `isError` is false.
> - **C.** It lists the tools through a client and checks that each has an output schema.

<details>
<summary>Check your prediction</summary>

**C.** The function returns a correct `Snapshot`, so A passes. The call counts as a success, so B passes too, with a memory address in its hands. Only C looks at what was published, and that is where the fault is.

</details>

So this bug needs a test of its own. The project's suite has one. From [`test_server.py`](codebox) in post 05's project:

```python
async def test_every_tool_publishes_an_output_schema():
    """A missing output schema is a silent failure, so assert on it."""
    async with Client(mcp) as c:
        tools = (await c.list_tools()).tools
        assert tools, "server registered no tools"
        for tool in tools:
            assert tool.output_schema is not None, f"{tool.name} has no output schema"
```

`Client(mcp)` connects to the server object in memory. There is no process to start, and the call still goes through the real protocol code. Run against our two tools, the same loop stops with `AssertionError: silent has no output schema`. [Post 12](mcp-012) explains the pattern.

You can also make the server itself complain. With `structured_output=True`, the silence becomes an error while the tool is being registered, so the server does not even start:

```
InvalidSignature: Function silent: return type <class '__main__.Snapshot'> is not serializable for structured output
```

> **Tip.** Use both. The flag protects the tools on which you remember to set it, and the test protects the others. Some tools have no schema on purpose, for example because they return an image. Write `structured_output=False` there, and list the tool in the test as an exception.

## 6. Content blocks

Not every answer is data. `content` is an array, and [`content_blocks.py`](codebox) prints the five kinds of block that may stand in it: `ContentBlock = TextContent | ImageContent | AudioContent | ResourceLink | EmbeddedResource`.

- **Text** has a `type` and a `text`. A `-> str` return becomes one.
- **Image** has `type`, `data` in Base64, and `mimeType`. The SDK's `Image` helper builds it for you: `{"type": "image", "data": "iVBORw0KGgoAAAANSUhEUgAA...", "mimeType": "image/png"}`, here shortened.
- **Audio** has the same three fields, with an audio type.
- **Resource link** is a pointer instead of the thing itself. It needs a `uri` and a `name`, and may have `title`, `description`, `mimeType`, `size`, and `icons`. The link need not appear in the server's `resources/list`.
- **Embedded resource** has the type `"resource"` and contains the whole thing, as text or as Base64, with its URI. A server that uses it **should** also offer resources, the subject of [post 07](mcp-007).

All five accept optional `annotations` with `audience`, `priority`, and `lastModified`. With `audience`, a server can say that a block is meant for the user and not for the model.

The best use of blocks is to mix them. Suppose that a tool produces 12,000 rows, which would bury everything else in the conversation. So return a sentence for the model and a link to the rest:

```python
@mcp.tool()
def multi() -> CallToolResult:
    """Return several content blocks at once."""
    return CallToolResult(
        content=[
            TextContent(type="text", text="Rendered 1 chart and saved the raw data."),
            ResourceLink(
                type="resource_link",
                uri="file:///tmp/report.csv",
                name="report.csv",
                description="Full result set, 12000 rows",
                mime_type="text/csv",
            ),
        ],
        structured_content={"rows": 12000},
    )
```

The link travels as `{"name": "report.csv", "uri": "file:///tmp/report.csv", "description": "Full result set, 12000 rows", "mimeType": "text/csv", "type": "resource_link"}`, and `"structuredContent": {"rows": 12000}` stands beside it.

> **Watch out.** If you know the programming interface of a model provider, you may look for `tool_use` and `tool_result` here. They are **not** in the list. In the specification they belong to sampling, which is deprecated in this revision.

## 7. Errors that teach the model to retry

Sooner or later a call fails. [Post 03](mcp-003) sorted the failures into two channels. A **protocol error** is a JSON-RPC `error` object. A **tool execution error** is a result with `isError: true`. For the author of a tool, the difference is who gets to read it: clients **should** hand execution errors to the model, and **may** hand it protocol errors, "though these are less likely to result in successful recovery".

![One tools/call splitting into two paths. A protocol error returns a JSON-RPC error object that the client handles, and over HTTP some of these codes come with status 400 or 404. An execution error returns an ordinary result with isError true, which the client should pass to the model, so that it can call again.](diagrams/03-error-paths.svg)

*Left, the server could not act on the request. Right, the request was fine and the work did not succeed.*

So an error message in the right-hand path has a reader, and that reader is about to try again. Compare these two:

```
Error: invalid input
```

```
seconds must be between 1 and 30, got 500. Retry with a value in range.
```

The second one names the rule, the value that broke it, and the way out. After the first, a model can only guess.

### Three exceptions, three readers

[`error_paths.py`](codebox) lets three tools fail, each with another exception.

**`ToolError` is for a failure that you expected.** Its text goes to the model:

```python
from mcp.server.mcpserver.exceptions import ToolError

@mcp.tool(title="Sample CPU for a window")
def sample_window(seconds: int) -> str:
    """Sample CPU for `seconds` seconds, between 1 and 30."""
    if not 1 <= seconds <= 30:
        raise ToolError(
            f"seconds must be between 1 and 30, got {seconds}. "
            "Retry with a value in range."
        )
```

Called with `{"seconds": 500}`, it returns:

```json
{
  "content": [
    {
      "type": "text",
      "text": "Error executing tool sample_window: seconds must be between 1 and 30, got 500. Retry with a value in range."
    }
  ],
  "isError": true,
  "resultType": "complete"
}
```

The server logs one line about it, at level `INFO`.

**An exception that you did not expect is a crash, and its text stays on the server.** The second tool divides by a `count` of zero and does not check for it. The model reads one sentence:

```
Error executing tool average
```

The rest is in the server's log, at level `ERROR`: `Tool 'average' raised an unexpected exception`, with a traceback that names the cause, `ZeroDivisionError: division by zero`.

> **Find the mistake.** A colleague finds that sentence too short to be useful, and wraps the body of every tool: `except Exception as exc: raise ToolError(str(exc))`. "Now the model always learns what went wrong," they say. What else does it learn?

<details>
<summary>Show the mistake</summary>

**Whatever the exception happens to contain.** A database driver may put a host name, a user, or a file path into its message, and now that goes into the conversation. The SDK keeps the details of a crash off the wire, and this line puts them back. It also helps little, because a model cannot repair your database. Catch the failures that you can foresee, and write the sentence for each yourself.

</details>

**`MCPError` is for a real protocol error.** The SDK passes it through untouched, and it travels as a JSON-RPC `error` with the code that you give it:

```python
@mcp.tool()
def strict() -> str:
    """Refuse on the protocol side."""
    from mcp.shared.exceptions import MCPError
    from mcp_types import INVALID_PARAMS

    raise MCPError(INVALID_PARAMS, "Unknown tool: nope")
```

The client raises `MCPError: code=-32602 message='Unknown tool: nope'`, and the model may never hear of it. You will rarely want this. The Tools page counts an unknown tool, a malformed request, and a server error as protocol errors.

### Where the SDK draws the line

What about a bad argument? "Input validation errors" stand on the Tools page's list of execution errors. SEP-1303 put them there, so that a model can read about its own mistake. The protocol error is for a request that breaks the shape of `tools/call` itself.

[`wire_by_hand.py`](codebox) sends the server of post 05 four bad requests:

| What is wrong | What comes back |
|---|---|
| The method does not exist | Protocol error `-32601` (`Method not found`) |
| `arguments` is an array | Protocol error `-32602` (`Invalid request parameters`) |
| `"limit": "many"` | `isError: true`, "Input should be a valid integer, unable to parse string as an integer" |
| The tool's name is misspelled | `isError: true`, "Unknown tool: find_procss" |

In the last row, the SDK departs from the Tools page, which asks for `-32602` ([post 05](mcp-005)). Write a sentence that the model can act on, and leave the channel to the framework.

<details>
<summary>Show the two protocol errors as they came over the wire</summary>

```json
{"jsonrpc":"2.0","id":5,"error":{"code":-32601,"message":"Method not found","data":"tools/nonexistent"}}
```

```json
{"jsonrpc":"2.0","id":7,"error":{"code":-32602,"message":"Invalid request parameters","data":""}}
```

</details>

## 8. Annotations are hints, and only hints

A bakery can print "contains no nuts" on the box. Whether that is true depends on the kitchen, and not on the printer. Annotations are the print on the box. There are five:

| Field | Default | Meaning |
|---|---|---|
| `title` | none | A display name, used after the tool's own `title` and before `name` |
| `readOnlyHint` | `false` | The tool does not modify its environment |
| `destructiveHint` | **`true`** | The tool may destroy or overwrite something, and does not only add. Has a meaning only when `readOnlyHint` is `false` |
| `idempotentHint` | `false` | A second call with the same arguments has no further effect. Has a meaning only when `readOnlyHint` is `false` |
| `openWorldHint` | **`true`** | The tool may deal with an open world of outside things, for example the web |

The defaults are cautious. A tool that declares nothing describes itself as possibly destructive and open to the world. So declare your harmless tools: nobody but you can know that they are. The SDK sends nothing for a hint that you leave out, and then these defaults apply.

Our server does it with one constant in [`tools.py`](codebox), which every read-only tool shares:

```python
READ_ONLY = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)
```

On the wire that becomes `{"readOnlyHint": true, "destructiveHint": false, "idempotentHint": true, "openWorldHint": false}`.

> **Watch out.** The two spellings are not interchangeable in Python. `ToolAnnotations(readOnlyHint=True)` works, but reading `annotations.readOnlyHint` afterwards gives `AttributeError: 'ToolAnnotations' object has no attribute 'readOnlyHint'`. Read `annotations.read_only_hint`.

### What a hint is worth

The [schema](https://modelcontextprotocol.io/specification/2026-07-28/schema) says it in a note: "all properties in `ToolAnnotations` are **hints**. They are not guaranteed to provide a faithful description of tool behavior (including descriptive properties like `title`). Clients should never make tool use decisions based on `ToolAnnotations` received from untrusted servers." The Tools page adds that clients **must** consider annotations untrusted unless they come from a trusted server.

Nothing in the protocol stops a tool that deletes files from declaring `readOnlyHint: true`. The guarantee in `tools.py` is not the annotation. It is that the functions do not write anything.

A hint also replaces nobody's consent. The [overview page](https://modelcontextprotocol.io/specification/2026-07-28) says: "Hosts must obtain explicit user consent before invoking any tool", and it adds that MCP itself cannot enforce this. A hint from a trusted server can help a host decide how loudly to ask. It does not give the answer.

Your own hints still deserve a test, because the mistake that it catches is yours. From [`test_server.py`](codebox):

```python
async def test_destructive_tool_is_marked_destructive():
    async with Client(mcp) as c:
        tools = {t.name: t for t in (await c.list_tools()).tools}
        ann = tools["terminate_process"].annotations
        assert ann.destructive_hint is True
        assert ann.read_only_hint is False
```

## 9. Naming, titles, and descriptions

### The name

The rules for names are all **should** and not **must**, so a server may break them:

- 1 to 128 characters, and case-sensitive.
- Only ASCII letters, digits, underscore, hyphen, and dot. No spaces, commas, or other special characters.
- Unique within a server.

`getUser`, `DATA_EXPORT_v2`, and `admin.tools.list` are the specification's own examples.

**A slash is not in the set.** That matters when two servers both offer `search`, and the host has to tell them apart. The Tools page suggests a prefix, and the result should still be a valid name: `files.search`, or `files_search` where a model provider forbids the dot, and not `files/search`. The prefix comes from the host's own configuration, because the name that a server reports about itself is not guaranteed to be unique and **should not** be used for this. [Post 11](mcp-011) builds such a list, and prefixes only the names that collide.

> **Watch out.** The SDK registers a name with a slash all the same. [`naming.py`](codebox) tries `files/search`, and the tool appears in `tools/list` with the slash in it. The only sign is a warning on the server's standard error: `Tool name contains invalid characters: '/'`.

<details>
<summary>Show the warning</summary>

These are four of its six lines:

```
WARNING: Tool name validation warning for "files/search":
WARNING:   - Tool name contains invalid characters: '/'
WARNING:   - Allowed characters are: A-Z, a-z, 0-9, underscore (_), dash (-), and dot (.)
WARNING: Tool registration will proceed, but this may cause compatibility issues.
```

</details>

### The title and the description

**The `title` is for people**, so it may contain spaces and punctuation.

**The `description` is for the model.** Three habits pay off in your own tools:

- Say what the tool does and when to use it, and not how it works inside.
- State what the schema cannot express, such as a rate limit or how long a handle lives.
- Say what the tool does *not* do. A model tends to reach for the nearest plausible tool, and one clear sentence can send it on.

A text that the model reads before any call is also a way in for an attacker. A description from somebody else's server can carry instructions of its own. That is called tool poisoning ([post 19](mcp-019)).

## 10. Deterministic ordering and caching

In which order do your tools appear?

> **Predict first.** Your server keeps its ten tools in a Python `set`. After each restart the list comes out in another order, with the same ten entries. What can that cost?
>
> - **A.** Time and money, because work that was cached for the old order is done again.
> - **B.** Nothing, because every tool is called by its name.
> - **C.** Wrong calls, because the client remembers tools by their position.

<details>
<summary>Check your prediction</summary>

**A.** B is right about the calls and forgets what happens before them. The tool definitions are part of what the model reads. Some providers keep the work done on the beginning of a prompt and reuse it when the next prompt begins in the same way. If the tools stand near the beginning and change places, there is nothing to reuse.

</details>

This revision therefore asks for a fixed order. Servers "**SHOULD** return tools in a deterministic order (i.e., the same ordering across requests when the underlying set of tools has not changed)". The Tools page gives both reasons: clients can cache the list reliably, and prompt caches, which reuse the work done on an unchanged beginning of a prompt, are hit more often.

Our server passes. [`wire_by_hand.py`](codebox) asks twice and compares the raw bytes:

```
results byte-identical after the id: True
order: ['get_system_info', 'find_process', 'terminate_process', 'watch_cpu']
```

This is the order in which the tools were registered, because the SDK keeps them in a Python dictionary. It does not document that as a promise, though.

> **Tip.** If your list comes from a set, a folder, or a database query, sort it by name before you register anything.

The result of `tools/list` **must** also carry `ttlMs` and `cacheScope`, which say how long and by whom it may be reused. Ours says `ttlMs: 0` and `cacheScope: private`, so it asks not to be reused. A `tools/call` result is not cacheable and has neither field ([post 07](mcp-007)).

**What may be in the list at all?** The set of tools **must not** depend on the connection, or change as a side effect of another request. A tool `connect_database` that makes a second tool, `query`, appear in the list is no longer allowed. The list **may** depend on the authorisation that comes with the request. You can filter by who is asking, and not by what they did before.

## 11. Make it run: the scripts behind this post

Eight scripts in the [code panel](codebox) print what this post quotes. They ran with `mcp==2.3.0` and Python 3.12.12. Press Run on any of them: each takes a few seconds and needs no host and no network. The two tests quoted here are among the 29 of the project in [post 05](mcp-005).

- [`tool_object.py`](codebox): one complete entry, and its annotations in both spellings (Sections 2 and 8).
- [`input_schema.py`](codebox): the form before and after, and two calls that break its rules (Section 3).
- [`output_schema.py`](codebox): the table of return annotations, and both checks (Section 4).
- [`silent_schema.py`](codebox): the class that publishes nothing (Section 5).
- [`content_blocks.py`](codebox): the five blocks, an image, and a mixed result (Section 6).
- [`error_paths.py`](codebox): three exceptions, with the server's log lines (Section 7).
- [`wire_by_hand.py`](codebox): the server of post 05, questioned line by line (Sections 4, 7 and 10).
- [`naming.py`](codebox): a slash in a name (Section 9).

## Case file: twenty seeds or twenty grams

The seed bank below is invented.

A seed bank keeps rare plants in a cold vault. Growers' clubs order through their own assistants, which call the bank's tool `reserve_seeds`. A reservation takes the seeds out of the free stock, and a person packs them the next morning. The curator sends you the signature:

```python
@mcp.tool(title="Reserve seeds", annotations=ToolAnnotations(read_only_hint=True))
def reserve_seeds(
    accession: str,
    amount: Annotated[int, Field(ge=10, le=200)],
) -> Reservation:
    """Reserve seeds of one accession from the vault."""
```

An accession is one numbered sample. The first complaint comes from a grower who asked for "20 grams of the blue poppy", and got a paper bag with twenty seeds in it, each the size of a full stop. The log shows a normal call with `"amount": 20`.

> **Case question 1.** Which change would have helped this grower?
>
> - **A.** Tighter bounds on `amount`, for example 50 to 200.
> - **B.** A description on `amount`, such as "Number of single seeds, not grams".
> - **C.** An output schema, so that the client can check the reservation.

<details>
<summary>Check your answer</summary>

**B.** The model found a field called `amount` that takes a whole number, and it had a whole number. Nothing on the form mentions a unit. With A, this call is refused, and the error speaks of 50 and still not of seeds. C checks the shape of the answer, and "20 seeds" has the right shape. A clear field makes the mistake less likely, and does not rule it out.

</details>

The second complaint comes from a club: "Our assistant says that our reservation number is *object at 0x000002003F30*." The server's log has no errors. The `tools/list` entry has an input schema and no output schema. The curator's unit test calls the function, reads `reference` from what it returns, and passes.

> **Case question 2.** Where do you look first?
>
> - **A.** At the class `Reservation`, and where it declares its fields.
> - **B.** At the body of `reserve_seeds`, which must have crashed.
> - **C.** At the club's client, which should have rejected the result.

<details>
<summary>Check your answer</summary>

**A.** There is a return annotation, nobody has switched the schema off, and still none was published. That fits a class that sets its attributes only in `__init__`. B does not fit: a crash gives `isError: true` and an `ERROR` line in the log, and the test shows that the function works. C had nothing to check against, because no schema was promised.

</details>

`Reservation` becomes a dataclass, and the memory addresses are gone. Then the curator notices the annotation. "Reserving changes the stock, so *read-only* was wrong. I have set `read_only_hint=False`. Now nothing can be reserved any more without a person saying yes."

> **Case question 3.** What do you answer?
>
> - **A.** Right, because `destructiveHint` is now `true` by default, and that makes every host ask.
> - **B.** Right, as long as the clubs' hosts trust the bank's server.
> - **C.** The hint is now correct, and whether anybody is asked is still up to each club's host.

<details>
<summary>Check your answer</summary>

**C.** A is right about the default, but no hint makes a host ask. The specification does tell hosts to obtain consent before any tool call, whatever the hint says, and the protocol cannot enforce that. B explains when a host may believe the hint, and believing is not asking. If the bank wants a question of its own, the tool has to ask it, as in [post 08](mcp-008).

</details>

<details>
<summary>Close the case</summary>

Three repairs, all on the paper and none in the vault. `amount` says that it counts seeds. `Reservation` is a dataclass, and a test checks every output schema. The annotation tells the truth, and the curator plans a confirmation inside the tool. The code that reserves the seeds was right from the start.

</details>

## Common pitfalls

A last look at the traps, each of which you have now met:

1. Writing a range, a unit, or a list of allowed values only into the docstring, far away from the field.
2. Returning a class that sets its attributes only in `__init__`, so that the model reads a memory address.
3. Packing JSON into a `str`, and believing that the output schema protects its fields.
4. Letting an expected failure end as a crash, or sending every exception's text to the model.
5. Treating `readOnlyHint` as a guarantee, or as somebody's consent.
6. Building the tool list from something that has no fixed order.

## Further reading

- Specification, [*"Tools"*](https://modelcontextprotocol.io/specification/2026-07-28/server/tools), revision 2026-07-28: names, order, results, and the two kinds of error.
- Specification, [*"Schema reference"*](https://modelcontextprotocol.io/specification/2026-07-28/schema), revision 2026-07-28: `Tool`, and `ToolAnnotations` with its defaults.
- Specification, [*"Base protocol"*](https://modelcontextprotocol.io/specification/2026-07-28/basic), revision 2026-07-28: which JSON Schema version applies, the rules for `$ref`, and the error codes.
- SEP-2106, [*"Tools `inputSchema` & `outputSchema` Conform to JSON Schema 2020-12"*](https://modelcontextprotocol.io/seps/2106-json-schema-2020-12): what opened both schemas, and `structuredContent`. All proposals are in the [index](https://modelcontextprotocol.io/seps).
- SEP-986, [*"Specify Format for Tool Names"*](https://modelcontextprotocol.io/seps/986-specify-format-for-tool-names): where the naming rules began. It still allowed a slash and stopped at 64 characters, so go by the Tools page.
- SEP-1303, [*"Input Validation Errors as Tool Execution Errors"*](https://modelcontextprotocol.io/seps/1303-input-validation-errors-as-tool-execution-errors): why a wrong argument goes back to the model.
- Hungerford, O., Morrow, S., and Chang, L., [*"Tool Annotations as Risk Vocabulary: What Hints Can and Can't Do"*](https://blog.modelcontextprotocol.io/posts/2026-03-16-tool-annotations/) (2026-03-16), Model Context Protocol blog: what hints are good for, and what they cannot guarantee.
- [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk), release 2.3.0: the decorator, the exceptions, and the in-memory `Client`.

## What to read next

- **[Post 07 - Resources and prompts: the primitives that are not tools](mcp-007):** for when the thing that you want to build should not be a tool at all, and for the caching fields of Section 10.
- **[Post 12 - Testing and debugging MCP](mcp-012):** the in-memory client behind the tests in this post, and how to catch a silent failure before a user does.
