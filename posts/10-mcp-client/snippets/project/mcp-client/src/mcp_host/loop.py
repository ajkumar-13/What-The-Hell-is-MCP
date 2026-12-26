"""The tool-execution loop.

Post 11. The first figure of that post is this file: send, decide, gate,
execute, feed back, repeat. What matters is the order.

    user text
        |
        v
    +-> send to the model ---- no tool calls ----> final answer
    |       |
    |       | tool calls
    |       v
    |   PERMISSION GATE   <-- the only place a call can be stopped
    |       |
    |       v
    |   execute approved calls, all at once
    |       |
    |       v
    +-- feed every result back, in one message

Three properties hold it together.

**The gate is on the only path.** Nothing in this loop leads from a model's
tool call to a server without passing through `gate.check`.

**Deciding is sequential, and running is parallel.** Two questions that
compete for one terminal would be unusable, so the gate takes one call at a
time. The approved calls then run together under `asyncio.gather`, so a round
lasts as long as its slowest call.

**Every requested call gets a result.** Denied, unknown, failed: each one
comes back with an entry, in the order in which the model asked, in a single
message. Without its result, a denied call would leave a tool-use id that
nothing answers, and the model would not learn that it was refused.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any, Callable, Sequence

from .catalog import CatalogEntry, ServerPool, UnknownTool
from .permissions import PermissionGate, request_for
from .providers import LLMProvider, ToolCall, ToolResult
from .results import ToolOutcome

DEFAULT_SYSTEM = (
    "You are a command-line assistant with access to local tools over MCP.\n"
    "Rules:\n"
    "- Use the tools for anything about this machine. Do not guess.\n"
    "- A tool result beginning with TOOL FAILED means the call did not "
    "succeed. Say so and suggest a next step; never present it as an answer.\n"
    "- Some calls need the user's permission and may be refused. A refusal is "
    "the user's decision: report it, do not retry the same call.\n"
    "- Keep answers short unless asked for detail."
)


@dataclass
class Turn:
    """What one user message produced."""

    text: str
    rounds: int = 0
    results: list[ToolResult] = field(default_factory=list)
    stopped_early: bool = False


class ToolLoop:
    """A model, a catalogue, and a gate between them."""

    def __init__(
        self,
        pool: ServerPool,
        gate: PermissionGate,
        provider: LLMProvider,
        *,
        system: str = DEFAULT_SYSTEM,
        max_rounds: int = 8,
        on_event: Callable[[str, dict[str, Any]], None] | None = None,
    ) -> None:
        self.pool = pool
        self.gate = gate
        self.provider = provider
        self.system = system
        # A model that never stops calling tools is a real failure, and each
        # round costs money with a paid provider. So the rounds have a cap.
        self.max_rounds = max_rounds
        self._on_event = on_event or (lambda kind, data: None)
        # Owned by the provider; the loop only passes it along.
        self.messages: list[Any] = []

    def _emit(self, kind: str, **data: Any) -> None:
        self._on_event(kind, data)

    async def run(self, user_text: str) -> Turn:
        """Drive one user message to a final answer."""
        provider = self.provider
        tools = provider.format_tools(self.pool.catalog)
        provider.append_user(self.messages, user_text)

        turn = Turn(text="")
        for round_index in range(self.max_rounds):
            turn.rounds = round_index + 1
            reply = await provider.send(self.messages, tools, self.system)
            provider.append_assistant(self.messages, reply)

            if not reply.tool_calls:
                turn.text = reply.text or "(no output)"
                return turn

            self._emit("round", index=turn.rounds, calls=len(reply.tool_calls))
            results = await self._run_calls(reply.tool_calls)
            turn.results.extend(results)
            provider.append_tool_results(self.messages, results)

        # Out of rounds. Say so rather than returning the last tool result as
        # if it were an answer.
        turn.stopped_early = True
        turn.text = (
            f"Stopped after {self.max_rounds} tool rounds without a final answer."
        )
        return turn

    async def _run_calls(self, calls: Sequence[ToolCall]) -> list[ToolResult]:
        """Gate every call, then run the approved ones together."""
        # By position, because a careless provider may use an id twice.
        approved: list[tuple[int, CatalogEntry]] = []
        outcomes: dict[int, ToolOutcome] = {}

        for i, call in enumerate(calls):
            try:
                entry = self.pool.catalog.resolve(call.name)
            except UnknownTool:
                # Nothing to gate: the tool does not exist. Tell the model.
                outcomes[i] = ToolOutcome.failed(
                    call.name,
                    "no such tool. Check the tool list and try again.",
                )
                self._emit("unknown", tool=call.name)
                continue

            verdict = await self.gate.check(request_for(entry, call.arguments))
            self._emit(
                "gate",
                tool=call.name,
                allowed=verdict.allowed,
                reason=verdict.reason,
            )
            if verdict.allowed:
                approved.append((i, entry))
            else:
                outcomes[i] = ToolOutcome.failed(
                    call.name, f"permission denied by the user ({verdict.reason})"
                )

        if approved:
            self._emit("execute", tools=[calls[i].name for i, _ in approved])
            # Call the approved entry. By now, its name may mean another tool.
            gathered = await asyncio.gather(
                *(self.pool.call_entry(e, calls[i].arguments) for i, e in approved)
            )
            for (i, _), outcome in zip(approved, gathered):
                outcomes[i] = outcome

        # Rebuilt in the order the model asked, so ids line up on the way back.
        return [
            ToolResult(
                call=call,
                text=outcomes[i].for_model(),
                is_error=not outcomes[i].ok,
            )
            for i, call in enumerate(calls)
        ]
