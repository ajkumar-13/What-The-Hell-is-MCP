# Setting up and running the series

Every command the series needs, kept in one place for setting up a server or a fresh machine. Readers run a post's scripts from its code panel; the posts carry no commands except the ones a post teaches. Commands run from the series root unless a block changes directory.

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
| First server | `posts/05-first-server/snippets/project/first-server` | 22 | `system_info` |
| Client and host | `posts/10-mcp-client/snippets/project/mcp-client` | 68 | `mcp_host` |
| Database analyst | `posts/13-database-analyst/snippets/project/postgres-analyst` | 89, 12 skipped | `pg_analyst` |
| DevOps responder | `posts/15-devops-responder/snippets/project/devops-responder` | 78 | `k8s_responder` |
| Research browser | `posts/17-research-browser/snippets/project/research-browser` | 75, 1 skipped | `research_browser` |
| Authorization | `posts/20-authorization/snippets/project/auth` | 22 | `auth_demo`, `toy_as` |
| Knowledge base | `posts/23-multi-client/snippets/project/knowledge-base` | 51 | `knowledge_base` |
| Apps | `posts/24-mcp-apps-and-frontier/snippets/project/mcp-app` | 11 | `mcp_app_demo` |

In any of those directories:

```bash
uv sync --extra dev
uv run --extra dev pytest
uv run python -m <main module>              # stdio, what a desktop host spawns
uv run python -m <main module> --http       # Streamable HTTP on 127.0.0.1:8000
```

The client project depends on the first server's by relative path, so syncing one syncs both. Its command line:

```bash
uv run python -m mcp_host list                    # the catalog of servers.example.json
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
uv run --extra dev pytest                         # the twelve needs_database tests now run
cd -
uv run python posts/13-database-analyst/snippets/jobs/against_postgres.py
uv run python posts/14-database-writes/snippets/jobs/live_lab.py
```

### Posts 15 and 16: a cluster

`uv run python -m k8s_responder --context <kubeconfig context>`, with `--max-replicas` and `--protect` to tighten the guards.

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
