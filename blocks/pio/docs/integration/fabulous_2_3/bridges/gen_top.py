"""Top wrapper for a bridge: general pads and clock, read from the fabric itself.

Pad i is eFPGA_top's I_top[i]/O_top[i]. A tile names its pads A_, B_ in the
order of its pad BELs, which are not BELs A and B when a PIO comes first.

A PIO that the design does not use still gets the design's reset, pad 0 (ADR 0047): its registers have no
start value, so it could drive its pins. The design names its PIOs as LOC("X5Y1.A") in <design>.v, in the
current directory. --leave-idle-pios leaves the others alone.

Usage: gen_top.py <FABulous project> <design> [--leave-idle-pios] > top_<design>.v
"""

import re
import sys
from pathlib import Path

PAD = "IO_1_bidirectional_frame_config_pass"
proj, design = Path(sys.argv[1]), sys.argv[2]
bels: dict[str, list[str]] = {}
pios: list[str] = []
for row in (proj / ".FABulous/bel.txt").read_text().splitlines():
    f = row.split(",")
    if len(f) > 4 and f[4] == PAD:
        bels.setdefault(f[0], []).append(f[3])
    if len(f) > 4 and f[4] == "pio_bel":
        pios.append(f"{f[0]}.{f[3]}")
top = (proj / "Fabric/eFPGA_top.v").read_text()
pads = re.findall(r"\.Tile_(X\d+Y\d+)_([A-Z])_I_top\(I_top\[(\d+)\]\)", top)

print("module top_wrapper;\n  wire clk;\n  wire [7:0] i, o, oeb;")
print("  (* keep *) Global_Clock clk_i (.CLK(clk));")
for loc, prefix, n in pads:
    bel = f"{loc}.{bels[loc][ord(prefix) - ord('A')]}"
    print(
        f'  (* keep, BEL="{bel}" *) {PAD} p{n} (.I(o[{n}]), .T(oeb[{n}]), .O(i[{n}]), .Q());'
    )
print(f"  {design} user_design_i (.clk(clk), .io_in(i), .io_out(o), .io_oeb(oeb));")
if "--leave-idle-pios" not in sys.argv[3:]:
    source = re.sub(r"//.*|/\*[\s\S]*?\*/", "", Path(f"{design}.v").read_text())
    used = set(re.findall(r'LOC\("(\w+\.\w)"\)', source))
    for bel in sorted(set(pios) - used):
        print(
            f'  pio_unit #(.LOC("{bel}")) idle_{bel[:-2]} (.clk(clk), .rst_n(i[0]), .en(1\'b0),'
            " .tx_tdata(), .tx_tvalid(), .tx_tready(), .rx_tdata(), .rx_tvalid(), .rx_tlast(), .rx_tready());"
        )
print("endmodule")
