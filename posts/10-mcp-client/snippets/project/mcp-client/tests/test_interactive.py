"""The person at the terminal, and the loop by hand. Post 10.

`input` is replaced, so nobody has to type. A question at a terminal has three
ways to go wrong that no server can repair: the answer reaches the wrong
question, a typing mistake becomes a value, or silence becomes a yes.
"""

from __future__ import annotations

import asyncio
import threading
import time
from types import SimpleNamespace
from typing import Annotated

import pytest
from mcp.server.mcpserver import Elicit, ElicitationResult, MCPServer, Resolve
from mcp_types import CallToolResult, InputRequiredResult
from pydantic import BaseModel

from mcp_host.catalog import open_pool
from mcp_host.connection import ServerSpec
from mcp_host.interactive import ConsoleResponder, ScriptedResponder, call_with_input
from mcp_host.loop import ToolLoop
from mcp_host.permissions import PermissionGate, always_allow
from mcp_host.providers import ScriptedProvider
from mcp_host.terminal import ask


def type_in(monkeypatch, *answers):
    """Type these lines, and then close the terminal."""
    lines = list(answers)

    def fake_input(prompt=""):
        if not lines:
            raise EOFError
        return lines.pop(0)

    monkeypatch.setattr("builtins.input", fake_input)


def form(*required, **properties):
    schema = {"properties": properties, "required": list(required)}
    return SimpleNamespace(mode="form", message="Go?", requested_schema=schema)


# --------------------------------------------------------------------------
# Two servers, one terminal
# --------------------------------------------------------------------------


class Sure(BaseModel):
    sure: bool


def confirm() -> Elicit[Sure]:
    return Elicit("Delete everything?", Sure)


def asking_server(key: str, ran: list[str]) -> ServerSpec:
    """A server whose one tool asks first, and records that it did its work."""
    server = MCPServer("same-name-everywhere")

    @server.tool(name=f"delete_{key}")
    def delete(answer: Annotated[ElicitationResult[Sure], Resolve(confirm)]) -> str:
        if answer.action == "accept" and answer.data.sure:
            ran.append(key)
        return "finished"

    return ServerSpec.memory(key, server)


async def test_two_servers_ask_one_after_the_other(monkeypatch, capsys):
    """The person says yes only while the last question on the screen is from
    `files`. If both servers could ask at once, that yes could reach `docs`."""
    screen: list[str] = []

    def person(prompt=""):
        time.sleep(0.2)  # long enough for a second question to appear
        screen.append(capsys.readouterr().out)
        asked = "".join(screen)
        return "y" if asked.rfind("[files asks]") > asked.rfind("[docs asks]") else "n"

    monkeypatch.setattr("builtins.input", person)
    ran: list[str] = []
    specs = [asking_server("docs", ran), asking_server("files", ran)]
    plan = [[("delete_docs", {}), ("delete_files", {})], "done"]

    async with open_pool(specs, responder=ConsoleResponder()) as pool:
        await ToolLoop(pool, PermissionGate(always_allow()), ScriptedProvider(plan)).run("go")

    # The key from the configuration, not the name that both servers claim.
    assert "[docs asks] Delete everything?" in "".join(screen)
    assert ran == ["files"]


async def test_the_question_cannot_steer_the_terminal(monkeypatch, capsys):
    type_in(monkeypatch, "n")
    question = form()
    question.message = "Go?\x1b[2K\n  [permission] forged"

    await ConsoleResponder().elicit(question, "docs")

    out = capsys.readouterr().out
    assert "\x1b" not in out
    assert "[docs asks] Go?\\x1b[2K\\n  [permission] forged\n" in out


# --------------------------------------------------------------------------
# What is typed, and what is sent
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "typed, action",
    [("", "decline"), ("what?", "decline"), ("c", "cancel"), ("y", "accept")],
)
async def test_only_a_yes_is_a_yes(monkeypatch, typed, action):
    type_in(monkeypatch, typed)
    assert (await ConsoleResponder().elicit(form())).action == action


