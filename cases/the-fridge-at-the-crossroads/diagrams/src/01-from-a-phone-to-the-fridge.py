"""Case "the fridge at the crossroads", figure 1 (hero): the way of a wish from a phone to a fridge, through one address and three copies.

Writes diagrams/01-from-a-phone-to-the-fridge.svg. The case is invented, so the figure measures nothing. The client side is blue and the
server side terracotta, as in the posts of this series. The three copies look alike on purpose: the figure must not give anything away.
"""
import sys
from pathlib import Path

sys.dont_write_bytecode = True
KIT = next(p / "series-standard" / "tools" for p in Path(__file__).resolve().parents
           if (p / "series-standard" / "tools" / "figkit.py").exists())
sys.path.insert(0, str(KIT))
import figkit  # noqa: E402
from figkit import Box, Figure  # noqa: E402

# The series' tokens.css has its own names for the two sides (primary, accent). The kit asks for blue and orange with a text,
# a soft and a line form, so we add those here, built around the same two colours: (light, dark).
PALETTE = {
    "rule": ("#8E8E88", "#6A6D74"), "arrow": ("#6E6E68", "#9A9A94"), "neutral-soft": ("#F2F2EE", "#1C1E23"),
    "blue": ("#4D6CA2", "#8BA8E0"), "blue-ink": ("#3A5480", "#A9BFEA"),
    "blue-soft": ("#E6EBF4", "#1B2436"), "blue-line": ("#A9B9D6", "#3F5482"),
    "orange": ("#D98E5F", "#E8B088"), "orange-ink": ("#8A4B22", "#F0C4A3"),
    "orange-soft": ("#FBEDE4", "#33231A"), "orange-line": ("#E8BFA3", "#7A5337"),
}
load, figkit.REQUIRED = figkit.load_series, ()


def with_palette(start):
    s = load(start)
    s.light += [(k, v[0]) for k, v in PALETTE.items() if k not in dict(s.light)]
    s.dark += [(k, v[1]) for k, v in PALETTE.items() if k not in dict(s.dark)]
    return s


figkit.load_series = with_palette

fig = Figure(
    "01-from-a-phone-to-the-fridge", "From a phone to the fridge",
    "On the left, on the client side in blue, a member's phone and the farms' office, each with an assistant. Both lead to one address. "
    "From there, arrows lead to three equal copies of the fridge server, in terracotta, and from each copy to the fridge at the "
    "crossroads. Below, on its own, stands the pass office, and a dashed card with a question mark shows a "
    "look-alike server from the registry, joined to nothing.",
    subtitle="The door was opened three times before sunrise. Who or what let it happen?", height=540, data_w=True)

W = 196
COL = [40, 268, 496, 724]


def card(x, y, h, head, lines, colour=None, dash=False):
    b = Box(x, y, W, h)
    if dash:
        fig.outline(b, "ink-muted", width=1.5, dash="lead", radius=8)
    elif colour:
        fig.fill(b, f"{colour}-soft", radius=8)
        fig.outline(b, colour, width=1.5, radius=8)
    else:
        fig.card(x, y, W, h, heading=head, lines=lines, style="label")
        return b
    fig.text(x + 16, y + 32, head, "head", color=f"{colour}-ink" if colour else "ink")
    for j, line in enumerate(lines):
        fig.text(x + 16, y + 60 + j * 24, line, "note" if dash else "label")
    return b


phone = card(COL[0], 116, 88, "A member’s phone", ["with an assistant"], "blue")
desk = card(COL[0], 260, 88, "The farms’ office", ["with an assistant"], "blue")
gate = card(COL[1], 180, 104, "One address", ["the copies take", "turns"])
copies = [card(COL[2], 124 + i * 80, 56, f"Server, copy {i + 1}", [], "orange") for i in range(3)]
fridge = card(COL[3], 180, 104, "The fridge", ["at the crossroads"])
office = card(COL[0], 376, 104, "The pass office", ["issues and signs", "the passes"])
twin = card(COL[2], 376, 104, "A look-alike?", ["one letter less,", "in the registry"], dash=True)

fig.arrow((phone.x + W, phone.cy), (gate.x, 212))
fig.arrow((desk.x + W, desk.cy), (gate.x, 252))
for c, y0, y1 in zip(copies, (208, 232, 256), (208, 232, 256)):
    fig.arrow((gate.x + W, y0), (c.x, c.cy))
    fig.arrow((c.x + W, c.cy), (fridge.x, y1))
fig.caption("Every wish carries a pass. The pass office issues it, and a copy of the server looks at it.")
fig.write()
