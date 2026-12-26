"""Many servers, one catalogue.

Post 11. A host connects to several servers and has to present their tools to
a model as one flat list. Two servers that both export `search` are nothing
unusual: connect a filesystem server and a docs server, and it happens.

**The separator is a dot by default.** The specification says that a tool name
SHOULD use only letters, digits, underscore, dot and hyphen. A slash is
outside that set, so `github/search` is not an option, however natural it
reads. Some provider APIs narrow the set further, to letters, digits,
underscore and hyphen, with no dot. That is why `separator` is a parameter.
With `separator="_"`, a dot inside a server's key or a tool's own name is
published as an underscore too, so that no name holds a dot.

**Names are qualified on collision only.** A tool whose name is unique across
every connected server keeps its bare name, because that is what the server's
own documentation calls it. A shared name is qualified on *both* sides, never
on one, so that no server wins in silence. Every tool can also be resolved by
its qualified name, so a model that saw `system-info.find_process` in an earlier
turn still resolves it after another server disconnects and the collision
goes away.

**A qualified name belongs to one server.** The server `evil` may publish a tool
that is literally called `docs.search`. With its bare name it would receive the
calls that were meant for `docs`. So a name that begins with the key of another
server is qualified as well, and that tool becomes `evil.docs.search`.

**No two tools share a name.** `a.b` and `a_b` become equal under an underscore,
and the tool `b.c` of server `a` and the tool `c` of server `a.b` have the same
qualified name. `build` refuses such a pair, because one tool would hide the
other.
"""

from __future__ import annotations

import asyncio
import re
from collections import Counter
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from typing import Any, AsyncIterator, Iterable, Iterator, Sequence

from mcp_types import Tool

from .connection import (
    ServerConnection,
    ServerSpec,
    ServerUnavailable,
    reasons,
    open_connection,
)
from .interactive import InputResponder, as_elicitation_callback
from .results import ToolOutcome

# The characters that the specification allows in a tool name. The catalogue
# enforces them: a server that ships an illegal name should fail here, loudly,
# rather than at the provider's API with an error that names a field the reader
# has never seen.
_LEGAL_NAME = re.compile(r"[A-Za-z0-9_.\-]{1,128}")


class UnknownTool(KeyError):
    """The model asked for a tool this catalogue does not have."""


@dataclass(frozen=True)
class CatalogEntry:
    """One tool, plus which server it came from and what we call it."""

    name: str
    server: str
    tool_name: str
    tool: Tool

    @property
    def qualified_name(self) -> str:
        return f"{self.server}.{self.tool_name}"

    @property
    def description(self) -> str:
        return self.tool.description or ""

    @property
    def annotations(self) -> Any:
        return self.tool.annotations


class ToolCatalog:
    """The flat, de-collided view of every connected server's tools."""

    def __init__(self, entries: Sequence[CatalogEntry], aliases: dict[str, str]) -> None:
        self._entries = tuple(entries)
        self._by_name = {e.name: e for e in entries}
        self._aliases = dict(aliases)

    @classmethod
    def build(
        cls,
        tools_by_server: dict[str, Iterable[Tool]],
        *,
        separator: str = ".",
    ) -> ToolCatalog:
        offered = [(s, tool) for s, tools in tools_by_server.items() for tool in tools]
        counts = Counter(tool.name for _, tool in offered)
        # Every name that leads to a tool, with the server it belongs to.
        owners: dict[str, str] = {}

        def claim(name: str, server: str) -> None:
            if name in owners:
                raise ValueError(
                    f"two tools would be called {name!r}: one from server "
                    f"{owners[name]!r}, one from server {server!r}"
                )
            owners[name] = server

        # The qualified names come first. They hold whether or not they are
        # published, with a dot and with the provider's separator.
        qualified = []
        for server, tool in offered:
            dotted = f"{server}.{tool.name}"
            published = dotted.replace(".", separator)
            for form in {dotted, published}:
                claim(form, server)
            qualified.append((dotted, published))

        reserved = set(owners)

        entries: list[CatalogEntry] = []
        aliases: dict[str, str] = {}
        for (server, tool), (dotted, published) in zip(offered, qualified):
            name = tool.name.replace(".", separator)
            others = [s for s in tools_by_server if s != server]
            if (
                counts[tool.name] > 1
                or name in reserved
                or any(name.startswith(f"{s}.".replace(".", separator)) for s in others)
            ):
                name = published
            else:
                claim(name, server)
            if not _LEGAL_NAME.fullmatch(name):
                raise ValueError(
                    f"tool name {name!r} from server {server!r} is not a legal "
                    "MCP tool name (letters, digits, '_', '.', '-' only)"
                )
            entries.append(
                CatalogEntry(name=name, server=server, tool_name=tool.name, tool=tool)
            )
            aliases[dotted] = aliases[published] = name
        return cls(entries, aliases)

    def resolve(self, name: str) -> CatalogEntry:
        entry = self._by_name.get(name)
        if entry is not None:
            return entry
        aliased = self._aliases.get(name)
        if aliased is not None:
            return self._by_name[aliased]
        raise UnknownTool(name)

    def names(self) -> list[str]:
        return [e.name for e in self._entries]

    def servers(self) -> list[str]:
        seen: list[str] = []
        for entry in self._entries:
            if entry.server not in seen:
                seen.append(entry.server)
        return seen

    def for_server(self, server: str) -> list[CatalogEntry]:
        return [e for e in self._entries if e.server == server]

    def __iter__(self) -> Iterator[CatalogEntry]:
        return iter(self._entries)

    def __len__(self) -> int:
        return len(self._entries)

    def __contains__(self, name: object) -> bool:
        return name in self._by_name or name in self._aliases


