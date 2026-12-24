"""Current in the power wires, against IHP's limits for electromigration.

usage: em.py <top.gds> <OUT prefix of ir_chip.tcl>   (needs the klayout package)

Limits: SG13CMOS5L Process Specification Rev. 0.2, section 3.5 (11 years at 105 C). Wide wires
have a limit per um of width; narrow ones a fixed one.
"""

import csv
import sys
from pathlib import Path

import klayout.db as kdb  # ty: ignore[unresolved-import]

LAYERS = {"Metal1": 8, "Metal2": 10, "Metal3": 30, "Metal4": 50}
# mA per um of width above the second number (um); mA in any narrower wire
WIDE = {
    "Metal1": (1.0, 0.36),
    "Metal2": (2.0, 0.3),
    "Metal3": (2.0, 0.3),
    "Metal4": (2.0, 0.3),
}
NARROW = {"Metal1": 0.36, "Metal2": 0.6, "Metal3": 0.6, "Metal4": 0.6}
REACH = 30  # um to either side when measuring a wire's width

layout = kdb.Layout()
layout.read(sys.argv[1])
top = layout.top_cell()
dbu = layout.dbu
flat = kdb.Layout()  # merged metal in small pieces, so that looking up a place is quick
flat.dbu = dbu
pieces = {}
for name, number in LAYERS.items():
    metal = kdb.Region(top.begin_shapes_rec(layout.layer(number, 0)))
    metal.merge()
    pieces[name] = flat.create_cell(name).shapes(flat.layer(number, 0))
    pieces[name].insert(metal.decompose_trapezoids_to_region())


def width(layer: str, x: float, y: float, *, along_x: bool) -> float:
    """Width in um of the wire at (x, y), across its current; 0 if there is no metal."""
    cx, cy, d = round(x / dbu), round(y / dbu), round(REACH / dbu)
    low, high = (cx, cy - d), (cx, cy + d)
    if not along_x:
        low, high = (cx - d, cy), (cx + d, cy)
    line = kdb.Edge(*low, *high)
    here = cy if along_x else cx
    spans = []
    for shape in pieces[layer].each_touching(line.bbox()):
        for cut in (kdb.Edges(line) & kdb.Region(shape.polygon)).each():
            box = cut.bbox()
            ends = (box.bottom, box.top) if along_x else (box.left, box.right)
            spans.append(ends)
    start = end = None
    for a, b in sorted(spans):  # join the pieces that touch
        if end is None or a > end:
            if end is not None and start <= here <= end:
                break
            start, end = a, b
        else:
            end = max(end, b)
    if start is None or not start <= here <= end:
        return 0.0
    return (end - start) * dbu


for net in ("VPWR", "VGND"):
    with Path(f"{sys.argv[2]}_em_{net}.csv").open() as f:
        rows = list(csv.reader(f))[1:]
    wires, vias = [], []
    for l0, x0, y0, l1, x1, y1, amps in rows:
        a, b = (float(x0), float(y0)), (float(x1), float(y1))
        (wires if l0 == l1 else vias).append((abs(float(amps)) * 1e3, l0, l1, a, b))
    for layer, (per_um, wide) in WIDE.items():
        worst = (0.0, 0.0, 0.0, 0.0, 0.0)
        checked = unknown = 0
        for ma, _, _, a, b in (w for w in wires if w[1] == layer and w[0] > 0):
            x, y = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
            w = width(layer, x, y, along_x=abs(a[0] - b[0]) >= abs(a[1] - b[1]))
            checked += 1
            if not w:
                unknown += 1
                continue
            allowed = per_um * w if w > wide else NARROW[layer]
            worst = max(worst, (ma / allowed, ma, w, x, y))
        share, ma, w, x, y = worst
        print(
            f"{net} {layer}: {share:.0%} of the limit ({ma:.2f} mA in {w:.2f} um"
            f" at {x:.0f},{y:.0f}); {checked} segments, {unknown} without a width"
        )
    ma, l0, l1, a, _ = max(vias)
    print(f"{net} vias: {ma:.2f} mA, {l0}-{l1} at {a[0]:.0f},{a[1]:.0f}")
