#!/usr/bin/env bash
# Build the bridges and check them on the fabric RTL. Run inside the Nix
# shell (../flake.nix). usage: run.sh <FABulous project> <build dir>
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
proj=$(cd "$1" && pwd)
mkdir -p "$2"
build=$(cd "$2" && pwd)
cp "$here"/*.v "$here"/pio_programs.vh "$build"
cd "$build"

# RTL only: hardening leaves netlists under macro/. Skip tiles not in this fabric:
# several carry their own copy of the same BEL.
skip=()
for dir in "$proj"/Tile/*/; do
  t=$(basename "$dir")
  grep -q "^Tile,./Tile/$t/" "$proj/fabric.csv" || skip+=(-not -path "*/$t/*")
done
rm -rf fabric && mkdir fabric
find "$proj/Tile" "$proj/Fabric" -name '*.v' -not -path '*/macro/*' \
  "${skip[@]}" -exec cp {} fabric/ \;
iverilog -g2012 -s bridge_tb -o tb.vvp fabric/* bridge_tb.v 2> >(grep -v sorry >&2)

# The PIO column, and the designs this fabric has room and pads for.
col=$(grep -m1 ',pio_bel,' "$proj/.FABulous/bel.txt" | cut -dY -f1)
pads=$(grep -c ',IO_1_bidirectional_frame_config_pass,' "$proj/.FABulous/bel.txt")
designs=(uart_to_spi spi_to_uart uart_to_i2c i2c_to_uart)
[ "$pads" -ge 8 ] && designs+=(i2c_to_spi spi_to_can three_protocols uart_listener spi_fault)
# Placement seeds, in the order above: best of 8 (spi_to_can and three_protocols: 32) by post-layout timing on the 6-column
# fabric (README). Time the bitstream before using another.
read -ra seeds <<<"${SEEDS:-5 7 3 8 6 13 30 1 20}"

for k in "${!designs[@]}"; do
  d=${designs[k]} seed=${seeds[k]}
  sed -i "s/\"X2Y/\"${col}Y/" "$d.v"
  python3 "$here/gen_top.py" "$proj" "$d" >"top_$d.v"
  sed "s|^USER_DESIGN_VERILOG=.*|USER_DESIGN_VERILOG=pio_unit.v $d.v|; s|^TOP_WRAPPER_VERILOG=.*|TOP_WRAPPER_VERILOG=top_$d.v|; s|^BUILD_DIR=.*|BUILD_DIR=.|; s|^FAB_PROJ_ROOT=.*|FAB_PROJ_ROOT=$proj|" \
    "$proj/Test/Makefile" >Makefile
  # Use the flip-flops' enable and reset inputs: 55 logic cells for CAN instead of 72. The small
  # bridges get bigger. three_protocols uses the resets only: with enables too, it has more
  # different control signals than the 8 tiles can take. spi_fault needs them too:
  # with resets made of lookup tables, its registers stay X on the netlist.
  reset='-ff \$$_SDFF_PP?_ 0' enable='-ff \$$_DFFE_PP_ 0 -ff \$$_SDFFCE_PP?P_ 0'
  prims="-extra-plib $proj/user_design/custom_prims.v" controls=()
  case $d in
    spi_to_can) controls=("CUSTOM_PRIMS=$prims $enable $reset") ;;
    three_protocols | spi_fault) controls=("CUSTOM_PRIMS=$prims $reset") ;;
  esac
  FAB_ROOT=$proj make DESIGN=$d "${controls[@]}" run_yosys >"$d.yosys.log" 2>&1
  FAB_ROOT=$proj nextpnr-generic --uarch fabulous --json "$d.json" -o fasm="$d.fasm" --freq 60 --seed "$seed" --timing-allow-fail \
    --report "$d.report.json" -l "$d.npnr.log" -q
  bit_gen -genBitstream "$d.fasm" "$proj/.FABulous/bitStreamSpec.bin" "$d.bin" >"$d.bitgen.log" 2>&1
  python3 "$proj/Test/makehex.py" "$d.bin" 16384 "$d.hex"
  echo "$d: $(grep -oE 'FABULOUS_LC: *[0-9]+/ *[0-9]+' "$d.npnr.log" | head -1)"
done

# The last four are checked in ../tt_top/cocotb/: test_can.py, test_three.py, test_snapshot.py,
# test_fault.py.
{
vvp tb.vvp +mode=0 +n=200 +bitstream_hex=uart_to_spi.hex
vvp tb.vvp +mode=1 +n=200 +bitstream_hex=spi_to_uart.hex
vvp tb.vvp +mode=2 +bitstream_hex=uart_to_i2c.hex
vvp tb.vvp +mode=2 +stretch=300 +bitstream_hex=uart_to_i2c.hex
vvp tb.vvp +mode=3 +bitstream_hex=i2c_to_uart.hex
vvp tb.vvp +mode=3 +stretch=300 +bitstream_hex=i2c_to_uart.hex
# No target at the address: the NACK flag must rise.
vvp tb.vvp +mode=3 +addr=51 +n=4 +bitstream_hex=i2c_to_uart.hex
if [ "$pads" -ge 8 ]; then
  vvp tb.vvp +mode=4 +bitstream_hex=i2c_to_spi.hex
  vvp tb.vvp +mode=4 +sel=01 +n=25 +stretch=300 +bitstream_hex=i2c_to_spi.hex
  vvp tb.vvp +mode=4 +addr=51 +n=4 +bitstream_hex=i2c_to_spi.hex
fi
} | tee sim.log
[ "$(grep -c ': PASS$' sim.log)" = $((${#designs[@]} == 9 ? 10 : 7)) ] || { echo "FAILED" >&2; exit 1; }
