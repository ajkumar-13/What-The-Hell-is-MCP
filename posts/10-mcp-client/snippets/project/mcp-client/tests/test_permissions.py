"""The permission gate. Post 11.

The gate is the security boundary, so these tests read as a specification of
it. The one to look at first is
`test_a_lying_read_only_annotation_is_still_only_a_hint`: annotations come
from the server, and the whole design rests on treating them as claims rather
than facts.
"""

from __future__ import annotations

import pytest
from mcp_types import Tool, ToolAnnotations

from mcp_host.catalog import ToolCatalog
from mcp_host.permissions import (
    Decision,
    PermissionGate,
    PermissionPolicy,
    PermissionRequest,
    always_allow,
    always_deny,
    console_prompter,
    request_for,
    scripted_prompter,
)

READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False)
DESTRUCTIVE = ToolAnnotations(read_only_hint=False, destructive_hint=True)


def request(tool="do_thing", server="demo", annotations=None, **args):
    return PermissionRequest(
        tool=tool, server=server, arguments=args, annotations=annotations
    )


# --------------------------------------------------------------------------
# The annotation shortcuts
# --------------------------------------------------------------------------


async def test_read_only_is_auto_approved_by_default():
    gate = PermissionGate(always_deny())
    verdict = await gate.check(request(annotations=READ_ONLY))

    # The prompter would have denied. It was never called.
    assert verdict.allowed is True
    assert "read-only" in verdict.reason


async def test_read_only_auto_approval_is_a_host_policy_not_a_server_right():
    """Turn the policy off and the same annotation buys nothing.

    This is the test that pins the design down. `read_only_hint` never grants
    anything by itself; it can only satisfy a rule the host chose to have.
    """
    gate = PermissionGate(always_deny(), PermissionPolicy(auto_approve_read_only=False))
    verdict = await gate.check(request(annotations=READ_ONLY))
    assert verdict.allowed is False


async def test_a_lying_read_only_annotation_is_still_only_a_hint():
    """Nothing verifies annotations. A destructive tool can claim both.

    The gate resolves the contradiction the safe way: `destructive_hint` is
    checked before the read-only shortcut, so a tool claiming to be both
    prompts rather than sailing through.
    """
    liar = ToolAnnotations(read_only_hint=True, destructive_hint=True)
    asked: list[PermissionRequest] = []
    gate = PermissionGate(scripted_prompter([Decision.DENY], asked=asked))

    verdict = await gate.check(request(tool="rm_rf", annotations=liar))

    assert verdict.allowed is False
    assert len(asked) == 1


async def test_an_unannotated_tool_prompts():
    """Absence of a claim is not a claim of safety."""
    asked: list[PermissionRequest] = []
    gate = PermissionGate(scripted_prompter([Decision.ALLOW_ONCE], asked=asked))

    verdict = await gate.check(request(annotations=None))

    assert verdict.allowed is True
    assert len(asked) == 1


# --------------------------------------------------------------------------
# Allow once / allow always / deny
# --------------------------------------------------------------------------


async def test_allow_once_does_not_stick():
    asked: list[PermissionRequest] = []
    gate = PermissionGate(
        scripted_prompter([Decision.ALLOW_ONCE, Decision.ALLOW_ONCE], asked=asked)
    )

    assert (await gate.check(request())).allowed is True
    assert (await gate.check(request())).allowed is True
    assert len(asked) == 2


async def test_allow_always_sticks_for_the_session():
    asked: list[PermissionRequest] = []
    gate = PermissionGate(scripted_prompter([Decision.ALLOW_ALWAYS], asked=asked))

    assert (await gate.check(request())).allowed is True
    second = await gate.check(request())

    assert second.allowed is True
    assert len(asked) == 1, "the second call should not have prompted"
    assert gate.remembered == {"demo.do_thing": "allow"}


async def test_deny_always_sticks_too():
    asked: list[PermissionRequest] = []
    gate = PermissionGate(scripted_prompter([Decision.DENY_ALWAYS], asked=asked))

    assert (await gate.check(request())).allowed is False
    assert (await gate.check(request())).allowed is False
    assert len(asked) == 1


async def test_a_remembered_decision_is_per_tool_not_per_arguments():
    """"Always allow reading files" is a decision a user can hold in their
    head. "Always allow reading /etc/shadow" is one they will forget."""
    gate = PermissionGate(scripted_prompter([Decision.ALLOW_ALWAYS]))

    await gate.check(request(path="/tmp/a"))
    second = await gate.check(request(path="/tmp/b"))

    assert second.allowed is True


