"""Switch-matrix list of PIO_IO: PIO_SEQ3E plus the two general I/O pads of E_IO.

Input: the list from make_edge_list.py. The pads cost 8 config bits (four 4:1
input muxes); their outputs replace duplicates of `irq` and take tracks of the
long west wires that PIO_SEQ3E tied to ground. Track i of WW4BEG ends i // 4 + 1
tiles to the west, of W6BEG i // 2 + 1, so every logic column can be reached.

Usage: add_pads.py <in.list> <out.list>
"""

import re
import sys
from pathlib import Path

# Jump wires of groups EF and GH, which no PIO input uses.
INPUTS = {"A_I": ("EF", 0), "A_T": ("EF", 1), "B_I": ("GH", 0), "B_T": ("GH", 1)}
TRACKS = {
    **{f"W6BEG{i}": ("A_O", "B_O")[i % 2] for i in range(2, 10)},
    "W6BEG10": "A_Q",
    "W6BEG11": "B_Q",
    **{
        f"WW4BEG{base + i}": src
        for base in (8, 12)
        for i, src in enumerate(["tx_tready", "rx_tvalid", "rx_tlast", "rx_tdata0"])
    },
}
IRQ_SLOT = {"JN2BEG": "A_O", "JS2BEG": "B_O", "W6BEG0": "A_O", "W6BEG1": "B_O"}

out = []
for line in Path(sys.argv[1]).read_text().splitlines():
    dst = re.sub(r"^\{\d+\}", "", line.split(",")[0])
    if dst in TRACKS:
        assert line == f"{dst},GND0", line
        line = f"{dst},{TRACKS[dst]}"
    for prefix, pad in IRQ_SLOT.items():
        if dst == prefix or (prefix.endswith("BEG") and dst.startswith(prefix)):
            line = re.sub(r"\birq\b", pad, line)
    out.append(line)
out.append("# General I/O pads (E_IO's BELs)")
for port, (group, i) in INPUTS.items():
    srcs = [f"J2MID_{group}a_END{i}", f"J2MID_{group}b_END{i}"]
    srcs += [f"J2END_{group}_END{i}", f"J_l_{group}_END{i}"]
    out.append(f"{{4}}{port},[{'|'.join(srcs)}]")
Path(sys.argv[2]).write_text("\n".join(out) + "\n")
