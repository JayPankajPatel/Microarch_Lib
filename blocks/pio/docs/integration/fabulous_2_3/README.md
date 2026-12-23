# PIO edge tiles for FABulous 2.3.1 / IHP CMOS5L

Two tiles: `PIO_IO` (use this one) and `PIO_SEQ3E`, the same without general pads.

The PIO's pads are EXTERNAL pins, which FABulous can only bring out from a tile
on the fabric's edge (ADR 0031). `PIO_SEQ3E` is the last column, in place of E_IO.

- `PIO_SEQ3E.csv`, `PIO_SEQ3E_switch_matrix.list`: the tile. Add `pio_bel.sv` from `../flatten_bel.sh`.
- `make_edge_list.py`: makes that list from `PIO_SEQ3E_generated_full.list`, the output of `generate_switch_matrix_list`.
- `pio3_uart_tx_edge_tb.v`: testbench for the 4-pad fabric; same user design as `../pio3_uart_tx.v`.
- `flake.nix`: the tool shell (`nix develop path:<dir> --accept-flake-config`).

The `fabric.csv` rows must end at `PIO_SEQ3E`. A trailing `NULL` column makes
FABulous treat the tile as interior and put the pins on the south side.

## PIO_IO: PIO plus two general pads

An edge tile that also carries the two pads of the old `E_IO` tile, so the fabric keeps 8 general pads.

- `PIO_IO.csv`, `PIO_IO_switch_matrix.list`; `add_pads.py` makes the list from `PIO_SEQ3E_switch_matrix.list`. 598 of 640 config bits.
- The tile needs `pio_bel.v` and `IO_1_bidirectional_frame_config_pass.v` (the stock pad BEL) next to its CSV.
- Its pads are BELs B and C, though their ports are named A_ and B_. `bridges/gen_top.py` handles this.
- It hardens at 320 um. At 300 it is 95% full and does not route.
- `fabric_6col.csv`: W_IO, four LUT4AB, PIO_IO, two rows: 64 logic cells, 2 PIOs, 8 pads, 1539.84 x 549.36 um. Tiny Tapeout's 8x4 slot on this process is 1724.16 x 710.64 um, so a third row or fifth LUT column does not fit.

## Before running `timing_model`

- Run it in a copy of the project with only this fabric's tiles. It reads every tile directory, and two that hold `pio_bel.v` clash.

- Name the flattened BEL `pio_bel.v`: `timing_model` and the Makefile's `copy_files` only collect `*.v`.
- In that copy, drop the `#(...)` on the `pio_core` instance (the values equal its defaults). FABulous's netlist parser fails on Yosys's `\$paramod` module names with "Top module not found".

## Hardening

- `gds/*.gds_config.yaml`: the PIO tiles (300 and 320 um wide) and LUT4AB (290 um), with OpenROAD's repair step added after placement. The stock tile flow never buffers high-fanout nets, and its slew checker has no corners set, so it does not report the violations either.
- `N/S_term_*` widths must match the column (290, and 300 or 320).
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
   3. Delete old results first: `cut_loops.py` stops on a design with a loop, and a stale cut netlist then gives a wrong speed. If the log has `differs from constraint` warnings, run `timing/drop_conflicts.py` on it and repeat step 2 until it prints 0. This happens when a design routes a constant 1.
   4. `timing/cut_loops.py` writes a copy of the fabric without the routing's structural loops.
   5. `timing/fabric_sta.tcl` with `MODE=time`. Check that it reports no loops, no `differs from constraint` warnings, and no gate with 0.000 delay on the path.
5. PIO alone, any program: `timing/routing_case.py`, then `timing/pio_tile_sta.tcl` with `TILE` set.
6. Configuration loading: `timing/config_sta.tcl` with `TILES` set.

## Bridges: SPI and I2C on the fabric

`bridges/` has five user designs that join two protocols, one per PIO tile. The PIOs run the
bus timing; the logic cells only hand over words and collect results.

| Design | What it does | Logic cells | Max clock, slow corner |
|---|---|---|---|
| `uart_to_spi` | each UART byte is one SPI write burst | 6 | 59 MHz |
| `spi_to_uart` | sends `9F`, reads 3 bytes, sends them over UART | 12 | 57 MHz |
| `uart_to_i2c` | each UART byte is written to I2C address 50 | 15 | 58 MHz |
| `i2c_to_uart` | register read with repeated START, sent over UART | 15 | 58 MHz |
| `i2c_to_spi` | register read, written to SPI; retries on a NACK (needs 8 pads) | 28 | 55 MHz |

