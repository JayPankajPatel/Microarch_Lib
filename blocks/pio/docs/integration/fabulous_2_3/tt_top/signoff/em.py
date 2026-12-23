"""Current per um of width in the power wires, against the DC limits in the PDK's tech LEF.

usage: em.py <top.gds> <OUT prefix of ir_chip.tcl>   (needs the klayout package)
"""

import csv
import sys
from pathlib import Path

import klayout.db as kdb  # ty: ignore[unresolved-import]

LAYERS = {"Metal1": 8, "Metal2": 10, "Metal3": 30, "Metal4": 50}
LIMIT = {"Metal1": 1.0, "Metal2": 2.0, "Metal3": 2.0, "Metal4": 2.0}  # mA/um
REACH = 30  # um to either side when measuring a wire's width

layout = kdb.Layout()
layout.read(sys.argv[1])
top = layout.top_cell()
dbu = layout.dbu
metal = {}
for name, number in LAYERS.items():
    metal[name] = kdb.Region(top.begin_shapes_rec(layout.layer(number, 0)))
    metal[name].merge()


def width(layer: str, x: float, y: float, *, along_x: bool) -> float:
    """Width in um of the wire at (x, y), across its current; 0 if there is no metal."""
    cx, cy, d = int(x / dbu), int(y / dbu), int(REACH / dbu)
    line = (
        kdb.Edge(cx, cy - d, cx, cy + d)
        if along_x
        else kdb.Edge(cx - d, cy, cx + d, cy)
    )
    here = kdb.Point(cx, cy)
    cuts = [e for e in (kdb.Edges(line) & metal[layer]).each() if e.contains(here)]
    return max((e.length() * dbu for e in cuts), default=0.0)


for net in ("VPWR", "VGND"):
    with Path(f"{sys.argv[2]}_em_{net}.csv").open() as f:
        rows = list(csv.reader(f))[1:]
    wires, vias = [], []
    for l0, x0, y0, l1, x1, y1, amps in rows:
        a, b = (float(x0), float(y0)), (float(x1), float(y1))
        (wires if l0 == l1 else vias).append((abs(float(amps)) * 1e3, l0, l1, a, b))
    for layer, limit in LIMIT.items():
        worst = (0.0, 0.0, 0.0, 0.0, 0.0)
        for ma, _, _, a, b in sorted(w for w in wires if w[1] == layer)[-4000:]:
            x, y = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
            w = width(layer, x, y, along_x=abs(a[0] - b[0]) >= abs(a[1] - b[1]))
            if w:
                worst = max(worst, (ma / w, ma, w, x, y))
        density, ma, w, x, y = worst
        print(
            f"{net} {layer}: {density:.3f} mA/um, {density / limit:.0%} of the limit"
            f" ({ma:.2f} mA in {w:.2f} um at {x:.0f},{y:.0f})"
        )
    ma, l0, l1, a, _ = max(vias)
    print(f"{net} vias: {ma:.2f} mA, {l0}-{l1} at {a[0]:.0f},{a[1]:.0f}")
