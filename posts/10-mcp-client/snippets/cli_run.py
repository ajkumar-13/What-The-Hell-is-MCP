"""The project's command line, listing tools and calling one.

The script writes a temporary configuration file with one entry, the server of
post 05, and runs two commands on it. `list` connects and prints what the server
offers. `call` sends a text where the tool wants a number. Look at the words
TOOL FAILED in front of the message, and at the exit code.
"""

from __future__ import annotations

import json
import logging
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True  # leave no compiled files behind
ROOT = Path(__file__).resolve().parents[3]
SRC = ROOT / "posts" / "05-first-server" / "snippets" / "project" / "first-server" / "src"
sys.path.insert(0, str(ROOT / "posts" / "10-mcp-client" / "snippets" / "project" / "mcp-client" / "src"))

from mcp_host.cli import main  # noqa: E402

logging.disable(logging.WARNING)  # hide the log lines


def run(config: Path, *argv: str) -> None:
    shown = " ".join(f"'{arg}'" if " " in arg else arg for arg in argv)
    print(f"$ mcp-host {shown}")
    code = main(["--config", str(config), *argv])
    print(f"(exit code {code})\n")


with tempfile.TemporaryDirectory() as tmp:
    config = Path(tmp) / "servers.json"
    entry = {
        "command": sys.executable,
        "args": ["-m", "system_info"],
        "cwd": str(SRC),
        "env": {"PYTHONDONTWRITEBYTECODE": "1"},
    }
    config.write_text(json.dumps({"mcpServers": {"system-info": entry}}), encoding="utf-8")

    run(config, "list")
    run(config, "call", "find_process", "--args", '{"limit": "not-a-number"}')
