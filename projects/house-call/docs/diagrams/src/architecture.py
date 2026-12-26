"""Project house-call, architecture: which module does what. Writes docs/diagrams/architecture.svg."""
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[3] / "diagrams" / "src"))
from palette import Box, Figure  # noqa: E402

fig = Figure(
    "architecture", "One visit, and one module for each side of it",
    "The module cli takes the command, gets the server from the module config, and starts the module visit. The module visit connects "
    "through the module wire, which holds the tape. The module wire starts a program through the module proc, or connects to an address. "
    "What the tape holds goes to the module checks, which has the 24 rules. The module card writes what was seen and compares it "
    "with an older card.",
    subtitle="Only proc starts programs, and checks needs no server at all.", data_w=True)
rows = {
    "config": (40, 104, ["command, address,", "a host's file"], None), "cli": (40, 248, ["commands, output"], None),
    "card": (40, 392, ["write, compare"], None), "visit": (288, 248, ["connect, list,", "call, compare"], "blue"),
    "checks": (288, 392, ["24 rules"], "purple"), "wire": (536, 248, ["two transports,", "one tape"], "orange"),
    "proc": (536, 104, ["start, and end", "completely"], None),
}
box = {}
for name, (x, y, lines, color) in rows.items():
    box[name] = b = Box(x, y, 176, 80 if y == 392 else 104)
    fig.card(b.x, b.y, b.w, b.h, heading=name, lines=lines, style="note", color=color)
server, web = Box(784, 104, 136, 104), Box(784, 248, 136, 104)
fig.card(server.x, server.y, server.w, server.h, heading="a program", lines=["over stdio"], style="note")
fig.card(web.x, web.y, web.w, web.h, heading="an address", lines=["over HTTP"], style="note")
fig.arrow((box["cli"].cx, box["cli"].y), (box["config"].cx, box["config"].bottom))
fig.arrow((box["cli"].cx, box["cli"].bottom), (box["card"].cx, box["card"].y))
fig.arrow((box["cli"].right, box["cli"].cy), (box["visit"].x, box["visit"].cy))
fig.arrow((box["visit"].cx, box["visit"].bottom), (box["checks"].cx, box["checks"].y))
fig.arrow((box["visit"].right, box["visit"].cy), (box["wire"].x, box["wire"].cy))
fig.arrow((box["wire"].cx, box["wire"].y), (box["proc"].cx, box["proc"].bottom))
fig.arrow((box["proc"].right, box["proc"].cy), (server.x, server.cy))
fig.arrow((box["wire"].right, box["wire"].cy), (web.x, web.cy))
fig.caption("The checks are functions of the tape, so each rule can be tried with a few lines of JSON.")
fig.write()
