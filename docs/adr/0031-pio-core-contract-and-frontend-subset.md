---
status: accepted
date: 2026-12-21
---

# 0031. `pio_core` is one state machine with its program as config ports, pins wired straight to pads, nibble-wide RX, and RTL limited to a subset all four frontends accept

## Context and Problem Statement

ADR 0030 fixes the PIO's ISA. The core that runs it becomes a FABulous BEL
(tile PIO_SEQ3), and that sets hard limits:

- A tile has 32 BEL inputs and 8 BEL outputs through the switch matrix.
- About 232 BEL config bits remain once the switch matrix takes its share.
- Fabric flip-flops have only a synchronous reset (ADR 0020).

The same RTL also passes through four tools that disagree on SystemVerilog:

- Verilator, for lint and cocotb.
- Yosys's native `read_verilog -sv`. FABulous's BEL parser runs it on the BEL file (`fabulous/fabric_definition/yosys_obj.py`: `read_verilog -sv ...; hierarchy -auto-top; proc`), and the tile's LibreLane hardening config has `USE_SLANG: false`.
- Yosys's slang frontend, for formal only (ADR 0024). No ADR on any branch adopts slang for synthesis or BEL parsing, so ADR 0024's wider language support does not reach the FABulous flow.
- Icarus Verilog, which runs FABulous's `eFPGA_top` fabric simulation.

## Decision Drivers

- Port and config-bit caps, given above.
- The program must be changeable from a testbench without recompiling.
- The fabric-level design must be provable equivalent to the Python golden model.
- Area. The competition cap is 8x4 Tiny Tapeout tiles (about 1.0 mm² nominal, per the rules page). The current 2x2-core fabric (W_IO, LUT4AB, PIO_SEQ2, E_IO, two rows) stitches to 0.355 mm² on CMOS5L (2026-12-21 trial, FABulous 2.3.1); the 1.691 mm² figure in the wiki is an older seven-column fabric.
- Freeze 2027-01-18. Avoid tool fights late in the schedule.

## Considered Options

1. **Program, divisor and pin map as parameters** (as `pio_seq_prim` does), with protocol pins on the switch matrix.
2. **Program, divisor and map as plain input ports** that the BEL wrapper slices from `ConfigBits`, with protocol pins as `(* FABulous, EXTERNAL *)` pads.
3. As option 2, plus a TX FIFO, an RX FIFO and several state machines per tile.

## Decision Outcome

Chosen option: **2**.

**Config as ports.** `cfg_prog[192]`, `cfg_div[12]` and `cfg_map` (`pio_pkg::pio_map_t`, 16 bits) are core inputs. `pio_bel` slices them out of `ConfigBits[219:0]`, and cocotb drives them directly. One compiled simulator can therefore run every program, including 150 random ones.

**Pins as EXTERNAL pads.** `pin_in`, `pin_out` and `pin_oe` (4 bits each) bypass the switch matrix. That leaves 15 switch-matrix inputs (rst_n, en, 11-bit tx_tdata, tx_tvalid, rx_tready) and 8 outputs (tx_tready, rx_tvalid, rx_tlast, 4-bit rx_tdata, irq). The output side sits exactly at the cap. This only works for a tile on the fabric's edge; see Consequences.

**RX streams out in nibbles.** PUSH copies the 9-bit ISR into a holding register, which drains low beat first as up to three 4-bit AXI-Stream beats, with `rx_tlast` on the last. TX has no FIFO: a PULL asserts `tx_tready` for the cycle it issues (never while `rst_n` is low, since a beat accepted in reset would be lost) and loads the OSR directly. Both ports follow valid/ready rules, so `ma_axis_checker` binds to them unchanged.

**Structure.** One state machine, sync reset, Gaisler two-process style. The single `state_t` struct puts `pc`, `x` and `y` in its most-significant bits. The testbench reads them from `r` rather than through debug ports, so the design RTL carries no verification code (ADR 0025).

