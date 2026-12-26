"""Case "the red kite over car park two", figure 1 (hero): one question, four screens, two answers.

Writes diagrams/01-one-question-four-screens.svg. The case is invented, so the figure measures nothing.
Terracotta cards belong to the server side, and blue cards are the four hosts on the client side.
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
    "01-one-question-four-screens", "One question, four screens",
    "At the top, two cards: the limits file, with a wind limit for each field, and the wind mast on the hill. Arrows lead from both to a "
    "wide card, the festival's server, which compares wind and limit. From it, four arrows lead down to four hosts: Ada at the "
    "main gate, Mika at car park two, Bo at first aid, and Lior at the kite field. Ada, Bo and Lior read closed, and Mika reads open. "
    "The upper cards are terracotta, the four hosts blue.",
    subtitle="Ten o’clock on a windy hill. Is the kite field open?", height=540, data_w=True)


def card(b, hue, head, lines):
    fig.fill(b, f"{hue}-soft", radius=8)
    fig.outline(b, hue, width=1.5, radius=8)
    fig.text(b.cx, b.y + 28, head, "head", anchor="middle")
    for j, line in enumerate(lines):
        fig.text(b.cx, b.y + 52 + j * 24, line, "note", anchor="middle")


limits, mast = Box(200, 108, 240, 72), Box(520, 108, 240, 72)
server = Box(200, 224, 560, 72)
card(limits, "orange", "The limits file", ["how much wind is allowed"])
card(mast, "orange", "The wind mast", ["how much wind there is"])
card(server, "orange", "The festival’s server", ["is the wind above the limit?"])
for b in (limits, mast):
    fig.arrow((b.cx, b.bottom), (b.cx, server.y))
HOSTS = [("Ada", "main gate", "closed"), ("Mika", "car park two", "open"), ("Bo", "first aid", "closed"),
         ("Lior", "kite field", "closed")]
starts = [260, 408, 552, 700]
for i, (name, place, answer) in enumerate(HOSTS):
    b = Box(40 + i * 228, 360, 196, 112)
    card(b, "blue", name, [place])
    fig.text(b.cx, b.y + 88, f"“{answer}”", "head", anchor="middle")
    fig.arrow((starts[i], server.bottom), (b.cx, b.y))
fig.caption("Terracotta: the server side. Blue: the four hosts, each with its answer.")
fig.write()
