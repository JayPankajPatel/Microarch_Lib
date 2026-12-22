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
   3. `timing/cut_loops.py` writes a copy of the fabric without the routing's structural loops.
   4. `timing/fabric_sta.tcl` with `MODE=time`. Check that it reports no loops, no `differs from constraint` warnings, and no gate with 0.000 delay on the path.
5. PIO alone, any program: `timing/routing_case.py`, then `timing/pio_tile_sta.tcl`.
6. Configuration loading: `timing/config_sta.tcl`.