**Frontend-portable subset.** The core avoids the following. Each item breaks at least one tool:

| Construct | Breaks | Used instead |
|---|---|---|
| `import pkg::*` in the module header or body | native Yosys (syntax error) | `pio_pkg::`-qualified names and local `localparam` aliases |
| `return` in a function | native Yosys | assign to the function name |
| struct variables declared inside `always_comb` | native Yosys (latch inferred on the struct) | scratch variables at module scope |
| a struct field used as a bit-select index, read or write (`v[cfg_map.pin]`) | Icarus (elaboration error) | `pin_at()`, and a shift/rotate mask in `put_pins()` |
| function `inout` arguments bound to struct fields | Verilator 5.052 (internal error) | pure functions |

Option 1 makes every program change a recompile, and it spends switch-matrix ports on pins. Option 3 does not fit in the area. The core alone already costs 4× `pio_seq_prim`; see Consequences.

### Consequences

- **One state machine per tile, where PIO_SEQ2 had two.** The 2-row fabric goes from 4 PIO engines to 2. Two limits each force this on their own: one engine already uses all 8 outputs the automatic switch-matrix generator allows, and 618 of the 640 config bits. The same generator I/O cap set the two-lane limit of the BTS2 tile in the ARC 2027 paper. A narrower interface or a hand-written switch matrix would lift the port limit, but not the config-bit one.
- **Area.** Measured with Yosys `synth` plus `dfflibmap`/`abc`, pre-P&R cell area, on both IHP libraries: `sg13g2_stdcell_typ_1p20V_25C` and `sg13cmos5l_stdcell_typ_1p20V_25C` (IHP-Open-PDK `e73adb40`, 2026-11-10, via ciel 3.3.0 into a scratch PDK root):
  - `pio_bel`: 13,675 µm² (1,022 cells), identical on both libraries.
  - `pio_seq_prim`: 3,543 µm², so PIO_SEQ2's pair is 7,086 µm².
  - The PIO_SEQ3 tile also needs 50 more config latches (618 against 568 bits), about 1.5k µm² at 30.84 µm² per `dlhq_1`.
  - The CMOS5L cells are the sg13g2 cells renamed, with the same areas (`dfrbp_1` 52.62, `dlhq_1` 30.84, `nand2_1` 7.26 µm²). What differs is routing: CMOS5L has Metal1-4 and TopMetal1 (which Tiny Tapeout reserves for the chip grid), against sg13g2's Metal1-5, TopMetal1 and TopMetal2. With Metal4 as the top layer, PIO_SEQ3E and LUT4AB still route clean at their sg13g2 sizes (without the repair step below).
  - Hardened on CMOS5L (2026-12-21 trial, FABulous 2.3.1, LibreLane 3.1.0.dev8) with Metal4 as the top layer, because Tiny Tapeout reserves TopMetal1: PIO_SEQ3E 300 × 245.28 µm, LUT4AB 290.4 × 245.28 µm. DRC, LVS and antenna are clean.
  - The fabric with two PIO_SEQ3E (W_IO, LUT4AB, PIO_SEQ3E, two rows) stitches clean at 648.48 × 549.36 µm = 0.356 mm².
  - Both tiles are wider than they need to be for logic alone (280.32 and 244.8 µm) to make room for about 650 repair buffers each; see Speed.
- **The fabric for the 8x4 slot** (2026-12-21): W_IO, four LUT4AB, PIO_IO, two rows. 64 logic cells, 2 PIOs, 8 general pads, 1539.84 × 549.36 µm = 0.846 mm², with DRC, LVS and antenna clean and no slew violations.
  - Tiny Tapeout's 8x4 slot on CMOS5L is 1724.16 × 710.64 µm (`tt-support-tools`, `tile_sizes.yaml`), so neither a third row (about 795 µm) nor a fifth LUT column (about 1830 µm) fits. The strip above or below is free for the configuration logic.
  - Two PIOs use all 8 of Tiny Tapeout's bidirectional pins, and 8 general pads match its 8 inputs and 8 outputs.
