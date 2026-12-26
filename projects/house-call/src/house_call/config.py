"""From a command line or a host's configuration file to a server that can be visited.

The hosts agree on the inside of an entry and disagree on everything around it: the key, the `type`, the way to write a
variable. The table holds what their documentation says. A file with an unknown name is read generously.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from mcp.client.stdio import DEFAULT_INHERITED_ENV_VARS

from house_call import secret
from house_call.checks import Finding

KEYS = ("mcpServers", "servers", "context_servers")
BRACES = r"\$\{(?P<name>\w+)(?::-(?P<default>[^}]*))?\}"
PREFIXED = r"\$\{env:(?P<env>\w+)\}"
BARE = r"\$(?P<bare>\w+)"
# The parts of a JSON file with comments: a space, a text, a comment, a bracket or a comma, and everything else.
PART = re.compile(r'\s+|"(?:[^"\\]|\\.)*"?|//[^\n]*|/\*|[,\]}/]|[^\s",\]}/]+', re.DOTALL)


class WrongUse(Exception):
    """The visit cannot be made as it was asked for. The message says why."""


@dataclass(frozen=True)
class Host:
    ending: str  # of the path
    name: str
    key: str
    variables: str = ""  # a pattern; empty if none are documented
    needs_type: bool = False  # skips an address that comes without a type
    remote: bool = True
    comments: bool = False  # reads comments and trailing commas


HOSTS = (
    Host("claude_desktop_config.json", "Claude Desktop", "mcpServers", remote=False),
    Host(".claude.json", "Claude Code", "mcpServers", BRACES, needs_type=True),
    Host(".mcp.json", "Claude Code", "mcpServers", BRACES, needs_type=True),
    Host(".cursor/mcp.json", "Grok Build", "mcpServers", PREFIXED),
    Host(".copilot/mcp-config.json", "VS Code", "mcpServers", BRACES),
    Host(".vscode/mcp.json", "VS Code (older format)", "servers", PREFIXED, comments=True),
    Host(".gemini/settings.json", "Gemini CLI", "mcpServers", f"{BRACES}|{BARE}"),
    Host("zed/settings.json", "Zed", "context_servers", comments=True),
)


@dataclass
class Target:
    """One server, and everything that is needed to reach it."""

    title: str
    argv: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    folder: Path | None = None
    url: str | None = None
    headers: dict[str, str] = field(default_factory=dict)
    findings: list[Finding] = field(default_factory=list)
    remarks: list[str] = field(default_factory=list)


def from_command(argv: list[str]) -> Target:
    return Target(title=" ".join(argv), argv=argv)


def _checked(url: str) -> str:
    try:
        parts = urlsplit(url)
        good = parts.scheme in ("http", "https") and parts.hostname and parts.port != 0 and not re.search(r"\s", url)
    except ValueError:  # a port or brackets that are none
        good = False
    if not good:  # it is not repeated here, because it may hold a password
        raise WrongUse("The url is no address of a server. It looks like https://example.com/mcp, with http:// or https://.")
    return url


def from_url(url: str, pairs: list[str]) -> Target:
    target = Target(title="", url=_checked(url))
    secret.add_address(url)
    for number, pair in enumerate(pairs, 1):
        name, equals, variable = pair.partition("=")
        # The value itself is refused, because a command line is kept in the history of the shell.
        if not (re.fullmatch(r"[\w-]+", name) and equals and re.fullmatch(r"\w+", variable)):
            raise WrongUse("--header-env needs NAME=VARIABLE: a header, and the environment variable that holds its value.")
        if not (value := os.environ.get(variable, "").strip()):
            # The name is not repeated: somebody may have typed the key itself.
            raise WrongUse(f"--header-env number {number}: there is no environment variable of this name, or it is empty.")
        target.headers[name] = value
        secret.add(value)
    # What stands before an @ or after a question mark may be a password or a key.
    target.title = re.sub(r"//[^/]*@", "//", url.partition("?")[0]).partition("#")[0]
    return target


def without_comments(text: str) -> str:
    """Strict JSON from a file that has comments, or commas before a closing bracket."""
    parts, comma, at = [], -1, 0
    while match := PART.match(text, at):
        part, at = match[0], match.end()
        if part == "/*":
            at = text.find("*/", at) + 2
            if at < 2:
                raise ValueError("a comment has no end")
        if part.startswith("/") and len(part) > 1:
            part = " "
        elif not part.isspace():
            if part in ("]", "}") and comma >= 0:
                parts[comma] = " "
            comma = len(parts) if part == "," else -1
        parts.append(part)
    return "".join(parts)


def from_file(path: Path, name: str | None) -> Target:
    try:
        raw = path.read_bytes()
        text = raw.decode("utf-8-sig")
        data = json.loads(plain := without_comments(text))
    except OSError as exc:
        raise WrongUse(f"{path} cannot be read: {exc.strerror or exc}.") from exc
    except (ValueError, RecursionError) as exc:
        raise WrongUse(f"{path} is no valid JSON: {exc}.") from exc
    where = path.absolute().as_posix()
    host = next((host for host in HOSTS if where.endswith(host.ending)), None)
    key = next((key for key in ((host.key,) if host else ()) + KEYS if isinstance(data, dict) and key in data), None)
    entries = data[key] if key else None
    if not isinstance(entries, dict) or not entries:
        raise WrongUse(f"{path} has no servers under {', '.join(KEYS)}.")
    if name is None and len(entries) > 1:
        raise WrongUse(f"{path} has several servers. Choose one with --name: {', '.join(entries)}.")
    name = name if name is not None else next(iter(entries))
    if name not in entries:
        raise WrongUse(f"{path} has no server {name!r}. It has: {', '.join(entries)}.")

    target = _entry(name, entries[name], host)
    if plain != text and not (host and host.comments):
        target.remarks.append("The file holds comments or commas that JSON does not know. Not every host reads such a file.")
    if raw.startswith(b"\xef\xbb\xbf"):
        seen = "The file begins with a byte order mark."
        target.findings.append(Finding("config-entry", name, seen, ["EF BB BF"], "Save the file as UTF-8 without a mark."))
    if host and key != host.key:
        seen = f"The servers stand under {key!r}, and {host.name} reads {host.key!r} from this file."
        do = f"Rename the key {key!r} to {host.key!r}."
        target.findings.append(Finding("config-entry", name, seen, [f'"{key}": {{ "{name}": ... }}'], do))
    return target


def _entry(name: str, entry: Any, host: Host | None) -> Target:
    target = Target(title=name)
    if not isinstance(entry, dict):
        raise WrongUse(f"The entry {name!r} is no JSON object.")

    def fill(value: Any) -> str:
        if not isinstance(value, str):
            raise WrongUse(f"The entry {name!r} has something that is no text where a text is needed.")

        def replace(match: re.Match[str]) -> str:
            found = match.groupdict()
            variable = found.get("name") or found.get("env") or found.get("bare") or ""
            if (known := os.environ.get(variable)) is not None:
                if variable.upper() not in DEFAULT_INHERITED_ENV_VARS:  # those are given to every server
                    secret.add(known)
                return known
            if (default := found.get("default")) is not None:
                return default
            target.remarks.append(f"The variable {variable} is not set here, so the text {match[0]} was used as it stands.")
            return match[0]

        pattern = host.variables if host else f"{BRACES}|{PREFIXED}"
        filled = re.sub(pattern, replace, value) if pattern else value
        if "${" in filled and filled == value and not target.remarks:
            target.remarks.append("The entry holds a ${...} that this host does not fill in, as far as its pages say.")
        return filled

    def table(key: str) -> dict[str, str]:
        found = entry.get(key) or {}
        if not isinstance(found, dict):
            raise WrongUse(f"{key!r} in the entry {name!r} is no JSON object.")
        filled = {inner: fill(value) for inner, value in found.items()}
        for inner, value in filled.items():
            secret.add_variable(inner, value)
        return filled

    args = entry.get("args") or []
    url = entry.get("url") or entry.get("httpUrl")
    if not isinstance(args, list) or not (url or entry.get("command")):
        raise WrongUse(f"The entry {name!r} needs a command with a list of args, or a url.")
    if not url:
        target.argv = [fill(entry["command"]), *map(fill, args)]
        target.env = table("env")
        target.folder = Path(fill(entry["cwd"])) if entry.get("cwd") else None
        return target
    target.url, target.headers = _checked(fill(url)), table("headers")
    secret.add_address(target.url)
    if host and not host.remote:
        seen = f"The entry has a url, and {host.name} starts only programs on this computer from this file."
        do = "Add the address in the settings of the application, as a custom connector."
        target.findings.append(Finding("config-entry", name, seen, ['"url": ...'], do))
    elif host and host.needs_type and "type" not in entry:
        seen = f"The entry has a url and no type. {host.name} skips such an entry."
        target.findings.append(Finding("config-entry", name, seen, ['"url": ...'], 'Add "type": "http" to the entry.'))
    return target
