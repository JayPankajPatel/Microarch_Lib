"""Follow the metal of a chip GDS and check its power nets.

usage: power_net.py <top.gds> <eFPGA.lef> <sram.lef>   (needs the klayout package)

Connectivity comes from the drawn shapes only (Metal1 to Metal4 and their vias). The LEFs only
say where the macros' power pins are. This is the check for the blockages that
prepare_macros.py opens: a LEF that does not match the GDS shows up as an open or a short.
"""

import itertools
import re
import sys
from pathlib import Path

import klayout.db as kdb  # ty: ignore[unresolved-import]

STACK = [
    ("Metal1", 8),
    ("Via1", 19),
    ("Metal2", 10),
    ("Via2", 29),
    ("Metal3", 30),
    ("Via3", 49),
    ("Metal4", 50),
]
RAM = "RM_IHPSG13_1P_256x8"
Net = tuple[str, int]

gds, fabric_lef, ram_lef = map(Path, sys.argv[1:])
layout = kdb.Layout()
layout.read(str(gds))
top = layout.top_cell()
dbu = layout.dbu

extract = kdb.LayoutToNetlist(kdb.RecursiveShapeIterator(layout, top, []))
layers = {n: extract.make_layer(layout.layer(i, 0), n) for n, i in STACK}
for layer in layers.values():
    extract.connect(layer)
for (lower, _), (upper, _) in itertools.pairwise(STACK):
    extract.connect(layers[lower], layers[upper])
extract.extract_netlist()


def net_at(layer: str, point: kdb.Point | kdb.DPoint) -> Net | None:
    net = extract.probe_net(layers[layer], point)
    return None if net is None else (net.circuit().name, net.cluster_id)


chip: dict[str, set[Net | None]] = {"VPWR": set(), "VGND": set()}
for shape in top.shapes(layout.layer(50, 25)).each():
    if shape.is_text() and shape.text_string in chip:
        at = kdb.Point(shape.text.x, shape.text.y)
        chip[shape.text_string].add(net_at("Metal4", at))
assert all(chip.values()), "no VPWR or VGND label"
assert None not in chip["VPWR"] | chip["VGND"], "a label is not on metal"


def pins(lef: Path, pin: str) -> list[kdb.DPoint]:
    """The middle of every Metal4 shape of a macro's pin."""
    name = re.escape(pin)
    body = re.search(rf"PIN {name}\n(.*?)END {name}", lef.read_text(), re.DOTALL)
    assert body, pin
    out, layer = [], ""
    for line in body[1].splitlines():
        if found := re.search(r"LAYER (\S+)", line):
            layer = found[1]
        if layer == "Metal4" and "RECT" in line:
            x0, y0, x1, y1 = map(float, re.findall(r"[\d.]+", line))
            out.append(kdb.DPoint((x0 + x1) / 2, (y0 + y1) / 2))
    return out


bad = 0


def report(what: str, supply: str, nets: list[Net | None]) -> None:
    global bad
    good = sum(n in chip[supply] for n in nets)
    bad += len(nets) - good
    print(f"{what}: {good} of {len(nets)} on {supply}")


rails: dict[str, list[Net | None]] = {"VDD": [], "VSS": []}
for inst in top.each_inst():
    cell = inst.cell
    macro = {"eFPGA": [(fabric_lef, "VPWR", "VPWR"), (fabric_lef, "VGND", "VGND")]}
    if cell.name.startswith(RAM):
        macro[cell.name] = [
            (ram_lef, "VDD!", "VPWR"),
            (ram_lef, "VDDARRAY!", "VPWR"),
            (ram_lef, "VSS!", "VGND"),
        ]
    for lef, pin, supply in macro.get(cell.name, []):
        points = [inst.dcplx_trans * p for p in pins(lef, pin)]
        where = f"{cell.name} at x {inst.dbbox().left:.1f}, {pin}"
        report(where, supply, [net_at("Metal4", p) for p in points])
    if cell.name.startswith("sg13cmos5l"):
        for shape in cell.shapes(layout.layer(8, 25)).each():
            if shape.is_text() and shape.text_string in rails:
                at = kdb.Point(shape.text.x, shape.text.y)
                rails[shape.text_string] += [
                    net_at("Metal1", t * at) for t in inst.cell_inst.each_trans()
                ]
for name, supply in (("VDD", "VPWR"), ("VSS", "VGND")):
    report(f"standard cells, {name}", supply, rails[name])
short = bool(chip["VPWR"] & chip["VGND"])
print("VPWR and VGND shorted" if short else "VPWR and VGND are separate nets")
sys.exit(1 if bad or short else 0)
