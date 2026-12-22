#!/usr/bin/env bash
# Build the four bridges and check them on the fabric RTL. Run inside the Nix
# shell (../flake.nix). usage: run.sh <FABulous project> <build dir>
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
proj=$(cd "$1" && pwd)
mkdir -p "$2"
build=$(cd "$2" && pwd)
cp "$here"/*.v "$here"/pio_programs.vh "$build"
cd "$build"

# RTL only: hardening leaves netlists under macro/.
rm -rf fabric && mkdir fabric
find "$proj/Tile" "$proj/Fabric" -name '*.v' -not -path '*/macro/*' \
  -not -path '*/PIO_SEQ3/*' -not -path '*/E_IO/*' -exec cp {} fabric/ \;
iverilog -g2012 -s bridge_tb -o tb.vvp fabric/* bridge_tb.v 2> >(grep -v sorry >&2)

# design:placement seed. Best of 8 by post-layout timing (README); all above 50 MHz
# at the slow corner with the slow-corner pips.txt.
for ds in uart_to_spi:5 spi_to_uart:7 uart_to_i2c:7 i2c_to_uart:6; do
  d=${ds%:*} seed=${ds#*:}
  sed "s/^pio3_[a-z_]* user_design_i/$d user_design_i/" "$proj/user_design/top_wrapper.v" >"top_$d.v"
  sed "s|^USER_DESIGN_VERILOG=.*|USER_DESIGN_VERILOG=pio_unit.v $d.v|; s|^TOP_WRAPPER_VERILOG=.*|TOP_WRAPPER_VERILOG=top_$d.v|; s|^BUILD_DIR=.*|BUILD_DIR=.|; s|^FAB_PROJ_ROOT=.*|FAB_PROJ_ROOT=$proj|" \
    "$proj/Test/Makefile" >Makefile
  FAB_ROOT=$proj make DESIGN=$d run_yosys >"$d.yosys.log" 2>&1
  FAB_ROOT=$proj nextpnr-generic --uarch fabulous --json "$d.json" -o fasm="$d.fasm" --freq 60 --seed "$seed" --timing-allow-fail \
    --report "$d.report.json" -l "$d.npnr.log" -q
  bit_gen -genBitstream "$d.fasm" "$proj/.FABulous/bitStreamSpec.bin" "$d.bin" >"$d.bitgen.log" 2>&1
  python3 "$proj/Test/makehex.py" "$d.bin" 16384 "$d.hex"
  echo "$d: $(grep -oE 'FABULOUS_LC: *[0-9]+/ *[0-9]+' "$d.npnr.log" | head -1)"
done

{
vvp tb.vvp +mode=0 +n=200 +bitstream_hex=uart_to_spi.hex
vvp tb.vvp +mode=1 +n=200 +bitstream_hex=spi_to_uart.hex
vvp tb.vvp +mode=2 +bitstream_hex=uart_to_i2c.hex
vvp tb.vvp +mode=2 +stretch=300 +bitstream_hex=uart_to_i2c.hex
vvp tb.vvp +mode=3 +bitstream_hex=i2c_to_uart.hex
vvp tb.vvp +mode=3 +stretch=300 +bitstream_hex=i2c_to_uart.hex
# No target at the address: the NACK flag must rise.
vvp tb.vvp +mode=3 +addr=51 +n=4 +bitstream_hex=i2c_to_uart.hex
} | tee sim.log
[ "$(grep -c ': PASS$' sim.log)" = 7 ] || { echo "FAILED" >&2; exit 1; }
