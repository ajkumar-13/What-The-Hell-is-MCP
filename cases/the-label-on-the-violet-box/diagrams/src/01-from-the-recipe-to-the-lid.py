"""Case "the label on the violet box", figure 1 (hero): the way of a label, and the five first suspects.

Writes diagrams/01-from-the-recipe-to-the-lid.svg. The case is invented, so the figure measures nothing. The assistant is blue
(the client side) and the two servers are terracotta (the server side), as in the figures of the posts. The suspects are dashed
ink cards beside the step where the label could have gone wrong.
"""
import sys
from pathlib import Path

sys.dont_write_bytecode = True
KIT = next(p / "series-standard" / "tools" for p in Path(__file__).resolve().parents
           if (p / "series-standard" / "tools" / "figkit.py").exists())
sys.path.insert(0, str(KIT))
import figkit  # noqa: E402
from figkit import Box, Figure  # noqa: E402

# The series' tokens.css has its own names (primary, accent), and the kit wants hues. So the kit's names are added
# here with the values of the series: blue is the client side, orange is the server side.
LIGHT = {"rule": "#8E8E88", "arrow": "#6E6E68", "neutral-soft": "#F2F2EE",
         "blue": "#4D6CA2", "blue-ink": "#3A5484", "blue-soft": "#E6ECF6", "blue-line": "#A9BBDA",
         "orange": "#D98E5F", "orange-ink": "#8F4F24", "orange-soft": "#FAEBE0", "orange-line": "#E8BD9F"}
DARK = {"rule": "#6E6E68", "arrow": "#9A9A92", "neutral-soft": "#1C1F24",
        "blue": "#8BA8E0", "blue-ink": "#B3C6EC", "blue-soft": "#1E2738", "blue-line": "#465C88",
        "orange": "#E8B088", "orange-ink": "#F0C6A8", "orange-soft": "#33241A", "orange-line": "#80583C"}


def series_with_hues(start, load=figkit.load_series):
    figkit.REQUIRED = ()
    s = load(start)
    s.light += [(k, v) for k, v in LIGHT.items() if k not in dict(s.light)]
    s.dark += [(k, v) for k, v in DARK.items() if k not in dict(s.dark)]
    return s


figkit.load_series = series_with_hues

fig = Figure(
    "01-from-the-recipe-to-the-lid", "The way of a label, from the recipe to the lid",
    "Five cards in a row, joined by arrows: the kitchen's server, which has the recipes; the assistant at the packing desk; the "
    "label server; the printer; the violet box. A person stands above the assistant, and an arrow in each direction joins the two. "
    "In dashed outlines stand five suspects: the yes, to the left of the person; an old recipe below the assistant; a lost line "
    "below the label server; a failed print below the printer; a wrong tray below the box.",
    subtitle="The lid says \u201cwithout nuts\u201d, and there is a hazelnut in the box.", height=540, data_w=True)

W, STEP, X0 = 160, 184, 32
TOP, MID, SUS = 112, 240, 384
H = 88


def x(i):
    return X0 + i * STEP


def card(col, y, head, line, color=None):
    fig.card(x(col), y, W, H, heading=head, lines=[line], style="note", color=color)
    return Box(x(col), y, W, H)


def suspect(col, y, head, line):
    b = Box(x(col), y, W, H)
    fig.outline(b, "ink-muted", width=1.5, dash="lead", radius=8)
    fig.text(b.x + 16, b.y + 32, head, "head")
    fig.text(b.x + 16, b.y + 64, line, "note")
    return b


row = [card(0, MID, "Kitchen server", "has the recipes", "orange"),
       card(1, MID, "Assistant", "at the packing desk", "blue"),
       card(2, MID, "Label server", "asks, then prints", "orange"),
       card(3, MID, "Printer", "60 labels"),
       card(4, MID, "Violet box", "twelve pieces")]
fig.chain(row)
person = card(1, TOP, "A person", "confirms the line")
fig.arrow((person.cx - 24, TOP + H), (person.cx - 24, MID))
fig.arrow((person.cx + 24, MID), (person.cx + 24, TOP + H))
yes = suspect(0, TOP, "The yes?", "to a wrong line")
fig.arrow((yes.right, yes.cy), (person.x, yes.cy), dash="proj")
for col, head, line in ((1, "An old recipe?", "a copy kept too long"), (2, "A lost line?", "on the way over"),
                        (3, "A failed print?", "old labels used"), (4, "A wrong tray?", "mixed up by hand")):
    b = suspect(col, SUS, head, line)
    fig.arrow((b.cx, SUS), (b.cx, MID + H), dash="proj")
fig.caption("Each dashed card is a suspect, beside the step where it could have acted.")
fig.write()
