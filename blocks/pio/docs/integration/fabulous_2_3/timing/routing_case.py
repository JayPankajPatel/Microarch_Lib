"""OpenSTA case analysis fixing a hardened PIO tile's routing muxes.

Without it, STA reports paths that leave the PIO, cross the switch matrix and
come back in. The PIO's own 220 config bits stay free, so the result holds for
any program, divider and pin map.

Usage: routing_case.py <ConfigMem.v> <tile.nl.v> <ConfigBits as binary, MSB first>
"""

import re
import sys
from pathlib import Path

from config_latches import config_latches

PIO_BITS = 220

mem, netlist = (Path(p).read_text() for p in sys.argv[1:3])
bits = sys.argv[3][::-1]
index = {
    int(f) * 32 + int(b): int(i)
    for f, b, i in re.findall(
        r"config_latch Inst_[Ff]rame(\d+)_bit(\d+) \(.*?\.Q\(ConfigBits\[(\d+)\]\)",
        mem,
        re.DOTALL,
    )
}
latches = {index[k]: name for k, name in config_latches(netlist).items()}
for i, name in sorted(latches.items()):
    if i >= PIO_BITS:
        print(f"set_case_analysis {bits[i]} [get_pins {name}/Q]")
