# house-call

You name an MCP server, and `house-call` visits it as a host would. It tells you what is broken, what will confuse a model or a person, and what to do about it. No tool is called unless you name it.

This folder belongs to a project page on axonn.in, which explains how it was built and tested.

**It is no sandbox.** To visit a server over stdio, it starts the server's program with your rights. If you do not trust the server, do all of this in a container or a virtual machine. **And no finding is no seal of approval:** a visit sees what a server shows, and not what its code does.

## Install

You need [uv](https://docs.astral.sh/uv/). In this folder:

```bash
uv sync --frozen --no-dev
uv run --no-dev house-call --help
```

It needs Python 3.11 or later, which uv installs if you do not have it.

## See it work

The file `scripts/patients.py` holds small servers with one planted fault each. This one says hello on standard output, where only messages may stand:

```bash
uv run --no-dev house-call visit -- python "$PWD/scripts/patients.py" greeting
```

The answer has one finding:

```text
pool 1.0.0, revision 2026-07-28: 2 tools

BROKEN     stray-output  (stdout)
  Seen:  The server wrote a line to stdout that is no message.
  Shown: Pool server ready, waiting for a client
  Why:   The wire belongs to the protocol. One client skips what does not fit, and another loses a message or the connection.
  Do:    Send logs and greetings to stderr, and write each message as one line of UTF-8.

1 BROKEN, 0 CONFUSING, 0 NOTE
```

With `plain` in place of `greeting`, nothing is reported. If you also leave out `$PWD/`, you get `not-as-a-host`, because a host does not start a server in your folder. (`$PWD` works in PowerShell and in Unix shells.)

## Visit your own server

Install the command, so that you can call it in any folder:

```bash
uv tool install .
```

(`uv tool uninstall house-call` removes it again. If the command is not found afterwards, run `uv tool update-shell` and open a new terminal.) There are three ways to name a server:

```bash
house-call visit -- uv --directory /path/to/server run python -m my_server
house-call visit --url http://127.0.0.1:8000/mcp --header-env Authorization=MY_TOKEN
house-call visit --config .mcp.json --name my-server
```

Everything after `--` is the command, exactly as a host would get it. `--header-env` takes the name of an environment variable that holds the whole value of the header, such as `Bearer abc`. `--config` reads the files of Claude Desktop, Claude Code, Grok Build, VS Code, Gemini CLI and Zed, each with its own key and its own way to write a variable. A file with another name is read generously. Comments and trailing commas are accepted.

The first start is in an empty temporary folder, with a few harmless variables and those that the entry names. If the server fails there, it is started again in your folder **with your whole environment**, and then with only one of the two, to find the reason. A healthy server is started twice.

| Option | Meaning |
|---|---|
| `--call TOOL JSON` | calls this one tool and reads the answer; there is no second visit then |
| `--card FILE` | writes the visiting card |
| `--against FILE` | compares with an older card |
| `--strict` | lets CONFUSING count in the exit code |
| `--json` | prints JSON for a program |
| `--timeout SECONDS` | for the start, each list and the call; 30 if left out |

In Windows PowerShell 5.1, the quotes inside the JSON of `--call` need a backslash: `--call opening_hours '{\"day\": \"Monday\"}'`.

`house-call show` takes the same servers and prints each tool as a model gets it: the description and the schemas, uncut. Invisible characters that no script needs are written out. It says so when a list could not be read to its end. `house-call compare OLD NEW` compares two cards.

Exit codes of `visit`: 0 if nothing is BROKEN, 1 if something is, or if a card has changed, 2 if the visit could not be made (a wrong option, a missing login, an interrupt). `compare` ends with 1 if anything has changed.

## The findings

| BROKEN | A host, or some hosts, cannot use this |
|---|---|
| `does-not-start` | the program was not found, or ended before it had answered |
| `not-as-a-host` | it starts only in your folder or with your environment |
| `no-answer` | the program runs, or the address exists, and there is no MCP server |
| `config-entry` | the host does not read the entry as it stands |
| `stray-output` | something on standard output is no message, or not as one line of UTF-8; or an answer that fits no request, or a request, which 2026-07-28 does not allow a server |
| `list-fails` | a list that was declared cannot be read, or the question for one ends the server |
| `not-declared` | a list works and was not declared |
| `endless-list` | the pages of a list do not end, or it has more than 10,000 entries |
| `duplicate-name` | two definitions have one name |
| `bad-definition` | a definition or its schema is not valid, or a reference leads nowhere or to the network; only a NOTE for a tool name against the advice of the specification |
| `call-failed` | the tool that you called failed, or did not answer |
| `broken-answer` | the answer is malformed, or does not fit the tool's output schema |

| CONFUSING | It works, and somebody will be misled |
|---|---|
| `stays-running` | the server, or something that it started, does not end with its input |
| `unstable-list` | the second visit got another order or other content |
| `no-description` | a tool has no description |
| `vague-parameter` | no description and no list of values explains a parameter or what is inside it, or a required one is never defined |
| `contradicting-hints` | a tool says that it only reads and that it destroys |
| `hidden-characters` | a text holds characters that nobody sees and no script needs, or that a terminal obeys; only a NOTE for a mark that a language or an emoji may need |
| `opaque-answer` | a value is a memory address; only a NOTE for JSON inside a string, which may be a document |
| `unknown-tool` | you called a tool that is not listed, and the server said that it worked |
| `origin-unchecked` | a local server answers a request from a foreign web page |
| `open-to-network` | a local server also answers in the network, without a login |

| NOTE | Good to know |
|---|---|
| `old-revision` | the server speaks only the older handshake |
| `no-promises` | some tools have no output schema or no annotations |

## What it does not do

- It does not judge whether a description is good, and it does not say whether a text gives the model bad orders. `show` prints every text and every schema uncut, so that you can.
- It does not report a range that stands only in words, a failure that a tool returns as a normal answer, or an annotation that is not true. It lists resources and prompts, and does not open them.
- It does not know your host. It uses the client of the Python SDK. An application that you open from the desktop may find other programs than your terminal does.
- An equal card proves equal words. The code behind them can be new.
- It hides the secrets that it knows, as a help against accidents and not against a hostile server: headers from `--header-env`, what `${VARIABLE}` brings into an entry, the login and the query of an address, and variables whose name looks secret or whose value looks like a key. It does not hide what stands as plain text in a command or in `args`, the path of an address, or values with fewer than four characters. `docs/SECURITY.md` has the whole list.
- On Linux and macOS, a program that starts a session of its own is not ended with the others.

It was tested on Windows 10 with Python 3.11, 3.12 and 3.13. It has code for Linux and macOS, which nobody has run yet.

## Tests and evaluation

```bash
uv sync --frozen
uv run pytest
uv run python scripts/evaluate.py faulty
uv run python scripts/evaluate.py endings
uv run python scripts/evaluate.py write
```

The tests take about two minutes. `faulty` plants 36 faults and takes four to seven minutes, and `endings` interrupts 50 visits in six to nine. Neither needs a network. `write` puts the numbers into `docs/EVALUATION.md`. `docs/ARCHITECTURE.md` explains the parts, and `docs/SECURITY.md` what a hostile server can do.

## Licence

MIT for the code, CC BY 4.0 for the text and the figure. See `LICENSE`.
