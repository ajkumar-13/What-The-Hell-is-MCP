"""Case "the bells at ten past three", figure 1 (hero): every known way to the bells, and the four first suspects.

Writes diagrams/01-from-the-callers-to-the-bells.svg. The case is invented, so the figure measures nothing. The callers are blue
(the client side) and the tower server is terracotta (the server side), as in the figures of the posts. The suspects are dashed
ink cards beside the place where each could stand.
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
    "01-from-the-callers-to-the-bells", "Every known way to the bells",
    "Two callers on the left, the guest desk and the town's assistant, send requests to a gateway, which has a logbook and a night "
    "lock. The gateway passes them to the tower server. The tower server gives orders to the drive, a set of motors, and the drive "
    "rings the 23 bells. A laptop is connected to the tower server by a cable. A keyboard rings the bells by hand. In dashed "
    "outlines stand four suspects: the wrong server below the assistant, the harmless request below the gateway, a memory below "
    "the tower server, and a hand in the tower beside the keyboard.",
    subtitle="At ten past three at night they played a dance. Which way did it come?", height=540, data_w=True)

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


desk = card(0, TOP, "Guest desk", "orders on time", "blue")
assistant = card(0, MID, "Assistant", "asks before it rings", "blue")
gate = card(1, MID, "Gateway", "logbook, night lock")
server = card(2, MID, "Tower server", "two tools", "orange")
drive = card(3, MID, "The drive", "motors, no memory")
bells = card(4, MID, "The bells", "23 of them")
laptop = card(2, TOP, "Laptop", "for repairs", "blue")
keys = card(4, TOP, "Keyboard", "played by hand")
fig.chain([assistant, gate, server, drive, bells])
fig.arrow((desk.right, desk.cy), (gate.cx, MID), via=[(gate.cx, desk.cy)])
fig.arrow((laptop.cx, TOP + H), (laptop.cx, MID))
fig.arrow((keys.cx, TOP + H), (keys.cx, MID))
for col, head, line in ((0, "Wrong server?", "one name, two tools"), (1, "The request?", "more than it says"),
                        (2, "A memory?", "an order from Friday")):
    b = suspect(col, SUS, head, line)
    fig.arrow((b.cx, SUS), (b.cx, MID + H), dash="proj")
hand = suspect(3, TOP, "A hand?", "in the dark tower")
fig.arrow((hand.right, hand.cy), (keys.x, hand.cy), dash="proj")
fig.caption("Each dashed card is a suspect, beside the place where it could have acted.")
fig.write()
