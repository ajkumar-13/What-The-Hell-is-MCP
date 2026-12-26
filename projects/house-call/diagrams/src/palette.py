"""The colours of this series for the figure kit, shared by the three figure scripts of this project.

The series' tokens.css has names of its own for the two sides (primary for the client, accent for the server). The kit asks
for blue, orange and purple with a text, a soft and a line form, so they are added here: (light, dark).
"""
import sys
from pathlib import Path

sys.dont_write_bytecode = True
KIT = next(p / "series-standard" / "tools" for p in Path(__file__).resolve().parents
           if (p / "series-standard" / "tools" / "figkit.py").exists())
sys.path.insert(0, str(KIT))
import figkit  # noqa: E402
from figkit import Box, Figure  # noqa: E402

PALETTE = {
    "rule": ("#8E8E88", "#6A6D74"), "arrow": ("#6E6E68", "#9A9A94"), "neutral-soft": ("#F2F2EE", "#1C1E23"),
    "blue": ("#4D6CA2", "#8BA8E0"), "blue-ink": ("#3A5480", "#A9BFEA"),
    "blue-soft": ("#E6EBF4", "#1B2436"), "blue-line": ("#A9B9D6", "#3F5482"),
    "orange": ("#D98E5F", "#E8B088"), "orange-ink": ("#8A4B22", "#F0C4A3"),
    "orange-soft": ("#FBEDE4", "#33231A"), "orange-line": ("#E8BFA3", "#7A5337"),
    "purple": ("#A14D8C", "#D58CC4"), "purple-ink": ("#833E72", "#E2A6D3"),
    "purple-soft": ("#F4E4EF", "#331F2E"), "purple-line": ("#D3A5C6", "#6E4466"),
}
load, figkit.REQUIRED = figkit.load_series, ()


def with_palette(start):
    s = load(start)
    s.light += [(k, v[0]) for k, v in PALETTE.items() if k not in dict(s.light)]
    s.dark += [(k, v[1]) for k, v in PALETTE.items() if k not in dict(s.dark)]
    return s


figkit.load_series = with_palette
__all__ = ["Box", "Figure"]
