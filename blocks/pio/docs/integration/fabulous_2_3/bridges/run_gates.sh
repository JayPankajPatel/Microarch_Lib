#!/usr/bin/env bash
# Rerun the bridge checks on the hardened tiles' post-layout netlists (zero
# delay), with the bitstreams run.sh built. Run inside the Nix shell.
# usage: run_gates.sh <FABulous project> <build dir of run.sh> <stdcell verilog dir>
#
# The cells' flip-flops have no power-up value, and unknowns stick in user logic
# without a reset. So start every flip-flop at 0, then repeat with all at 1:
# passing both means the result does not depend on the power-up state. Config
# latches start at 0; the bitstream overwrites all of them.
set -euo pipefail
proj=$(cd "$1" && pwd)
cells=$(cd "$3" && pwd)
cd "$2"
mapfile -t tiles < <(sed -n 's|^Tile,./Tile/\([^/]*\)/.*|\1|p' "$proj/fabric.csv")
netlists=("$proj/Fabric/macro/final_views/nl/eFPGA.nl.v")
for t in "${tiles[@]}"; do netlists+=("$proj/Tile/$t/macro/final_views/nl/$t.nl.v"); done
# The configuration logic around the fabric is not hardened yet: RTL.
mapfile -t rtl < <(find "$proj/Fabric" -maxdepth 1 -name '*.v' -not -name eFPGA.v)

rm -rf gates && mkdir gates
for init in 0 1; do
  awk -v init="1'b$init" -v zero="1'b0" '
    /^primitive/ { value = ($2 ~ /dff/) ? init : zero; state = 0 }
    /^[ \t]*reg q;/ { state = 1 }
    /^[ \t]*table/ && state { print "    initial q = " value ";" }
    { print }' \
    "$cells/sg13cmos5l_udp.v" >"gates/udp_$init.v"
  iverilog -g2012 -gno-specify -s bridge_tb -o "gates/tb_$init.vvp" "gates/udp_$init.v" \
    "$cells/sg13cmos5l_stdcell.v" "${rtl[@]}" "${netlists[@]}" bridge_tb.v 2> >(grep -v sorry >&2)
  {
    echo "flip-flops start at $init"
    vvp "gates/tb_$init.vvp" +mode=0 +n=60 +bitstream_hex=uart_to_spi.hex
    vvp "gates/tb_$init.vvp" +mode=1 +n=60 +bitstream_hex=spi_to_uart.hex
    vvp "gates/tb_$init.vvp" +mode=2 +n=8 +stretch=300 +bitstream_hex=uart_to_i2c.hex
    vvp "gates/tb_$init.vvp" +mode=3 +n=8 +stretch=300 +bitstream_hex=i2c_to_uart.hex
    vvp "gates/tb_$init.vvp" +mode=3 +n=4 +addr=51 +bitstream_hex=i2c_to_uart.hex
    if [ -f i2c_to_spi.hex ]; then
      vvp "gates/tb_$init.vvp" +mode=4 +n=8 +stretch=300 +bitstream_hex=i2c_to_spi.hex
      vvp "gates/tb_$init.vvp" +mode=4 +n=4 +addr=51 +bitstream_hex=i2c_to_spi.hex
    fi
  } | tee "gates/sim_$init.log"
done
[ "$(cat gates/sim_?.log | grep -c ': PASS$')" = "$([ -f i2c_to_spi.hex ] && echo 14 || echo 10)" ] || { echo "FAILED" >&2; exit 1; }
