"""East-edge switch-matrix list from FABulous's generated full-tile list.

generate_switch_matrix_list only knows four-sided tiles. At the east edge:
- muxes driving east-going wires are dropped (nothing there to drive);
- inputs from west-going wires (nothing there drives them) become the matching
  wire from another direction that the mux does not already have, so mux sizes
  stay powers of two and no input floats;
- the edge tile owns every track of the long west wires, not only the ones a
  middle tile starts. WW4BEG4-7 (which reach the tile two columns west) carry
  the PIO control outputs directly; the rest are grounded, as E_IO does;
- W2BEGb<i>, a pass-through of W2MID<i>, is driven by JW2END<i> instead.
Usage: make_edge_list.py <in.list> <out.list>
"""

import re
import sys
from pathlib import Path

EAST_OUT = re.compile(r"^(E1BEG|E2BEGb?|EE4BEG|E6BEG)\d+$")
FROM_EAST = re.compile(r"^(W1END|W2MID|W2END|WW4END|W6END)(\d+)$")
SUBST = {
    "W1END": ["E1END", "N1END", "S1END"],
    "W2MID": ["E2MID", "N2MID", "S2MID"],
    "W2END": ["E2END", "N2END", "S2END"],
    "WW4END": ["EE4END", "NN4END", "SS4END", "N4END", "S4END"],
    "W6END": ["E6END", "N4END", "S4END", "NN4END", "SS4END", "EE4END"],
}
WIDTH = {"1": 4, "2": 8, "4": 4, "6": 2}


def substitute(base: str, idx: int, used: set[str]) -> str:
    for step in range(8):
        for cand in SUBST[base]:
            width = WIDTH[cand.lstrip("ENSW")[0]]
            name = f"{cand}{(idx + step) % width}"
            if name not in used:
                return name
    raise SystemExit(f"no substitute for {base}{idx}")


out, dropped, swapped = [], 0, 0
for line in Path(sys.argv[1]).read_text().splitlines():
    m = re.match(r"^(\{\d+\})?([^,#]+),(\[)?([^\]]*)\]?$", line)
    if not m:
        out.append(line)
        continue
    size, dst, bracket, srcs = m.groups()
    if EAST_OUT.match(dst):
        dropped += 1
        continue
    s = srcs.split("|")
    for i, x in enumerate(s):
        f = FROM_EAST.match(x)
        if not f:
            continue
        s[i] = (
            f"JW2END{f[2]}"
            if dst.startswith("W2BEGb")
            else substitute(f[1], int(f[2]), set(s))
        )
        swapped += 1
    assert len(set(s)) == len(s), line
    body = "|".join(s)
    out.append(f"{size or ''}{dst},[{body}]" if bracket else f"{dst},{body}")
out.append("# Extra tracks of the long west wires, owned by the edge tile")
for i, src in enumerate(["tx_tready", "rx_tvalid", "rx_tlast", "irq"]):
    out.append(f"WW4BEG{4 + i},{src}")
out += [f"WW4BEG{i},GND0" for i in range(8, 16)]
out += [f"W6BEG{i},GND0" for i in range(2, 12)]
Path(sys.argv[2]).write_text("\n".join(out) + "\n")
print(f"dropped {dropped} east-going outputs, substituted {swapped} inputs")
