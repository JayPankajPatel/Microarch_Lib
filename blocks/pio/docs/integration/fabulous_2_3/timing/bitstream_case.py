"""OpenSTA case analysis fixing every config latch of a stitched fabric to a bitstream.

Timing the hardened fabric this way gives a user design's real speed. nextpnr's
own figure takes block port delays from synthesis, not from the layout.

Usage: bitstream_case.py <project> <design.fasm> <tile>=<tile.nl.v> ...
"""

import pickle
import re
import sys
from pathlib import Path

from config_latches import config_latches
from fasm import (  # ty: ignore[unresolved-import]  # in the FABulous Nix shell
    fasm_tuple_to_string,
    parse_fasm_filename,
    parse_fasm_string,
)

project, fasm_file = Path(sys.argv[1]), sys.argv[2]
with (project / ".FABulous/bitStreamSpec.bin").open("rb") as spec_file:
    spec = pickle.load(spec_file)  # written by our own FABulous run

# The spec numbers a tile's bits as frame * 32 + bit.
latches: dict[str, dict[int, str]] = {}
# Named routing wires: (wire, driving cell, pin). Of the tile's output ports only the
# one-tile families are listed: for longer wires the port bit is not the wire number.
ONE_TILE_WIRE = r"[NESW][12]BEGb?\[\d+\]$"
wires: dict[str, list[tuple[str, str, str]]] = {}
flops: dict[str, list[tuple[str, str]]] = {}  # tile -> (cell, output net)
for arg in sys.argv[3:]:
    tile, netlist = arg.split("=")
    text = Path(netlist).read_text()
    flops[tile] = re.findall(
        r"sg13cmos5l_s?df\w+\s+(\S+)\s*\([^;]*?\.Q\(([^)]*)\)", text
    )
    for cell, body in re.findall(r"sg13cmos5l_\w+\s+(\S+)\s*\(([^;]*)\);", text):
        for pin, net in re.findall(r"\.(X|Y|Q)\(\s*([^)]*?)\s*\)", body):
            wire = net.split("switch_matrix.")[-1]
            if "switch_matrix." in net or re.match(ONE_TILE_WIRE, net) or net == "Co":
                wires.setdefault(tile, []).append((re.sub(r"\W", "", wire), cell, pin))
    latches[tile] = config_latches(text)

bits: dict[str, dict[int, int]] = {}
used: set[tuple[str, str]] = set()  # (location, BEL letter)
routed: set[tuple[str, str]] = set()  # (location, wire)
features = fasm_tuple_to_string(parse_fasm_filename(fasm_file), True)
for line in parse_fasm_string(features):
    if not line.set_feature:
        continue
    loc, *rest = line.set_feature.feature.split(".")
    name = ".".join(rest[:2])
    if line.set_feature.start is not None:
        name += f"[{line.set_feature.start}]"
    if "CLK" in name:
        continue
    routed |= {(loc, rest[0]), (loc, rest[1])}
    if rest[1] in ("FF", "PROG"):
        used.add((loc, rest[0]))
    for i, v in spec["TileSpecs"][loc][name].items():
        bits.setdefault(loc, {})[int(i)] = int(v)

# A wire with one possible source is the same net under another name (E2BEG3 copies
# JE2BEG3), so it shares a driver. Resolve every wire to the start of its chain.
sources: dict[tuple[str, str], list[str]] = {}
for row in (project / ".FABulous/pips.txt").read_text().splitlines():
    if row.strip() and not row.startswith("#"):
        loc, src, to_loc, dst = row.split(",")[:4]
        if loc == to_loc:
            sources.setdefault((loc, dst), []).append(src)


def net_root(loc: str, wire: str) -> str:
    while len(sources.get((loc, wire), [])) == 1:
        wire = sources[loc, wire][0]
    return wire


used_nets = {(loc, net_root(loc, w)) for loc, w in routed}

for loc, tile in sorted(spec["TileMap"].items()):
    for i, latch in sorted(latches.get(tile, {}).items()):
        value = bits.get(loc, {}).get(i, 0)
        print(f"set_case_analysis {value} [get_pins Tile_{loc}_{tile}/{latch}/Q]")
    # Unused muxes sit at their default input. Tie their outputs off, or STA reports
    # paths into cell inputs the design ignores. Wires we cannot name stay (pessimistic).
    for wire, cell, pin in wires.get(tile, []):
        if (loc, net_root(loc, wire)) not in used_nets and not (
            wire == "Co" and tile != "LUT4AB"
        ):
            print(f"set_case_analysis 0 [get_pins Tile_{loc}_{tile}/{cell}/{pin}]")

# Registers the design uses: a PIO's, and logic cells with the flip-flop on.
# Others see default routing and would report paths that do not matter.
cells = []
for loc, tile in spec["TileMap"].items():
    for cell, net in flops.get(tile, []):
        lut = re.search(r"Inst_L([A-H])_LUT4c", net)
        if (loc, lut[1] if lut else "A") in used:
            cells.append(f"Tile_{loc}_{tile}/{cell}")
print("set used_regs [get_cells {" + " ".join(cells) + "}]")
