"""Post 24, Section 5: one server, a client that draws and two that do not.

Opens three clients in memory on the same server: one that declares nothing, one
that declares MCP Apps with the type of page, and one that names the extension
with empty settings. Their calls take turns, and the server's own log line for
each call is printed in order. Look at the fourth line: the server remembers
nothing from the second.

After that come one result as it travels, a comparison of all three results,
and a question about a zone that does not exist. The script holds the project's
clock at 12:00 UTC on 9 October 2026, so that each run prints the same times.
Nothing else in the project is changed.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.dont_write_bytecode = True  # leave no __pycache__ behind in the projects
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "posts" / "24-mcp-apps-and-frontier" / "snippets" / "project" / "mcp-app" / "src"))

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
