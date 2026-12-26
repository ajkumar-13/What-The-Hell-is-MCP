"""Case "the lamp in the lower gallery", figure 1 (hero): the way of a change from the assistant to the lamp, and four suspects.

Writes diagrams/01-from-the-assistant-to-the-lamp.svg. The case is invented, so the figure measures nothing. The client side is blue and
the server side terracotta, as in the posts of this series. The suspects are dashed ink cards under the part where each could act.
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
    "01-from-the-assistant-to-the-lamp", "From the assistant to the lamp",
    "Four cards in a row, joined by arrows: the assistant, on the client side in blue; the cave's server, in terracotta, with a tool "
    "that reads and a tool that changes; the table with one row for each gallery; the board at the entrance with the lamp. Below, in "
    "dashed outlines, a suspect stands under each card: a web page under the assistant, the reading tool under the server, a hand under "
    "the table, and an old picture under the board.",
    subtitle="The guide closed the lower gallery, and its lamp is on. Who opened it?", height=540, data_w=True)

W, H, STEP, TOP, SUS = 196, 120, 228, 128, 328
CARDS = [("The assistant", ["takes the guide’s", "wishes"], "blue"), ("The cave’s server", ["one tool reads,", "one tool changes"], "orange"),
         ("The table", ["one row for each", "gallery"], None), ("Board and lamp", ["show what the", "table says"], None)]
SUSPECTS = [("A web page?", ["it calls the", "gallery open"]), ("The reading tool?", ["it did more than", "read"]),
            ("A hand?", ["changed in the", "office"]), ("An old picture?", ["the program", "hangs"])]
row = []
for i, (head, lines, colour) in enumerate(CARDS):
    b = Box(40 + i * STEP, TOP, W, H)
    if colour:
        fig.fill(b, f"{colour}-soft", radius=8)
        fig.outline(b, colour, width=1.5, radius=8)
        fig.text(b.x + 16, b.y + 32, head, "head", color=f"{colour}-ink")
        for j, line in enumerate(lines):
            fig.text(b.x + 16, b.y + 64 + j * 24, line, "label")
    else:
        fig.card(b.x, b.y, W, H, heading=head, lines=lines, style="label")
    row.append(b)
fig.chain(row)
for b, (head, lines) in zip(row, SUSPECTS):
    s = Box(b.x, SUS, W, H)
    fig.outline(s, "ink-muted", width=1.5, dash="lead", radius=8)
    fig.text(s.x + 16, s.y + 32, head, "head")
    for j, line in enumerate(lines):
        fig.text(s.x + 16, s.y + 64 + j * 24, line, "note")
    fig.arrow((s.cx, SUS), (s.cx, TOP + H), dash="proj")
fig.caption("Each suspect stands under the part where it could have acted.")
fig.write()
