"""Post 23, sections 1, 2, 5 and 6: the knowledge base as an in-memory client sees it.

Run from the series root:
    uv run python posts/23-multi-client/snippets/server_surface.py

Imports the server object from code/23-knowledge-base/src and connects to it in
memory with `Client(mcp)`, as the project's tests do: no subprocess, no socket.
Prints the server's identity and instructions, the three tools with their
annotations and output schemas, the resources, templates and prompts, then the
degradation mapping checked resource by resource (including the section
template, which the project's test does not walk), an error result from a tool,
the error a resource read gets, and what a server with tools and nothing else
answers to `resources/list` and `prompts/list`.
"""

from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # leave no __pycache__ behind in code/
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "code" / "23-knowledge-base" / "src"))

logging.disable(logging.INFO)  # the package logs its startup line at INFO on stderr

from mcp import Client, MCPError  # noqa: E402
from mcp.server.mcpserver import MCPServer  # noqa: E402

from knowledge_base import mcp  # noqa: E402


async def surface(client: Client) -> None:
    info = client.server_info
    print(f"serverInfo: name={info.name!r} title={info.title!r} version={info.version!r}")
    print(f"protocol:   {client.protocol_version}")
    instructions = client.instructions or ""
    print(f"instructions: {len(instructions)} characters; names resources: "
          f"{'resource' in instructions.lower()}, names prompts: {'prompt' in instructions.lower()}")
    print()
    for tool in (await client.list_tools()).tools:
        a = tool.annotations
        print(f"  {tool.name:<12} inputs={list(tool.input_schema.get('properties', {}))!s:<20} "
              f"outputSchema={'yes' if tool.output_schema else 'no'}  readOnly={a.read_only_hint} "
              f"destructive={a.destructive_hint} idempotent={a.idempotent_hint} openWorld={a.open_world_hint}")
    resources = (await client.list_resources()).resources
    templates = (await client.list_resource_templates()).resource_templates
    prompts = (await client.list_prompts()).prompts
    print(f"resources ({len(resources)}): {[str(r.uri) for r in resources]}")
    print(f"templates ({len(templates)}): {[t.uri_template for t in templates]}")
    print(f"prompts ({len(prompts)}): {[p.name for p in prompts]}")
    print()


async def degradation(client: Client) -> None:
    print("every resource against the tool that covers it:")
    for resource in (await client.list_resources()).resources:
        uri = str(resource.uri)
        text = (await client.read_resource(uri)).contents[0].text
        if uri == "knowledge://index":
            topics = (await client.call_tool("list_topics", {})).structured_content["topics"]
            named = all(f"knowledge://doc/{t['slug']}" in text for t in topics)
            print(f"  {uri:<30} names every document list_topics() returns ({len(topics)}): {named}")
            continue
        slug = uri.rsplit("/", 1)[-1]
        via_tool = (await client.call_tool("get_doc", {"slug": slug})).structured_content["text"]
        print(f"  {uri:<30} get_doc({slug!r}) text identical: {via_tool == text}")
    uri = "knowledge://section/runbooks/database-failover"
    text = (await client.read_resource(uri)).contents[0].text
    data = (await client.call_tool(
        "get_doc", {"slug": "runbooks", "section": "database-failover"})).structured_content
    print(f"  {uri} (template)")
    print(f"    get_doc text identical: {data['text'] == text}; "
          f"resource = '# ' + heading + blank line + get_doc text + newline: "
          f"{text == '# ' + data['section'] + chr(10) * 2 + data['text'] + chr(10)}")
    print()


async def failures(client: Client) -> None:
    result = await client.call_tool("get_doc", {"slug": "nope"})
    print(f"tools/call get_doc(slug='nope'): isError={result.is_error}")
    print(f"  {result.content[0].text}")
    for uri in ("knowledge://doc/nope", "knowledge://doc/../../etc/passwd"):
        try:
            await client.read_resource(uri)
        except MCPError as error:
            print(f"resources/read {uri}: error {error.error.code} {error.error.message}")
    print()


async def main() -> None:
    async with Client(mcp) as client:
        await surface(client)
        await degradation(client)
        await failures(client)

    bare = MCPServer("tools-only")

    @bare.tool()
    def echo(text: str) -> str:
        """Return the text unchanged."""
        return text

    async with Client(bare) as client:
        print("a server with one tool and nothing else:")
        print(f"  resources/list -> {(await client.list_resources()).resources}")
        print(f"  prompts/list   -> {(await client.list_prompts()).prompts}")


if __name__ == "__main__":
    asyncio.run(main())
