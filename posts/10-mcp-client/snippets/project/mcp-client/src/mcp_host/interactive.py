"""Answering a server that asks a question mid-call.

Post 10, and the client-side view of post 08. Under revision 2026-07-28 a
server has no back-channel: it cannot call into the client and block. So when
a tool needs an answer it does not *ask*, it *returns* -- an
`InputRequiredResult` carrying the questions and an opaque `request_state`.
The client answers and calls the same tool again, same name, same arguments,
with `input_responses` and the echoed `request_state` attached.

There are two ways to be that client, and this module has both.

**The automatic one.** Hand `Client(...)` an `elicitation_callback` and it
drives the whole loop for you: it dispatches each request, retries with the
answers, and hands back a plain `CallToolResult`. Bounded by
`input_required_max_rounds` (10 by default). This is what you want in a real
host. `as_elicitation_callback` adapts a responder to that signature.

**The manual one.** `call_with_input` drives the loop by hand through
`client.session.call_tool(..., allow_input_required=True)`, which returns the
`InputRequiredResult` instead of resolving it. It takes longer to write and has
the same effect. It shows every step, and a host can use it to put the
questions of several servers into one form.

One thing that is not optional either way: the client must still declare the
elicitation capability, which it does by having an `elicitation_callback` at
all. Connect without one and a server whose tool needs an answer fails the
call with `-32021` before it ever gets to ask.
"""

from __future__ import annotations

import asyncio
import math
from typing import Any, Protocol, runtime_checkable

from mcp_types import (
    CallToolResult,
    CreateMessageRequest,
    ElicitRequest,
    ElicitResult,
    InputRequiredResult,
    ListRootsRequest,
    ListRootsResult,
)

from .terminal import ask, safe


@runtime_checkable
class InputResponder(Protocol):
    """How this host answers a server's question.

    One method, because elicitation is the only one of the three request types
    that is not deprecated. Sampling and roots both are, as of 2026-07-28:
    `_fulfil` below answers roots with an empty list and refuses sampling.
    `server` is the key from the host's configuration. A server can give itself
    any name, so the name in its own answers would prove nothing.
    """

    async def elicit(self, params: Any, server: str = "server") -> ElicitResult: ...


class ScriptedResponder:
    """A responder that always answers the same way. For tests and demos."""

    def __init__(
        self,
        action: str = "decline",
        content: dict[str, Any] | None = None,
        *,
        seen: list[str] | None = None,
    ) -> None:
        self.action = action
        self.content = content
        # Recording the questions is how a test asserts that a server asks
        # once per call rather than once per round.
        self.seen = seen if seen is not None else []

    async def elicit(self, params: Any, server: str = "server") -> ElicitResult:
        self.seen.append(getattr(params, "message", ""))
        return ElicitResult(action=self.action, content=self.content)


class ConsoleResponder:
    """Asks the human at the terminal.

    Every read goes through `ask` in terminal.py, so the other connections go
    on while the user thinks.

    One responder serves every server of a host, and approved calls run
    together. So two servers may ask at the same moment, and the lock lets the
    second one wait until the first has its answer.
    """

    def __init__(self) -> None:
        self._terminal = asyncio.Lock()

    async def elicit(self, params: Any, server: str = "server") -> ElicitResult:
        async with self._terminal:
            try:
                return await self._ask_user(params, server)
            except EOFError:
                # Nobody can answer any more. Half a form is not a yes, and a
                # crash would be the wrong failure.
                return ElicitResult(action="cancel")

    async def _ask_user(self, params: Any, server: str) -> ElicitResult:
        mode = getattr(params, "mode", "form")
        print(f"\n[{safe(server)} asks] {safe(getattr(params, 'message', ''))}")

        if mode == "url":
            print(f"  open: {safe(getattr(params, 'url', ''))}")
            answer = await ask("  done? [y/N] ")
            if answer.strip().lower() not in {"y", "yes"}:
                return ElicitResult(action="decline")
            return ElicitResult(action="accept")

        schema = getattr(params, "requested_schema", None) or {}
        properties: dict[str, Any] = schema.get("properties") or {}
        required = set(schema.get("required") or [])

        answer = await ask("  answer? [y/N/c to cancel] ")
        choice = answer.strip().lower()
        if choice in {"c", "cancel"}:
            return ElicitResult(action="cancel")
        if choice not in {"y", "yes"}:
            return ElicitResult(action="decline")

        content: dict[str, Any] = {}
        for key, prop in properties.items():
            label = safe(prop.get("description") or key)
            choices = _choices(prop) or _choices(prop.get("items") or {})
            if choices:
                label += f" ({safe(', '.join(map(str, choices)))})"
            while True:
                raw = (await ask(f"  {label}: ")).strip()
                if not raw and key not in required:
                    break
                try:
                    content[key] = _parse(raw, prop)
                    break
                except ValueError as exc:
                    print(f"    not understood: {exc}")
        return ElicitResult(action="accept", content=content)


