"""Post 24, sections 3 and 10: the rules `mcp.server.apps` enforces, and the ones it leaves to the host.

Run from the series root:
    uv run python posts/24-mcp-apps-and-frontier/snippets/apps_rules.py

Builds a small dashboard server of its own with the SDK's Apps extension (no
project code): a ui:// resource that declares two external domains, a clipboard
permission and a border preference, one tool the model may call and one tool
only the view may call. Connects an in-memory client and prints the resource's
_meta and what tools/list returns. Then makes four mistakes on purpose and
prints the error the SDK raises for each.
"""

from __future__ import annotations

import asyncio
import json

from mcp import Client
from mcp.server.apps import Apps, ResourceCsp, ResourcePermissions
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.resources import TextResource

URI = "ui://dashboard/app.html"
HTML = "<!DOCTYPE html><html lang=\"en\"><body>dashboard</body></html>"

apps = Apps()


@apps.tool(resource_uri=URI)
def show_dashboard() -> str:
    """Summarize the dashboard."""
    return "3 services up, 0 down."


@apps.tool(resource_uri=URI, visibility=["app"])
def refresh_dashboard() -> str:
    """Refresh the dashboard data."""
    return "refreshed"


apps.add_html_resource(
    URI,
    HTML,
    csp=ResourceCsp(connect_domains=["https://api.example.com"], resource_domains=["https://cdn.example.com"]),
    permissions=ResourcePermissions(clipboard_write={}),
    prefers_border=True,
)

server = MCPServer("dashboard", extensions=[apps])


def mistake(label: str, action) -> None:
    try:
        action()
    except ValueError as error:
        print(f"{label}\n  ValueError: {error}")
    else:
        print(f"{label}\n  accepted")


def orphan_tool() -> None:
    orphan = Apps()

    @orphan.tool(resource_uri="ui://nowhere/app.html")
    def broken() -> str:
        """Points at a resource nobody registered."""
        return "hello"

    MCPServer("orphan", extensions=[orphan])


async def main() -> None:
    async with Client(server) as client:
        resource = (await client.list_resources()).resources[0]
        print("== resources/list: _meta of the ui:// entry ==")
        print(json.dumps(resource.model_dump(mode="json", by_alias=True)["_meta"], indent=2))

        print("\n== tools/list, as the server returns it ==")
        for tool in (await client.list_tools()).tools:
            print(f"{tool.name:<18} _meta.ui = {json.dumps(tool.meta['ui'])}")

    print("\n== four mistakes ==")
    mistake("a tool bound to a ui:// resource nobody registered", orphan_tool)
    mistake("a resource outside the ui:// scheme",
            lambda: Apps().add_html_resource("https://example.com/app.html", HTML))
    mistake("a ui:// resource with another MIME type",
            lambda: Apps().add_resource(TextResource(uri=URI, name="x", mime_type="text/html", text=HTML)))
    mistake("a tool that sets _meta['ui'] itself",
            lambda: Apps().tool(resource_uri=URI, meta={"ui": {"resourceUri": URI}}))


asyncio.run(main())
