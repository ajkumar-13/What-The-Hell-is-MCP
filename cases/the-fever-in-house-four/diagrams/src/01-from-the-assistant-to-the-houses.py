"""Case "the fever in house four", figure 1 (hero): the way of a reading, and five suspects.

Writes diagrams/01-from-the-assistant-to-the-houses.svg. The case is invented, so the figure measures nothing.
Blue cards belong to the client side, terracotta cards to the server side, and the suspects are dashed.
"""
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
KIT = next(p / "series-standard" / "tools" for p in Path(__file__).resolve().parents
           if (p / "series-standard" / "tools" / "figkit.py").exists())
sys.path.insert(0, str(KIT))
import figkit  # noqa: E402
from figkit import Box, Figure  # noqa: E402

# This series names its colours by their job (primary, accent, ...). The kit wants hue names, so we derive them
# from the series' own tokens.css: blue is the client side, orange (terracotta) the server side.
FROM_SERIES = {"rule": "ink-subtle", "arrow": "ink-muted", "neutral-soft": "neutral-1", "blue": "primary",
               "orange": "accent", "green": "success", "red": "alert", "purple": "primary"}
FORMS = {"blue": (("#3A5583", "#E8EDF6", "#A9BAD8"), ("#A9C0EC", "#1B2536", "#40557F")),
         "orange": (("#8A4B22", "#FAEEE6", "#E6BC9F"), ("#F0C4A3", "#33241A", "#7A5539")),
         "green": (("#3B7455", "#E6F1EA", "#A8CDB8"), ("#9FD2B5", "#1A2C22", "#3F6B52")),
         "red": (("#97453A", "#F8E7E4", "#E0ADA5"), ("#E6A69F", "#351E1B", "#7A443D")),
         "purple": (("#3A5583", "#E8EDF6", "#A9BAD8"), ("#A9C0EC", "#1B2536", "#40557F"))}


def load_series(start):
    root = figkit.find_series_root(start)
    css = (root / "assets" / "diagrams" / "style" / "tokens.css").read_text(encoding="utf-8")
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    cut = css.index("@media")
    out = []
    for theme, part in enumerate((css[:cut], css[cut:])):
        tokens = dict(re.findall(r"--mcp-([a-z0-9-]+):\s*([^;]+);", part))
        for name, source in FROM_SERIES.items():
            tokens.setdefault(name, tokens[source])
        for hue, themes in FORMS.items():
            for form, value in zip(("ink", "soft", "line"), themes[theme]):
                tokens[f"{hue}-{form}"] = value
        out.append(list(tokens.items()))
    return figkit.Series(root, "mcp", out[0], out[1], {})


figkit.load_series = load_series

fig = Figure(
    "01-from-the-assistant-to-the-houses", "Six houses, one assistant, one long night",
    "Five cards in a row, joined by arrows in both directions: the assistant, which asks and orders heat; the program, "
    "with its loop and its gate; the clients, one for each box; the address list, which says which box is which; and the six boxes, "
    "each with a thermometer and a valve. The program, the clients and the list are blue, the boxes terracotta. Below each card stands "
    "a dashed suspect: mixed-up houses, a stopped call, a lost part, two swapped boxes, and a wrong thermometer.",
    subtitle="Questions go to the right, answers come back to the left. Where did house four go wrong?", height=540, data_w=True)

STEPS = [("The assistant", ["asks, and", "orders heat"], None), ("The program", ["with its loop", "and its gate"], "blue"),
         ("The clients", ["one for", "each box"], "blue"), ("The address list", ["which box is", "which house"], "blue"),
         ("The six boxes", ["thermometer", "and valve"], "orange")]
SUSPECTS = [("The assistant?", ["mixed up the", "houses"]), ("The gate?", ["stopped a call", "that was needed"]),
            ("The clients?", ["passed on only", "a part"]), ("The list?", ["two boxes", "swapped"]),
            ("Thermometer?", ["shows too", "little"])]

TOP, H, W, STEP, SUS_Y = 128, 112, 152, 184, 320
boxes = []
for i, (head, lines, hue) in enumerate(STEPS):
    b = Box(36 + i * STEP, TOP, W, H)
    if hue:
        fig.fill(b, f"{hue}-soft", radius=8)
        fig.outline(b, hue, width=1.5, radius=8)
    else:
        fig.outline(b, "ink-muted", width=1.5, radius=8)
    fig.text(b.x + 12, b.y + 32, head, "head")
    for j, line in enumerate(lines):
        fig.text(b.x + 12, b.y + 64 + j * 24, line, "note")
    boxes.append(b)
fig.chain(boxes, t=0.35)
fig.chain(boxes, t=0.65, reverse=True)
for b, (head, lines) in zip(boxes, SUSPECTS):
    s = Box(b.x, SUS_Y, W, H)
    fig.outline(s, "ink-muted", width=1.5, dash="lead", radius=8)
    fig.text(s.x + 12, s.y + 32, head, "head")
    for j, line in enumerate(lines):
        fig.text(s.x + 12, s.y + 64 + j * 24, line, "note")
    fig.arrow((s.cx, SUS_Y), (s.cx, TOP + H), dash="proj")
fig.caption("Blue: the client side. Terracotta: the server side. Dashed: a suspect.")
fig.write()