def _choices(prop: dict[str, Any]) -> list[str]:
    """The answers that a field allows, or an empty list if it allows any."""
    titled = prop.get("oneOf") or prop.get("anyOf") or []
    return prop.get("enum") or [c["const"] for c in titled if "const" in c]


def _parse(raw: str, prop: dict[str, Any]) -> Any:
    """Turn one typed line into what the requested schema asked for.

    A line that does not fit raises `ValueError`, and the question is asked
    again. A guess would send the server a value that nobody typed. Limits
    such as `minimum` are left to the server, which has to check them anyway.
    """
    kind = prop.get("type")
    if kind == "array":
        parts = [part.strip() for part in raw.split(",")]
        return [_parse(part, prop.get("items") or {}) for part in parts if part]
    if kind == "boolean":
        if raw.lower() in {"y", "yes", "true", "1"}:
            return True
        if raw.lower() in {"n", "no", "false", "0"}:
            return False
        raise ValueError("please answer y or n")
    if kind == "integer":
        try:
            return int(raw)
        except ValueError:
            raise ValueError("please type a whole number") from None
    if kind == "number":
        try:
            number = float(raw)
        except ValueError:
            number = math.nan
        # `float` also reads "nan" and "inf", which JSON cannot carry.
        if not math.isfinite(number):
            raise ValueError("please type a number")
        return number
    choices = _choices(prop)
    if choices and raw not in choices:
        raise ValueError("please type one of the answers in brackets")
    return raw


def as_elicitation_callback(responder: InputResponder, server: str = "server") -> Any:
    """Adapt a responder to the callback `Client(...)` expects.

    The SDK's callback takes `(context, params)`; `context` is request
    plumbing a host rarely needs, so it is dropped here. What a person does
    need is the name of the server that asks. So make one callback for each
    connection, as `open_pool` does.
    """

    async def callback(context: Any, params: Any) -> ElicitResult:
        return await responder.elicit(params, server)

    return callback


async def call_with_input(
    client: Any,
    name: str,
    arguments: dict[str, Any] | None,
    responder: InputResponder,
    *,
    max_rounds: int = 8,
) -> CallToolResult:
    """Drive the multi-round trip by hand.

    Three rules hold this together, and breaking any of them makes the call
    fail or loop until it hits the round cap:

    1. Same tool name and the *same arguments* on every leg. The arguments are
       not "already sent"; each leg is a complete, independent call.
    2. Echo `request_state` back verbatim. It is sealed by the server and is
       how it recognises the continuation.
    3. Key the responses by the same keys the server used in `input_requests`.
    """
    server = getattr(client, "name", "server")
    session = getattr(client, "client", client)
    session = getattr(session, "session", session)
    arguments = arguments or {}

    result = await session.call_tool(name, arguments, allow_input_required=True)

    for _ in range(max_rounds):
        if not isinstance(result, InputRequiredResult):
            return result

        responses: dict[str, Any] = {}
        for key, request in (result.input_requests or {}).items():
            responses[key] = await _fulfil(request, responder, server)

        result = await session.call_tool(
            name,
            arguments,
            allow_input_required=True,
            input_responses=responses,
            request_state=result.request_state,
        )

    # The last permitted answer may have been the one that was missing.
    if not isinstance(result, InputRequiredResult):
        return result
    raise RuntimeError(
        f"tool {name!r} still asking for input after {max_rounds} rounds; "
        "the server is most likely rewording its question between rounds, "
        "so the recorded answer never matches its digest"
    )


async def _fulfil(request: Any, responder: InputResponder, server: str) -> Any:
    """Answer one entry of `input_requests`."""
    if isinstance(request, ElicitRequest):
        return await responder.elicit(request.params, server)
    if isinstance(request, ListRootsRequest):
        # Roots are deprecated as of 2026-07-28. An empty list is an honest
        # answer: this host exposes no filesystem roots.
        return ListRootsResult(roots=[])
    if isinstance(request, CreateMessageRequest):
        raise NotImplementedError(
            "this host does not offer sampling; the server asked for a model "
            "completion, which the 2026-07-28 revision deprecates"
        )
    raise NotImplementedError(f"unsupported input request: {type(request).__name__}")
