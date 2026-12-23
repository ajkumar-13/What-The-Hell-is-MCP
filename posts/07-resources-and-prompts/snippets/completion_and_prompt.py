"""Suggestions while typing, and a prompt.

A client in this process talks to the server of post 05. First it asks for
completions with several prefixes: look at `zzz`, which gets nothing, and at the
capital `H`, which still finds its match. Then it expands the prompt
diagnose_performance.

The last part uses a small server of its own, with one prompt whose argument is
required. It shows the errors for a missing argument and for an unknown prompt,
and what the client does with an argument that is not a string.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # leave no __pycache__ folder behind
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "posts" / "05-first-server" / "snippets" / "project" / "first-server" / "src"))

from mcp import Client, MCPError  # noqa: E402
from mcp.server.mcpserver import MCPServer  # noqa: E402
from mcp_types import PromptReference, ResourceTemplateReference  # noqa: E402
from pydantic import ValidationError  # noqa: E402

from system_info import mcp  # noqa: E402

# The server logs a traceback for each prompt that we make fail below. We keep
# that quiet, because this script is about what the client sees.
logging.getLogger("mcp.shared.direct_dispatcher").setLevel(logging.CRITICAL)


def wire(model) -> dict:
    """The object as it travels, without the fields that are not set."""
    return model.model_dump(mode="json", by_alias=True, exclude_none=True)


async def main() -> None:
    async with Client(mcp) as client:
        print("== completion/complete ==")
        disk = ResourceTemplateReference(uri="system://disk/{disk}")
        for value in ("r", "zzz", ""):
            result = await client.complete(ref=disk, argument={"name": "disk", "value": value})
            print(f"ref/resource disk, value {value!r}: {json.dumps(wire(result.completion))}")
        symptom = PromptReference(name="diagnose_performance")
        for value in ("s", "H"):
            result = await client.complete(ref=symptom, argument={"name": "symptom", "value": value})
            print(f"ref/prompt symptom, value {value!r}: {json.dumps(wire(result.completion))}")
        result = await client.complete(ref=disk, argument={"name": "disk", "value": "r"})
        print("one full result:", json.dumps(wire(result)))

        print("\n== prompts/get diagnose_performance ==")
        prompt = await client.get_prompt("diagnose_performance", {"symptom": "high fan noise"})
        print(f"description: {prompt.description!r}; {len(prompt.messages)} message(s)")
        message = prompt.messages[0]
        print(f"role {message.role!r}, content type {message.content.type!r}")
        print(f"first line: {message.content.text.splitlines()[0]!r}")
        print(f"result carries ttlMs: {'ttlMs' in wire(prompt)}")

    print("\n== prompt failures, on a throwaway server ==")
    server = MCPServer("prompts")

    @server.prompt()
    def review(code: str) -> str:
        return f"Review this code:\n{code}"

    async with Client(server) as client:
        listed = (await client.list_prompts()).prompts[0]
        print(f"prompts/list: {json.dumps(wire(listed))}")
        for name, arguments in (("review", {}), ("no_such_prompt", {})):
            try:
                await client.get_prompt(name, arguments)
            except MCPError as exc:
                print(f"get_prompt({name!r}, {arguments}): error {exc.error.code} {exc.error.message!r}")
        try:
            await client.get_prompt("review", {"code": 42})
        except ValidationError as exc:
            first = exc.errors()[0]
            print(f"get_prompt('review', {{'code': 42}}): refused by the client before sending: "
                  f"{first['loc']} {first['msg']}")


asyncio.run(main())