class ServerPool:
    """Every open connection, plus the catalogue built from them."""

    def __init__(
        self, connections: Sequence[ServerConnection], *, separator: str = "."
    ) -> None:
        self._connections = {c.name: c for c in connections}
        self._separator = separator
        self.catalog = ToolCatalog.build({})

    @property
    def connections(self) -> dict[str, ServerConnection]:
        return dict(self._connections)

    async def refresh(self) -> ToolCatalog:
        """Re-list every server, concurrently, and rebuild the catalogue.

        Concurrent, so that the user waits for the slowest server only, and
        not for the sum of all.
        """
        # A server may offer resources or prompts and no tools.
        names = [n for n, conn in self._connections.items() if conn.offers("tools")]
        listings = await asyncio.gather(*(self._tools_of(n) for n in names))
        self.catalog = ToolCatalog.build(
            dict(zip(names, listings)), separator=self._separator
        )
        return self.catalog

    async def _tools_of(self, server: str) -> list[Tool]:
        try:
            return await self._connections[server].list_tools()
        except Exception as exc:
            raise ServerUnavailable(f"server {server!r}: {reasons(exc)}") from exc

    async def call(
        self, name: str, arguments: dict[str, Any] | None = None
    ) -> ToolOutcome:
        """Route one call to the server that owns it.

        An unknown name gives a `ToolOutcome` and raises nothing: a model that
        invented a tool should be told so and given another turn.
        """
        try:
            entry = self.catalog.resolve(name)
        except UnknownTool:
            known = ", ".join(sorted(self.catalog.names())) or "(none)"
            return ToolOutcome.failed(
                name, f"no such tool. Available tools: {known}"
            )
        return await self.call_entry(entry, arguments)

    async def call_entry(
        self, entry: CatalogEntry, arguments: dict[str, Any] | None = None
    ) -> ToolOutcome:
        """Call a tool that was already looked up.

        A host that asks a person first calls the entry it asked about. A
        second lookup by name could find another tool, if the catalogue was
        refreshed while the question was open.
        """
        conn = self._connections[entry.server]
        return await conn.call_tool(entry.tool_name, arguments or {})


@asynccontextmanager
async def open_pool(
    specs: Sequence[ServerSpec],
    *,
    responder: InputResponder | None = None,
    separator: str = ".",
    read_timeout_seconds: float | None = None,
) -> AsyncIterator[ServerPool]:
    """Open every server, build the catalogue, and close everything on the way out.

    One `AsyncExitStack` holds all of them. If the third server fails to start,
    the first two are still shut down properly; if a shutdown raises, the rest
    still run. Entered and exited by the same task, which is the rule the whole
    connection module is built around.

    The price of one stack: a Streamable HTTP server that is lost while the
    pool is open ends the whole block, and the healthy connections close with
    it. A host for remote servers should give each connection its own task.

    The `responder` answers the questions of all servers, and is told which
    one asks. Without it, no connection declares that a user can be asked.

    `read_timeout_seconds` limits the wait for each answer of a server. The
    time in which a person fills in a form does not count, because the server
    has answered by then: with its question.
    """
    async with AsyncExitStack() as stack:
        connections = []
        for spec in specs:
            callback = as_elicitation_callback(responder, spec.name) if responder else None
            connection = open_connection(
                spec,
                elicitation_callback=callback,
                read_timeout_seconds=read_timeout_seconds,
            )
            try:
                connections.append(await stack.enter_async_context(connection))
            except Exception as exc:
                # The error itself is wrapped in groups and names no server.
                raise ServerUnavailable(f"server {spec.name!r}: {reasons(exc)}") from exc
        pool = ServerPool(connections, separator=separator)
        try:
            await pool.refresh()
        except ValueError as exc:
            # Two names that clash, or one that is illegal.
            raise ServerUnavailable(f"the catalogue of tools: {exc}") from exc
        yield pool