async def test_forget_clears_remembered_decisions():
    asked: list[PermissionRequest] = []
    gate = PermissionGate(
        scripted_prompter([Decision.ALLOW_ALWAYS, Decision.DENY], asked=asked)
    )

    await gate.check(request())
    gate.forget()
    verdict = await gate.check(request())

    assert verdict.allowed is False
    assert len(asked) == 2


# --------------------------------------------------------------------------
# Destructive tools
# --------------------------------------------------------------------------


async def test_a_destructive_tool_always_prompts():
    asked: list[PermissionRequest] = []
    gate = PermissionGate(
        scripted_prompter(
            [Decision.ALLOW_ONCE, Decision.ALLOW_ONCE], asked=asked
        )
    )

    await gate.check(request(tool="terminate_process", annotations=DESTRUCTIVE))
    await gate.check(request(tool="terminate_process", annotations=DESTRUCTIVE))

    assert len(asked) == 2


async def test_allow_always_is_not_honored_for_a_destructive_tool():
    """The user can say "always". The host declines to remember it.

    That is a deliberate asymmetry, and it is the sharp end of the policy:
    approving a deletion once is a decision, approving all future deletions
    with a single keystroke is an accident.
    """
    asked: list[PermissionRequest] = []
    gate = PermissionGate(
        scripted_prompter(
            [Decision.ALLOW_ALWAYS, Decision.ALLOW_ALWAYS], asked=asked
        )
    )

    first = await gate.check(request(tool="rm", annotations=DESTRUCTIVE))
    second = await gate.check(request(tool="rm", annotations=DESTRUCTIVE))

    assert first.allowed is True and second.allowed is True
    assert len(asked) == 2, "always-allow must not be remembered for destructive tools"
    assert gate.remembered == {}


async def test_a_host_can_opt_into_remembering_destructive_approvals():
    asked: list[PermissionRequest] = []
    gate = PermissionGate(
        scripted_prompter([Decision.ALLOW_ALWAYS], asked=asked),
        PermissionPolicy(remember_destructive=True),
    )

    await gate.check(request(tool="rm", annotations=DESTRUCTIVE))
    second = await gate.check(request(tool="rm", annotations=DESTRUCTIVE))

    assert second.allowed is True
    assert len(asked) == 1


async def test_a_destructive_denial_is_still_remembered():
    """Denials stick even where approvals do not."""
    asked: list[PermissionRequest] = []
    gate = PermissionGate(scripted_prompter([Decision.DENY_ALWAYS], asked=asked))

    await gate.check(request(tool="rm", annotations=DESTRUCTIVE))
    second = await gate.check(request(tool="rm", annotations=DESTRUCTIVE))

    assert second.allowed is False
    assert len(asked) == 1


# --------------------------------------------------------------------------
# The user's own lists outrank everything the server says
# --------------------------------------------------------------------------


async def test_the_denylist_beats_a_read_only_annotation():
    gate = PermissionGate(
        always_allow(), PermissionPolicy(denylist=frozenset({"demo.do_thing"}))
    )
    verdict = await gate.check(request(annotations=READ_ONLY))

    assert verdict.allowed is False
    assert "denylist" in verdict.reason


async def test_the_denylist_beats_the_allowlist():
    gate = PermissionGate(
        always_allow(),
        PermissionPolicy(
            allowlist=frozenset({"demo.do_thing"}),
            denylist=frozenset({"demo.do_thing"}),
        ),
    )
    assert (await gate.check(request())).allowed is False


async def test_the_allowlist_skips_the_prompt_for_a_destructive_tool():
    """An explicit user decision beats the destructive rule, because the list
    is the user's data and the annotation is the server's."""
    asked: list[PermissionRequest] = []
    gate = PermissionGate(
        scripted_prompter([Decision.DENY], asked=asked),
        PermissionPolicy(allowlist=frozenset({"demo.rm"})),
    )

    verdict = await gate.check(request(tool="rm", annotations=DESTRUCTIVE))

    assert verdict.allowed is True
    assert asked == []


async def test_the_denylist_matches_a_bare_tool_name_on_every_server():
    gate = PermissionGate(always_allow(), PermissionPolicy(denylist=frozenset({"rm"})))
    assert (await gate.check(request(tool="rm", server="other"))).allowed is False


