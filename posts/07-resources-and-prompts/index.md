# 07 - Resources and prompts: the primitives that are not tools

> **TL;DR.** A server of the Model Context Protocol (MCP) can make everything a tool, and it will work. It will also send the model to fetch things that somebody has already chosen, and miss out on what only resources and prompts can do. In this post we add a resource, a resource template, a prompt, and suggestions while typing to the server of post 05, and see what each of them gains. On the way, three attempts to break out of a path fail, and that turns out to say very little about our own code.

![Three columns, one for each party that decides: a diamond for the model above tools, a window for the application above resources, and a person for the user above prompts. Under each figure stands the specification's word, model-controlled, application-driven or user-controlled, and below it a box with the primitive and its method.](diagrams/01-three-primitives.svg)

*Start at the top of a column. Who decides comes first, and the primitive follows from it.*

<details>
<summary>In a hurry? The whole post in one minute</summary>

Reading the full post? Leave this closed, because it gives away the answers.

- **Choose the primitive by who should decide.** The model calls tools, the application reads resources, and the user picks prompts.
- **A resource can do things that a tool cannot.** Its reads say how long they stay fresh, a client can watch one address for changes, and the address can be completed while somebody types.
- **The variable in an address is untrusted input.** Two layers of the software development kit (SDK) stopped our path tricks. Neither knows which names are allowed, so the handler needs its own list.
- **The SDK does not filter suggestions.** Your completion handler matches the prefix, and also decides who may see which value.
- **Nothing is broadcast.** A client gets exactly the notifications that it asked for with `subscriptions/listen`, and an update brings the address without the new content.
- **`"public"` means that anyone may get the copy.** The caching hint of the high-level Python server covers every resource at once.
- **That server does not paginate.** It ignores the cursor and returns the whole list.

**Have ten minutes?** Read [Section 3](#3-uri-design-and-templates) for the path tricks, [Section 6](#6-caching-with-ttlms-and-cachescope) for caching, and [Section 10](#10-a-decision-table-tool-resource-or-prompt) for the decision table.

</details>

> **Before you start.**
>
> **Prerequisites:** [Post 06 - Tools in depth: schemas, structured output, and annotations](mcp-006).
>
> **Safe to skip?** You can skip this post if you can choose the right primitive for a piece of data, keep a hostile template variable away from your files, write a completion handler that filters by prefix, and say what a listen stream, a time to live, and a cursor do on a server built with the Python SDK.
>
> **After reading, you will be able to:**
>
> - Decide for any piece of data whether it belongs behind a tool, a resource, or a prompt, by naming who should decide to fetch it.
> - Register a URI template and defend its variables as untrusted input with an allowlist that the handler enforces.
> - Write a completion handler that does the prefix match itself, since the SDK returns whatever the handler returns.
> - State what subscriptions/listen, ttlMs with cacheScope, and pagination give a client, and what the high-level Python server leaves out.

---

## 1. The question: why not make everything a tool?

You have a blister on your heel, and you walk into a chemist's shop. The plasters hang on a rack by the door, so you take a packet. For your cough you go to the counter, because somebody there has to decide what suits you. By the till lies a leaflet, *Packing for a hot country*, and you pick it up, because you fly on Friday.

Now imagine the same shop after a reform. Everything has moved behind the counter. You can see the plasters you want, and you have to describe them. The assistant listens carefully, goes to the back, and returns with a bandage.

Many MCP servers are that shop. Take one for a company's internal wiki, with three tools: `search_pages`, `get_page`, and `list_recent`. All three work. But a user who knows exactly which page they mean has to describe it. From the description the model invents a search, and the search may find the page that the user could have pointed at.

The counter is the right place when somebody has to decide. It is the wrong place when the decision has already been made. So this is our question: **when should a server offer something as a resource or a prompt instead of a tool?**

[Post 02](mcp-002) sorted the three by who starts them. In the specification's words, tools are **model-controlled**, resources are **application-driven**, and prompts are **user-controlled**. Here we build the two that are not tools, and it turns out that the protocol gives them abilities of their own:

- **A resource read says how long it stays fresh.** A tool result has no field for that (Section 6).
- **A client can watch a single resource for changes.** For tools it learns only that something in the list has changed (Section 5).
- **Values can be suggested while a user types.** That works for the variables of a resource and for the arguments of a prompt. For tool arguments the protocol has no such method (Section 4).
- **A resource has a place outside the model's turn.** The application can show it in a picker or a sidebar, and read it because a person clicked.

> **Watch out.** The last point has a catch. The specification leaves the interface to the host, so a host may show no picker for resources at all, while a tool reaches the model wherever a host offers its tools. Before you move something out of a tool, look at what your users' hosts do. Section 10 has a bridge for when you need both.

The code is in [`resources.py`](codebox), part of the system-information server from [post 05](mcp-005). It uses `mcp==2.3.0` and protocol revision 2026-07-28, and the scripts of Section 11 print every output below.

## 2. Resources, and who decides to read one

A **resource** is a piece of data with an address. The address is a Uniform Resource Identifier (URI), such as `system://processes/top`, and the application decides when to read it.

A server announces its resources in the `server/discover` result. [`resource_surface.py`](codebox) prints what ours declares:

```
resources: {"subscribe": true, "listChanged": true}
prompts: {"listChanged": true}
completions: {}
```

Both resource flags are optional. `listChanged` says that the server announces changes to the list, and `subscribe` that a client can watch single resources (Section 5). We set neither of them. The SDK's `MCPServer` filled them in.

### One entry in the list

A client finds the resources with `resources/list`. Our server has one:

```
{"name": "top_processes", "title": "Top processes by memory", "uri": "system://processes/top", "description": "The ten processes currently using the most memory, as a Markdown table.", "mimeType": "text/markdown"}
```

Only `uri` and `name` are required. These are all the fields:

| Field | What it is for |
|---|---|
| `uri` | The address that a `resources/read` names. Required. |
| `name` | An identifier for programs. Required. |
| `title` | A label for people. |
| `description` | Free text. A model may read it if the host offers the resource. |
| `mimeType` | The media type of what a read returns. |
| `size` | The size in bytes, before any encoding (Section 9). |
| `annotations` | `audience`, `priority`, `lastModified` (Section 9). |
| `icons` | Pictures for a user interface (Section 9). |
| `_meta` | The server's own metadata. |

### One read

The answer to `resources/read` is a list of contents. This is the example from the [Resources page](https://modelcontextprotocol.io/specification/2026-07-28/server/resources), for the address `file:///project/src/main.rs`:

```json
{
  "jsonrpc": "2.0",
  "id": 2,
  "result": {
    "resultType": "complete",
    "contents": [
      {
        "uri": "file:///project/src/main.rs",
        "mimeType": "text/x-rust",
        "text": "fn main() {\n    println!(\"Hello world!\");\n}"
      }
    ],
    "ttlMs": 60000,
    "cacheScope": "private"
  }
}
```

`contents` is a list because one read may return several entries, for example the files of a folder. Each entry carries either `text` or a `blob`, binary data written as Base64 text. A read may also come back as a question to the user, with `input_required` instead of contents ([post 08](mcp-008)).

### The code

A resource is a function with a decorator, and what it returns becomes the content:

```python
@mcp.resource(
    "system://processes/top",
    title="Top processes by memory",
    mime_type="text/markdown",
)
def top_processes() -> str:
    """The ten processes currently using the most memory, as a Markdown table."""
    rows = []
    for proc in psutil.process_iter(["pid", "name", "memory_info"]):
        try:
            info = proc.info
            mem = info["memory_info"]
            rows.append((info["pid"], info["name"] or "", mem.rss if mem else 0))
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    rows.sort(key=lambda r: r[2], reverse=True)

    lines = ["| PID | Name | Memory (MB) |", "| --- | --- | --- |"]
    for pid, name, rss in rows[:10]:
        # A line break or a pipe in a name would forge rows or columns, so both
        # are escaped, and the backslash too, or it would undo the escape.
        # Untrusted text in a formatted document is where injection starts.
        safe_name = printable(name).replace("\\", "\\\\").replace("|", "\\|")
        lines.append(f"| {pid} | {safe_name} | {rss / (1024 * 1024):.1f} |")

    return "\n".join(lines)
```

As with a tool, the SDK takes `name` from the function and `description` from its docstring.

The line with `safe_name` looks like tidiness, and it is protection. Whoever can start a process on this machine can choose its name. A line break in it would add a row to a table that a model is about to read as fact. So `printable`, the helper from [post 05](mcp-005), spells line breaks out.

### When there is nothing at that address

A server **must** answer a read of a missing resource with the JSON-RPC error `-32602` (`Invalid params`). Older code used `-32002`, and clients **should** still accept that. In Python, raise `ResourceNotFoundError` from `mcp.server.mcpserver.exceptions`, and the SDK sends the right code together with the address.

> **Watch out.** Do not return an empty `contents` list for something that does not exist. The specification forbids it, because "An empty array is ambiguous": the resource could be there and be empty. A client would then show an empty document where it should have shown an error.

## 3. URI design and templates

One address for each resource does not carry us far. A **resource template** is an address with a gap in it, such as `system://disk/{disk}`, and one function answers for every value. No flag says which kind you are writing. **If the URI contains `{...}` variables, it is a template. If not, it is a static resource.**

[`registration_errors.py`](codebox) registers three that work:

```python
@mcp.resource("config://app")                        # static
def config() -> str: ...

@mcp.resource("weather://{city}/current")            # one variable
def weather(city: str) -> str: ...

@mcp.resource("notes://{name}{?limit}")              # query expansion
def notes(name: str, limit: int = 10) -> str: ...
```

Clients find them in two different lists:

```
resources/list carries ['config://app']
resources/templates/list carries ['weather://{city}/current', 'notes://{name}{?limit}']
```

An entry in the second list has a `uriTemplate` where a resource has its `uri`. The last template also has an optional part: `{?limit}` stands for a query such as `?limit=5`, and a client may leave it out.

> **Predict first.** You write the third one in a hurry, as `def notes(name: str, limit: int)`, without the default. When do you find out?
>
> - **A.** When the first client reads a note without a limit.
> - **B.** When your server starts.
> - **C.** When a client sends a limit that is not a number.

<details>
<summary>Check your prediction</summary>

**B.** The SDK reads the template when the decorator runs, and compares its variables with the parameters of the function. It sees that a client may omit the value and that your function has nothing to put there. So it raises an error, and the server never gets as far as a client. A is what would happen without that check: a fault that waits for the first user who does something unusual.

</details>

The script breaks the rules in six ways, and each is refused while the server starts. Two of them are worth reading now:

```
static_with_context:
    ValueError: Resource 'static://x' has no URI template variables, but the handler declares a Context parameter. Context injection for static resources is not supported. Add a template variable to the URI or remove the Context parameter.
query_without_default:
    ValueError: Resource 'notes://{name}{?b}': query parameter(s) ['b'] have no default value. A client may omit a {?...}/{&...} query parameter, so the matching handler parameter must declare a default.
```

The first one surprises people who come from tools. A tool may take a `Context`, the SDK's object for logging and notifications, and so can a template. A static resource cannot.

<details>
<summary>Show the other four refusals</summary>

```
static_with_parameter:
    ValueError: Resource 'static://y' has no URI template variables, but the handler declares parameters {'a'}. Add matching {...} variables to the URI or remove the parameters.
names_disagree:
    ValueError: Mismatch between URI parameters {'city'} and function parameters {'town'}
adjacent_variables:
    InvalidUriTemplate: Variables 'a' and 'b' are adjacent with no literal separator; matching cannot determine where one ends and the other begins. Add a literal between them or use a single variable.
no_parentheses:
    TypeError: The @resource decorator was used incorrectly. Did you forget to call it? Use @resource('uri') instead of @resource
```

</details>

### Choosing the address

The part before the colon is the **scheme**. The Resources page describes three common ones. `https://` **should** be used only if the client can fetch the address by itself, without your server. `file://` is for things that behave like files, and `git://` is for version control. For everything else, make up your own. It **must** follow [RFC 3986](https://www.rfc-editor.org/rfc/rfc3986), the standard for URIs.

Ours is `system://`, which says plainly that only this server knows what the address means. Keep it readable: `system://disk/{disk}` is better than `system://d?x={disk}`, because a host may show the address to a user.

> **Good to know.** Templates follow [RFC 6570](https://www.rfc-editor.org/rfc/rfc6570), which has four levels. The specification does not say which level an SDK must support, or what happens to a template that it cannot read. The Python SDK handles Levels 1 to 3 and part of Level 4, and refuses a template that it cannot match without ambiguity. Another SDK may differ, so keep templates simple.

### A template variable is untrusted input

Here is our template, and the list that it consults:

```python
# The disks we are willing to describe through the templated resource below.
# An allowlist, rather than accepting any path the caller sends, is the whole
# defence here: a resource template variable is untrusted input.
_ALLOWED_DISKS = {
    "root": pathlib.Path.home().anchor or "/",
}
```

```python
@mcp.resource(
    "system://disk/{disk}",
    title="Disk usage",
    mime_type="text/plain",
)
def disk_usage(disk: str) -> str:
    """Usage for one named disk. `disk` is a key from the server's allowlist."""
    path = _ALLOWED_DISKS.get(disk)
    if path is None:
        # The SDK turns this into -32602 Invalid params for the client.
        known = ", ".join(sorted(_ALLOWED_DISKS))
        raise ResourceNotFoundError(f"Unknown disk {disk!r}. Known disks: {known}.")

    usage = psutil.disk_usage(path)
    return (
        f"disk: {disk}\n"
        f"path: {path}\n"
        f"used: {usage.used // _GB} GB\n"
        f"total: {usage.total // _GB} GB\n"
        f"percent: {usage.percent:.1f}\n"
    )
```

`_ALLOWED_DISKS` is an **allowlist**, a fixed set of names that the server is willing to answer for. The value from the client is never used as a path. It is only looked up. The specification says that servers **must** validate all resource URIs, and sanitise the path when they serve `file://`. An allowlist is the kind of validation that is easiest to review.

The classic attack on such a variable is **path traversal**: a value with `..` in it climbs out of the intended folder. [`template_refusals.py`](codebox) sends one harmless-looking name and three tricks. All four come back with `-32602`, but not from the same place:

| Read | Where it stopped |
|---|---|
| `system://disk/etc` | In our handler: `Unknown disk 'etc'. Known disks: root.` |
| `system://disk/../../etc/passwd` | At the SDK's matcher. A plain `{disk}` does not match a slash that is written out. |
| `system://disk/..%2F..%2Fetc%2Fpasswd` | At the SDK's path check. The matcher decodes `%2F` to `/` and binds `../../etc/passwd`. |
| `system://disk/..` | At the same path check. |

![Four resources/read requests enter from the left and pass up to three layers: the SDK's matcher, the SDK's path check, and your allowlist. The read of root passes all three and reaches the disk lookup. The read of etc passes the first two and is stopped by the allowlist with error -32602. The percent-encoded traversal matches and is stopped by the path check. The plain traversal does not match the template at all.](diagrams/02-uri-template.svg)

*Three reads fail, at three different layers. The author of the server wrote only the last one.*

The path check is called `ResourceSecurity`, and `MCPServer` applies it to each template variable by default. It rejects three things: a value whose `..` parts climb above its starting point, a value that looks like an absolute path, and a null byte.

<details>
<summary>Show the script's output</summary>

What the client gets:

```
system://disk/etc
    error {"code": -32602, "message": "Unknown disk 'etc'. Known disks: root.", "data": {"uri": "system://disk/etc"}}
system://disk/../../etc/passwd
    error {"code": -32602, "message": "Unknown resource: system://disk/../../etc/passwd", "data": {"uri": "system://disk/../../etc/passwd"}}
system://disk/..%2F..%2Fetc%2Fpasswd
    error {"code": -32602, "message": "Unknown resource: system://disk/..%2F..%2Fetc%2Fpasswd", "data": {"uri": "system://disk/..%2F..%2Fetc%2Fpasswd"}}
system://disk/..
    error {"code": -32602, "message": "Unknown resource: system://disk/..", "data": {"uri": "system://disk/.."}}
```

What the two SDK layers say when the script asks them directly:

```
system://disk/etc
    matcher: {'disk': 'etc'}; ResourceSecurity: passes
system://disk/../../etc/passwd
    matcher: no match
system://disk/..%2F..%2Fetc%2Fpasswd
    matcher: {'disk': '../../etc/passwd'}; ResourceSecurity: rejects 'disk'
system://disk/..
    matcher: {'disk': '..'}; ResourceSecurity: rejects 'disk'
```

</details>

> **Find the mistake.** A colleague reads the table and says: "The SDK takes care of paths." So their server offers `reports://{name}`, and its function opens `"/srv/reports/" + name` directly. The folder holds `june.txt`, which is for everybody, and `salaries.txt`, which is not. Which layer stops a read of `reports://salaries.txt`?

<details>
<summary>Show the mistake</summary>

**None.** The name has no slash and no `..`, so both layers let it pass, and the file goes out. The SDK can recognise a value that tries to climb. It cannot know which names you meant to offer.

</details>

The SDK's layers are also easier to lose than they look. Some values contain slashes for good reasons, and then an author writes `{+disk}`, which allows them. If the path check gets in the way as well, one argument exempts the variable from it: `security=ResourceSecurity(exempt_params={"disk"})`. The script does both on a throwaway server:

```
default policy: error -32602: Unknown resource: system://disk/../../etc/passwd
policy off for disk: handler entered with disk='../../etc/passwd'
```

The allowlist keeps working whatever the template looks like. The project's tests pin both messages, `Unknown disk` and `Unknown resource`. If somebody widens the template and also exempts the variable, the second message changes and a test fails. Widening alone would go unnoticed, because the path check gives the same message. From [`test_server.py`](codebox):

```python
async def test_traversal_shaped_uri_does_not_match_the_template_at_all():
    """A URI with path separators fails to match before the handler is reached."""
    async with Client(mcp) as c:
        with pytest.raises(Exception) as excinfo:
            await c.read_resource("system://disk/../../etc/passwd")
        assert "Unknown resource" in str(excinfo.value)
```

> **Watch out.** A refused read raises `MCPError`, which you import from `mcp`. Catch it inside the `async with Client(...)` block. Once it leaves the block, it arrives wrapped in an `ExceptionGroup`, and an `except MCPError` out there never fires. If you have to catch it outside, use `except*`.

<details>
<summary>Show what arrives outside the block</summary>

```
caught as ExceptionGroup; 2 group level(s) down: MCPError -32602 "Unknown disk 'etc'. Known disks: root."
```

</details>

## 4. Completions

`system://disk/{disk}` helps nobody who does not know what to put into the gap. A **completion** fills that need: while the user types, the host asks the server for matching values and shows them. The server declares `completions`, as ours did in Section 2.

[`client_requests.py`](codebox) prints what the client sends after the user has typed `r`:

```
{
  "method": "completion/complete",
  "params": {
    "ref": {
      "type": "ref/resource",
      "uri": "system://disk/{disk}"
    },
    "argument": {
      "name": "disk",
      "value": "r"
    }
  }
}
```

`ref` says what is being filled in. There are two kinds, `ref/resource` and `ref/prompt`. The answer holds a list of `values`, at most 100 of them. Two optional fields, `total` and `hasMore`, tell the client that there are more. If other gaps are already filled, the client puts them into `context.arguments`, so that a list of regions can depend on the chosen country.

In Python, one handler serves the whole server. It has to be `async`:

```python
@mcp.completion()
async def complete(ref, argument, context):
    """Suggest values while a user is filling in a prompt or a resource template.

    The SDK does not filter for you. Whatever this returns is what the user
    sees, so the prefix match has to be written by hand.
    """
    if isinstance(ref, ResourceTemplateReference) and argument.name == "disk":
        prefix = (argument.value or "").lower()
        return Completion(
            values=[d for d in sorted(_ALLOWED_DISKS) if d.startswith(prefix)]
        )

    if isinstance(ref, PromptReference) and argument.name == "symptom":
        prefix = (argument.value or "").lower()
        suggestions = [
            "general slowness",
            "high fan noise",
            "slow disk access",
            "unresponsive windows",
        ]
        return Completion(values=[s for s in suggestions if s.startswith(prefix)])

    return None
```

The `startswith` is the line that people forget. **The SDK passes on whatever the handler returns.** A handler that ignores `argument.value` offers the full list after every keystroke, and the picker turns into a wall. `None` becomes an empty list, which is the right answer for anything that you do not serve.

[`completion_and_prompt.py`](codebox) tries a few prefixes:

```
ref/resource disk, value 'r': {"values": ["root"]}
ref/resource disk, value 'zzz': {"values": []}
ref/resource disk, value '': {"values": ["root"]}
ref/prompt symptom, value 's': {"values": ["slow disk access"]}
ref/prompt symptom, value 'H': {"values": ["high fan noise"]}
```

The capital `H` matches because our handler lowers the prefix first. The second line, a miss that returns nothing, is the one that the project's tests pin.

<details>
<summary>Show one full result, and the test</summary>

```
one full result: {"_meta": {"io.modelcontextprotocol/serverInfo": {"name": "system-info", "version": "0.2.0"}}, "completion": {"values": ["root"]}, "resultType": "complete"}
```

```python
async def test_completion_filters_by_prefix():
    async with Client(mcp) as c:
        hit = await c.complete(
            ref=ResourceTemplateReference(uri="system://disk/{disk}"),
            argument={"name": "disk", "value": "r"},
        )
        assert "root" in hit.completion.values

        miss = await c.complete(
            ref=ResourceTemplateReference(uri="system://disk/{disk}"),
            argument={"name": "disk", "value": "zzz"},
        )
        assert miss.completion.values == []
```

</details>

> **Find the mistake.** A server offers `customers://{name}`, and its handler checks that the caller may read that customer. Its author says: "The completion handler needs no such check. It only suggests names, and nobody can read a record through it." What can a curious caller do?

<details>
<summary>Show the mistake</summary>

**Collect the customer list.** Type `a`, then `b`, then `c`, and write down what comes back. For many companies the names alone are confidential, and no record has to be opened. The suggestions need the same check as the reads.

</details>

The [Completion page](https://modelcontextprotocol.io/specification/2026-07-28/server/utilities/completion) makes this a **must**: control access to sensitive suggestions, prevent disclosure through completion, validate the inputs, and limit the rate of requests. So filter by what the caller is allowed to see, and only then by the prefix. Our own list is harmless, because the error message already names the known disks.

## 5. Change notification with `subscriptions/listen`

How does a client learn that a resource has changed, without asking again and again?

It opens one request, `subscriptions/listen`, and the answer to that request stays open as a stream. A filter says what the client wants to hear. The core protocol has four fields, all optional:

```typescript
export interface SubscriptionFilter {
  toolsListChanged?: boolean;
  promptsListChanged?: boolean;
  resourcesListChanged?: boolean;
  resourceSubscriptions?: string[];
}
```

The first three are about whole lists. The fourth names single resources, and it has no counterpart for tools. An extension can add a field, as the tasks of [post 09](mcp-009) do with `taskIds`.

What the client leaves out, it does not get. The [Subscriptions page](https://modelcontextprotocol.io/specification/2026-07-28/basic/patterns/subscriptions) says that the server "**MUST NOT** send notification types the client has not explicitly requested."

> **Watch out.** A capability is not a broadcast. If your server declares `listChanged: true` and a client never opens a stream, the client hears nothing, and both sides are behaving correctly. When notifications seem to be missing, look for the listen request first, and then at its filter.

![A sequence diagram with a client and a server. The client sends subscriptions/listen with a filter that names notes://today. The server first sends an acknowledgement with the subscription id. Then a tool on the server rewrites the note, and notifications/resources/updated travels down the open stream with the URI and without the new text. Last, the client sends an ordinary resources/read.](diagrams/03-subscription-flow.svg)

*Step 3 says that something has changed. The new text arrives only after step 4.*

### Announcing a change

Nothing in our first server announces a change, so [`listen_and_cache.py`](codebox) builds a small one, with the resource `notes://today` and a tool that rewrites it:

```python
@mcp.tool()
async def rewrite_note(text: str, ctx: Context) -> str:
    """Replace today's note, then tell every listener that asked about it."""
    NOTE["text"] = text
    await ctx.notify_resource_updated("notes://today")
    await ctx.notify_resources_changed()
    return "rewritten"
```

The announcement belongs where the change happens, which is usually a tool. The static resource itself could not do it, because it cannot take a `Context` (Section 3).

The client listens inside an `async with` block, which is entered once the server has acknowledged:

```python
async def watch(client: Client) -> None:
    async with client.listen(
        tools_list_changed=True,
        resource_subscriptions=["notes://today"],
    ) as sub:
        print(f"subscription id {sub.subscription_id!r}, honored "
              f"{json.dumps(sub.honored.model_dump(mode='json', by_alias=True, exclude_none=True))}")
        await client.call_tool("rewrite_note", {"text": "second draft"})
        event = await asyncio.wait_for(sub.__anext__(), timeout=5)
        print(f"event: {event!r}")
```

After that, the script waits half a second for another event and reads the note again:

```
resources capability: subscribe=True listChanged=True
subscription id 'listen-1', honored {"toolsListChanged": true, "resourceSubscriptions": ["notes://today"]}
event: ResourceUpdated(uri='notes://today')
no second event within 0.5 s (resources list_changed was not requested)
re-read: 'second draft'
```

These lines show the rules at work:

- **The acknowledgement comes first.** The server **must** send it before any other notification of this subscription. It repeats the part of the filter that the server accepts, and the client **should** compare that with what it asked for.
- **The subscription id is the `id` of the listen request,** here `listen-1`. Each message on the stream carries it in `_meta`, under `io.modelcontextprotocol/subscriptionId`. Over stdio, where all streams share one channel, a client **must** use it to tell them apart.
- **The update names the address and brings no content.** The new text came with the second read.
- **The tool announced two things, and one arrived.** This client had not asked for `resourcesListChanged`.

Progress and log messages never appear here. They travel with the request that they belong to.

### How a stream ends

The client may end it, by closing the stream over HTTP or with `notifications/cancelled` over stdio. The connection may break. Or the server ends it, for example when it shuts down, and then it **should** first send the ordinary response to the listen request, as a sign that the end was intended. The Cancellation page adds that a server which ends a stream **must** also send `notifications/cancelled` for that listen request, and **must not** use that notification for anything else. The schema describes this for stdio.

The server remembers no subscriptions from one connection to the next. After a lost stdio connection, the client **must** send the listen request again.

> **Good to know.** This method "replaces the former `resources/subscribe` RPC and the HTTP GET endpoint", says the Subscriptions page. Code that calls `resources/subscribe` was written for an older revision, and our high-level server answers it with `-32601` (`Method not found`). If you must serve such a client, register `on_subscribe_resource` on the SDK's low-level `Server`.

You can also switch the whole mechanism off with `MCPServer(subscriptions=False)`. Then both flags are false, and the listen request itself gets `-32601`.

<details>
<summary>Show both refusals</summary>

```
== a pre-2026 resources/subscribe call ==
error -32601 'Method not found'

== MCPServer(subscriptions=False) ==
resources capability: subscribe=False listChanged=False
subscriptions/listen: error -32601 'Method not found'
```

</details>

## 6. Caching with `ttlMs` and `cacheScope`

A stream costs an open connection. Often a simpler promise is enough: "this will do for the next five minutes." The [Caching page](https://modelcontextprotocol.io/specification/2026-07-28/server/utilities/caching), which came with SEP-2549, a Specification Enhancement Proposal, requires two fields for that:

```typescript
export interface CacheableResult extends Result {
  ttlMs: number;                        // REQUIRED, minimum 0
  cacheScope: "public" | "private";     // REQUIRED
}
```

Six methods **must** send them with a complete result: `server/discover`, `tools/list`, `prompts/list`, `resources/list`, `resources/templates/list`, and `resources/read`. The missing names tell you more. `tools/call`, `prompts/get`, and `completion/complete` carry neither field, so their results say nothing about how long they stay good.

### How long: `ttlMs`

The **time to live** (TTL) is a number of milliseconds, counted from the moment the client receives the answer. During that time the client **should** treat its copy as fresh. Zero means stale at once. If the field is missing or negative, the client **should** assume zero.

It is a hint and not a guarantee, because the data may change earlier. If a client has also subscribed, the notification makes its copy stale immediately. So the two mechanisms fit together: the TTL limits how old a copy can get, and a subscription cuts that time short.

> **Watch out.** A TTL is permission to skip a request, and not an order to send one. Clients **should not** fetch again in the background each time it runs out. An implementation that polls anyway **must** spread its requests and slow down after failures, with jitter and backoff.

A copy belongs to one method and to the parameters that affect the answer, such as the `uri` of a read. A client **must not** use it for any other request. And the result of a retry that carried a user's answer ([post 08](mcp-008)) **must not** be cached at all.

### For whom: `cacheScope`

| Value | Meaning |
|---|---|
| `"public"` | Nothing in here is specific to a user. Any client, gateway, or proxy may store it and serve it to anyone. |
| `"private"` | It may be reused for the same authorisation only. A cache **must not** be shared between, for example, two access tokens. |

This one is a matter of security. A `"public"` answer may be passed on to other callers even if it came from an endpoint that requires a login. Mark a personal resource `"public"`, and one word has leaked it. The reverse does not hold: `"private"` protects nothing by itself. Servers **must not** rely on `cacheScope` alone to keep people out, so the access check stays in your code.

### What the Python server sends

Unless you say otherwise, the SDK sends the cautious answer: `ttlMs` is 0 and `cacheScope` is `"private"`. The `@mcp.resource` decorator has no argument for either. You set them for a whole method, when you create the server:

```python
hinted = MCPServer("hinted", cache_hints={"resources/read": CacheHint(ttl_ms=60_000, scope="public")})
```

[`listen_and_cache.py`](codebox) compares the two:

```
default:     resources/list ttlMs=0 'private'; resources/read ttlMs=0 'private'
cache_hints: resources/list ttlMs=0 'private'; resources/read ttlMs=60000 'public'
cache_hints for prompts/get: ValueError: cache_hints keys must be cacheable methods (see CacheableMethod); got: 'prompts/get'
```

> **Watch out.** The hint covers *every* read that this server answers, whichever resource it names. One personal resource among twenty public ones is enough to make `"public"` wrong for all of them. For a value per resource, build the `ReadResourceResult` yourself, in an `on_read_resource` handler on the low-level `Server`.

The SDK's `Client` follows these hints without being asked. It keeps its copies in memory, and an update on a listen stream throws the matching copy away.

## 7. Pagination, and what the high-level server does not do

Four methods can deliver their answer in pages: `resources/list`, `resources/templates/list`, `prompts/list`, and `tools/list`. The server decides how large a page is. If there is more, the result has a `nextCursor`, and the client sends that string back as `cursor` to get the next page. If the field is missing, the list is complete.

The cursor is **opaque**: its content is the server's business. A client **must not** take it apart, or conclude anything from its value.

> **Predict first.** A server returns ten resources and `"nextCursor": ""`, an empty string. What should the client do?
>
> - **A.** Stop, because an empty cursor means that nothing is left.
> - **B.** Treat the answer as broken, because a cursor needs content.
> - **C.** Ask for the next page, and send the empty string as the cursor.

<details>
<summary>Check your prediction</summary>

**C.** The field is there, so there is another page. That the string is empty is a fact about its content, and the content is none of the client's business. A is what Python does by itself if you write `while page.next_cursor:`, because an empty string counts as false. Write `is not None`.

</details>

The [Pagination page](https://modelcontextprotocol.io/specification/2026-07-28/server/utilities/pagination) names this trap: "an empty string is a valid cursor and thus **MUST NOT** be treated as the end of results".

Pages are also cached one by one, which leads to three more rules:

- **Each page has its own `ttlMs`,** and its own clock. The pages may come from different moments, so a client that needs one consistent list **should** start again from the first page.
- **All pages of a list have the same `cacheScope`.** The server **must** see to that.
- **An invalid cursor should give the error `-32602`.** If a cursor that used to work is refused, the client **should** throw away all its pages and begin again.

### On the high-level Python server, there is one page

`MCPServer` ignores the cursor. [`resource_surface.py`](codebox) sends one that the server never issued:

```
== resources/list with cursor 'page-2' ==
1 resource(s); ttlMs=0 cacheScope='private' nextCursor=None
```

It returns the whole list, with no next page and no error. A server with five thousand resources would send all five thousand every time. That is allowed, because the server chooses the page size, and still a surprise for whoever runs it.

> **Tip.** Before you write pagination, ask whether you need the long list. One template such as `system://disk/{disk}`, with a completion handler behind it, replaces thousands of entries. If you do need pages, write the list handler on the low-level `Server`, whose `on_list_resources` receives the cursor.

The client side has no such gap. `list_tools`, `list_resources`, `list_resource_templates`, and `list_prompts` all accept `cursor=`.

## 8. Prompts as user-invoked entry points

Now for the leaflets by the till. A **prompt** is an opening that the server has prepared and that a person picks, typically as a slash command or from a menu. The host lists the prompts with `prompts/list`. When the user chooses one, the host fetches it, and the conversation begins with its messages.

Here is our entry in the list. Only `name` is required, for the prompt and for each argument. Both may have a title and a description, and the prompt also icons:

```
{"name": "diagnose_performance", "title": "Diagnose slow machine", "description": "Start an investigation into why this machine feels slow.", "arguments": [{"name": "symptom", "required": false}]}
```

And this is the request that fetches it, as [`client_requests.py`](codebox) prints it:

```
{
  "method": "prompts/get",
  "params": {
    "name": "diagnose_performance",
    "arguments": {
      "symptom": "high fan noise"
    }
  }
}
```

The result is an optional description and a list of messages. A message has a `role`, which is `"user"` or `"assistant"`, and one piece of content: text, an image, audio, a link to a resource, or an embedded resource. **There is no system role.** If you want to set the scene, do it in the text of the first user message.

### A template that runs code

```python
@mcp.prompt(
    title="Diagnose slow machine",
    description="Start an investigation into why this machine feels slow.",
)
def diagnose_performance(symptom: str = "general slowness") -> list[Message]:
    """Build an opening message with a live snapshot already attached."""
    cpu = psutil.cpu_percent(interval=0.5)
    mem = psutil.virtual_memory()

    return [
        UserMessage(
            f"This machine is showing {symptom}.\n\n"
            f"Current readings: CPU {cpu:.1f} percent, "
            f"memory {mem.percent:.1f} percent used.\n\n"
            "Investigate the likely cause. Use the process tools if you need "
            "to see what is running, and tell me what you would check next."
        )
    ]
```

This is what separates a prompt from a saved piece of text. The user picks *Diagnose slow machine*, and the conversation opens with the processor (CPU) and memory figures of this moment. The model did not have to decide to look, and no tool was called. Because a prompt carries no caching hints, no server can declare such a reading fresh for the next hour either.

A prompt function may return a string, a `Message`, a dict, a content block, or a sequence of these. A bare string becomes a user message. [`completion_and_prompt.py`](codebox) shows ours expanded:

```
description: 'Start an investigation into why this machine feels slow.'; 1 message(s)
role 'user', content type 'text'
first line: 'This machine is showing high fan noise.'
result carries ttlMs: False
```

<details>
<summary>Show the test that pins both halves, the symptom and the live reading</summary>

```python
async def test_prompt_embeds_a_live_reading():
    async with Client(mcp) as c:
        result = await c.get_prompt(
            "diagnose_performance", {"symptom": "high fan noise"}
        )
        text = result.messages[0].content.text
        assert "high fan noise" in text
        assert "CPU" in text
```

</details>

### Two things that surprise people

**All arguments are strings.** A tool has a schema with numbers, booleans, and nested objects. A prompt has a flat set of text fields, because a person fills them in. The Python client checks this before it sends anything:

```
get_prompt('review', {'code': 42}): refused by the client before sending: ('arguments', 'code') Input should be a valid string
```

So send `"42"`, turn it into a number on the server, and say in the argument's description which format you expect.

**The SDK's error code is not the one in the specification.** The [Prompts page](https://modelcontextprotocol.io/specification/2026-07-28/server/prompts) says that an unknown prompt or a missing argument **should** give `-32602`, and an internal failure `-32603`. With `mcp==2.3.0`, both mistakes come back as internal errors:

```
get_prompt('review', {}): error -32603 'Internal server error'
get_prompt('no_such_prompt', {}): error -32603 'Internal server error'
```

> **Tip.** If your client shows "check the arguments" when it sees `-32602`, it will not do so for these two mistakes. Compare the arguments with the `required` flags from `prompts/list` before you send them. In your own prompt function you can raise `MCPError` with `-32602` for a bad value. And when you meet a bare `Internal server error`, read the server's log.

A prompt may also ask the user something first, by returning `input_required`. The SDK's shortcut for that, `Resolve`, works for tools only, so here you write the message by hand ([post 08](mcp-008)).

## 9. Titles, icons, and annotations

A few small fields decide how your work looks in somebody else's application.

**`name` and `title`.** The name is for programs, and the title is for people and may contain spaces. A host shows the title, and the name if there is none. Tools have one more place to look, `annotations.title` ([post 06](mcp-006)).

**`icons`.** Each icon has a `src`, and optionally a `mimeType`, `sizes`, and a `theme`. No host is obliged to draw them. One that does **must** treat them as untrusted, and reject addresses such as `file:` or `javascript:`. So use an `https:` or `data:` address, and host the picture on the same origin as your server.

**`annotations`.** Resources, templates, and all content blocks can carry three hints:

| Field | Value | What it says |
|---|---|---|
| `audience` | a list of `"user"` and `"assistant"` | Who this is meant for |
| `priority` | a number from 0.0 to 1.0 | 1 is effectively required, 0 is entirely optional |
| `lastModified` | a timestamp in ISO 8601 form, such as `"2025-01-12T15:00:58Z"` | When it last changed |

With `audience: ["user"]` you tell the host that a document is for a person to look at, and not for the model. The host may follow the hint or ignore it. Nothing enforces it, so never use it to keep a secret from the model.

**`size`.** The schema defines it as "The size of the raw resource content, in bytes (i.e., before base64 encoding or any tokenization), if known." With it, a host can show the size of a file, and estimate how much of the model's context a resource will take. For anything large, set it.

## 10. A decision table: tool, resource, or prompt

First, what the protocol gives to each. These are facts and not preferences:

| | Tools | Resources | Prompts |
|---|---|---|---|
| Who starts it | the model | the application | the user |
| Method | `tools/call` | `resources/read` | `prompts/get` |
| Found by | name | URI | name |
| Arguments | JSON Schema, any type | variables in the URI | strings only |
| Result says how long it is fresh | no | **yes** | no |
| Change notification for a single item | no | **yes** | no |
| Suggestions while typing | no | **yes** | **yes** |
| List can have pages | yes | yes | yes |
| May ask the user for input | yes | yes | yes |

And here is how that works out for things that you might build:

| What you have | Primitive | Why |
|---|---|---|
| The text of a document that the user has picked | **resource** | The decision has been made. The model could only guess at it again. |
| Full-text search in ten million documents | **tool** | The model has to invent the query, and the result has no address yet. |
| This week's on-call rota, read-only, renewed hourly | **resource** | It can have a real TTL, and a client can watch it. |
| One report for each of thousands of customers | **resource template** | The customer's id is the variable, and completion makes it a picker. |
| Restarting a service | **tool** | It changes the world, and the model must be able to reach it in the middle of a task. |
| "Review this pull request" as a slash command | **prompt** | The user chooses to start it, and the server supplies the checklist. |
| An opening for an incident, with live figures | **prompt** | The function runs code, so the figures are in the first message. |
| A log file of 40 megabytes (MB) | **tool with a resource link** | The tool returns a summary and a pointer, and the host fetches the rest if needed. |

So why do so many servers have only tools? Because that is the easy way. `@mcp.tool()` works as soon as a host offers its tools to the model, while a resource waits for the host to build something around it. So `get_config` ships as a tool, and the model spends a call on something that nobody needed it to think about.

> **Tip.** You need not choose only one. Offer the data as a resource, because that is what it is. If the model must also reach it, add a thin tool that returns a `resource_link`, a content block with the same URI in it ([post 06](mcp-006)). There is one definition of the data, with two doors.

Two rules hold for all three primitives:

- **The list must not depend on what happened before.** [Post 02](mcp-002) showed why for tools, and the pages on resources and prompts say the same. You may filter by the caller's authorisation. You may not have a `connect_project` tool that makes new resources appear.
- **Descriptions can reach the model.** A host may put the description of a resource or a prompt into the context before anybody uses it. So the attacks through tool descriptions in [post 19](mcp-019) concern these texts too.

## 11. Make it run: the project and the scripts behind this post

The server is the project of [post 05](mcp-005) in the [code panel](codebox), and seven of its 29 tests cover the resources, the prompt, and the completions. Six scripts print what this post quotes. Press Run on any of them: each takes a few seconds, runs client and server in one process, and needs neither a host nor a network.

- [`resource_surface.py`](codebox): the capabilities, the three lists, a cursor, and two reads (Sections 2, 7 and 8).
- [`registration_errors.py`](codebox): three addresses that work, and six that are refused (Section 3).
- [`template_refusals.py`](codebox): four hostile reads, and the layer that stopped each (Section 3).
- [`client_requests.py`](codebox): what the client sends (Sections 4 and 8), and a listen request. To see it, the script wraps a private method of the SDK, which a later release may move.
- [`completion_and_prompt.py`](codebox): the suggestions, the prompt, and its errors (Sections 4 and 8).
- [`listen_and_cache.py`](codebox): a listen stream and the caching hints (Sections 5 and 6).

The disk figures and the processes come from the machine that runs the script, so yours will differ.

## Case file: the station with four tools

Time to use all of it. The station below is invented.

A small radio station keeps its archive on a server that anybody at the station can log in to, and everything on it is a tool. `search_recordings` looks through forty years of tapes. `get_running_order` returns tonight's programme, the same for everyone. `get_guests` returns the names and private telephone numbers of the guests of whoever is logged in. `move_item` changes the running order. The studio's application shows the running order beside the microphone, and refreshes it whenever somebody looks at it.

On Monday the server counts 900 calls of `get_running_order`. The programme changed three times that day. You are asked to help.

> **Case question 1.** Why could the studio's application not simply show the copy that it had fetched a minute earlier?
>
> - **A.** Because it had not asked for `toolsListChanged`, so it could not know that its copy was still good.
> - **B.** Because the result of a tool call says nothing about how long it stays fresh.
> - **C.** Because the results of a tool are private, so the application may not store them.

<details>
<summary>Check your answer</summary>

**B.** `tools/call` carries neither `ttlMs` nor `cacheScope`, so any reuse would be a guess. A would report a change in the list of tools, and not in tonight's programme. C sounds careful, but no field in the result says "private" either.

</details>

You make two resources out of two tools: `station://running-order`, and `station://guests`, which looks up the caller and returns that person's guests. The team is pleased and goes one step further. It sets a hint for `resources/read`, ten minutes and `"public"`, "because the running order is the same for everyone". Between the applications and the server stands a gateway that keeps copies.

On Tuesday at 18:02, Ilse opens the guest list and sees the telephone numbers of Tom's guests. The server's log shows one read of `station://guests` that evening. It came at 18:00 with Tom's login, and the answer was correct.

> **Case question 2.** What went wrong?
>
> - **A.** The gateway gave Ilse the copy that it had stored for Tom.
> - **B.** The function behind `station://guests` mixed up two callers.
> - **C.** The SDK's path check let a wrong name through.

<details>
<summary>Check your answer</summary>

**A.** Ilse's read never reached the server, so nothing on the server can have answered it wrongly. That clears B and C, and `station://guests` has no variable to check anyway. The hint was meant for one resource, and it covers every read. For ten minutes, `"public"` allowed the gateway to give Tom's answer to anyone.

</details>

The hint goes back to `"private"`, still with ten minutes, and the gateway stops keeping copies. On Wednesday at 19:52 a guest cancels, and the producer uses `move_item` to fill the gap. The studio had read the order at 19:50, and goes on showing the old one until 20:00.

> **Case question 3.** How does the studio learn of such a change at once?
>
> - **A.** `move_item` announces that the list of resources has changed, and the studio's client asks for `resourcesListChanged`.
> - **B.** The server sets the TTL to zero, so that clients are told as soon as their copy is stale.
> - **C.** `move_item` announces that `station://running-order` was updated, and the studio's client opens a stream that names this address.

<details>
<summary>Check your answer</summary>

**C.** The notification makes the copy stale at once, and the application reads the new order. A announces the wrong thing: the list still has the same two entries, and only the content of one is new. With B nobody is told anything. The change would show the next time somebody looks, and on Monday that meant 900 requests.

</details>

<details>
<summary>Close the case</summary>

Two of the four tools become resources. `search_recordings` and `move_item` stay tools, because the model has to invent the query, and because moving an item changes something. The hint stays private, since one server-wide value has to suit the most sensitive resource. If the guest list should be fetched afresh each time, it needs a TTL of zero. On this server that would hit the running order too, so give each resource its own value on the low-level server. And the stream takes care of the eight minutes in between.

</details>

## Common pitfalls

A last look at the traps, each of which you have now met:

1. Making a tool of something that a person or the application has already chosen.
2. Taking three refused path tricks as proof that the handler needs no allowlist.
3. Returning the full list from a completion handler, or suggesting names that the caller may not see.
4. Waiting for a notification that no listen stream has asked for.
5. Setting `"public"` for all reads because one resource is the same for everyone.
6. Ending a paginated loop at an empty cursor, or expecting pages from the high-level server.

## Further reading

- Specification, [*"Resources"*](https://modelcontextprotocol.io/specification/2026-07-28/server/resources), revision 2026-07-28: the fields, the URI schemes, the error for a missing resource, and the duties of the server.
- Specification, [*"Prompts"*](https://modelcontextprotocol.io/specification/2026-07-28/server/prompts), revision 2026-07-28: the messages, their content types, and the error codes.
- Specification, [*"Completion"*](https://modelcontextprotocol.io/specification/2026-07-28/server/utilities/completion), revision 2026-07-28: the two kinds of reference, the limit of 100, and the security rules.
- Specification, [*"Subscriptions"*](https://modelcontextprotocol.io/specification/2026-07-28/basic/patterns/subscriptions), revision 2026-07-28: the filter, the acknowledgement, and how a stream ends.
- Specification, [*"Caching"*](https://modelcontextprotocol.io/specification/2026-07-28/server/utilities/caching), revision 2026-07-28, and SEP-2549: the six methods, the TTL, and the warning about `"public"`.
- Specification, [*"Pagination"*](https://modelcontextprotocol.io/specification/2026-07-28/server/utilities/pagination), revision 2026-07-28: the four methods and the opaque cursor.
- [RFC 6570](https://www.rfc-editor.org/rfc/rfc6570), [*URI Template*](https://www.rfc-editor.org/rfc/rfc6570), and [RFC 3986](https://www.rfc-editor.org/rfc/rfc3986), [*Uniform Resource Identifier (URI): Generic Syntax*](https://www.rfc-editor.org/rfc/rfc3986).
- [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk), release 2.3.0: `@mcp.resource`, `@mcp.prompt()`, `@mcp.completion()`, `ResourceSecurity`, `cache_hints`, and `Client.listen`.

## What to read next

- **[Post 08 - Elicitation and MRTR: asking the user mid-call](mcp-008):** what a tool does when it needs a person's answer before it can finish.
- **[Post 13 - Project 1: A secure database analyst](mcp-013):** the decision table in a real server, with the database's schema as a resource beside the query tool.
