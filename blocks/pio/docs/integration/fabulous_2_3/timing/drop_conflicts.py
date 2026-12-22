"""Drop tie-offs that contradict the constant the bitstream really puts there.

bitstream_case.py ties unused muxes to 0, but an unused mux whose default input
carries a constant 1 is a 1. Edits the case file in place from the warnings in a
`fabric_sta.tcl` log and prints how many ties it dropped. Repeat until it prints 0.
Config latches are never dropped: a conflict there is an error.

Usage: drop_conflicts.py <case.tcl> <log>
"""

import re
import sys
from pathlib import Path

case, log = Path(sys.argv[1]), Path(sys.argv[2])
pins = set(
    re.findall(
        r"differs from constraint value of [01] on pin (\S+?)\.?$",
        log.read_text(),
        re.MULTILINE,
    )
)
kept, dropped = [], 0
for line in case.read_text().splitlines():
    m = re.match(r"set_case_analysis [01] \[get_pins (\S+)\]", line)
    if m and m[1] in pins:
        if m[1].endswith("/Q"):
            sys.exit(f"config latch conflicts with the netlist: {m[1]}")
        dropped += 1
        continue
    kept.append(line)
if pins and not dropped:
    sys.exit(f"conflicts not caused by a tie-off: {sorted(pins)[:5]}")
case.write_text("\n".join(kept) + "\n")
print(dropped)
