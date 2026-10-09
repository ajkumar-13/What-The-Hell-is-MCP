"""Post 24, sections 2 and 5: what the world-clock server publishes for MCP Apps.

Run from the series root:
    uv run python posts/24-mcp-apps-and-frontier/snippets/apps_surface.py

Imports the project under code/24-mcp-app/ and connects an in-memory client to
it, as that project's tests/test_app.py does: no subprocess, no socket, the real
protocol path. Prints the versions it ran against, the two constants of
`mcp.server.apps`, what `Apps` and `client_supports_apps` are, the extension the server advertises, the world_clock entry of
tools/list (its keys, then its name, title and _meta in wire spelling), the
ui:// entry of resources/list, the resources/read result with the document cut
to its first 40 characters, and the length of the hand-written postMessage
dialect in widget.html.
"""

from __future__ import annotations

import asyncio
import json
import sys
from importlib.metadata import version
from pathlib import Path

from mcp.server.apps import Apps, APP_MIME_TYPE, EXTENSION_ID, client_supports_apps
from mcp.server import extension

sys.dont_write_bytecode = True  # leave no __pycache__ behind in code/
ROOT = Path(__file__).resolve().parents[3]
PROJECT = ROOT / "code" / "24-mcp-app"
sys.path.insert(0, str(PROJECT / "src"))

from mcp import Client  # noqa: E402

from mcp_app_demo import APP_URI, mcp  # noqa: E402


def wire(model) -> dict:
    """A pydantic model in the spelling the wire carries (inputSchema, _meta)."""
    return model.model_dump(mode="json", by_alias=True, exclude_none=True)


def dialect_lines() -> int:
    """Lines of widget.html from `let nextId = 1;` to the end of the message listener."""
    lines = (PROJECT / "src" / "mcp_app_demo" / "widget.html").read_text(encoding="utf-8").splitlines()
    start = next(i for i, line in enumerate(lines) if "let nextId = 1;" in line)
    listener = next(i for i, line in enumerate(lines) if 'addEventListener("message"' in line)
    end = next(i for i, line in enumerate(lines) if i > listener and line.strip() == "});")
    return end - start + 1


async def main() -> None:
    print(f"mcp {version('mcp')}, Python {sys.version.split()[0]}")
    print(f"EXTENSION_ID = {EXTENSION_ID!r}")
    print(f"APP_MIME_TYPE = {APP_MIME_TYPE!r}")
    print(f"Apps subclasses {extension.Extension.__name__}: {issubclass(Apps, extension.Extension)}"
          f" ({extension.__doc__.splitlines()[0]})")
    print(f"client_supports_apps: {client_supports_apps.__doc__.splitlines()[0]}")

    async with Client(mcp) as client:
        print("\n== server/discover: capabilities.extensions ==")
        print(json.dumps(client.server_capabilities.extensions))

        tools = (await client.list_tools()).tools
        listed = wire(next(t for t in tools if t.name == "world_clock"))
        print(f"\n== tools/list: {len(tools)} tool; world_clock carries these keys ==")
        print(list(listed))
        print(json.dumps({key: listed[key] for key in ("name", "title", "_meta")}, indent=2))

        resources = (await client.list_resources()).resources
        widget = next(r for r in resources if str(r.uri) == APP_URI)
        print(f"\n== resources/list: {len(resources)} resource, the ui:// entry ==")
        print(json.dumps(wire(widget), indent=2))

        contents = wire((await client.read_resource(APP_URI)).contents[0])
        html = contents["text"]
        contents["text"] = html[:40] + "..."
        print("\n== resources/read, text cut to its first 40 characters ==")
        print(json.dumps(contents, indent=2))
        print(f"document length: {len(html):,} characters")

    print(f"\npostMessage dialect in widget.html: {dialect_lines()} lines")


asyncio.run(main())
