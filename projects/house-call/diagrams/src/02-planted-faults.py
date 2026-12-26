"""Project house-call, figure 2: how many of the planted faults a quick check and house-call notice, area by area.

Writes diagrams/02-planted-faults.svg. The results are read from docs/EVALUATION.json.
"""
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve()
from palette import Box, Figure  # noqa: E402

ROWS = [r for r in json.loads((HERE.parents[2] / "docs" / "EVALUATION.json").read_text(encoding="utf-8"))["faulty"] if r["area"] != "healthy"]
AREAS = {"start": "the start", "wire": "the wire", "lists": "the lists", "texts": "the texts", "results": "a result", "HTTP": "HTTP"}
assert len(ROWS) == 36 and {r["area"] for r in ROWS} == set(AREAS)
quick, ours = sum(bool(r["quick check"]) for r in ROWS), sum(r["right"] for r in ROWS)
count = {a: [sum(r["area"] == a for r in ROWS), sum(r["area"] == a and bool(r["quick check"]) for r in ROWS),
             sum(r["area"] == a and r["right"] for r in ROWS)] for a in AREAS}
said = ". ".join(f"{name}: {count[a][0]} faults, {count[a][1]} noticed by the quick check, {count[a][2]} by house-call" for a, name in AREAS.items())
fig = Figure(
    "02-planted-faults", f"The quick check notices {quick} of 36 faults, house-call {ours}",
    f"Six rows, one for each area, with a square for each planted fault. A filled square is a fault that was noticed. {said}.",
    subtitle="One square for each planted fault. A filled one was noticed.", data_w=True)
fig.text(200, 124, "quick check: connect and list", "note")
fig.text(576, 124, "house-call", "note")
for i, (area, name) in enumerate(AREAS.items()):
    y = 144 + 48 * i
    total, a, b = count[area]
    fig.text(40, y + 20, name, "label")
    for x, filled, colour in ((200, a, "orange"), (576, b, "blue")):
        for k in range(total):
            fig.card(x + 40 * k, y, 32, 32, radius=4, color=colour if k < filled else None)
        fig.text(x + 40 * total + 8, y + 20, f"{filled} of {total}", "note")
fig.caption("The quick check never calls a tool and reads no configuration file, so some of these it cannot see.")
fig.write()
