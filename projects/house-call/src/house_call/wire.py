"""The wire between house-call and a server, with a tape that runs along.

The client of the SDK is forgiving in two places where a check-up must not be. It skips a line that is no message, and it
answers with one exception for a whole list when a single definition is wrong. So every line and every raw answer passes
through here first, and is written down before the client gets it.
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass, field
from typing import Any

import anyio
import httpx2
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.message import SessionMessage
from mcp_types import JSONRPCError, JSONRPCRequest, JSONRPCResponse, jsonrpc_message_adapter

from house_call.proc import Place, start
from house_call.secret import hide

GRACE = 3.0  # seconds for a server to end by itself after the end of its input; the SDK gives it two
MAX_BYTES = 32_000_000  # for one connection. Nothing that a host asks for here is near that size.
MAX_STRAYS = 40
MAX_ERRORS = 60_000  # bytes of stderr
BOM = b"\xef\xbb\xbf"
LOST = (anyio.EndOfStream, anyio.ClosedResourceError, anyio.BrokenResourceError, OSError)

# The SDK logs what it cannot read, or does not expect, on stderr. Here the same thing becomes a finding.
for name in ("mcp", "client"):
    logging.getLogger(name).setLevel(logging.CRITICAL + 1)


@dataclass(frozen=True)
class Stray:
    """Something on the wire that is no message by itself: a whole line, or what was wrong around a message."""

    kind: str  # line, mark, encoding, split, around, deep, unended
    raw: bytes


@dataclass
class Tape:
    asked: dict[Any, str] = field(default_factory=dict)  # the id of each request without an answer, and its method
    methods: list[str] = field(default_factory=list)
    answers: dict[str, list[dict[str, Any]]] = field(default_factory=dict)  # raw, under the method
    misfits: list[str] = field(default_factory=list)  # answers that fit no request
    requests: list[str] = field(default_factory=list)  # what the server itself has asked
    strays: list[Stray] = field(default_factory=list)
    errors: bytes = b""  # the end of what the server wrote to stderr
    size: int = 0
    flood: bool = False
    ended: bool = False  # the server closed its output while somebody still listened
    closing: bool = False
    lingers: bool = False  # something was still running after the grace
    exit_code: int | None = None
    statuses: list[tuple[int, str]] = field(default_factory=list)  # of HTTP, with the type or the new address
    good_request: httpx2.Request | None = None

    def said(self, item: SessionMessage) -> None:
        if isinstance(item.message, JSONRPCRequest):
            self.asked[item.message.id] = item.message.method
            self.methods.append(item.message.method)

    def heard(self, item: SessionMessage | Exception) -> None:
        message = item.message if isinstance(item, SessionMessage) else None
        if isinstance(message, JSONRPCResponse | JSONRPCError):
            method = self.asked.pop(message.id, "") if message.id is not None else ""
            if not method and message.id is not None:
                # Some clients forgive "1" in place of 1, so the answer is kept, and the visit goes on.
                near = next((known for known in self.asked if str(known) == str(message.id)), None)
                method = self.asked.pop(near, "")
                fits = f"the request has the id {near!r}" if method else "no request is waiting for it"
                if len(self.misfits) < MAX_STRAYS:
                    self.misfits.append(f"an answer with the id {message.id!r}, and {fits}")
            body = {"result": message.result} if isinstance(message, JSONRPCResponse) else {"error": message.error.model_dump()}
            self.answers.setdefault(method, []).append(body)
        elif isinstance(message, JSONRPCRequest) and len(self.requests) < MAX_STRAYS:
            self.requests.append(f"a request of its own: {message.method}")

    def stray(self, kind: str, raw: bytes) -> None:
        if raw and not self.closing and len(self.strays) < MAX_STRAYS:
            self.strays.append(Stray(kind, hide(raw)[:2000]))

    def grow(self, more: int) -> bool:
        """Whether there is still room. A server that never stops writing must not fill the memory."""
        self.size += more
        self.flood = self.flood or self.size > MAX_BYTES
        return not self.flood


def parse(raw: bytes) -> Any:
    try:
        return jsonrpc_message_adapter.validate_json(raw, by_name=False)
    except ValueError:
        return None


def _too_deep(raw: bytes) -> bool:
    """A correct message that is nested deeper than the client of the SDK can read."""
    with suppress(ValueError, RecursionError):
        return b'"jsonrpc"' in raw and raw.count(b"{") + raw.count(b"[") > 90 and json.loads(raw).get("jsonrpc") == "2.0"
    return False


class Sieve:
    """Cuts the output of a stdio server into messages, one for each line, as the protocol has it.

    A message that a strict reader would lose is saved where possible, so that one fault does not hide all others. What
    was wrong with it goes on the tape.
    """

    def __init__(self, tape: Tape) -> None:
        self.tape = tape
        self.rest = bytearray()  # a line without its end
        self.open: list[bytes] = []  # lines that may be the beginning of one message

    def feed(self, chunk: bytes) -> list[Any]:
        self.rest += chunk
        if b"\n" not in chunk:
            return []
        *lines, self.rest = self.rest.split(b"\n")
        return [message for line in lines if (message := self.line(bytes(line))) is not None]

    def line(self, raw: bytes) -> Any:
        if message := parse(raw):
            self.give_up()
            return message
        if message := self.saved(raw):
            self.give_up()
            return message
        if _too_deep(raw):
            self.give_up()
            self.tape.stray("deep", raw)
            return None
        if self.open or raw.lstrip()[:1] == b"{":
            self.open.append(raw)
            # Only a closing bracket can end a message, and trying each line again would take quadratic time.
            if raw.rstrip()[-1:] == b"}" and (message := parse(b"\n".join(self.open))):
                self.tape.stray("split", b"\n".join(self.open))
                self.open = []
                return message
            if len(self.open) > 400:
                self.give_up()
            return None
        self.tape.stray("line", raw or b"\n")
        return None

    def saved(self, raw: bytes) -> Any:
        if raw.startswith(BOM) and (message := parse(raw[3:])):
            self.tape.stray("mark", raw)
            return message
        text = raw.decode("utf-8", "replace")
        if "\ufffd" in text and (message := parse(text.encode())):
            self.tape.stray("encoding", raw)
            return message
        at = text.find('{"')
        for _ in range(8):  # not at every bracket, because each try may read the whole line
            if at < 0:
                break
            with suppress(ValueError, RecursionError):
                _, end = json.JSONDecoder().raw_decode(text, at)
                if message := parse(text[at:end].encode()):
                    self.tape.stray("around", raw)
                    return message
            at = text.find('{"', at + 1)
        return None

    def give_up(self) -> None:
        """The open lines were no message after all."""
        for raw in self.open:
            self.tape.stray("line", raw)
        self.open = []

    def finish(self) -> None:
        self.give_up()
        # The first half of a message is no fault of a server that is cut off by us.
        if self.tape.ended or self.rest.lstrip()[:1] != b"{":
            self.tape.stray("unended", bytes(self.rest))
        self.rest.clear()


class Tapped:
    """One end of the wire, as the SDK expects it, with the tape beside it."""

    def __init__(self, inner: Any, tape: Tape) -> None:
        self.inner, self.tape = inner, tape

    async def send(self, item: Any) -> None:
        self.tape.said(item)
        await self.inner.send(item)

    async def receive(self) -> Any:
        item = await self.inner.receive()
        self.tape.heard(item)
        return item

    def __aiter__(self) -> Tapped:
        return self

    async def __anext__(self) -> Any:
        try:
            return await self.receive()
        except anyio.EndOfStream:
            raise StopAsyncIteration from None

    async def __aenter__(self) -> Tapped:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.inner.aclose()

    def __getattr__(self, name: str) -> Any:  # close, aclose, and the context that the SDK keeps with a message
        return getattr(self.inner, name)


@asynccontextmanager
async def over_stdio(argv: list[str], place: Place, tape: Tape) -> AsyncIterator[Any]:
    process, scope = await start(argv, place)
    assert process.stdin and process.stdout and process.stderr
    stdin, stdout, stderr = process.stdin, process.stdout, process.stderr
    to_client, from_server = anyio.create_memory_object_stream[Any](0)
    to_server, from_client = anyio.create_memory_object_stream[Any](0)
    sieve = Sieve(tape)
    read_all = anyio.Event()

    async def read() -> None:
        async with to_client:
            with suppress(*LOST):
                while True:
                    chunk = await stdout.receive()
                    if not tape.grow(len(chunk)):
                        return
                    if tape.closing:  # read on, or a server with a full pipe never sees the end of its input
                        continue
                    for message in sieve.feed(chunk):
                        with suppress(*LOST):
                            await to_client.send(SessionMessage(message))
            tape.ended = not tape.closing

    async def write() -> None:
        with suppress(*LOST):
            async for item in from_client:
                await stdin.send(item.message.model_dump_json(by_alias=True, exclude_unset=True).encode() + b"\n")

    async def listen() -> None:
        with suppress(*LOST):
            while True:
                tape.errors = hide(tape.errors + await stderr.receive())[-MAX_ERRORS:]
        read_all.set()

    calm = False
    async with anyio.create_task_group() as tasks:
        for job in (read, write, listen):
            tasks.start_soon(job)
        try:
            yield Tapped(from_server, tape), Tapped(to_server, tape)
            calm = True
        finally:
            with anyio.CancelScope(shield=True):  # an interrupt must not stop the cleaning up
                sieve.finish()
                tape.closing = True
                with suppress(*LOST):
                    await stdin.aclose()
                # After a failure there is no manner to observe, only an exit code that may still be on its way.
                with anyio.move_on_after(GRACE if calm and not tape.flood else 0.5 if tape.ended else 0) as patience:
                    while process.returncode is None or scope.alive():
                        await anyio.sleep(0.02)
                tape.lingers = calm and not tape.flood and patience.cancelled_caught
                tape.exit_code = process.returncode
                await anyio.to_thread.run_sync(scope.end)
                with anyio.move_on_after(1):
                    await read_all.wait()
                with anyio.move_on_after(2):
                    await process.aclose()
                for stream in (from_server, to_server, from_client):
                    stream.close()
            tasks.cancel_scope.cancel()


class Counted(httpx2.AsyncByteStream):
    def __init__(self, inner: Any, tape: Tape) -> None:
        self.inner, self.tape = inner, tape

    async def __aiter__(self) -> AsyncIterator[bytes]:
        async for chunk in self.inner:
            if not self.tape.grow(len(chunk)):
                raise httpx2.ReadError("the answer is too long")
            yield chunk

    async def aclose(self) -> None:
        await self.inner.aclose()


@asynccontextmanager
async def over_http(url: str, headers: dict[str, str], tape: Tape, seconds: float) -> AsyncIterator[Any]:
    async def note(response: httpx2.Response) -> None:
        # The SDK turns every refusal into the same sentence. The status says more.
        kind = response.headers.get("location") or response.headers.get("content-type", "no type")
        tape.statuses.append((response.status_code, kind))
        # The limit counts bytes as they come. A small packed answer could unpack to any size, so none is unpacked.
        response.headers.pop("content-encoding", None)
        if response.is_success and response.request.method == "POST" and tape.good_request is None:
            await response.request.aread()  # after a redirect the body is a stream that nobody has read
            tape.good_request = response.request
        response.stream = Counted(response.stream, tape)

    async with (
        httpx2.AsyncClient(
            headers=headers | {"Accept-Encoding": "identity"}, timeout=seconds, event_hooks={"response": [note]}
        ) as web,
        streamable_http_client(url, http_client=web) as (read, write),
    ):
        yield Tapped(read, tape), Tapped(write, tape)
