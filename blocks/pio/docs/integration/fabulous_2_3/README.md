# PIO_SEQ3E: edge tile for FABulous 2.3.1 / IHP CMOS5L

The PIO's pads are EXTERNAL pins, which FABulous can only bring out from a tile
on the fabric's edge (ADR 0031). `PIO_SEQ3E` is the last column, in place of E_IO.

- `PIO_SEQ3E.csv`, `PIO_SEQ3E_switch_matrix.list`: the tile. Add `pio_bel.sv` from `../flatten_bel.sh`.
- `make_edge_list.py`: makes that list from `PIO_SEQ3E_generated_full.list`, the output of `generate_switch_matrix_list`.
- `pio3_uart_tx_edge_tb.v`: testbench for the 4-pad fabric; same user design as `../pio3_uart_tx.v`.
- `flake.nix`: the tool shell (`nix develop path:<dir> --accept-flake-config`).

The `fabric.csv` rows must end at `PIO_SEQ3E`. A trailing `NULL` column makes
FABulous treat the tile as interior and put the pins on the south side.

## Before running `timing_model`

- Name the flattened BEL `pio_bel.v`: `timing_model` and the Makefile's `copy_files` only collect `*.v`.
- In that copy, drop the `#(...)` on the `pio_core` instance (the values equal its defaults). FABulous's netlist parser fails on Yosys's `\$paramod` module names with "Top module not found".

## Hardening

- `gds/*.gds_config.yaml`: the PIO tile (300 um wide) and LUT4AB (290 um), with OpenROAD's repair step added after placement. The stock tile flow never buffers high-fanout nets, and its slew checker has no corners set, so it does not report the violations either.
- `N/S_term_*` widths must match the column (290 and 300).
- Add this to `Tile/include/gds_config.yaml` (and `RT_MAX_LAYER`/`RT_CLOCK_MAX_LAYER: Metal4` to `Fabric/gds_config.yaml`). Tiny Tapeout reserves TopMetal1, and without the section the tools route on it:

  ```yaml
  pdk::ihp-sg13cmos5l:
    RT_MAX_LAYER: Metal4
    DIODE_CELL: "sg13cmos5l_antennanp/A"
  ```

## Timing

1. `gen_macro all_tile`, `gen_macro stitch`, then `timing_model --with-config-file <json>` with the corner's Liberty file.
2. `timing/pips_to_ps.py`, and `pipDelayScale=0.001` in `.FABulous/placement_estimate.txt`. As generated (ns with scale 0.05), nextpnr understates routing about 20x. `run_fab` resets both files.
3. `nextpnr-generic ... --freq <MHz> --report <json>` on a user design, e.g. `pio3_uart_echo.v` (both PIOs: UART in, echoed out; `pio3_uart_echo_tb.v` checks it). Use its Fmax only to compare placements: PIO port delays come from synthesis, not the layout.
4. Real speed of a bitstream, on the stitched layout (seconds per run):
   1. `timing/bitstream_case.py` turns the FASM into case analysis (needs `fasm` from the Nix shell).
   2. `timing/fabric_sta.tcl` with `MODE=edges` lists the arcs that bitstream makes inactive.
   3. If the log has `differs from constraint` warnings, run `timing/drop_conflicts.py` on it and repeat step 2 until it prints 0. This happens when a design routes a constant 1.
   4. `timing/cut_loops.py` writes a copy of the fabric without the routing's structural loops.
   5. `timing/fabric_sta.tcl` with `MODE=time`. Check that it reports no loops, no `differs from constraint` warnings, and no gate with 0.000 delay on the path.
5. PIO alone, any program: `timing/routing_case.py`, then `timing/pio_tile_sta.tcl`.
6. Configuration loading: `timing/config_sta.tcl`.

## Bridges: SPI and I2C on the fabric

`bridges/` has four user designs that join two protocols, one per PIO tile. The PIOs run the
bus timing; the logic cells only hand over words and collect results.

| Design | What it does | Logic cells (of 16) | Max clock, slow corner |
|---|---|---|---|
| `uart_to_spi` | each UART byte is one SPI write burst | 6 | 65 MHz |
| `spi_to_uart` | sends `9F`, reads 3 bytes, sends them over UART | 12 | 58 MHz |
| `uart_to_i2c` | each UART byte is written to I2C address 50 | 15 | 56 MHz |
| `i2c_to_uart` | register read with repeated START, sent over UART | 15 | 57 MHz |

- `run.sh <project> <build>` builds the bitstreams and checks them on the fabric RTL. `run_gates.sh` repeats the checks on the hardened tiles' netlists.
- `bridge_tb.v` models the UART, SPI target and I2C target from the pads, with random data and clock stretching. It checks the I2C edges against the Fast-mode (400 kHz) limits at a 50 MHz fabric clock.
- `run.sh` fixes the placement seed of each design (best of 8). Other seeds go as low as 39 MHz, so time the bitstream you use.
- `pio_programs.vh` comes from `gen_programs.py`. Rerun it after changing a program.
- Rule for one step counter per transaction: an engine pushes the result of word n before it pulls word n+1, so hold `tx_tvalid` low while a result is draining.
- `uart_to_i2c` does not report a NACK, and `i2c_to_uart` does not report one on its second address byte: there are no cells left for it.
