"""The terminal: printing text that somebody else wrote, and asking a person.

Posts 10 and 11. Descriptions, questions and results come from a server, and
what a server sends may hold more than letters. A terminal obeys control
characters: a few of them move the cursor up and erase a line. So a server
could paint over the host's own question, and a person would approve something
that they never saw.

`ask` reads one line from the person, and the rest of the host goes on meanwhile.
"""

from __future__ import annotations

import asyncio
import sys
import threading
import unicodedata
from typing import Any, Callable


def _visible(char: str) -> str:
    # The C categories are control characters, invisible format characters and
    # halves of a character. The two others are line breaks of Unicode's own.
    if unicodedata.category(char)[0] == "C" or char in "\u2028\u2029":
        return ascii(char)[1:-1]
    return char


def safe(text: object) -> str:
    """One line for the terminal. A line break in it is shown as `\\n`."""
    return "".join(map(_visible, str(text)))


def safe_lines(text: str) -> str:
    """Several lines for the terminal. Line breaks and tabs keep their meaning."""
    lines = text.splitlines()
    return "\n".join("\t".join(map(safe, line.split("\t"))) for line in lines)


def first_line(text: str) -> str:
    """The first line of a description, or nothing if the description is blank."""
    return safe(next(iter(text.strip().splitlines()), ""))


async def ask(prompt: str) -> str:
    """Read one line without stalling the event loop.

    A bare `input()` inside a coroutine blocks the event loop: nothing else
    progresses, no other server's call completes, and a read timeout cannot
    fire until the user has pressed Enter. It is one of the easiest ways to
    make an async host feel broken.

    So `input()` runs in a thread. `asyncio.to_thread(input, prompt)` would do
    that in one line, but asyncio waits for such threads when it stops. After
    Ctrl+C the host would hang until somebody pressed Enter. Nobody waits for
    a daemon thread.
    """
    if sys.stdin is None:  # closed by whoever started the host
        raise EOFError
    loop = asyncio.get_running_loop()
    answer = loop.create_future()

    def settle(finish: Callable[[Any], None], value: Any) -> None:
        # The question may have been given up before the line came.
        if not answer.done():
            finish(value)

    def read() -> None:
        try:
            # Half a character could not be sent on. It becomes a "?" here.
            line = input(prompt).encode(errors="replace").decode()
            outcome = answer.set_result, line
        except BaseException as exc:  # noqa: BLE001 - it belongs to the asker
            outcome = answer.set_exception, exc
        try:
            loop.call_soon_threadsafe(settle, *outcome)
        except RuntimeError:
            pass  # The loop has ended, and nobody waits for the line.

    threading.Thread(target=read, daemon=True).start()
    return await answer
