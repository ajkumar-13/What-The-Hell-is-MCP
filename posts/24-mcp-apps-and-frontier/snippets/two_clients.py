"""Post 24, sections 5 and 10: one server, a client that renders and clients that do not.

Run from the series root:
    uv run python posts/24-mcp-apps-and-frontier/snippets/two_clients.py

Imports the project under code/24-mcp-app/ and opens three in-memory clients on
the same server object at once: a plain one that declares no extension, one
that declares MCP Apps with the app MIME type (what a host that renders views
sends), and one that names the extension with an empty settings object. Their
world_clock calls are interleaved, and the server's own log line for each call
is captured and printed in order. Then the plain client's result is printed in
wire spelling (its text block cut short), its text block is compared with its
structuredContent, the whole result is compared with the other clients' results,
and an unknown zone is asked for. The script pins the project's clock
to 2026-10-09 12:00 UTC so that every run prints the same times; nothing else in
the project is changed.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.dont_write_bytecode = True  # leave no __pycache__ behind in code/
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "code" / "24-mcp-app" / "src"))

from mcp import Client  # noqa: E402
from mcp.client import advertise  # noqa: E402
from mcp.server.apps import APP_MIME_TYPE, EXTENSION_ID  # noqa: E402

import mcp_app_demo.server as server  # noqa: E402

PINNED = datetime(2026, 10, 9, 12, 0, tzinfo=timezone.utc)


class PinnedClock(datetime):
    """`datetime` whose now() always answers PINNED, in the zone it is asked for."""

    @classmethod
    def now(cls, tz=None):  # type: ignore[override]
        return PINNED.astimezone(tz) if tz else PINNED.replace(tzinfo=None)


server.datetime = PinnedClock  # the module reads `datetime.now(timezone.utc)`


class Lines(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.INFO)
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(f"{record.levelname} {record.name}: {record.getMessage()}")


captured = Lines()
log = logging.getLogger("world-clock")
log.setLevel(logging.INFO)
log.addHandler(captured)
log.propagate = False

ZONES = {"zones": ["UTC", "Asia/Tokyo"]}


def wire(result) -> dict:
    return result.model_dump(mode="json", by_alias=True, exclude_none=True)


async def main() -> None:
    renders = advertise(EXTENSION_ID, {"mimeTypes": [APP_MIME_TYPE]})
    names_only = advertise(EXTENSION_ID, {})

    async with (
        Client(server.mcp) as plain,
        Client(server.mcp, extensions=[renders]) as ui,
        Client(server.mcp, extensions=[names_only]) as half,
    ):
        results = {}
        for label, client in [("plain", plain), ("ui", ui), ("half", half), ("plain again", plain)]:
            results[label] = wire(await client.call_tool("world_clock", ZONES))

        print("== the server's log line for each call, in call order ==")
        order = ["plain", "ui", "half", "plain again"]
        for label, line in zip(order, captured.lines, strict=True):
            print(f"{label:<12} {line}")

        shown = json.loads(json.dumps(results["plain"]))
        text = shown["content"][0]["text"]
        shown["content"][0]["text"] = text[:30] + "..."
        print("\n== the plain client's result, in wire spelling, text block cut to 30 characters ==")
        print(json.dumps(shown, indent=2))
        print("text block equals structuredContent serialized as indented JSON: "
              f"{text == json.dumps(shown['structuredContent'], indent=2)}")

        print("\n== the same call from the other clients ==")
        for label in ("ui", "half"):
            same = results[label] == results["plain"]
            print(f"{label:<5} result identical to the plain client's: {same}")

        unknown = wire(await plain.call_tool("world_clock", {"zones": ["Mars/Olympus_Mons"]}))
        print("\n== an unknown zone ==")
        print(f"isError: {json.dumps(unknown.get('isError'))}")
        print(f"readings: {json.dumps(unknown['structuredContent']['readings'])}")


asyncio.run(main())