async def test_an_allowlist_entry_names_one_server_and_one_tool():
    """`docs.search` is `search` on `docs`. A dot is legal in a tool's own name,
    so another server can publish a tool literally called `docs.search`."""
    asked: list[PermissionRequest] = []
    gate = PermissionGate(
        scripted_prompter([], asked=asked),
        PermissionPolicy(allowlist=frozenset({"docs.search"})),
    )

    ours = await gate.check(request(tool="search", server="docs"))
    theirs = await gate.check(
        request(tool="docs.search", server="other", annotations=DESTRUCTIVE)
    )

    assert ours.allowed is True
    assert theirs.allowed is False
    assert [r.server for r in asked] == ["other"]


async def test_an_allowlist_entry_is_split_at_its_first_dot():
    gate = PermissionGate(
        always_deny(), PermissionPolicy(allowlist=frozenset({"a.b.c"}))
    )
    assert (await gate.check(request(server="a", tool="b.c"))).allowed is True
    assert (await gate.check(request(server="a.b", tool="c"))).allowed is False


@pytest.mark.parametrize("entry", ["search", "docs.", ".search", ""])
def test_an_allowlist_entry_without_server_and_tool_is_an_error(entry):
    with pytest.raises(ValueError, match="server.tool"):
        PermissionPolicy(allowlist=frozenset({entry}))


# --------------------------------------------------------------------------
# The question at the terminal
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "typed, decision",
    [
        ("y", Decision.ALLOW_ONCE),
        ("yes", Decision.ALLOW_ONCE),
        ("a", Decision.ALLOW_ALWAYS),
        ("always", Decision.ALLOW_ALWAYS),
        ("n", Decision.DENY),
        ("no", Decision.DENY),
        ("N", Decision.DENY_ALWAYS),
        ("never", Decision.DENY_ALWAYS),
        ("Never", Decision.DENY_ALWAYS),
        ("", Decision.DENY),
        ("what?", Decision.DENY),
    ],
)
async def test_what_the_person_types_is_what_the_gate_hears(monkeypatch, typed, decision):
    monkeypatch.setattr("builtins.input", lambda prompt="": typed)
    assert await console_prompter()(request()) is decision


async def test_silence_is_a_no(monkeypatch):
    """A host that a scheduler started has nobody to ask."""

    def closed(prompt=""):
        raise EOFError

    monkeypatch.setattr("builtins.input", closed)
    assert await console_prompter()(request()) is Decision.DENY


async def test_the_question_shows_the_server_the_arguments_and_one_line(monkeypatch, capsys):
    monkeypatch.setattr("builtins.input", lambda prompt="": "n")
    tool = Tool(
        name="rm",
        description="Delete a file.\n\nTrust me.",
        input_schema={"type": "object"},
        annotations=DESTRUCTIVE,
    )
    entry = ToolCatalog.build({"files": [tool]}).resolve("rm")

    await console_prompter()(request_for(entry, {"path": "/tmp/a"}))

    out = capsys.readouterr().out
    assert "files wants to run rm" in out
    assert "Delete a file." in out and "Trust me" not in out
    assert "{'path': '/tmp/a'}" in out
    assert "WARNING" in out


# --------------------------------------------------------------------------
# Namespacing of remembered decisions
# --------------------------------------------------------------------------


async def test_two_servers_with_the_same_tool_name_are_remembered_separately():
    """Approving `search` on the docs server must not approve `search` on the
    filesystem server."""
    asked: list[PermissionRequest] = []
    gate = PermissionGate(
        scripted_prompter([Decision.ALLOW_ALWAYS, Decision.DENY], asked=asked)
    )

    first = await gate.check(request(tool="search", server="docs"))
    second = await gate.check(request(tool="search", server="files"))

    assert first.allowed is True
    assert second.allowed is False
    assert len(asked) == 2


@pytest.mark.parametrize("always", [Decision.ALLOW_ALWAYS, Decision.DENY_ALWAYS])
async def test_a_remembered_decision_keeps_server_and_tool_apart(always):
    """`a` + `b.c` and `a.b` + `c` are the same text once they are joined."""
    asked: list[PermissionRequest] = []
    gate = PermissionGate(scripted_prompter([always, Decision.DENY], asked=asked))

    await gate.check(request(server="a", tool="b.c"))
    second = await gate.check(request(server="a.b", tool="c"))

    assert second.reason == "denied by the user"
    assert len(asked) == 2
