"""The one place that knows what house-call should not repeat, and that takes it out of a text.

This is a help against accidents, not against a hostile server, which can always write a secret in a way that nobody finds.
One process makes one visit, so the secrets are kept here, and nobody has to hand them on.

The rules work on the true text. A secret is taken out where something is written: at the end of a visit, and before a text
is cut, because half a key would not be found.
"""

from __future__ import annotations

import base64
import locale
import re
from contextlib import suppress
from typing import Any
from urllib.parse import unquote_plus

SHORTEST = 4  # hiding every "1" would spoil the report
SHORTEST_LINE = 8  # of a secret that has several lines, such as a private key
LOOKS_SECRET = re.compile(r"KEY|TOKEN|SECRET|PASS|CREDENTIAL|AUTH|COOKIE|_PWD|PWD_", re.IGNORECASE)
PLAIN = {"true", "false", "none", "null"}
LONGEST = 1_000_000  # a longer text is hidden as a whole, because nobody would read it, and the search takes long

_forms: dict[str, str] = {}  # each secret, and a pattern for all the ways to write it
_found: re.Pattern[str] | None = None


def forget() -> None:
    global _found
    _found = None
    _forms.clear()


def add(value: str) -> None:
    """A secret as a variable, a header or an address holds it."""
    value = value.strip()
    _add(value)
    add_address(value)
    if login := re.fullmatch(r"(?i:bearer|token|basic) +(\S+)", value):
        _add(login[1])
        with suppress(ValueError):  # user:password in Base64, or anything else
            _add_login(base64.b64decode(login[1] + "==").decode())


def add_variable(name: str, value: str) -> None:
    """A variable or a header of an entry. Its name tells whether it is secret, or else a value that looks like a key."""
    if LOOKS_SECRET.search(name) or (len(value) >= 12 and re.search("[A-Za-z]", value) and re.search("[0-9]", value)):
        add(value)
    add_address(value)


def add_address(value: str) -> None:
    """The login, and the values after the question mark."""
    if "://" not in value:
        return
    login, at, _ = re.split(r"[/?#]", value.partition("://")[2], maxsplit=1)[0].rpartition("@")
    if at:
        _add_login(unquote_plus(login.replace("+", "%2B")))
    for pair in re.split("[&;]", value.partition("?")[2].partition("#")[0]):
        _add(unquote_plus(pair.partition("=")[2]))


def _add_login(pair: str) -> None:
    user, _, password = pair.partition(":")
    for value in (user, password, base64.b64encode(pair.encode("utf-8", "replace")).decode().rstrip("=")):
        _add(value)


def _add(value: str) -> None:
    global _found
    _found = None
    value = value.replace("\r\n", "\n")
    for text in {value, *(line.strip() for line in value.split("\n") if len(line.strip()) >= SHORTEST_LINE)}:
        if len(text) >= SHORTEST and text.lower() not in PLAIN:
            _forms[text] = "".join(map(_written, re.findall(r"\\+|[^\\]", text)))


def _pattern() -> re.Pattern[str]:
    """One pattern for all secrets. It is made when it is first needed, because that takes a moment."""
    global _found
    if (found := _found) is None:
        first = re.escape("".join({text[0] for text in _forms}))  # most places of a text are out of the question at once
        longest_first = [_forms[text] for text in sorted(_forms, key=len, reverse=True)]
        _found = found = re.compile(f"(?=[{first}\\\\%+\\r\\udc80-\\udcff])(?:{'|'.join(longest_first)})")
    return found


def _written(char: str) -> str:
    """A pattern for one character as it stands, and as JSON, Python and an address write it.

    There may be several backslashes, for JSON inside JSON. Their number has a limit, or the search could take very long.
    """
    if char == "\n":
        return rf"{_written(chr(13))}?(?:\n|\\{{1,8}}n|{_coded(char)})"
    if char[0] == "\\":
        return rf"(?:{_coded(char[0])}|\\){{1,16}}"
    ways = [_coded(char), ("" if char.isalnum() else r"\\{0,8}") + re.escape(char)]
    ways += {" ": [r"\+"], "\t": [r"\\{1,8}t"], "\r": [r"\\{1,8}r"]}.get(char, [])
    with suppress(UnicodeError):  # a program may write to stderr in the code page of its computer
        ways += [char.encode(locale.getencoding()).decode("ascii", "surrogateescape")] if not char.isascii() else []
    return f"(?:{'|'.join(ways)})"


def _coded(char: str) -> str:
    units = re.findall("....", char.encode("utf-16-be", "surrogatepass").hex())
    ways = ["".join(rf"\\{{1,8}}u{unit}" for unit in units), rf"\\{{1,8}}(?:x|U0*){ord(char):02x}"]
    ways.append("".join(f"%(?:25){{0,3}}{byte:02x}" for byte in char.encode("utf-8", "surrogatepass")))
    return f"(?i:{'|'.join(ways)})"


def hide(value: Any) -> Any:
    """The same value with [hidden] in place of each secret, also in the names of keys and in place of a number."""
    if not _forms or value is None or isinstance(value, bool):
        return value
    if isinstance(value, dict):
        return {hide(key): hide(item) for key, item in value.items()}
    if isinstance(value, list):
        return [hide(item) for item in value]
    if isinstance(value, bytes):
        return hide(value.decode("utf-8", "surrogateescape")).encode("utf-8", "surrogateescape")
    if isinstance(value, str):
        return "[hidden]" if len(value) > LONGEST else _pattern().sub("[hidden]", value)
    return "[hidden]" if _pattern().fullmatch(repr(value)) else value
