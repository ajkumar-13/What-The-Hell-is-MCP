"""The Anthropic adapter, and the command line that drives it. Post 11.

No key and no network: a stand-in takes the place of the `anthropic` package,
records each request, and answers from a list.
"""

from __future__ import annotations

import re
import sys
from types import SimpleNamespace

import pytest
from mcp.server.mcpserver import MCPServer

from mcp_host.catalog import open_pool
from mcp_host.cli import cmd_chat
from mcp_host.connection import ServerSpec
from mcp_host.loop import ToolLoop
from mcp_host.permissions import PermissionGate, always_allow
from mcp_host.providers import AnthropicProvider, UnusableReply


class OverloadedError(Exception):
    """Stands in for the errors of the `anthropic` package."""


# The rule for a tool name in Claude's tool format.
CLAUDE_NAME = re.compile(r"[a-zA-Z0-9_-]{1,128}")

TEXT = SimpleNamespace(type="text", text="Half an ans")


def call(name):
    return SimpleNamespace(type="tool_use", id="toolu_1", name=name, input={})


def reply(stop_reason, *content):
    return SimpleNamespace(stop_reason=stop_reason, content=list(content))


@pytest.fixture
def claude(monkeypatch):
    """Install the stand-in. Tests fill `replies` and read `requests`."""
    api = SimpleNamespace(replies=[], requests=[])

    def create(**kwargs):
        api.requests.append(kwargs)
        answer = api.replies.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    client = SimpleNamespace(messages=SimpleNamespace(create=create))
    package = SimpleNamespace(Anthropic=lambda: client, APIError=OverloadedError)
    monkeypatch.setitem(sys.modules, "anthropic", package)
    monkeypatch.setenv(AnthropicProvider.MODEL_ENV, "a-model")
    monkeypatch.setenv(AnthropicProvider.KEY_ENV, "not-a-key")
    return api


def two_servers():
    """Both publish `search`, and each records that it was called."""
    called = []
    specs = []
    for key in ("docs", "files"):
        server = MCPServer(key)

        @server.tool()
        def search(key=key) -> str:
            called.append(key)
            return "found"

        specs.append(ServerSpec.memory(key, server))
    return specs, called


async def test_a_complete_call_and_a_finished_answer_are_used(claude):
    specs, called = two_servers()
    done = SimpleNamespace(type="text", text="Done.")
    claude.replies = [reply("tool_use", call("files_search")), reply("end_turn", done)]
    provider = AnthropicProvider()

    async with open_pool(specs, separator=provider.separator) as pool:
        turn = await ToolLoop(pool, PermissionGate(always_allow()), provider).run("go")

    assert turn.text == "Done."
    assert called == ["files"]


@pytest.mark.parametrize(
    "stop_reason, content",
    [
        ("max_tokens", TEXT),
        ("max_tokens", call("files_search")),
        ("refusal", TEXT),
        ("refusal", call("files_search")),
        ("model_context_window_exceeded", TEXT),
        ("pause_turn", TEXT),
        ("a_reason_from_next_year", TEXT),
        (None, TEXT),
        # The reason and the content contradict each other.
        ("end_turn", call("files_search")),
        ("tool_use", TEXT),
    ],
)
async def test_any_other_ending_is_not_an_answer_and_runs_nothing(
    claude, stop_reason, content
):
    specs, called = two_servers()
    claude.replies = [reply(stop_reason, content)]
    provider = AnthropicProvider()

    async with open_pool(specs, separator=provider.separator) as pool:
        loop = ToolLoop(pool, PermissionGate(always_allow()), provider)
        with pytest.raises(UnusableReply, match=re.escape(repr(stop_reason))):
            await loop.run("go")

    assert called == []
    # The broken reply is not in the history either.
    assert [m["role"] for m in loop.messages] == ["user"]


@pytest.mark.parametrize("content", [(), (SimpleNamespace(type="text", text=" "),)])
async def test_an_empty_answer_does_not_stay_in_the_history(claude, content):
    claude.replies = [reply("end_turn", *content)]
    provider = AnthropicProvider()

    async with open_pool([], separator=provider.separator) as pool:
        loop = ToolLoop(pool, PermissionGate(always_allow()), provider)
        with pytest.raises(UnusableReply, match="empty"):
            await loop.run("hello")

    assert [m["role"] for m in loop.messages] == ["user"]


async def test_chat_sends_only_names_that_claude_accepts(claude, monkeypatch, capsys):
    specs, _ = two_servers()
    claude.replies = [reply("max_tokens", TEXT), reply("end_turn", TEXT)]
    typed = iter(["first", "second", "quit"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(typed))

    assert await cmd_chat(specs, "anthropic", 8) == 0

    names = [t["name"] for t in claude.requests[0]["tools"]]
    assert names == ["docs_search", "files_search"]
    assert all(CLAUDE_NAME.fullmatch(n) for n in names)
    # The reply that was cut off is reported, and the chat goes on.
    out = capsys.readouterr().out
    assert "[error] the reply ended with stop reason 'max_tokens'" in out
    assert out.count("assistant>") == 1


async def test_a_failed_request_does_not_end_the_chat(claude, monkeypatch, capsys):
    specs, _ = two_servers()
    claude.replies = [OverloadedError("try later"), reply("end_turn", TEXT)]
    typed = iter(["first", "second", "quit"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(typed))

    assert await cmd_chat(specs, "anthropic", 8) == 0

    out = capsys.readouterr().out
    assert "[error] OverloadedError: try later" in out
    assert out.count("assistant>") == 1
    # The first question is still in the conversation.
    sent = [m["content"] for m in claude.requests[1]["messages"] if m["role"] == "user"]
    assert sent == ["first", "second"]
