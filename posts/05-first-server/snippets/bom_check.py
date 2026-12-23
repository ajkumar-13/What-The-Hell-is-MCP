"""An invisible mark at the start of a configuration file, and what it does to a parser.

The same small host configuration is written three times: as plain UTF-8, as UTF-8 with a
byte order mark (BOM), and as UTF-16 with one. Windows PowerShell 5.1 produces both marked
forms. For each file, look at the first bytes, and then at what happens when a program reads
the file as UTF-8 text and parses that. At the end, one marked file is written again without
its mark, and it parses.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

CONFIG = '{"mcpServers": {"system-info": {"command": "uv", "args": []}}}'


def first_bytes(path: Path) -> str:
    return " ".join(f"{b:02X}" for b in path.read_bytes()[:4])


def parse_as_utf8_text(path: Path) -> str:
    try:
        json.loads(path.read_bytes().decode("utf-8"))
        return "parsed"
    except (ValueError, UnicodeDecodeError) as exc:
        return f"{type(exc).__name__}: {exc}"


with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    files = {
        "utf-8": ("plain.json", "utf-8"),
        "utf-8 with BOM": ("bom8.json", "utf-8-sig"),
        "utf-16 with BOM": ("bom16.json", "utf-16"),
    }
    for label, (name, encoding) in files.items():
        path = tmp / name
        path.write_bytes(CONFIG.encode(encoding))
        print(f"{label:<16} first bytes {first_bytes(path)}")
        print(f"{'':<16} read as UTF-8 text: {parse_as_utf8_text(path)}")

    # Whether a mark does harm depends on the parser. Given the raw bytes, Python's
    # json module works out the encoding first and accepts all three files.
    sniffed = [json.loads((tmp / name).read_bytes()) == json.loads(CONFIG) for name, _ in files.values()]
    print(f"\njson.loads on the raw bytes instead: {sniffed}")

    # The repair: read the text and drop the mark, then write plain UTF-8.
    repaired = tmp / "bom8.json"
    repaired.write_text(repaired.read_text(encoding="utf-8-sig"), encoding="utf-8")
    print(f"utf-8 with BOM, rewritten without the mark: first bytes {first_bytes(repaired)}; "
          f"read as UTF-8 text: {parse_as_utf8_text(repaired)}")
