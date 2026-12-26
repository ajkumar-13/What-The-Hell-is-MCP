# 05 - Your first MCP server

> **TL;DR.** In this post you build a server for the Model Context Protocol (MCP) on your own computer, and a host starts it. The server is an ordinary Python package with two tools, and you will see how little of what it sends you have to write yourself. The harder part comes afterwards: a first server that goes wrong often says nothing at all. So we also learn to question it directly, and in which order to ask.

![A host process on the left starts a Python server process on the right. Three labelled channels run between them. The host writes JSON-RPC requests to the server's standard input. The server answers on standard output, where nothing else may be written. Its log lines go to standard error, which a host may keep in a log file.](diagrams/01-your-file-and-the-host.svg)

*The host starts your server as a child process, a program that belongs to the one that launched it. They talk through three streams.*

<details>
<summary>In a hurry? The whole post in one minute</summary>

Reading the full post? Leave this closed, because it gives away the answers.

- **You write functions, and the SDK writes the protocol.** The software development kit (SDK) turns a function's name, type hints, defaults, and docstring into the JSON that the model reads.
- **A schema is a description, not a guard for everything.** `limit: int` lets 9,999 through. The bounds have to be checked in the function.
- **A healthy server looks dead.** Started in a terminal, it prints nothing and waits for a request.
- **A host does not see what your terminal sees.** Write the full path to `uv` and to the project, quit the host completely, and start it again.
- **Standard output belongs to the protocol.** One line, printed and flushed before the server started, reached the client as a broken message.
- **When nothing appears, ask five questions in order:** does it run alone, are the paths absolute, is the file valid JSON, did the host restart, and is standard output clean?

**Have ten minutes?** Read [Section 5](#5-a-tool-with-arguments-and-how-a-signature-becomes-a-schema) for the schema, [Section 6](#6-connecting-it-to-a-host) for the host, and [Section 8](#8-troubleshooting-honestly) for the five questions.

</details>

> **Before you start.**
>
> **Prerequisites:** [Post 03 - The wire protocol: JSON-RPC, discovery, and the stateless model](mcp-003). If you come straight from post 02, that works too: we explain what we need from posts 03 and 04 on the way.
>
> **Safe to skip?** You can skip this post if you can build a `uv` project around `mcp[cli]==2.3.0`, predict the input schema of a typed function, talk to a server by hand over standard input and output (stdio), and get a local server to appear in a desktop host.
>
> **After reading, you will be able to:**
>
> - Create a uv project for an MCP server, pinned to one SDK release, that a desktop host can spawn.
> - Register a tool with @mcp.tool() and read the input schema the SDK generates from the function's type hints and defaults.
> - Drive the server by hand over standard input and output, one JSON-RPC request per line, and read each response or error.
> - Diagnose a server that does not appear in a host by checking the standalone run, the paths, the JSON, the restart and stdout, in that order.

---

## 1. The question: what is the smallest useful server?

The telephone rings in a car workshop. "My car makes a noise," says the caller. A sort of grinding, or perhaps a whistle.

The mechanic does not ask for a better description. They ask whether the noise is there when the car stands still, and then whether it stays when the engine is off. Each answer crosses out a part of the car. In the end they say: "Start it, and hold the phone to the engine."

Your first server may well ring you up like this. You have written sixty careful lines, and the host shows no tools and perhaps no error either. The host is the caller, and it is bad at describing noises. So in this post we build the car, and we also practise holding the phone to the engine.

One question goes with us: **what is the smallest useful MCP server, and where does the protocol go once the SDK is doing its job?**

Our server reports on the computer that it runs on. `get_system_info` takes a snapshot of processor (CPU), memory, and disk use. `find_process` searches the running programs by name. It makes a good first server for four reasons:

- **It needs no credentials.** There is no key, no database, and no network between you and the protocol.
- **Its data is live.** When the CPU number changes between two calls, you know that the call really happened.
- **One tool has no arguments, and the other has two.** That is the smallest pair that shows how a Python signature becomes a schema.
- **It makes you think about privacy.** Process names are real facts about your machine. What a server returns goes into the conversation, and with a cloud model also to the model's provider. Better to notice that on a harmless server.

## 2. Setup: a project, not a script

The finished project is in the [code panel](codebox), for reading. Here you build your own copy as you go. You need Python 3.10 or newer and [uv](https://docs.astral.sh/uv/), a package manager for Python. Check both:

```bash lesson
python --version
uv --version
```

Then create the project and add two dependencies, the SDK and `psutil`, a library that reads system information:

```bash lesson
uv init --package --build-backend hatch --name system-info mcp-system-info
cd mcp-system-info
uv add "mcp[cli]==2.3.0" psutil
```

Two details in these lines matter.

**`--package` makes the code installable.** It puts the code under `src/system_info/` and names a **build backend**, the tool that turns the folder into an installable package. So `uv run` can install it into the project's environment, and `python -m system_info` finds it. Without a build backend, nothing tells Python to look in `src/`, and the server never starts.

> **Good to know.** Since version 0.12, `uv init` makes a package even without the flag. With it, the command does the same in older versions.

**`==2.3.0` is an exact pin.** This series targets protocol revision **2026-07-28**, which the 2.x line of the SDK speaks. Releases within that line have changed what a server publishes, so only the exact version gives you the outputs printed below. `uv add` writes the pin into `pyproject.toml` and every resolved version into `uv.lock`. Each later `uv run` uses those versions, including the one that a host starts.

> **Watch out.** Many tutorials still import `FastMCP` from `mcp.server.fastmcp`. That is the 1.x SDK, and in 2.x the import fails. Do not repair only the import line. Such code was written for an earlier protocol revision too, so its message shapes may be out of date as well.

<details>
<summary>Show the error, and the 1.x import that still works</summary>

[`sdk_errors.py`](codebox) tries the old import:

```
import mcp.server.fastmcp
    ModuleNotFoundError: No module named 'mcp.server.fastmcp'. This is mcp 2.x, where FastMCP was renamed to MCPServer (from mcp.server.mcpserver import MCPServer) and other APIs changed; see the migration guide at https://py.sdk.modelcontextprotocol.io/v2/migration/#fastmcp-renamed-to-mcpserver or pin 'mcp<2' to keep running v1 code.
```

The other old import, `mcp.types`, still works, because 2.x keeps it as a mirror of the separate package `mcp_types`. The same script prints `mcp.types.Tool is mcp_types.Tool: True`.

</details>

The finished project looks like this:

```
mcp-system-info/
├── pyproject.toml
├── README.md
├── src/
│   └── system_info/
│       ├── __init__.py
│       ├── __main__.py       # the entry point
│       ├── app.py            # this post
│       ├── tools.py          # this post
│       ├── resources.py      # post 07
│       ├── interactive.py    # post 08
│       ├── progress.py       # post 09
│       └── request_state.py  # post 21
└── tests/
    ├── test_server.py
    └── test_request_state_key.py  # post 21
```

It is a package and not a single `server.py`, because a growing server wants its parts in separate files. You need only the first four files under `system_info/`. `uv init` has already created `__init__.py`. Replace its content with one line, and add a second in Section 4:

```python
from .app import mcp
```

(uv also wrote a start command into `pyproject.toml` that points at the old content. We do not use it.)

## 3. The smallest server that runs

This is [`app.py`](codebox) as it stands in the finished project:

```python
"""The server instance itself.

Everything else in this package imports `mcp` from here and hangs a tool, a
resource, or a prompt off it. Keeping the instance in its own module is what
lets the registrations live in separate files without a circular import.
"""

from __future__ import annotations

import logging
import sys

from mcp.server.mcpserver import MCPServer

from .request_state import request_state_security

# Under the stdio transport, standard output carries the protocol, and nothing
# else may be written there. So every log line goes to standard error, which a
# host may keep in a log file. Set this up before any other module has a chance
# to write something.
logging.basicConfig(
    stream=sys.stderr,
    level=logging.INFO,
    format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
)

log = logging.getLogger("system-info")

# The SDK does not look the version up: without the argument it sends an empty string.
# A test compares it with pyproject.toml.
mcp = MCPServer("system-info", version="0.2.0", request_state_security=request_state_security())
```

In your own copy, leave out the import of `request_state_security` and end the file with `mcp = MCPServer("system-info", version="0.1.0")`, or whatever version your `pyproject.toml` names. The argument that you leave out is for post 21, where several copies of the server share a key. With nothing configured it is `None`, which is the same as leaving it out.

**`MCPServer(...)` creates the server.** The first string is the name that it reports about itself, next to its version. The name need not be unique, and [post 02](mcp-002) explained why a host should not rely on it.

**`logging.basicConfig(stream=sys.stderr, ...)` is the line that will save you an evening.** A desktop host uses the **stdio transport**: it starts your program and talks to it through standard input and standard output ([post 04](mcp-004)). The specification describes this among its [transports](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports), and its [stdio page](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/stdio) says that the server **MUST NOT** write anything to standard output that is not a valid MCP message. Standard error is free for log lines, and a host may capture, forward, or ignore them.

Notice what is missing: no port, no handshake, no list of capabilities. A client declares its capabilities with every request, and the SDK answers the question about the server's own, `server/discover`, without any code from you.

The entry point is [`__main__.py`](codebox), which reads its arguments and calls `run()`:

```python
from __future__ import annotations

import argparse

from . import mcp


def main() -> None:
    parser = argparse.ArgumentParser(prog="system-info")
    parser.add_argument(
        "--http",
        action="store_true",
        help="serve over Streamable HTTP instead of stdio",
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    if args.http:
        # Bind to loopback by default. A local server listening on 0.0.0.0 is
        # reachable by anything on the network, and this one reports on your
        # machine and can terminate processes on it.
        mcp.run("streamable-http", host=args.host, port=args.port)
    else:
        mcp.run()


if __name__ == "__main__":
    main()
```

The first argument of `mcp.run()` is the transport, and it defaults to `"stdio"`. So the bare `mcp.run()` is what a desktop host needs. The call is synchronous: it returns only when the server stops. The other branch serves over the Hypertext Transfer Protocol (HTTP).

> **Watch out.** `host` and `port` belong to `run()`. If you hand them to the constructor, the server stops before it starts: `TypeError: MCPServer.__init__() got an unexpected keyword argument 'port'`.

Now start it:

```bash lesson
uv run python -m system_info
```

> **Predict first.** The cursor jumps to the next line, and nothing else happens. A minute later the terminal is still empty. What do you conclude?
>
> - **A.** The server has crashed without a message.
> - **B.** The log lines are going to the wrong place.
> - **C.** Nothing is wrong, and the server is working.

<details>
<summary>Check your prediction</summary>

**C.** The server is reading standard input, and nobody has written to it. It has no reason to greet you. A crashed program would have given you back the prompt, usually below a traceback, Python's report of an error. And this server had nothing to log yet.

</details>

So silence is what a healthy stdio server sounds like. Press Ctrl+C to stop it. If it stops by itself instead, there is a traceback, and that is your bug.

## 4. The first tool

A server without tools is a polite listener. Before we write one, look at what a client will receive. This is the entry for our first tool in the answer to `tools/list`, as [`tool_surface.py`](codebox) prints it:

```json
{
  "name": "get_system_info",
  "title": "Get system snapshot",
  "description": "Read current CPU, memory, and disk usage for this machine.\n\n    Returns a single snapshot taken over a short sampling interval.\n    ",
  "inputSchema": {
    "type": "object",
    "properties": {},
    "title": "get_system_infoArguments"
  },
  "outputSchema": {
    "properties": {
      "cpu_percent": {"title": "Cpu Percent", "type": "number"},
      "memory_percent": {"title": "Memory Percent", "type": "number"},
      "memory_used_gb": {"title": "Memory Used Gb", "type": "integer"},
      "memory_total_gb": {"title": "Memory Total Gb", "type": "integer"},
      "disk_percent": {"title": "Disk Percent", "type": "number"},
      "disk_used_gb": {"title": "Disk Used Gb", "type": "integer"},
      "disk_total_gb": {"title": "Disk Total Gb", "type": "integer"}
    },
    "required": [
      "cpu_percent",
      "memory_percent",
      "memory_used_gb",
      "memory_total_gb",
      "disk_percent",
      "disk_used_gb",
      "disk_total_gb"
    ],
    "title": "SystemSnapshot",
    "type": "object"
  },
  "annotations": {
    "readOnlyHint": true,
    "destructiveHint": false,
    "idempotentHint": true,
    "openWorldHint": false
  }
}
```

Read it from top to bottom:

- **`name`** is what gets called. Together with `inputSchema` it is all that the specification requires of a tool ([Tools page](https://modelcontextprotocol.io/specification/2026-07-28/server/tools)).
- **`title`** is for people, in the host's interface.
- **`description`** is the text from which the model learns what the tool is for.
- **`inputSchema`** describes the arguments. Here there are none.
- **`outputSchema`** promises the shape of the answer.
- **`annotations`** are hints about the tool's behaviour. Clients must treat them as untrusted unless the server is trusted.

None of this JSON was written by hand. The top of [`tools.py`](codebox) holds the imports, the hints, and the return type:

```python
from __future__ import annotations

import pathlib
from dataclasses import dataclass

import psutil
from mcp_types import ToolAnnotations

from .app import mcp

_GB = 1024**3

READ_ONLY = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)


@dataclass
class SystemSnapshot:
    """A point-in-time reading of this machine.

    The class-body annotations below are load-bearing. A class that only sets
    attributes inside __init__ has no type hints for the SDK to read, and you
    get `outputSchema: null` with no warning at all. Post 06 covers this trap.
    """

    cpu_percent: float
    memory_percent: float
    memory_used_gb: int
    memory_total_gb: int
    disk_percent: float
    disk_used_gb: int
    disk_total_gb: int
```

Further down comes the tool, a function with a **decorator** on top. The decorator, `@mcp.tool(...)`, registers the function with the server:

```python
@mcp.tool(
    title="Get system snapshot",
    annotations=READ_ONLY,
)
def get_system_info() -> SystemSnapshot:
    """Read current CPU, memory, and disk usage for this machine.

    Returns a single snapshot taken over a short sampling interval.
    """
    # A zero interval would compare against the previous call and return a
    # meaningless number on the first invocation.
    cpu = psutil.cpu_percent(interval=0.5)
    mem = psutil.virtual_memory()

    # Path.home().anchor gives "C:\\" on Windows and "/" on Unix.
    disk = psutil.disk_usage(pathlib.Path.home().anchor or "/")

    return SystemSnapshot(
        cpu_percent=round(cpu, 1),
        memory_percent=round(mem.percent, 1),
        memory_used_gb=mem.used // _GB,
        memory_total_gb=mem.total // _GB,
        disk_percent=round(disk.percent, 1),
        disk_used_gb=disk.used // _GB,
        disk_total_gb=disk.total // _GB,
    )
```

Registering happens when the file is imported. So add the second line to your `__init__.py`:

```python
from . import tools
```

Now hold the function against the JSON, and every field has a source:

| In Python | On the wire |
|---|---|
| the function's name | `name` |
| the docstring | `description` |
| the parameters, here none | `inputSchema` |
| the class `SystemSnapshot` | `outputSchema`, one property for each attribute |
| `title=` and `annotations=` | `title` and `annotations`, where `read_only_hint` becomes `readOnlyHint` |

The docstring travels with its line breaks and even its indentation. We ran Python 3.12. Python 3.13 removes the indentation when it compiles a docstring, so there the description reads `"...machine.\n\nReturns a single snapshot taken over a short sampling interval.\n"`.

One line in the body is worth stealing: `pathlib.Path.home().anchor` spares the code from asking which system it is on.

> **Watch out.** Do not forget the parentheses in `@mcp.tool()`. Without them the import fails with `TypeError: The @tool decorator was used incorrectly. Did you forget to call it? Use @tool() instead of @tool`. In a terminal you read that and smile. A host may only tell you that the process died.

`outputSchema` and `annotations` get a whole post, [post 06](mcp-006), which also covers the trap that the docstring of `SystemSnapshot` warns about.

## 5. A tool with arguments, and how a signature becomes a schema

The second tool takes input. This is its signature in [`tools.py`](codebox):

```python
def find_process(name: str, limit: int = 25) -> ProcessMatches:
```

And this is the `inputSchema` that the server publishes for it:

```json
{
  "type": "object",
  "properties": {
    "name": {"title": "Name", "type": "string"},
    "limit": {"default": 25, "title": "Limit", "type": "integer"}
  },
  "required": ["name"],
  "title": "find_processArguments"
}
```

![On the left, the Python function find_process with its parameters name, a str without a default, and limit, an int with the default 25. On the right, the JSON Schema that the SDK generated from it. An arrow runs from each parameter to the property that it became. Panels along the bottom state the rule: without a default the parameter is listed in required, and with one it carries a default keyword and is left out of required.](diagrams/02-signature-to-schema.svg)

*Follow the two colours. The default decides whether an argument may be left out.*

Four rules cover almost everything that a first server needs:

1. **The parameter's name becomes the property's name,** unchanged.
2. **The type hint becomes the type.** `str` is `"string"`, `int` is `"integer"`, `float` is `"number"`, and `bool` is `"boolean"`.
3. **A default makes a parameter optional.** `limit` has one, so it is missing from `required`.
4. **The docstring becomes the description,** and that includes what you write about the arguments.

> **Watch out.** A parameter without a type hint is published as a string, and nothing warns you. [`sdk_errors.py`](codebox) registers `def lookup(key, limit: int = 5)`, and the model is told `"key": {"title": "key", "type": "string"}`. If you meant a number, say so.

What if a caller leaves out `name`? The function does not run. The SDK returns a result that is marked as an error and names the missing field (we leave out its last line, a link):

```
isError: true
Error executing tool find_process: 1 validation error for find_processArguments
name
  Field required [type=missing, input_value={}, input_type=dict]
```

The docstring of `find_process` also says: "limit: Maximum number of processes to return, between 1 and 50."

> **Predict first.** A model asks for `"limit": 9999`. What stops it from getting 9,999 processes?
>
> - **A.** Only a check in the function's own code.
> - **B.** The schema, because the SDK validates every argument against it.
> - **C.** The docstring, because the SDK turns the range into a limit.

<details>
<summary>Check your prediction</summary>

**A.** The SDK does validate, but look at what the schema says: `limit` is an integer, and 9,999 is one. The range stands only in the docstring. The model may read it and stick to it, and the SDK passes it on as plain text.

</details>

So the range has to be written twice: in the docstring for the model, and in the code for everybody. The function's first line is that check:

```python
@mcp.tool(
    title="Find processes by name",
    annotations=READ_ONLY,
)
def find_process(name: str, limit: int = 25) -> ProcessMatches:
    """Find running processes whose name contains `name`, case-insensitively.

    Args:
        name: Substring to match against the process name.
        limit: Maximum number of processes to return, between 1 and 50.
    """
    # Clamp rather than reject. A model that asks for 5000 results is not being
    # malicious, it just does not know the limit; silently doing the sensible
    # thing beats an error the model has to recover from.
    limit = max(1, min(limit, 50))
    needle = (name or "").strip().lower()

    matches: list[ProcessInfo] = []
    for proc in psutil.process_iter(["pid", "name", "memory_info"]):
        try:
            proc_name = printable(proc.info["name"] or "")
            if needle and needle not in proc_name.lower():
                continue
            mem_info = proc.info["memory_info"]
            matches.append(
                ProcessInfo(
                    pid=proc.info["pid"],
                    name=proc_name,
                    memory_mb=round(mem_info.rss / (1024 * 1024), 1) if mem_info else 0.0,
                )
            )
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            # Processes die between the iterator yielding them and us reading
            # them. On Windows, many system processes simply refuse inspection.
            continue

    matches.sort(key=lambda p: p.memory_mb, reverse=True)

    return ProcessMatches(
        query=name,
        total_matches=len(matches),
        returned=min(len(matches), limit),
        processes=matches[:limit],
    )
```

It **clamps** the number, which means that it moves it to the nearest allowed value. We could have refused the call. But then the model would need a second round trip to ask for what we could have given it at once. The test `test_find_process_clamps_the_limit` asks for 9,999 and checks that at most 50 come back.

> **Tip.** Keep the `try` block when you copy this. A tool that gives up at the first `AccessDenied` may work on your computer and fail on the next one.

Two more dataclasses, above the first tool, carry the result. `total_matches` and `returned` are separate, so that a reader can tell "there were three" from "there were three hundred, and here are 25". The helper below them is for odd names: on Linux a name may hold bytes that are not text, and a single one would make the whole call fail.

```python
@dataclass
class ProcessInfo:
    """One matching process."""

    pid: int
    name: str
    memory_mb: float


@dataclass
class ProcessMatches:
    """The result of a process search."""

    query: str
    total_matches: int
    returned: int
    processes: list[ProcessInfo]


def printable(name: str) -> str:
    """Spell out line breaks, control characters, and bytes that are not text."""
    # ascii("\n") is "'\\n'", and the slice takes the quotes off.
    return "".join(c if c.isprintable() else ascii(c)[1:-1] for c in name)
```

That is the whole server. Now somebody else has to start it.

## 6. Connecting it to a host

A host that speaks stdio needs a command and its arguments:

```json
{
  "command": "uv",
  "args": ["--directory", "/absolute/path/to/mcp-system-info", "run", "python", "-m", "system_info"]
}
```

The table in [post 01](mcp-001) lists which file this goes into and under which key, and [post 23](mcp-023) compares the hosts in full. We use Claude Desktop, where **Settings > Developer > Edit Config** leads to the file, and creates it if there is none. If you see no Developer page, go to **Settings > Desktop app**, select **Manage** next to **Extensions**, and look under **Local MCP servers**.

| System | Claude Desktop's configuration file |
|---|---|
| Windows | `%APPDATA%\Claude\claude_desktop_config.json`. In November 2026, Claude began to [move its data](https://claude.com/docs/cowork/changelog) below `%LOCALAPPDATA%\Claude-Data`, so go by the button. |
| macOS | `~/Library/Application Support/Claude/claude_desktop_config.json` |
| Linux | `~/.config/Claude/claude_desktop_config.json` |

> **Find the mistake.** A colleague writes `"command": "uv"` and `"--directory", "mcp-system-info"` into this file and says: "It has to be right. I typed exactly the same command into my terminal, and the server started." What does the terminal have that the host may not?

<details>
<summary>Show the mistake</summary>

**A search path and a place to stand.** The terminal found `uv` through its `PATH`, the list of folders in which it looks for programs. And it found `mcp-system-info` because the colleague was in the folder above it. A host brings its own `PATH` and its own working directory, so the same words can mean something else, or nothing.

</details>

So write **both paths in full**. A desktop host may not have the `PATH` of your terminal, and you do not choose the folder that it starts from. This command prints the full path to `uv`:

```powershell
# Windows
Get-Command uv | Select-Object -ExpandProperty Source
```

```bash
# macOS and Linux
which uv
```

A complete Windows example:

```json
{
  "mcpServers": {
    "system-info": {
      "command": "C:\\Users\\yourname\\.local\\bin\\uv.exe",
      "args": [
        "--directory",
        "C:\\Users\\yourname\\code\\mcp-system-info",
        "run",
        "python",
        "-m",
        "system_info"
      ]
    }
  }
}
```

The key `system-info` is the host's name for this connection. It need not match the name in `app.py`. Look for this one in the host's menus and log files.

> **Watch out.** Double every backslash, because a single one starts an escape sequence in JSON. `\U` makes the file invalid. `\t` is worse: the file stays valid, and the path now contains a tab. Forward slashes work on Windows too, and they save you the trouble.

Then **quit the host and start it again**. (Better still, quit it before you edit, because it can overwrite the file while it runs.) Closing the window may not be enough. On Windows, right-click its icon in the system tray and choose Quit. On macOS, press Cmd+Q. Claude Desktop shows connected servers behind the plus button of the chat box, under **Connectors**. Ask how busy your computer is, allow the call, and your function runs.

### Why not let the SDK write the file?

The SDK has a command for this, `mcp install`, which edits Claude Desktop's configuration for you. It is made for a server in a single file. Ours is a package, and there the command appears to succeed and leaves you with an entry that cannot start.

<details>
<summary>Show what mcp install does with a package</summary>

`uv run mcp install path/to/server.py` loads one file on its own and looks in it for an object called `mcp`, `server`, or `app`, to read the server's name. Our `__main__.py` begins with `from . import mcp`. The dot means "from my own package", and a file loaded on its own has none. The import fails, and the command catches the failure, uses the file's name instead, and writes the entry anyway. [`mcp_install_sandbox.py`](codebox) tries it in a throwaway home directory:

```
exit code 0; terminal output: 0 characters
server entries written: ['__main__']
```

The entry runs `mcp run` on the same file. So the error comes back when the host starts it, where nobody is watching. Run by hand, that command ends with exit code 1 and this line:

```
ImportError: attempted relative import with no known parent package
```

Neither the command nor our layout is broken. They want different things.

</details>

## 7. Watching the messages go past

You do not need a host to know whether the server works. This is the moment to hold the phone to the engine.

[`stdio_by_hand.py`](codebox) starts `python -m system_info`, the same program that the host's entry starts. It writes one line to the server's standard input and reads one line from its standard output. The line is a JSON-RPC request. It has an `id`, a `method`, and `params`, and inside `params` an object called `_meta`, in which the client introduces itself:

```json
{"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "get_system_info", "arguments": {}, "_meta": {"io.modelcontextprotocol/protocolVersion": "2026-07-28", "io.modelcontextprotocol/clientInfo": {"name": "hand", "version": "1.0.0"}, "io.modelcontextprotocol/clientCapabilities": {}}}}
```

And the server answers:

```json
{"jsonrpc":"2.0","id":1,"result":{"content":[{"text":"{\n  \"cpu_percent\": 22.7,\n  \"memory_percent\": 80.2,\n  \"memory_used_gb\": 6,\n  \"memory_total_gb\": 7,\n  \"disk_percent\": 91.5,\n  \"disk_used_gb\": 358,\n  \"disk_total_gb\": 391\n}","type":"text"}],"isError":false,"resultType":"complete","structuredContent":{"cpu_percent":22.7,"memory_percent":80.2,"memory_used_gb":6,"memory_total_gb":7,"disk_percent":91.5,"disk_used_gb":358,"disk_total_gb":391},"_meta":{"io.modelcontextprotocol/serverInfo":{"name":"system-info","version":"0.2.0"}}}}
```

One line in, one line out. No greeting came first, and no session was opened. The numbers are one reading of the author's machine, and yours will differ. The shape will not.

- **The request's `_meta` has three keys.** The specification requires `protocolVersion` and `clientCapabilities` on every request, and says that a client **SHOULD** also send `clientInfo`. [Post 03](mcp-003) explains all three.
- **The answer holds the data twice.** `content` is text. `structuredContent` is the same data as an object, and it is there because the function declares a return type.
- **The server signs its answer** in `serverInfo`, as the [Base protocol page](https://modelcontextprotocol.io/specification/2026-07-28/basic) says it **SHOULD**. The version is the one that `app.py` passes.

### What a refusal looks like

The script sends four more lines. Three are wrong on purpose, and one leaves something out. Without any `_meta`, the server refuses, as the specification says it must:

```json
{"jsonrpc":"2.0","id":3,"error":{"code":-32602,"message":"params._meta must be an object carrying the required 'io.modelcontextprotocol/protocolVersion' and 'io.modelcontextprotocol/clientCapabilities' envelope keys"}}
```

A request with those two keys and without `clientInfo` is accepted. A method that does not exist gets another code, `-32601`:

```json
{"jsonrpc":"2.0","id":2,"error":{"code":-32601,"message":"Method not found","data":"tools/frobnicate"}}
```

And a misspelled tool name gets this:

```json
{"jsonrpc":"2.0","id":5,"result":{"content":[{"text":"Unknown tool: get_sysinfo","type":"text"}],"isError":true,"resultType":"complete","_meta":{"io.modelcontextprotocol/serverInfo":{"name":"system-info","version":"0.2.0"}}}}
```

The first two are **protocol errors**, with a member called `error`. The third is a *result* that says `isError: true`, like the missing argument in Section 5. A model can read such a result and try again.

> **Good to know.** Here the SDK and the specification disagree. The Tools page counts an unknown tool among the protocol errors, with the code `-32602`, and SDK 2.3.0 returns a result. For arguments that fail validation they agree: a result with `isError: true`. [Post 06](mcp-006) takes the two channels apart.

When the script closes standard input, the server exits with code 0. Standard output carried the five answers and nothing else. Standard error carried one line, the SDK's note about the misspelled tool: `Tool 'get_sysinfo' failed: 'Unknown tool: get_sysinfo'`. That is the right stream for it.

### The same server over HTTP

Started with `--http`, the server listens at `http://127.0.0.1:8000/mcp`, and the small client from [post 03](mcp-003) can read it. [`http_discover.py`](codebox) does both, on a free port.

<details>
<summary>Show what the client prints</summary>

```
server        system-info, version "0.2.0"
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

There are four tools because this is the finished project, with the additions of posts 08 and 09. The line `versions` is what the server says it supports, and not the outcome of a negotiation. The line `serverInfo` says where the name arrived: in the `_meta` of each result.

Over HTTP the two protocol errors also get a status. The missing `_meta` comes back as `HTTP 400 Bad Request` and the unknown method as `HTTP 404 Not Found`, as the specification asks. The script prints both.

</details>

> **Tip.** The fastest check of all is a test. The project's tests connect a client straight to the server object, with no process to start and no port, and still go through the real protocol code. Write one for each tool while you still remember what it should do. [Post 12](mcp-012) shows the pattern.

<details>
<summary>Show the test run</summary>

```
tests\test_request_state_key.py ...                                      [ 10%]
tests\test_server.py ..........................                          [100%]

============================= 29 passed in 9.25s ==============================
```

Of the 29 tests, 26 cover the server of posts 05 to 09, and three cover the shared key of post 21. The seconds depend on the machine.

</details>

## 8. Troubleshooting, honestly

Back to the telephone. The caller says: "Your server does not show up." You could guess. Or you could ask five questions, in an order in which each answer crosses something out.

![Five questions in a column, for a server that does not appear in a host. Does it run on its own and wait? Is every path in the configuration absolute? Is the configuration valid JSON without a byte order mark? Was the host quit and not just closed? Does standard output carry nothing but protocol? Each no leads to a repair on the right, and five times yes leads to the log that Claude Desktop keeps for the server.](diagrams/03-troubleshooting-tree.svg)

*Start at the top. The early questions need no host at all.*

### Does the server run at all?

```bash lesson
uv run python -m system_info
```

It should wait, as in Section 3. If it exits, read the traceback. `No module named 'mcp'` means that the dependencies are not installed.

### Are the command and the folder absolute paths?

Section 6 gave the reason. Check `command`, and check the folder after `--directory` as well.

### Is the configuration file valid JSON, with no byte order mark?

First look for the ordinary faults: a trailing comma, a missing brace, a single backslash. Then there is one that you cannot see.

A file can begin with a **byte order mark** (BOM), a few bytes that announce how the text is encoded. Windows PowerShell 5.1 writes one when you tell it `-Encoding UTF8`: the three bytes `EF BB BF`. Its `>` writes another encoding, UTF-16, with the mark `FF FE`. Most editors show neither.

A program that reads the file as plain UTF-8 meets a first character that is not `{`, and rejects the whole file. Then *no* server loads, and not only yours. [`bom_check.py`](codebox) shows Python doing so:

```
utf-8 with BOM   first bytes EF BB BF 7B
                 read as UTF-8 text: JSONDecodeError: Unexpected UTF-8 BOM (decode using utf-8-sig): line 1 column 1 (char 0)
utf-16 with BOM  first bytes FF FE 7B 00
                 read as UTF-8 text: UnicodeDecodeError: 'utf-8' codec can't decode byte 0xff in position 0: invalid start byte
```

Some parsers are more tolerant. Given the raw bytes, Python's own `json` works out the encoding and accepts both files. Do not bet on your host being one of them. Look at the first bytes:

```powershell
# The file that Edit Config led you to
$path = "$env:APPDATA\Claude\claude_desktop_config.json"
# Should begin 7B ({), not EF BB BF or FF FE
Format-Hex $path | Select-Object -First 2
```

If there is a mark, these lines rewrite the file without it. They repair both kinds, because `Get-Content` understands both marks:

```powershell
$content = Get-Content $path -Raw
$utf8NoBom = New-Object System.Text.UTF8Encoding $false
[System.IO.File]::WriteAllText($path, $content, $utf8NoBom)
```

### Did the host really restart?

A closed window can leave the host running. When you open it again, you may get the same process back, still with the old configuration, and nothing on the screen tells you.

> **Tip.** Take care when you end processes by name. On Windows, the desktop application and the command-line tool Claude Code are both called `claude`. That is why the command below asks for the folder as well, so that it does not end somebody's coding session.

Look for leftover processes in the task manager, or end the desktop application with a command:

```powershell
Get-Process claude -ErrorAction SilentlyContinue | Where-Object { $_.Path -match "AnthropicClaude|WindowsApps\\Claude_" } | Stop-Process -Force
```

```bash
# macOS
pkill -9 Claude
```

`AnthropicClaude` is the folder of older installations, and `WindowsApps\Claude_...` is that of the newer Windows package.

### Does standard output carry nothing but protocol?

The rule from Section 3 again: under stdio, standard output is for the protocol. That rules out `print()`, a debugger's prompt, and a library's banner.

How much harm does one do? While it serves, this SDK points everybody else's writes at standard error, as [post 04](mcp-004) shows. So a flushed `print()` inside a tool is caught. One at the top of the file, before `mcp.run()`, goes straight to the client. [`stray_print.py`](codebox) runs a server of each kind. For the `print()` inside the tool:

```
what the client logged:
    (nothing)
what the server wrote to stderr:
    about to answer
```

And for the one at the top of the file, again without the link at the end:

```
what the client logged:
    ERROR:mcp.client.stdio:Failed to parse JSONRPC message from server
    pydantic_core._pydantic_core.ValidationError: 1 validation error for union[JSONRPCRequest,JSONRPCNotification,JSONRPCResponse,JSONRPCError]
      Invalid JSON: expected ident at line 1 column 2 [type=json_invalid, input_value='noisy server starting\r', input_type=str]
```

> **Predict first.** The second client has just read a line that is not JSON. Then it calls the tool. What does it get?
>
> - **A.** An error, because the broken line is taken for the answer to its call.
> - **B.** The answer, `'42'`.
> - **C.** Nothing, because every later message is now off by one line.

<details>
<summary>Check your prediction</summary>

**B.** Each message has a line of its own, and an answer is matched by its `id`. The broken line has none, so nobody is waiting for it. This client logged the failure, dropped the line, and went on.

</details>

Do not rely on that. Another client may give up at the first broken line, because the specification does not say how to recover.

> **Watch out.** The SDK's protection has gaps. A `print()` without `flush=True` waits in Python's buffer and can reach the client when the server exits, as [post 04](mcp-004) shows. Send every message through `log.info(...)`, and you need not think about any of this.

<details>
<summary>Show the two bugs, and what the odd \r means</summary>

```python
    if where == "import":
        print("noisy server starting", flush=True)  # the bug: stdout is the protocol channel

    @mcp.tool()
    def answer() -> str:
        """Return the answer."""
        if where == "tool":
            print("about to answer", flush=True)  # the bug: stdout is the protocol channel
        return "42"
```

The `\r` in the client's log comes from Windows. There `print()` ends a line with two characters, a carriage return and a line feed, and the client splits at the line feed.

</details>

### When the host gives up waiting

One symptom is not on the list. All five answers are yes, and the host says that it could not connect, or that the server took too long. Then the file was read and the process was started. Look at what happens *before* the server can answer.

A common cause is downloading. The entry that `mcp install` writes contains `uv run --frozen --with mcp[cli]==2.3.0`. `--with` builds a fresh environment, so the first start may have to fetch packages while the host waits. The entry from Section 6 uses the project's own environment. Run `uv sync` once in the project, and nothing needs fetching at the start.

### Reading the host's log

Claude Desktop writes down what happened. It keeps a general file, `mcp.log`, and one file for each server, named after its key in the configuration:

| System | Log file |
|---|---|
| Windows | `%LOCALAPPDATA%\Claude\logs\mcp-server-system-info.log` |
| macOS | `~/Library/Logs/Claude/mcp*.log` |
| Linux | `~/.config/Claude/logs/mcp*.log` |

```powershell
Get-Content "$env:LOCALAPPDATA\Claude\logs\mcp-server-system-info.log" -Tail 30
```

If the file is not there, look in `%APPDATA%\Claude\logs`. In December 2026, Anthropic's help page named the first folder and the MCP documentation the second. Your server's standard error ends up in this file, which is why Section 3 made such a fuss about one line of logging.

## 9. Make it run: the project and the scripts behind this post

The project in the [code panel](codebox) is the finished server. Everything that this post quotes as output comes from its tests or from seven scripts beside it. They ran with `mcp==2.3.0`, `mcp-types==2.3.0`, and Python 3.12.12. Press Run on any of them: each takes a few seconds, needs no host, and stops what it started.

- [`tool_surface.py`](codebox): what the two tools publish, and a call without its argument (Sections 4 and 5).
- [`sdk_errors.py`](codebox): what the SDK says to the common slips (Sections 2 to 5).
- [`stdio_by_hand.py`](codebox): five requests, written by hand (Section 7).
- [`http_discover.py`](codebox): the same server over HTTP (Section 7).
- [`bom_check.py`](codebox): three encodings of one configuration file (Section 8).
- [`stray_print.py`](codebox): one `print()` in the tool, and one before the start (Section 8). It is the client, and it starts itself again as the broken server.
- [`mcp_install_sandbox.py`](codebox): `mcp install` on a package (Section 6). It never touches your real configuration.

## Case file: the kiln that nobody could read

Now your telephone rings. The studio below is invented.

A pottery studio works with an assistant on the studio's Windows computer. For a year the host there has had one server, `glazes`, which looks up recipes. Now Noor has written a second one, `kiln`, which reads the temperature of the kiln. "It runs," says Noor. "I start it in the terminal, it says *Kiln server ready*, and then it waits. But the host shows only the glazes."

You ask for the new entry in the configuration. Both of its paths are absolute.

> **Case question 1.** Noor goes on: "I saved the file, closed the window, and opened it again. The glazes still work. Both servers share one file, so the file must be fine." What do you answer?
>
> - **A.** Agreed. If the file were broken, the glazes would be gone too.
> - **B.** The glazes' entry is fine, and the fault is in the kiln's entry.
> - **C.** That does not follow. The host may never have read the new file.

<details>
<summary>Check your answer</summary>

**C.** A closed window can leave the host running with the file that it read this morning. As long as that is possible, working glazes say nothing about the new file. A would be a good argument after a real restart. The list would send you to the file next, but Noor is sure of it. So let the host be the judge: quit it from the system tray, and start it again.

</details>

Noor quits the host properly and starts it. Now *both* servers are missing. The file looks perfect in the editor, with every comma in place and every backslash doubled. Noor mentions that a short script in Windows PowerShell 5.1 put the new entry in, and that its last line writes the file with `>`.

> **Case question 2.** What do you look at next?
>
> - **A.** The first bytes of the configuration file.
> - **B.** The Python code of the kiln server.
> - **C.** The full path to `uv`.

<details>
<summary>Check your answer</summary>

**A.** The glazes disappeared too, and nobody touched their entry. So look for a fault that both share, and that is the file. It looks right, which leaves what an editor does not show. In this PowerShell, `>` writes UTF-16, so expect `FF FE` in front. B and C could only explain a missing kiln.

</details>

The file is rewritten without the mark, and the glazes are back. The kiln is not. According to its log, this host gave up because the first message from the server was not valid JSON. Noor shows you the top of the program: `print("Kiln server ready", flush=True)`, and below it the call that starts the server.

> **Case question 3.** Which repair do you suggest?
>
> - **A.** Move the greeting into the tool, where the SDK catches a flushed `print()`.
> - **B.** Send the greeting through `logging`, set up for standard error.
> - **C.** Print the greeting as a JSON string, so that the host can parse it.

<details>
<summary>Check your answer</summary>

**B.** The greeting is flushed before the server starts, so it is the first line that the host reads. On standard error it does no harm, and it can land in the log. A silences the symptom and leans on a courtesy of this one SDK. C gives the host valid JSON that is still not an MCP message, and the rule asks for messages.

</details>

<details>
<summary>Close the case</summary>

Three faults were stacked on top of each other, and each hid the next: a host that had not restarted, a mark that no editor showed, and a friendly greeting on the wrong stream. The last one was in the first thing that Noor told you. A healthy stdio server keeps standard output empty until it is asked something.

</details>

## Common pitfalls

A last look at the traps, each of which you have now met:

1. Writing `"uv"` or a relative folder into the host's file, because the same command worked in the terminal.
2. Single backslashes in a Windows path, or an invisible mark at the start of the file.
3. Closing the host's window and believing that it has restarted.
4. Printing a greeting or a debugging line to standard output.
5. Expecting the schema to enforce a range that stands only in the docstring.
6. Pointing `mcp install` at a package, and trusting its exit code 0.

## Further reading

- Specification, [*"Tools"*](https://modelcontextprotocol.io/specification/2026-07-28/server/tools), revision 2026-07-28: the fields of a tool, annotations as untrusted hints, and the two kinds of error.
- Specification, [*"stdio"*](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/stdio), revision 2026-07-28: what may be written to which stream, and how a server is stopped.
- Specification, [*"Base protocol"*](https://modelcontextprotocol.io/specification/2026-07-28/basic), revision 2026-07-28: the required `_meta` keys, and the error codes with their HTTP statuses.
- [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk), release 2.3.0: `MCPServer`, `@mcp.tool()`, `run()`, and `mcp install`.
- Astral, [*uv documentation*](https://docs.astral.sh/uv/): `uv init --package`, `uv add`, `uv lock`, `uv sync`, and `uv run --directory`.
- Model Context Protocol, [*Connect to local MCP servers*](https://modelcontextprotocol.io/docs/develop/connect-local-servers): Claude Desktop's configuration file on three systems, and a checklist of its own.
- Anthropic, [*"Getting started with local MCP servers on Claude Desktop"*](https://support.claude.com/en/articles/10949351-getting-started-with-local-mcp-servers-on-claude-desktop): where to see connected servers, and where the logs are.

## What to read next

- **[Post 06 - Tools in depth: schemas, structured output, and annotations](mcp-006):** the two fields that this post showed and did not explain, and why the schema decides whether a model calls your tool correctly.
- **[Post 10 - Building your own MCP client](mcp-010):** the other end of the pipe that you worked by hand in Section 7, written properly.