Speeds are for the 6-column fabric. The first four also fit the 3-column one (16 cells) at 56 to 65 MHz.

- `run.sh <project> <build>` builds the bitstreams and checks them on the fabric RTL. `run_gates.sh` repeats the checks on the hardened tiles' netlists.
- `bridge_tb.v` models the UART, SPI target and I2C target from the pads, with random data and clock stretching. It checks the I2C edges against the Fast-mode (400 kHz) limits at a 50 MHz fabric clock.
- `run.sh` fixes the placement seed of each design (best of 8, for the 6-column fabric; set `SEEDS` for another). Other seeds go as low as 38 MHz, so time the bitstream you use.
- `pio_programs.vh` comes from `gen_programs.py`. Rerun it after changing a program.
- Rule for one step counter per transaction: an engine pushes the result of word n before it pulls word n+1, so hold `tx_tvalid` low while a result is draining.
- `uart_to_i2c` does not report a NACK, and `i2c_to_uart` does not report one on its second address byte: they were made to fit 16 cells.
- To run them on real hardware, see `pio_fabric/` in the AS02MC04 card repo (`Alibaba-Card-Bringup`): the fabric emulated on a Kintex UltraScale+ and driven over PCIe.

## Tiny Tapeout top

`tt_top/` puts the 6-column fabric in Tiny Tapeout's 8x4 slot (ADR 0032). Tiny Tapeout supplies the pads; the design ends at 43 pins on the slot's top edge.

| Pins | While loading | After |
|---|---|---|
| `ui_in[5]`, `[6]`, `[7]` | `CS_n`, `SCK` (at most clk/4), `MOSI` | general pads in |
| `ui_in[4:1]` | unused | general pads in |
| `ui_in[0]` | unused | general pad in, and the design's `rst_n`: the chip holds it low until 16 clocks after loading (ADR 0033) |
| `uo_out` | 0; bit 0 goes high once the header is seen | general pads out |
| `uio` | off | PIO pins: row 2 on `[3:0]`, row 1 on `[7:4]` |

To load: hold `rst_n` low for at least one clock edge with the clock running, then send the `bit_gen` file unchanged, SPI mode 0, MSB first. 366 words, about 1 ms at clk = 50 MHz.

Timing, recorded from the RTL by `blocks/pio/docs/waveforms/gen_chip_config.py`:

![Reset at power-up and while a design is running](../../waveforms/chip_reset.svg)

Nothing on the chip is defined until the first clock edge with `rst_n` low.

![The header and one frame being loaded](../../waveforms/chip_load.svg)

![The end word starts the design](../../waveforms/chip_start.svg)

The fabric's flip-flops have no start value, unlike an FPGA's. Use pad 0 as an active-low reset for every register that needs one. An FPGA prototype hides a missing reset.

Loading a design over another one: write zeros to all frames first, in the same stream (`cocotb/test_chip.py`, `blank_first`). Without that, old and new routing can join into an oscillating loop until the load is complete. The outputs are off meanwhile, but it draws current and hangs a simulation.

- `gen_top.py <project>` writes `tt_um_pio_fabric.v` from the project's `eFPGA_top.v`; `spi_cfg.sv` is the loader.
- `run_sim.sh <build of bridges/run.sh>`: the bridge checks through the chip pins, on RTL. `run_gates.sh`: the same on the post-layout netlists.
- `cocotb/`: whole-chip tests with published UART, SPI and I2C models (ADR 0034). `pixi run -e chip make -C <this dir>/tt_top/cocotb BUILD=<build of bridges/run.sh>`.
- `harden.sh <project> <work dir>`: the layout. The work dir needs `tt/` (tt-support-tools, branch `ihp-sg13cmos5l`), `template/` (ttihp-verilog-template, branch `cmos5l`) and `pdk/` (from tt-gds-action's `install_sg13cmos5l.sh`). Run it with `nix shell github:librelane/librelane/3.1.0.dev3`.
- `pdn_cfg.tcl`: the power grid.
- `chip_sta.tcl`: timing with the real tiles. The flow itself sees the fabric as a black box, so its own report covers only the loader.

Not covered: gate simulation with real delays, supply drop through the bars (hand estimate only), and Tiny Tapeout's own GitHub build.