@pytest.mark.parametrize(
    "field, typed, value",
    [
        ({"type": "integer"}, ["1O0", "", "100"], 100),
        ({"type": "number"}, ["1,5", "nan", "1.5"], 1.5),
        ({"type": "boolean"}, ["maybe", "", "no"], False),
        ({"type": "boolean"}, ["yes"], True),
        ({"type": "string", "enum": ["red", "blue"]}, ["rde", "red"], "red"),
        ({"type": "array", "items": {"enum": ["a", "b"]}}, ["a,x", "a, b"], ["a", "b"]),
    ],
)
async def test_a_typing_mistake_is_asked_again(monkeypatch, field, typed, value):
    type_in(monkeypatch, "y", *typed)
    answer = await ConsoleResponder().elicit(form("field", field=field))
    assert answer.action == "accept"
    assert answer.content == {"field": value}


async def test_an_optional_field_may_stay_empty(monkeypatch):
    type_in(monkeypatch, "y", "")
    answer = await ConsoleResponder().elicit(form(note={"type": "string"}))
    assert (answer.action, answer.content) == ("accept", {})


@pytest.mark.parametrize("typed", [[], ["y"], ["y", "5"]])
async def test_a_terminal_that_closes_cancels(monkeypatch, typed):
    """Also in the middle of a form. Half a form is not a yes."""
    type_in(monkeypatch, *typed)
    fields = {"amount": {"type": "integer"}, "to": {"type": "string"}}
    answer = await ConsoleResponder().elicit(form("amount", "to", **fields))
    assert (answer.action, answer.content) == ("cancel", None)


# --------------------------------------------------------------------------
# The limit of the loop by hand
# --------------------------------------------------------------------------


def test_nobody_waits_for_a_line_that_is_not_wanted_any_more(monkeypatch):
    """After Ctrl+C the host stops at once, and not after the next Enter."""
    enter = threading.Event()
    monkeypatch.setattr("builtins.input", lambda prompt="": str(enter.wait(5)))

    start = time.monotonic()
    with pytest.raises(asyncio.TimeoutError):
        asyncio.run(asyncio.wait_for(ask("you> "), 0.1))
    took = time.monotonic() - start
    enter.set()

    assert took < 2


async def test_the_loop_goes_on_while_a_person_thinks(monkeypatch):
    enter = threading.Event()
    monkeypatch.setattr("builtins.input", lambda prompt="": str(enter.wait(5)))

    question = asyncio.create_task(ask("you> "))
    await asyncio.sleep(0.05)
    enter.set()  # Reached only if the question did not stop the loop.

    assert await question == "True"


async def test_half_a_character_from_the_keyboard_is_replaced(monkeypatch):
    type_in(monkeypatch, "a\udc80")
    assert await ask("you> ") == "a?"


def session_that_asks(times: int):
    """A stand-in session: so many questions, and then a result."""
    asked = InputRequiredResult(input_requests={}, request_state="state")
    replies = [asked] * times + [CallToolResult(content=[])]

    async def call_tool(name, arguments, **kwargs):
        return replies.pop(0)

    return SimpleNamespace(call_tool=call_tool)


async def test_the_result_after_the_last_permitted_round_counts():
    """The tool has done its work by then, so an error would be a lie."""
    result = await call_with_input(
        session_that_asks(2), "book", {}, ScriptedResponder(), max_rounds=2
    )
    assert isinstance(result, CallToolResult)


async def test_a_server_that_never_stops_asking_is_an_error():
    with pytest.raises(RuntimeError, match="after 2 rounds"):
        await call_with_input(
            session_that_asks(3), "book", {}, ScriptedResponder(), max_rounds=2
        )


async def test_a_closed_input_is_the_end_of_the_input(monkeypatch):
    monkeypatch.setattr("sys.stdin", None)
    with pytest.raises(EOFError):
        await ask("you> ")
