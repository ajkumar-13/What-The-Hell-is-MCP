"""The rules for a parameter that the server fills in, each one tried out.

The first part registers five tools that are wrong on purpose and prints the
refusal for each. The refusal comes while the server is being built, long before
anybody calls the tool.

The second part makes calls and prints what happens: one question shared by two
parameters, a user who declines, the old way of asking, a client that cannot show
a question, the same trick on a prompt, and an error code that has been retired.
"""

from __future__ import annotations

import asyncio
import threading
from typing import Annotated

from pydantic import BaseModel
from mcp import Client
from mcp.server.mcpserver import Context, Elicit, ElicitationResult, MCPServer, Resolve
from mcp.shared.exceptions import UrlElicitationRequiredError
from mcp_types import ElicitRequestURLParams, ElicitResult, InputRequiredResult


class Ok(BaseModel):
    confirm: bool


def ask_confirm(pid: int) -> Elicit[Ok]:
    threads.append(threading.current_thread().name)
    return Elicit(f"Terminate process {pid}?", Ok)


threads: list[str] = []


# ---- five tools that are refused as soon as they are registered -------------

def in_a_union(pid: int, approval: Annotated[Ok, Resolve(ask_confirm)] | None = None) -> str: ...


def with_input_required(pid: int, approval: Annotated[Ok, Resolve(ask_confirm)]) -> str | InputRequiredResult: ...


def needs_user(user: str) -> Elicit[Ok]: ...


def unknown_parameter(pid: int, approval: Annotated[Ok, Resolve(needs_user)]) -> str: ...


# Python needs a name before it can be used, so cycle_a starts with a placeholder.
def cycle_a(b: Annotated[Ok, Resolve(lambda: None)]) -> Elicit[Ok]: ...


def cycle_b(a: Annotated[Ok, Resolve(cycle_a)]) -> Elicit[Ok]: ...


cycle_a.__annotations__["b"] = Annotated[Ok, Resolve(cycle_b)]  # close the circle: a needs b, and b needs a


def cyclic(pid: int, approval: Annotated[Ok, Resolve(cycle_a)]) -> str: ...


def two_arms(pid: int) -> Elicit[Ok] | Elicit[BaseModel]: ...


def asks_twice(pid: int, approval: Annotated[Ok, Resolve(two_arms)]) -> str: ...


def registration() -> None:
    print("== registration ==")
    for fn in (in_a_union, with_input_required, unknown_parameter, cyclic, asks_twice):
        try:
            MCPServer("rules").tool()(fn)
            print(f"{fn.__name__}: registered")
        except Exception as exc:  # noqa: BLE001 - the SDK's refusal is the result
            print(f"{fn.__name__}: {type(exc).__name__}: {exc}")


# ---- tools that register, and what happens when they are called -------------

mcp = MCPServer("rules")


@mcp.tool()
def both(
    pid: int,
    a: Annotated[ElicitationResult[Ok], Resolve(ask_confirm)],
    b: Annotated[ElicitationResult[Ok], Resolve(ask_confirm)],
) -> str:
    return f"a={a.action} b={b.action}"


@mcp.tool()
def bare(pid: int, approval: Annotated[Ok, Resolve(ask_confirm)]) -> str:
    return f"confirm={approval.confirm}"


@mcp.tool()
async def old_style(pid: int, ctx: Context) -> str:
    answer = await ctx.elicit(f"Terminate process {pid}?", Ok)
    return str(answer)


@mcp.tool()
def needs_url(pid: int) -> str:
    raise UrlElicitationRequiredError(
        [ElicitRequestURLParams(message="Sign in first.", url="https://mcp.example.com/connect")]
    )


@mcp.prompt()
def confirm_prompt(pid: int, approval: Annotated[Ok, Resolve(ask_confirm)]) -> str:
    return f"pid {pid}"


async def calls() -> None:
    shown: list[str] = []

    def user(action: str, content: dict | None = None):
        async def callback(context, params):
            shown.append(params.message)
            return ElicitResult(action=action, content=content)

        return callback

    print("\n== calls ==")
    async with Client(mcp, elicitation_callback=user("accept", {"confirm": True})) as client:
        result = await client.call_tool("both", {"pid": 7})
        print(f"one resolver behind two parameters: {result.content[0].text}; questions shown: {len(shown)}")
        print(f"thread the plain resolver ran on: {threads[-1]!r} (the call itself: {threading.current_thread().name!r})")

    async with Client(mcp, elicitation_callback=user("decline")) as client:
        result = await client.call_tool("bare", {"pid": 7})
        print(f"bare-model annotation, user declines: isError={result.is_error}: {result.content[0].text}")
        try:
            await client.call_tool("old_style", {"pid": 7})
        except Exception as exc:  # noqa: BLE001 - printing what comes back
            print(f"ctx.elicit() called in the tool body: {type(exc).__name__} {exc.error.code}: {exc}")

    # Without an elicitation_callback the client does not declare that it can ask a user.
    async with Client(mcp) as client:
        try:
            await client.call_tool("bare", {"pid": 7})
        except Exception as exc:  # noqa: BLE001 - printing what comes back
            print(f"client with no elicitation capability: {type(exc).__name__} {exc.error.code}: {exc}")

        prompt = next(p for p in (await client.list_prompts()).prompts if p.name == "confirm_prompt")
        print(f"Resolve on a prompt: published arguments {[a.name for a in prompt.arguments]}")
        try:
            await client.get_prompt("confirm_prompt", {"pid": "7"})
        except Exception as exc:  # noqa: BLE001
            print(f"prompts/get confirm_prompt: {type(exc).__name__} {exc.error.code}: {exc}")

        try:
            await client.call_tool("needs_url", {"pid": 7})
        except Exception as exc:  # noqa: BLE001
            print(f"a tool raising UrlElicitationRequiredError: {type(exc).__name__} {exc.error.code}: {exc}")


if __name__ == "__main__":
    import logging

    logging.disable(logging.CRITICAL)  # the prompt's failure would log a long traceback
    registration()
    asyncio.run(calls())
