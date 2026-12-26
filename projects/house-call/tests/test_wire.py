from __future__ import annotations

import json

import pytest

from house_call.wire import MAX_STRAYS, Sieve, Tape

ANSWER = {"jsonrpc": "2.0", "id": 1, "result": {"text": "Grüße"}}
LINE = json.dumps(ANSWER, ensure_ascii=False).encode()


def sift(raw: bytes, step: int = 7) -> tuple[int, list[str]]:
    """Feed the bytes in small pieces, as a pipe may deliver them."""
    tape = Tape()
    sieve = Sieve(tape)
    messages = [m for i in range(0, len(raw), step) for m in sieve.feed(raw[i : i + step])]
    tape.ended = True  # the server closed its output
    sieve.finish()
    assert all(message.result["text"].startswith("Gr") for message in messages)
    return len(messages), [stray.kind for stray in tape.strays]


@pytest.mark.parametrize(
    ("raw", "messages", "strays"),
    [
        (LINE + b"\n" + LINE + b"\r\n", 2, []),
        (b"hello\n" + LINE + b"\n", 1, ["line"]),
        (b"\n" + LINE + b"\n", 1, ["line"]),
        (b"\xef\xbb\xbf" + LINE + b"\n", 1, ["mark"]),
        (json.dumps(ANSWER, ensure_ascii=False).encode("cp1252") + b"\n", 1, ["encoding"]),
        (json.dumps(ANSWER, indent=2).encode() + b"\n" + LINE + b"\n", 2, ["split"]),
        (b"wait... " + LINE + b"\n", 1, ["around"]),
        (LINE + b" done\n", 1, ["around"]),
        (b'{"level": "info"}\n' + LINE + b"\n", 1, ["line"]),
        (b"{ hello\nyou\n" + LINE + b"\n", 1, ["line", "line"]),
        (b'{"a' * 50_000 + b"\n" + LINE + b"\n", 1, ["line"]),
        (LINE, 0, ["unended"]),
        (b"{\n" * 1000 + LINE + b"\n", 1, ["line"] * MAX_STRAYS),
    ],
    ids=str.split("two greeting blank mark encoding split before after foreign open nested unended brackets"),
)
def test_what_a_strict_reader_would_lose(raw: bytes, messages: int, strays: list[str]) -> None:
    assert sift(raw, 4096 if len(raw) > 5000 else 7) == (messages, strays)


def test_a_flood_is_noticed() -> None:
    tape = Tape()
    assert tape.grow(1000) and not tape.flood
    assert not tape.grow(10**9) and tape.flood


def test_a_message_that_is_too_deep_and_one_that_was_cut_off_by_us() -> None:
    deep = b'{"jsonrpc": "2.0", "id": 1, "result": {"a": ' + b'{"a": ' * 200 + b"1" + b"}" * 202
    assert sift(deep + b"\n" + LINE + b"\n", 4096) == (1, ["deep"])
    tape = Tape()
    sieve = Sieve(tape)
    sieve.feed(LINE[:20])
    sieve.finish()
    assert tape.strays == []
