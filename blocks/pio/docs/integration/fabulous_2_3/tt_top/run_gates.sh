#!/usr/bin/env bash
# Repeat run_sim.sh on post-layout netlists: the chip top and every hardened tile, zero
# delay, with all flip-flops starting at 0 and then at 1 (see ../bridges/run_gates.sh).
# usage: run_gates.sh <build dir of bridges/run.sh> <chip netlist .nl.v> <FABulous project> <stdcell verilog dir>
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
top=$(realpath "$2"); proj=$(cd "$3" && pwd); cells=$(cd "$4" && pwd)
cd "$1"; mkdir -p gates_tt
netlists=("$top" "$proj/Fabric/macro/final_views/nl/eFPGA.nl.v")
while read -r t; do netlists+=("$proj/Tile/$t/macro/final_views/nl/$t.nl.v"); done \
  < <(sed -n 's|^Tile,./Tile/\([^/]*\)/.*|\1|p' "$proj/fabric.csv")
for init in 0 1; do
  awk -v init="1'b$init" -v zero="1'b0" '
    /^primitive/ { value = ($2 ~ /dff/) ? init : zero; state = 0 }
    /^[ \t]*reg q;/ { state = 1 }
    /^[ \t]*table/ && state { print "    initial q = " value ";" }
    { print }' "$cells/sg13cmos5l_udp.v" >"gates_tt/udp_$init.v"
  iverilog -g2012 -gno-specify -DTT_TOP -s bridge_tb -o "gates_tt/tb_$init.vvp" "gates_tt/udp_$init.v" \
    "$cells/sg13cmos5l_stdcell.v" "${netlists[@]}" "$here/as_efpga_top.v" "$here/../bridges/bridge_tb.v" \
    2> >(grep -v sorry >&2)
  {
    vvp "gates_tt/tb_$init.vvp" +mode=0 +n=60 +bitstream_hex=uart_to_spi.hex
    vvp "gates_tt/tb_$init.vvp" +mode=1 +n=60 +bitstream_hex=spi_to_uart.hex
    vvp "gates_tt/tb_$init.vvp" +mode=2 +n=8 +stretch=300 +bitstream_hex=uart_to_i2c.hex
    vvp "gates_tt/tb_$init.vvp" +mode=3 +n=8 +stretch=300 +bitstream_hex=i2c_to_uart.hex
    vvp "gates_tt/tb_$init.vvp" +mode=3 +n=4 +addr=51 +bitstream_hex=i2c_to_uart.hex
    vvp "gates_tt/tb_$init.vvp" +mode=4 +n=8 +stretch=300 +bitstream_hex=i2c_to_spi.hex
    vvp "gates_tt/tb_$init.vvp" +mode=4 +n=4 +addr=51 +bitstream_hex=i2c_to_spi.hex
    vvp "gates_tt/tb_$init.vvp" +mode=0 +n=60 +autoreset +bitstream_hex=uart_to_spi.hex
  } | tee "gates_tt/sim_$init.log"
done
[ "$(cat gates_tt/sim_?.log | grep -c ': PASS$')" = 16 ] || { echo "FAILED" >&2; exit 1; }
