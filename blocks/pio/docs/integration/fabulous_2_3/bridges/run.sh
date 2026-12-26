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
[ "$pads" -ge 8 ] && designs+=(i2c_to_spi spi_to_can three_protocols uart_listener spi_fault uart_memo can_from_sram spdif_from_sram flexray_from_sram dali_from_sram tlc5620_from_sram pdi_from_sram ethernet_from_sram cpu_fuzzer)
# Placement seeds, in the order above: best of 8 to 160 by post-layout timing on the 6-column
# fabric (README). Time the bitstream before using another.
# Run the chip tests on the netlist too: with some seeds, unused inputs of the reset's inverter hang on registers
# that it resets. Harmless on the chip, but in simulation they stay unknown for ever (ADR 0044).
read -ra seeds <<<"${SEEDS:-17 34 6 43 8 13 30 1 20 18 51 59 22 51 21 11 168 32}"

for k in "${!designs[@]}"; do
  d=${designs[k]} seed=${seeds[k]:-1}
  sed -i "s/\"X2Y/\"${col}Y/" "$d.v"
  # These two leave a PIO unused and stay as they were submitted: ../tt_top/cocotb/check_pio_reset.py shows
  # that pad 0 resets it all the same. For every other design gen_top.py takes care of that (ADR 0047).
  idle=
  case $d in uart_listener | spi_fault) idle=--leave-idle-pios ;; esac
  python3 "$here/gen_top.py" "$proj" "$d" $idle >"top_$d.v"
  sed "s|^USER_DESIGN_VERILOG=.*|USER_DESIGN_VERILOG=pio_unit.v $d.v|; s|^TOP_WRAPPER_VERILOG=.*|TOP_WRAPPER_VERILOG=top_$d.v|; s|^BUILD_DIR=.*|BUILD_DIR=.|; s|^FAB_PROJ_ROOT=.*|FAB_PROJ_ROOT=$proj|" \
    "$proj/Test/Makefile" >Makefile
  # Every design uses the flip-flops' reset inputs: with resets made of lookup tables, registers stay X
  # on the netlist. The two CAN designs use the enable inputs too, for 55 logic cells instead of 72, spi_to_uart and
  # flexray_from_sram for speed, dali_from_sram for 54 instead of 65, ethernet_from_sram for 60 instead of 78 and
  # cpu_fuzzer for 58 instead of 66. three_protocols cannot:
  # with enables it has more different control signals than the 8 tiles can take.
  reset='-ff \$$_SDFF_PP?_ 0' enable='-ff \$$_DFFE_PP_ 0 -ff \$$_SDFFCE_PP?P_ 0'
  prims="-extra-plib $proj/user_design/custom_prims.v $reset"
  case $d in spi_to_can | can_from_sram | spi_to_uart | flexray_from_sram | dali_from_sram | ethernet_from_sram | cpu_fuzzer) prims+=" $enable" ;; esac
  FAB_ROOT=$proj make DESIGN=$d "CUSTOM_PRIMS=$prims" run_yosys >"$d.yosys.log" 2>&1
  FAB_ROOT=$proj nextpnr-generic --uarch fabulous --json "$d.json" -o fasm="$d.fasm" --freq 60 --seed "$seed" --timing-allow-fail \
    --report "$d.report.json" -l "$d.npnr.log" -q
  IFS=:/ read -r _ used all < <(grep -m1 -oE 'pio_bel: *[0-9]+/ *[0-9]+' "$d.npnr.log" | tr -d ' ') || true
  if [ -z "$idle" ] && [ "${used:-no report}" != "$all" ]; then
    echo "$d: a PIO is unused, so nothing resets it (ADR 0047)" >&2
    exit 1
  fi
  bit_gen -genBitstream "$d.fasm" "$proj/.FABulous/bitStreamSpec.bin" "$d.bin" >"$d.bitgen.log" 2>&1
  python3 "$proj/Test/makehex.py" "$d.bin" 16384 "$d.hex"
  echo "$d: $(grep -oE 'FABULOUS_LC: *[0-9]+/ *[0-9]+' "$d.npnr.log" | head -1)"
done

# The last thirteen are checked in ../tt_top/cocotb/, cpu_fuzzer in ../cpu_fuzz/: test_can.py, test_three.py, test_snapshot.py,
# test_fault.py, test_memory.py, test_can_memory.py, blind_spdif.py,
# blind_flexray.py, blind_dali.py, blind_tlc5620.py, blind_avr_pdi.py,
# stretch_ethernet.py.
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
[ "$(grep -c ': PASS$' sim.log)" = $((pads >= 8 ? 10 : 7)) ] || { echo "FAILED" >&2; exit 1; }
