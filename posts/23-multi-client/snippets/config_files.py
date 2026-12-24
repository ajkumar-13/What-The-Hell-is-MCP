"""What do the configuration files for the six hosts contain? (Post 23, Section 3)

The script reads the project's six files as plain JSON, so a comment in one of
them would stop it. For each file it prints the top-level key. For each entry it
prints the `type`, the key that holds the command or the address, and the
variables. Then it checks that all six files start the server with the same
command.

Compare the files: the command is the same everywhere, and nearly everything
around it differs. "Cursor" is the former name of Grok Build. No host is started.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CLIENTS = ROOT / "posts" / "23-multi-client" / "snippets" / "project" / "knowledge-base" / "clients"

HOSTS = {
    "claude_desktop_config.json": "Claude Desktop",
    "claude-code.mcp.json": "Claude Code",
    "cursor.mcp.json": "Cursor",
    "vscode.mcp.json": "VS Code",
    "gemini-settings.json": "Gemini CLI",
    "zed-settings.json": "Zed",
}
SERVER_KEYS = ("mcpServers", "servers", "context_servers")
VARIABLE = re.compile(r"\$\{[^}]+\}|\$[A-Z_][A-Z0-9_]*|%[A-Z_]+%")
SHARED_TAIL = ["run", "python", "-m", "knowledge_base"]


def main() -> None:
    files = sorted(CLIENTS.glob("*.json"))
    print(f"{len(files)} JSON files in clients/; "
          f"any '//' comment: {any('//' in f.read_text(encoding='utf-8').replace('://', '') for f in files)}")
    print()
    for name, host in HOSTS.items():
        with open(CLIENTS / name, encoding="utf-8") as handle:
            config = json.load(handle)
        key = next(k for k in SERVER_KEYS if k in config)
        others = [k for k in config if k != key]
        print(f"{host} ({name}): top-level key {key!r}"
              + (f", plus {others}" if others else ""))
        for entry_name, entry in config[key].items():
            transport = next(k for k in ("command", "httpUrl", "url") if k in entry)
            kind = entry.get("type", "(none)")
            variables = sorted(set(VARIABLE.findall(json.dumps(entry))))
            print(f"  {entry_name:<22} type={kind:<7} transport key={transport:<8} "
                  f"variables={variables if variables else 'none'}")
            if transport == "command":
                args = entry.get("args", [])
                ok = entry["command"] == "uv" and args[:1] == ["--directory"] and args[2:] == SHARED_TAIL
                print(f"  {'':<22} command: uv --directory <path> run python -m knowledge_base: {ok}")
        print()


if __name__ == "__main__":
    main()