- **Speed** (OpenSTA on the hardened, stitched CMOS5L layout, 2026-12-21; method in `blocks/pio/docs/integration/fabulous_2_3/README.md`).

  | Limit (MHz) | slow 1.08 V 125 °C | typ 1.20 V 25 °C | fast 1.32 V -40 °C |
  |---|---|---|---|
  | inside the PIO, any program | 109 (was 72) | 174 (114) | 266 (173) |
  | UART echo design, median of 8 placements | 55 (41) | 87 (65) | 134 (100) |
  | UART echo design, best placement | 62 (42) | 99 (67) | 152 (103) |

  - "Was" is the same RTL without the repair step. The stock FABulous tile flow does no buffering of high-fanout nets, and its slew checker has no corners set, so 303 pins past the library's slew limit at the slow corner went unreported. Adding `OpenROAD.RepairDesignPostGPL` after placement removed all of them.
  - The four bridge designs reach 56 to 65 MHz at the slow corner, 91 to 105 typical, 139 to 160 fast (best of 8 placements; the worst was 39 at slow). Paths from and to the pads are not constrained yet. On the six-column fabric they reach 57 to 59 at slow, and a fifth, 28-cell design 55. The PIO on its own reaches 99 there (PIO_IO), 109 in PIO_SEQ3E.
  - The echo's limiting path is `tx_tready` of one PIO through two LUT tiles to `rx_tready` of the other.
  - Configuration loading has 17 ns of setup and 37 ns of hold slack at 50 MHz, slow corner. Hold is met everywhere checked.
  - nextpnr's own Fmax is not used: FABulous takes a BEL's port delays from synthesis, not from the layout.
- **The PIO must be an edge tile.**
  - FABulous puts EXTERNAL pins on the side of the tile that faces the fabric border, and falls back to SOUTH for an interior tile (`Fabric.determine_border_side`). There the pins face the next tile, not a pad.
  - An interior PIO_SEQ3 simulates correctly and hardens clean on its own, but the fabric stitch fails: the pins of both PIOs in the column land on the same spots (`GRT-0080 Invalid pin placement`).
  - The edge version, `PIO_SEQ3E`, terminates the east-going wires and takes E_IO's place in the last column. That costs the fabric 4 of its 8 general I/O pads.
  - `PIO_IO` gives those pads back: PIO_SEQ3E plus the two pads of E_IO in one edge tile. The pads cost 8 config bits (598 of 640) and no PIO routing: their outputs replace duplicates of `irq` and use long-wire tracks that were tied to ground. The alternative, a separate E_IO column, would put the PIO back in the interior. PIO_IO is 320 µm wide (at 300 it does not route).
  - `generate_switch_matrix_list` only supports four-sided tiles, so `make_edge_list.py` derives the edge list from its output.
