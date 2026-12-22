#!/usr/bin/env bash
# Reproduce the PIO_SEQ3 scratch integration (ADR 0031 Confirmation) in a
# throwaway COPY of the protocol-emulator FABulous project. The source
# project is only read.
#
#   blocks/pio/docs/integration/run_scratch_fabric.sh <scratch-dir> [<fabulous-project>]
#
# Needs FABulous, oss-cad-suite (yosys, nextpnr-generic, iverilog, vvp) and
# bit_gen on PATH, plus pixi (for the replay against pio_model.py).
# Pass = replay prints "d=0: 0 mismatching cycles".
set -euo pipefail

repo=$(git -C "$(dirname "${BASH_SOURCE[0]}")" rev-parse --show-toplevel)
here="$repo/blocks/pio/docs/integration"
scratch=$(realpath -m "$1")
src=${2:-$HOME/Repos/Tracked_FPGA_experiments/FABulous_work/fabulous-v2/fabric_protocol_emulator_proj}
proj="$scratch/fabric_protocol_emulator_proj"
export PDK_ROOT=${PDK_ROOT:-$(dirname "$src")/.pdk}

# 1. Copy the project without macros, GDS and build products.
mkdir -p "$scratch"
rsync -a --exclude 'macro/' --exclude 'Test/build/' --exclude 'Test/obj_dir/' \
  --exclude 'gds/' --exclude 'squeeze_results/' --exclude '*.gds' --exclude 'runs/' \
  "$src/" "$proj/"

# 2. PIO_SEQ3 tile: flattened BEL + tile CSV; swap it in for PIO_SEQ2.
mkdir -p "$proj/Tile/PIO_SEQ3"
"$here/flatten_bel.sh" "$repo" "$proj/Tile/PIO_SEQ3/pio_bel.sv"
cp "$here/PIO_SEQ3.csv" "$proj/Tile/PIO_SEQ3/"
cp "$src/Tile/PIO_SEQ2/gds_config.yaml" "$proj/Tile/PIO_SEQ3/"
sed -i 's/,PIO_SEQ2,E_IO,/,PIO_SEQ3,E_IO,/; s#^Tile,./Tile/PIO_SEQ2/PIO_SEQ2.csv#Tile,./Tile/PIO_SEQ3/PIO_SEQ3.csv#' \
  "$proj/fabric.csv"

# 3. Generate the fabric.
(cd "$scratch" && FABulous --project-dir fabric_protocol_emulator_proj run "run_FABulous_fabric")
grep -m1 "parameter NoConfigBits" "$proj/Tile/PIO_SEQ3/PIO_SEQ3.v"

# 4. User design: UART TX on BEL X2Y1.A.
cp "$here/pio3_uart_tx.v" "$proj/user_design/"
cp "$here/pio3_uart_tx_tb.v" "$proj/Test/"
sed -i 's/^pio_seq2_uart_tx user_design_i/pio3_uart_tx user_design_i/' "$proj/user_design/top_wrapper.v"

# 5. synth_fabulous -> nextpnr -> bit_gen. The BelMap names bit 0 of each
# vector bare (PROG=0, PROG_1=1, ...), as LUT4c does for INIT: fasm's canonical
# form writes bit 0 as the bare name, so PROG_0 would miss in the spec.
cd "$proj/Test"
FAB_ROOT=.. make DESIGN=pio3_uart_tx run_yosys run_nextpnr
bit_gen -genBitstream build/pio3_uart_tx.fasm ../.FABulous/bitStreamSpec.bin build/pio3_uart_tx.bin
python3 makehex.py build/pio3_uart_tx.bin 16384 build/pio3_uart_tx.hex

# 6. eFPGA_top simulation (copy_files globs *.v only: add the .sv BEL).
make DESIGN=pio3_uart_tx copy_files 2>/dev/null
cp ../Tile/PIO_SEQ3/pio_bel.sv build/fabric_files/
iverilog -g2012 -s pio3_uart_tx_tb -o build/pio3.vvp build/fabric_files/* pio3_uart_tx_tb.v 2>/dev/null
vvp build/pio3.vvp +bitstream_hex=build/pio3_uart_tx.hex

# 7. Replay the trace through the golden model.
cd "$repo"
PYTHONPATH=blocks/pio/sw pixi run python "$here/replay.py" \
  "$proj/Test/build/pio3_trace.csv" blocks/pio/sw/programs/uart_tx.pio
