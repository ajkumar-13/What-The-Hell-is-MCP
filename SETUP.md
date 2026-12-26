# Setting up and running the series

Every command the series needs, kept in one place for setting up a server or a fresh machine. Readers run a post's scripts from its code panel; the posts carry no commands except the ones a post teaches. **For the axonn.in team:** the last section, "The website's code panel (for the axonn.in team)", lists everything the server needs for the code panel. Commands run from the series root unless a block changes directory.

## Environment

Python 3.12 or later and [uv](https://docs.astral.sh/uv/). The root `pyproject.toml` and `uv.lock` pin the SDK, `mcp[cli]==2.3.0`, and every library the post scripts import, `pytest` included, because several scripts load a project's `tests/conftest.py`.

```bash
uv sync
```

## Post scripts

Every script at the top level of a post's `snippets/` runs with no arguments, needs no key, host or network beyond 127.0.0.1, finishes in seconds, and stops whatever it started:

```bash
uv run python posts/NN-slug/snippets/<name>.py
```

A script may import a project from another post by its path from the series root, so a runner must mount the whole `posts/` directory, not one post. A few scripts also take arguments, which each docstring lists (post 04's `--serve`, post 08's worker flags, post 03's server URL).

## Projects

Each project lives in the post that starts it and is a self-contained `uv` project with its own `pyproject.toml`, `uv.lock` and in-memory tests:

| Project | Directory | Tests | Main module |
|---|---|---|---|
| First server | `posts/05-first-server/snippets/project/first-server` | 29 | `system_info` |
| Client and host | `posts/10-mcp-client/snippets/project/mcp-client` | 180 | `mcp_host` |
| Database analyst | `posts/13-database-analyst/snippets/project/postgres-analyst` | 216, 13 skipped | `pg_analyst` |
| DevOps responder | `posts/15-devops-responder/snippets/project/devops-responder` | 132 | `k8s_responder` |
| Research browser | `posts/17-research-browser/snippets/project/research-browser` | 208, 1 skipped | `research_browser` |
| Authorisation | `posts/20-authorization/snippets/project/auth` | 27 | `auth_demo`, `toy_as` |
| Knowledge base | `posts/23-multi-client/snippets/project/knowledge-base` | 67 | `knowledge_base` |
| Apps | `posts/24-mcp-apps-and-frontier/snippets/project/mcp-app` | 13 | `mcp_app_demo` |

In any of those directories:

```bash
uv sync --extra dev
uv run --extra dev pytest
uv run python -m <main module>              # stdio, what a desktop host spawns
uv run python -m <main module> --http       # Streamable HTTP on 127.0.0.1:8000
```

**house-call** (`projects/house-call/`, id `mcp-p01`) has its own environment. In its folder: `uv sync --frozen`, then `uv run pytest` (about two minutes), `uv run python scripts/evaluate.py faulty` (four to seven minutes) and `endings` (six to nine).

The client project depends on the first server's by relative path, so syncing one syncs both. Its command line:

```bash
uv run python -m mcp_host list                    # the catalogue of servers.example.json
uv run python -m mcp_host inspect system-info     # one server's tools, resources and prompts
uv run python -m mcp_host demo                    # the whole host loop, scripted model, no key
uv run python -m mcp_host call terminate_process --args '{"pid": 999999}'
```

A real model for the host needs the `anthropic` extra, `ANTHROPIC_API_KEY` and `MCP_HOST_MODEL`, then `uv run python -m mcp_host chat --provider anthropic`.

### Posts 13 and 14: a live PostgreSQL

The database analyst's `docker-compose.yml` starts PostgreSQL 17 on 127.0.0.1:5432, seeds three tables and creates both roles. Copy `.env.example` to `.env` (set `ENABLE_WRITES=true` for post 14):

```bash
cd posts/13-database-analyst/snippets/project/postgres-analyst
docker compose up -d
cp .env.example .env
uv run --extra dev pytest                         # the thirteen needs_database tests now run
cd -
uv run python posts/13-database-analyst/snippets/jobs/against_postgres.py
uv run python posts/14-database-writes/snippets/jobs/live_lab.py
```

### Posts 15 and 16: a cluster

`uv run python -m k8s_responder --context <kubeconfig context>`, with `--max-replicas` and `--protect` to tighten the guards. A value that it cannot read stops the start.

### Posts 17 and 18: a browser and a provider

```bash
cd posts/17-research-browser/snippets/project/research-browser
uv run playwright install chromium               # once, for live pages
uv run mcp-research-browser                      # or --http
uv sync --extra provider                         # the provider path, active only with ANTHROPIC_API_KEY set
```

### Post 21: the container

The build context is the first server's project, and the Dockerfile and compose file are the deployment project's:

```bash
docker build -f posts/21-deploying/snippets/project/deploy/Dockerfile -t mcp-system-info:0.2.0 posts/05-first-server/snippets/project/first-server
docker run --rm -p 127.0.0.1:8000:8000 mcp-system-info:0.2.0
cd posts/21-deploying/snippets/project/deploy
python -c "import secrets; print(secrets.token_hex(32))" > request_state.key
docker compose up --build --scale system-info=3
```

### Post 23: the programmatic client

```bash
cd posts/23-multi-client/snippets/project/knowledge-base
uv run python clients/programmatic_client.py                # over stdio
uv run python -m knowledge_base --http                      # terminal 1
uv run python clients/programmatic_client.py --http         # terminal 2
```

## Checks

The author's checks, with the sibling `series-standard/` repository beside this one. Start the lint wrapper with `uv run`, because the validator runs the snippets with the interpreter it is started with:

```bash
uv run python ../series-standard/tools/validate.py . --strict            # the whole series
uv run python tools/lint_repo.py                                         # validator plus the series checks
uv run python tools/lint_repo.py --posts 01 --run                        # one post, with its snippets
uv run python ../series-standard/tools/publish_rules.py .                # what is published
uv run python ../series-standard/tools/build_questions_html.py .         # question review viewer into .review/
```

## The website's code panel (for the axonn.in team)

This section lists what the server needs so that the Run button works on the 120 scripts the posts show, which are the `.py` files at the top level of each `snippets/` folder. The 118 that existed on 2026-12-22 were run on that day on the author's Windows laptop with the locked environment, from a copy of the committed files, each from its own folder, with connections to other machines refused and no API key set. All exited normally and printed a result. On 2026-12-24 all 120 were run again, from the series root and with the validator, and all exited normally. Nothing was run on Linux.

### Files

**The whole `posts/` folder is needed, not only the open post's `snippets/`.** Most scripts import a project, and often one from another post: posts 05 to 12 use the first server in post 05, posts 13 and 14 use the database analyst in post 13, posts 15 and 16 use the DevOps responder in post 15, posts 17 and 18 use the research browser in post 17, and post 21 uses the authorisation project in post 20. Post 05's `http_discover.py` runs post 03's `raw_discover.py`. The scripts find these by their own position in the repository, and the projects need no installation of their own.

No script writes into the repository, so it can be mounted read-only.

### Packages

Tested with Python 3.12.12; the series needs 3.12 or later. The root `uv.lock` pins every version, and with this many packages the lock file is the safest way to install them. The environment took 275 MB on disk on Windows.

```bash
uv sync --frozen          # creates .venv/ in the series root; then use .venv/bin/python
```

| Package | Version tested | Needed by |
|---|---|---|
| `mcp[cli]` | 2.3.0 | most scripts, from post 04 on |
| `psutil` | 7.2.2 | scripts in posts 05 to 12, 21 and 22 |
| `httpx` | 0.28.1 | 11 scripts |
| `asyncpg` and `sqlglot` | 0.32.0 and 30.13.0 | posts 13 and 14 |
| `kubernetes` | 36.0.3 | posts 15 and 16 |
| `trafilatura`, `markdownify`, `beautifulsoup4` | 2.1.0, 1.2.3, 4.15.0 | posts 17 and 18 |
| `playwright` | 1.61.0 | post 17 `browse_tools.py` |
| `pyjwt` | 2.13.0 | post 20, and post 21 `health_route.py` |
| `tzdata` | 2026.3 | post 24 |
| `pytest` and `pytest-asyncio` | 9.1.1 and 1.4.0 | 22 scripts in posts 15 to 18 and 20, which load a project's `tests/conftest.py` |

### Programs

- **Not needed:** a database, a Kubernetes cluster, Docker, Node.js, a browser or an API key. The scripts of posts 13 to 18 use stand-ins. The scripts that need a live PostgreSQL are in `snippets/jobs/`, which the panel does not show.
- **`uv`, optional.** Post 05's `mcp_install_sandbox.py` prints the path of `uv` when it finds one and a plain `uv` when it does not. It exits normally in both cases, and works in a temporary home folder, so it does not touch the server's own configuration.

### How to run a script

- From the script's own folder, `posts/<post>/snippets/`: `python <file>.py`, with no arguments. The panel must not pass an argument: `--serve` in post 04 starts a server that does not stop.
- Standard input: give it an empty one (`/dev/null`), as in this test.
- **Network: only the loopback address 127.0.0.1.** Ten scripts start a small HTTP server on a free port there and call it: post 03 `raw_discover.py` and `what_can_go_wrong.py`, post 04 `http_hello.py` and `progress_stream.py`, post 05 `http_discover.py`, post 08 `mrtr_wire.py` and `two_workers.py`, post 10 `transports.py`, and post 12 `targets.py` and `wire_trace.py`. Post 21 `round_robin.py` and post 23 `both_transports.py` do the same. A sandbox with no loopback interface breaks them; a container with `--network none` still has one.
- Allow child processes: more than twenty scripts start a second Python, which is the server they talk to.
- Writable space: a small `/tmp`.
- Set `PYTHONDONTWRITEBYTECODE=1`, since the checkout is read-only, and `PYTHONIOENCODING=utf-8`, because `http_hello.py` prints Chinese characters.

**Run each script in its own container or process namespace.** The first server reports the machine's processor, memory and processes, and it has a tool that ends a process by its number. The scripts ask it to end process 999999, which does not exist in a fresh namespace but could exist on a busy Linux host. Several scripts print live figures of the machine they run on, and these differ from the ones in the posts.

### Limits

The panel's limits of 180 seconds and 1 GB of memory are enough. No process used more than 141 MB; a script that starts servers has two or three such processes at once. The slowest, timed on a laptop that was busy with other work, are:

| Script | Time |
|---|---|
| post 10, `wire_frames.py` | 17 s |
| post 23, `both_transports.py`, and post 16, `ownership_mutant.py` | 15 s each |
| post 11, `cli_demo.py` | 13 s |
| post 10 `lifetimes.py`, post 12 `yield_fixture.py` and `targets.py` | 10 to 11 s |
| all the others | under 10 s |

Most of that time is Python importing the SDK once for each process.

### Checking the installation

Run this from the series root with the environment's Python first on the path. It should print nothing:

```bash
for f in posts/*/snippets/*.py; do
  out=$(cd "$(dirname "$f")" && python "$(basename "$f")" 2>&1 < /dev/null) || echo "FAILED  $f"
  [ -n "$out" ] || echo "EMPTY   $f"
done
```

## The mystery cases (for the axonn.in team)

A mystery case is a page of its own at the end of a part, in `cases/<slug>/`, with an `index.md`, a `frontmatter.yaml` and one figure. There is one for each part, with eight or nine questions in the text. A case has no quiz and no script.

| Part | Folder | Id | Stands after |
|---|---|---|---|
| I | `cases/the-bells-at-ten-past-three/` | `mcp-c01` | `mcp-004` |
| II | `cases/the-label-on-the-violet-box/` | `mcp-c02` | `mcp-009` |
| III | `cases/the-fever-in-house-four/` | `mcp-c03` | `mcp-012` |
| IV | `cases/the-lamp-in-the-lower-gallery/` | `mcp-c04` | `mcp-018` |
| V | `cases/the-fridge-at-the-crossroads/` | `mcp-c05` | `mcp-022` |
| VI | `cases/the-red-kite-over-car-park-two/` | `mcp-c06` | `mcp-024` |

How to import and show a case, and how it fits into the series map, is described in Section 10 of the AI Security series' `SETUP.md`. The same rules hold here: skip a case whose `status` is `draft`, and link it by its id.
