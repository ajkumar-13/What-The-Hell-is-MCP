"""Project house-call, hero: a server in the place that a host gives it, and what is read between the two.

Writes diagrams/01-visit.svg.
"""
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve()
from palette import Box, Figure  # noqa: E402

SRC = HERE.parents[2] / "src" / "house_call"
assert "TemporaryDirectory" in (SRC / "visit.py").read_text(encoding="utf-8")
assert "get_default_environment()" in (SRC / "proc.py").read_text(encoding="utf-8")

fig = Figure(
    "01-visit", "The same server, in two places",
    "Two boxes on the left stand for two places where one server can run. Your terminal gives it your folder and all your "
    "variables. A host gives it an empty folder and a few variables. An arrow leads from each place to the server. From the server, "
    "an arrow leads to a tape that keeps every line and every answer, and from the tape to a list of findings in three levels: "
    "BROKEN, CONFUSING and NOTE.",
    subtitle="One command, and two places that give it different things.", data_w=True)
mine, host = Box(40, 136, 216, 104), Box(40, 320, 216, 104)
server, tape, found = Box(344, 228, 160, 104), Box(568, 228, 160, 104), Box(792, 212, 128, 136)
fig.card(mine.x, mine.y, mine.w, mine.h, heading="your terminal", lines=["your folder,", "all your variables"], style="label")
fig.card(host.x, host.y, host.w, host.h, heading="a host", lines=["an empty folder,", "a few variables"], style="label", color="blue")
fig.card(server.x, server.y, server.w, server.h, heading="the server", lines=["the same command", "in both places"], style="label")
fig.card(tape.x, tape.y, tape.w, tape.h, heading="the tape", lines=["every line,", "every answer"], style="label", color="orange")
fig.card(found.x, found.y, found.w, found.h, heading="findings", lines=["BROKEN", "CONFUSING", "NOTE"], style="label", color="purple")
fig.arrow((mine.right, mine.cy), (server.cx, server.y), via=((server.cx, mine.cy),))
fig.arrow((host.right, host.cy), (server.cx, server.bottom), via=((server.cx, host.cy),))
fig.arrow((server.right, server.cy), (tape.x, tape.cy))
fig.arrow((tape.right, tape.cy), (found.x, found.cy))
fig.caption("A server that works only on the upper way is the one that runs in your terminal and is missing in the host.")
fig.write()
