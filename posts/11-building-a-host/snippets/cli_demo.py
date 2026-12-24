"""Post 11, Sections 9 and 10: the command line's demo, the whole loop with no key.

Runs the project's `demo` command in this process, with a temporary servers
file. Its one entry starts the server of post 05 as a stdio subprocess. The
model is ScriptedProvider, whose plan comes from the first two read-only tools
that need no arguments, so nothing contacts a model provider. The readings are
from the machine that runs the script. The last line gives the time that the
whole command took, and the subprocess stops when the command returns.
"""

from __future__ import annotations

import json
import logging
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True  # leave no __pycache__ behind in the projects
ROOT = Path(__file__).resolve().parents[3]
SRC = ROOT / "posts" / "05-first-server" / "snippets" / "project" / "first-server" / "src"
sys.path.insert(0, str(ROOT / "posts" / "10-mcp-client" / "snippets" / "project" / "mcp-client" / "src"))

from mcp_host.cli import main  # noqa: E402

logging.disable(logging.WARNING)  # keep the output to what the command line prints

with tempfile.TemporaryDirectory() as tmp:
    config = Path(tmp) / "servers.json"
    entry = {
        "command": sys.executable,
        "args": ["-m", "system_info"],
        "cwd": str(SRC),
        "env": {"PYTHONDONTWRITEBYTECODE": "1"},
    }
    config.write_text(json.dumps({"mcpServers": {"system-info": entry}}), encoding="utf-8")

    print("$ mcp-host demo")
    start = time.perf_counter()
    code = main(["--config", str(config), "demo"])
    elapsed = time.perf_counter() - start
    print(f"\n(exit code {code}; the command took {elapsed:.1f} s, watch_cpu's default is 5 seconds)")
