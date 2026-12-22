#!/usr/bin/env bash
# Harden the Tiny Tapeout top around a hardened fabric. Use the LibreLane that Tiny Tapeout
# pins, not the FABulous shell's: the legalizer in 3.1.0.dev8 fails when the rows start
# far above the core's bottom. nix shell github:librelane/librelane/3.1.0.dev3 -c harden.sh ...
# usage: harden.sh <FABulous project> <tt_top work dir with tt/, template/, pdk/> [librelane args]
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
proj=$(cd "$1" && pwd); work=$(cd "$2" && pwd); shift 2
mkdir -p "$work/run/src"
cp "$here"/{spi_cfg.sv,tt_um_pio_fabric.v,pdn_cfg.tcl} "$work/run/src"
python3 - "$proj/Fabric/macro/final_views" "$work" <<'P'
import json, sys
views, work = sys.argv[1:]
def last_wins(p): return dict(p)
c = json.load(open(f"{work}/template/src/config.json"), object_pairs_hook=last_wins)
c.pop("//", None)
# What tt_tool.py --create-user-config adds
c |= {
    "DESIGN_NAME": "tt_um_pio_fabric",
    "VERILOG_FILES": ["dir::spi_cfg.sv", "dir::tt_um_pio_fabric.v"],
    "DIE_AREA": "0 0 1724.16 710.64",
    "FP_DEF_TEMPLATE": f"{work}/tt/tech/ihp-sg13cmos5l/def/tt_block_8x4_pgvdd.def",
    "VDD_PIN": "VPWR", "GND_PIN": "VGND", "RT_MAX_LAYER": "Metal4",
}
# The LEF blocks all Metal4 in the empty corners above and below W_IO, where the VGND
# strap must pass. Leave its track open there.
lef = open(f"{views}/lef/eFPGA.lef").read()
for y in ("520.170 68.810 546.985", "1.535 68.810 29.190"):
    y0, _, y1 = y.split()
    old = f"        RECT 15.260 {y} ;\n"
    assert lef.count(old) == 1, "Metal4 blockage of the corners has moved"
    lef = lef.replace(old, f"        RECT 15.260 {y0} 16.610 {y1} ;\n        RECT 18.030 {y0} 68.810 {y1} ;\n")
open(f"{work}/run/src/eFPGA.lef", "w").write(lef)
# Ours
c |= {
    "MACROS": {"eFPGA": {
        "gds": [f"{views}/gds/eFPGA.gds"], "lef": ["dir::eFPGA.lef"],
        "vh": [f"{views}/vh/eFPGA.vh"],
        "instances": {"fabric": {"location": [76.8, 22.68], "orientation": "FS"}}}},
    "PDN_MACRO_CONNECTIONS": ["fabric VPWR VGND VPWR VGND"],
    "PDN_CFG": "dir::pdn_cfg.tcl",
    # Keep the cell rows beside the fabric: OpenROAD's placement check rejects a macro with
    # no rows at its height (and FP_OBSTRUCTIONS would delete them). pdn_cfg.tcl removes
    # the rows under the Metal3 bars.
    "FP_MACRO_HORIZONTAL_HALO": 10, "FP_MACRO_VERTICAL_HALO": 24,
    # The fabric has no timing model here, so the load of its pins is not counted.
    "DESIGN_REPAIR_MAX_CAP_PCT": 50, "DESIGN_REPAIR_MAX_SLEW_PCT": 50,
    "GRT_DESIGN_REPAIR_MAX_CAP_PCT": 40, "GRT_DESIGN_REPAIR_MAX_SLEW_PCT": 40,
}
json.dump(c, open(f"{work}/run/src/config_merged.json", "w"), indent=2)
P
cd "$work/run"
librelane --manual-pdk --pdk-root "$work/pdk" --pdk ihp-sg13cmos5l "$@" src/config_merged.json