- **The BelMap names bit 0 of each vector bare: `PROG=0, PROG_1=1, ...`, likewise `DIV` and `MAP`.**
  - bit_gen canonicalizes the FASM with the `fasm` library, which writes bit 0 of a vector feature under its bare name (`X2Y1.A.PROG`, not `X2Y1.A.PROG[0]`).
  - FABulous's BEL parser turns `PROG_0` into the spec key `PROG[0]`, so that name misses. FABulous's own parser docstring shows the `_0` form; the stock LUT4c BEL uses the bare form (`INIT=0, INIT_1=1`) and works.
  - PIO_SEQ2 (`PROG_0=0`) only avoided the miss because its programs left bit 0 clear.
  - Upstream FABulous-bit-gen (checked 2026-12-21, through #22) still has no fallback, and no FABulous issue reports it.
- **The fabric Test Makefile's `copy_files` globs only `*.v`.** `pio_bel.sv` has to be copied into `build/fabric_files` by hand (or the glob widened), or the fabric simulation has no BEL module.
- **The subset rules are only partly guarded.**
  - Native Yosys is guarded by `test_pio_core_netlist`, which runs the same lockstep tests on a native-frontend gate netlist.
  - Icarus has no guard in this repo. A cleanup back to idiomatic indexing would pass lint and regression, then break the fabric simulation. See Confirmation for the manual check.
- **`pio_bel` carries a dummy CARRY port pair.** It exists only for pin-track alignment with LUT4AB's carry chain, the same pattern as PIO_SEQ2. User designs must leave the pair unconnected.

### Confirmation

Results from 2026-12-21:

- **Lint.** `pixi run lint-all` passes with `-Wall` and includes `pio_pkg`, `pio_core` and `pio_bel`.
- **RTL against the model.** `blocks/pio/verif/tb/test_pio_core` runs 6/6 tests, comparing every output plus (pc, x, y) to `pio_model.py` on every cycle:
  - UART TX and UART RX.
  - SPI mode 0, full duplex.
  - I2C write and read, with a 9-cycle target clock stretch.
  - I2C register read with a repeated START and a 9-cycle stretch: bus conditions must be exactly S, Sr, P.
  - 150 random programs × 500 cycles, with random maps, divisors, en dropouts and stream pressure. A coverage gate requires at least 20 issues in each of the 24 (op, sub-field) bins and at least 20 hits on each of 7 corner events: last `x--` iteration, WAIT stall, PULL on empty (blocking and non-blocking), PUSH while busy (blocking and non-blocking), and ISR saturation.
- **Mutation checks.** Each mutant below fails the random test: an `x--` off-by-one, a side-set delay-bit error, a dropped OR on lsb-first IN, and a non-blocking PUSH drop that keeps the ISR.
- **Native-Yosys netlist.** `test_pio_core_netlist` passes 6/6 on the gate netlist from `read_verilog -sv; synth`.
- **Scratch FABulous integration.** This ran on a copy of `fabric_protocol_emulator_proj`; the real project is untouched.
  - `run_FABulous_fabric` passes.
  - PIO_SEQ3 has `NoConfigBits` = 618 of 640 with the 11-bit TX word (616 with 10 bits), with `MaxFramesPerCol` unchanged at 20.
  - `synth_fabulous`, nextpnr and the stock bit_gen, against the unmodified bitstream spec, all pass. The program sets `PROG` bit 0 to 1, so the bare bit-0 name was exercised.
  - The `eFPGA_top` gate-level simulation of `uart_tx.pio` produced a 1,200-cycle trace, covering a 130-cycle `tvalid` gap and an `en` dropout. It matches `pio_model.py` on every cycle at input latency 0. Latencies 1 to 4 give 139 to 464 mismatching cycles, so the check discriminates.
  - Scope: only the TX path was checked on the fabric (EXTERNAL `pin_out`/`pin_oe`, `tx_tdata` through the switch matrix, `tx_tready`). EXTERNAL `pin_in`, `rx_*` and `irq` are verified at RTL and netlist level only.
  - `blocks/pio/docs/integration/run_scratch_fabric.sh <scratch-dir>` reproduces all of it end to end. It was re-run from an empty directory after the BelMap rename and again after the TX widening, matching both times (618 bits; 0 mismatches at d=0).
- **CMOS5L trial, FABulous 2.3.1.** Files in `blocks/pio/docs/integration/fabulous_2_3/`.
  - PIO_SEQ3E has `NoConfigBits` = 590 of 640.
  - The UART TX trace on the three-column fabric matches `pio_model.py` on every cycle (0 mismatches at d=0, 139 at d=1). This is an RTL simulation, not one of the hardened netlist.
  - A UART echo (X2Y2 receives, 6 LUTs join the nibbles, X2Y1 sends) returns 40 of 40 bytes on the same fabric. This covers EXTERNAL `pin_in` and the `rx_*` ports, which the TX-only test did not. `irq` has not run on the fabric.
  - SPI and I2C run on the same fabric in four bridge designs (`fabulous_2_3/bridges/`), each at most 15 of the 16 logic cells. UART to SPI: 200 bytes. SPI to UART: 200 bytes. UART to I2C and I2C to UART (repeated START): 24 bytes each, with and without up to 300 clocks of stretching, with every bus edge inside the Fast-mode limits. A missing I2C target raises the NACK flag. Four broken variants (swapped nibbles, no wait for the result, SCL too fast, STOP for repeated START) all fail.
  - The same bitstreams pass on the hardened tiles' post-layout netlists (zero-delay gate simulation, configuration logic still RTL), with every flip-flop starting at 0 and again at 1. With unknown start values the two read designs fail at start-up, which these two runs show is simulator pessimism.
  - Six-column fabric: the four bridges plus `i2c_to_spi` (NACK retry; register select and status on PIO_IO's pads) pass on the RTL and on the post-layout netlists, from both flip-flop start values. Four broken variants of `i2c_to_spi` fail. Configuration loading has 13.7 ns of setup slack at 50 MHz, slow corner.
  - The stitched layout has 24 PIO pads at 24 distinct positions, and 0 disconnected pins.
- **Manual Icarus check** (no pixi package yet). Run `blocks/pio/docs/integration/flatten_bel.sh <repo> pio_bel_flat.sv && iverilog -g2012 -s pio_bel -o /dev/null pio_bel_flat.sv`. It must exit 0. The only acceptable output is Icarus's "sorry: constant selects" and "unique qualities" notices.
- **Formal** (`blocks/pio/verif/formal/test_pio_core/pio_core.sby`; `pixi run run-formal` gives PASS):
  - The program, divisor and map are free but held static after reset, so the proof covers every program.
  - Unbounded k-induction (depth 8) proves these rules:
    - en low resets the state machine and holds the pins.
    - Between ticks, nothing architectural changes and the divider counts down.
    - A delay tick only decrements the delay.
    - An accepted TX beat loads the OSR.
    - irq comes only from an issued IRQ that did not stall.
    - `tx_tready` is never high while `rst_n` is low.
    - Open drain never drives a 1.
    - Side-set lands on every issue and wins over the instruction's own pin write.
  - It also proves `ma_axis_checker` on RX (the DUT transmits) and assumes it on TX.
  - All 14 covers are reached by step 5: push, irq, clock-stretch stall, open-drain release, and the AXI-Stream handshake orderings.
  - `$check` count guards: 8/8/13 per checker instance.
  - `NoTxReadyInReset` was written first and failed against the ungated `tx_tready`; it passes with the `rst_n` gate.
  - Mutation check: each of these RTL mutants fails the proof on its target rule:
    - side-set applied only on stalled issues → `SideSetApplied`
    - en low clears `pin_oe` → `EnLowHoldsPins`
    - RX drains without `rx_tready` → `u_rx_chk` stability rules
    - open drain also writes `pin_out` → `OpenDrainNeverDrivesHigh`
  - An earlier, equivalent mutant passed, as it should.

## Affected Files

- `blocks/pio/rtl/pio_pkg.sv`
- `blocks/pio/rtl/pio_core.sv`
- `blocks/pio/rtl/pio_bel.sv`
- `Bender.yml`
- `blocks/pio/verif/tb/test_pio_core/`
- `blocks/pio/verif/tb/test_pio_core_netlist/`
- `blocks/pio/docs/integration/`
- `blocks/pio/verif/formal/test_pio_core/`
- `blocks/pio/docs/waveforms/` (generated from the model)

## More Information

- ADR 0030: ISA. ADR 0020: sync reset for fabric BELs. ADR 0025: verification code stays outside the RTL.
- Wiki: `fpga_tapeout/fabulous-dummy-carry-port-user-design-gotcha.md` and the BTS carry-chain pin-alignment experiment.
