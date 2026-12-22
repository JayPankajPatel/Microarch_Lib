"""Rewrite FABulous timing_model pips.txt from ns to whole picoseconds.

nextpnr (the build in FABulous 2.3.1's Nix shell) truncates the delay column to
an integer. Pair with pipDelayScale=0.001 in .FABulous/placement_estimate.txt.

Usage: pips_to_ps.py <pips.txt> > <out>
"""

import sys
from pathlib import Path

for line in Path(sys.argv[1]).read_text().splitlines():
    if line.strip() and not line.startswith("#"):
        f = line.split(",")
        f[4] = str(max(1, round(float(f[4]) * 1000)))
        print(",".join(f))
    else:
        print(line)
