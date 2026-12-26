# house-call

`mcp-p01` of the series What The Hell is MCP? You name an MCP server by its command, its address or its entry in a host's file. `house-call` visits it as a host would, and says what is broken and what will confuse somebody. It starts from the client of [post 10](mcp-010) and uses ideas from posts [04](mcp-004), [05](mcp-005), [06](mcp-006), [19](mcp-019) and [23](mcp-023).

The page for readers is `index.md`. This file and `docs/` are for people who work on the code. `project.yaml` holds the state of the release.

## Where things are

| Path | What it holds |
|---|---|
| `index.md`, `frontmatter.yaml`, `diagrams/` | the page on the website |
| `download/` | the readers' manual, the list of files they get, and the archive |
| `src/house_call/` | the entry, the processes, the wire, the visit, the rules, the card and the commands |
| `scripts/patients.py` | small servers with one planted fault each |
| `scripts/evaluate.py` | the evaluation, which writes `docs/EVALUATION.json` and `docs/EVALUATION.md` |
| `docs/ARCHITECTURE.md`, `docs/adr/` | the parts, a visit step by step, and six decisions |
| `docs/SECURITY.md` | what a hostile server can and cannot do to a visit, and which secrets are hidden |

## Quickstart

From this directory, with [uv](https://docs.astral.sh/uv/):

```bash
uv sync --frozen
uv run house-call visit -- uv --directory /path/to/server run python -m my_server
```

`download/README.md` shows the rest: the options, the findings, and the card.

## Checks

```bash
uv run pytest --cov=src --cov-fail-under=90
uv run ruff check .
uv run ruff format --check .
uv run pyright
uv run python scripts/evaluate.py faulty
uv run python scripts/evaluate.py endings
uv run python scripts/evaluate.py write
```

After a change to a file that readers get, build the archive again with `readerzip.py` of the shared standard. After a new evaluation, run `diagrams/src/02-planted-faults.py` again and compare the numbers on the page. The part `healthy` of the evaluation needs a file with other people's servers and a network, so it is not in the readers' list of commands.

## What was measured

Of 36 planted faults, a quick check with the client of the SDK noticed 9, and `house-call` 32, each with the right name. The four misses had been announced. Ten other servers (six of this series, one of them over both transports, and four from PyPI) got no BROKEN and no CONFUSING finding. Of 50 visits that were to be ended at random moments, 48 were really cut short, and no started process was left. `docs/EVALUATION.md` has the tables, what they do not show, and what outside reviewers found with servers of their own.

## Limits

- It is no sandbox. Starting a server means running its program with your rights.
- No finding is no seal of approval. It sees what a server shows, and not what its code does.
- It does not judge whether a description is good.
- It has been tried with the client of the Python SDK, and with no desktop host.
- Tested on Windows only, with Python 3.11, 3.12 and 3.13. The part for Linux and macOS (process groups) has not run yet.
- The faults and the rules have the same author, so the evaluation is a regression test and no rate.

## Contributing

The series takes no outside contributions, and corrections go through its website. The owner is Ajay.

Licence: MIT for the code, CC BY 4.0 for the text and the figures (see `LICENSE`).
