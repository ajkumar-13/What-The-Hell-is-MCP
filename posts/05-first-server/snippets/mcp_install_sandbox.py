"""What `mcp install` does when it is pointed at a package instead of a single file.

The command writes into Claude Desktop's configuration in the user's home directory. This
script gives it a temporary home, so your real configuration is not touched. Look at the exit
code and at how little the command prints. Then look at the last line, which is the error that
the entry causes when a host starts it.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
TARGET = ROOT / "posts" / "05-first-server" / "snippets" / "project" / "first-server" / "src" / "system_info" / "__main__.py"
MCP_CLI = [sys.executable, "-c", "from mcp.cli import app; app()"]


def claude_dir(home: Path) -> Path:
    """The directory in which the SDK looks for Claude Desktop, on each system."""
    if sys.platform == "win32":
        return home / "AppData" / "Roaming" / "Claude"
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / "Claude"
    return home / ".config" / "Claude"


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        config_dir = claude_dir(home)
        config_dir.mkdir(parents=True)
        env = dict(
            os.environ,
            USERPROFILE=str(home),
            HOME=str(home),
            XDG_CONFIG_HOME=str(home / ".config"),
            PYTHONDONTWRITEBYTECODE="1",
        )

        relative = TARGET.relative_to(ROOT).as_posix()
        print(f"== mcp install {relative} ==")
        install = subprocess.run(MCP_CLI + ["install", str(TARGET)], env=env,
                                 capture_output=True, text=True, encoding="utf-8", timeout=90)
        print(f"exit code {install.returncode}; terminal output: {len(install.stdout + install.stderr)} characters")

        config = json.loads((config_dir / "claude_desktop_config.json").read_text(encoding="utf-8"))
        entries = config["mcpServers"]
        print(f"server entries written: {list(entries)}")
        print(json.dumps(entries, indent=2))

        print(f"\n== mcp run {relative}, the command that entry gives the host ==")
        run = subprocess.run(MCP_CLI + ["run", str(TARGET)], env=env,
                             capture_output=True, text=True, encoding="utf-8", timeout=90)
        last = (run.stderr.strip().splitlines() or ["(nothing on stderr)"])[-1]
        print(f"exit code {run.returncode}; last line on stderr:")
        print(last.strip())


if __name__ == "__main__":
    main()
