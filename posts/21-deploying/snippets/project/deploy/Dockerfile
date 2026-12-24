# A container for the system-information server, post 05's project.
#
# The build context is that project, not this directory:
#
#   docker build -f posts/21-deploying/snippets/project/deploy/Dockerfile -t mcp-system-info:0.2.0 posts/05-first-server/snippets/project/first-server
#
# There are two stages. The first has uv and installs the packages. The second
# gets only the finished virtual environment, so uv is not part of the image
# that faces the network.

# ---------------------------------------------------------------------------
# Stage 1: install what the lockfile lists.
# ---------------------------------------------------------------------------
# This tag stays with one Debian release, which `python:3.12-slim` does not.
# It still moves when repairs come in. Only a digest names one exact image, and
# post 21 gives the command that prints it.
FROM python:3.12-slim-bookworm AS build

# uv has a fixed version too. With `:latest`, a newer uv could behave
# differently in the next build.
COPY --from=ghcr.io/astral-sh/uv:0.11.7 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

# /app in both stages, on purpose. A virtual environment records its own
# absolute path, so in another directory the scripts in .venv/bin would break.
WORKDIR /app

# The dependencies come first, in a layer of their own. A change in a tool then
# does not install them again.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project --no-editable

# Then the project itself. `--no-editable` puts a real copy of the package into
# the virtual environment, so the second stage does not need the source.
COPY README.md ./
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

# ---------------------------------------------------------------------------
# Stage 2: the image that runs.
# ---------------------------------------------------------------------------
FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"

# An account without a login shell and without a home directory.
RUN useradd --system --no-create-home --shell /usr/sbin/nologin --uid 10001 mcp

WORKDIR /app
COPY --from=build --chown=mcp:mcp /app/.venv /app/.venv

USER 10001
EXPOSE 8000

# This opens a connection to the port and closes it. It does not speak MCP.
# Post 21, Section 5, says what that shows, and what a route of your own adds.
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import socket; socket.create_connection(('127.0.0.1', 8000), 2).close()"]

# A container has to bind 0.0.0.0, and that has a price. The SDK checks Host and
# Origin by itself only for a loopback address, so here both checks are OFF.
# Check them in front of this container, or pass TransportSecuritySettings in
# the server (post 21, Section 4).
CMD ["python", "-m", "system_info", "--http", "--host", "0.0.0.0", "--port", "8000"]
