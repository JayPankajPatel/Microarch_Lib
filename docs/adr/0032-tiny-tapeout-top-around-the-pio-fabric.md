---
status: accepted, superseded in part by 0035 (resets), 0039 (recorder and `uo_out[1]`) and 0040 (pin values)
date: 2026-12-22
---

# 0032. The Tiny Tapeout top borrows three inputs to load the bitstream, keeps outputs off until it is complete, and powers the fabric from wide straps beside it

## Context and Problem Statement

The six-column fabric (ADR 0031) must sit in Tiny Tapeout's 8x4 slot on
`ihp-sg13cmos5l`: 1724.16 x 710.64 um, all signal pins on the top edge. Two PIOs and 8
general pads already use all 24 signal pins, so the bitstream has no pins of its own.
Configuration latches power up random. And the slot's rules clash with the fabric's
power grid: chip power straps must be Metal4, at least 2.1 um wide and full height, with
TopMetal1 reserved, while the fabric's Metal4 straps are 1 um wide.

## Considered Options

Loading:
1. FABulous's `eFPGA_Config` (UART, bit-bang and parallel ports).
2. A small SPI loader on three inputs that ignores its pins once the bitstream is complete.

Power:
1. Re-harden every tile with 2.1 um straps.
2. Wide Metal4 straps beside the fabric as the chip's power pins, joined to the fabric's
   straps by Metal3 bars above and below it.

## Decision Outcome

- **Loading: option 2.** Option 1 watches its pins forever, so user traffic on shared
  pins could be taken as configuration, and it brings two ports that have no pins here.
  The word format is unchanged, so `bit_gen` output loads as is. The end word (bit 20)
  releases the pins; `rst_n` starts over.
- **No PIO pin is driven until the end word**, so a random or half-loaded configuration
  cannot drive a bidirectional pin against its partner. The other outputs are low, except
  `uo_out[0]` (header seen) and, since ADR 0039, `uo_out[1]` while the recorder is read.
- **Power: option 2.** The tiles are 88 to 95% full and would all have to route again
  with wider straps. The cost is that the fabric's supply current crosses the bars.
- **The fabric is mirrored top to bottom**, so its 120 frame strobes and its clock face
  the free strip where the loader and the chip pins are.
- Harden with Tiny Tapeout's LibreLane (3.1.0.dev3), not the one FABulous 2.3.1 ships.

### Consequences

- Good: 24 pins belong to the user's design; the loader and wiring cells take 1.5% of the slot.
- Bad: a reload needs `rst_n`, so a user design cannot use that pin for itself.
- Bad: before the first `rst_n` the outputs are undefined.
- Bad: about 40 mV of supply drop across the bars at 12 mA (hand estimate: 0.103 ohm/sq,
  6 um bars fed at both ends). Not simulated, and electromigration is not checked.

### Confirmation

Files and commands: `blocks/pio/docs/integration/fabulous_2_3/tt_top/`. Run 2026-12-22:

- Layout: 0 DRC, LVS and antenna errors, 0 slew and capacitance violations.
- Tiny Tapeout's precheck (branch `ihp-sg13cmos5l`, `d66cf17`), run locally: 9 of 9 checks pass.
- The five bridge designs, loaded and checked through the chip pins: 7 of 7 runs on RTL,
  14 of 14 on the post-layout netlists (zero delay, flip-flops starting at 0 and at 1).
- Whole-chip timing with the tiles' real netlists and wires, slow corner, 50 MHz:
  configuration data reaches the last latch 8.9 ns after the write; the latches close
  after 60 ns.

### Update, 2026-12-23: power sign-off, measured

Replaces the hand estimate and "not checked" above. Layout of `feature/pio-recorder` (ADR 0039),
LibreLane 3.1.0, Tiny Tapeout tools `18d8371`. Load: fabric 14.5 mW (fast corner, a fifth of all
signals toggling per clock at 50 MHz), 1 mW per memory (its Liberty files give at most 0.83 mW at 50 MHz, below). Scripts in `tt_top/signoff/`.

| Check | Result |
|---|---|
| Metal4 of `eFPGA.gds` in the gap opened in the LEF (x 16.610 to 18.030, both corners) | none; the whole original blockage is empty in the GDS |
| Power traced through the drawn metal of the merged GDS (`power_net.py`) | all 252 fabric and 112 memory power pins and 37,502 cell rails on their net; no short. With the Metal3 bars removed, the memories' 112 pins show as open |
| OpenROAD `analyze_power_grid`, connectivity | all shapes connected on `VPWR` and `VGND` |
| Supply drop up to the macros' pins | 10.0 mV on one net, 9.7 mV on the other, 0.8% of 1.2 V each |
| Inside the fabric (1 um straps, 549 um long) | about 3 to 5 mV more, calculated, not simulated |
| Highest DC current, of IHP's limit (SG13CMOS5L Process Specification Rev. 0.2, section 3.5: 11 years at 105 °C) | Metal1 20%, Metal3 47%, Metal4 84%, Via3 at most 18% per cut (24 cuts per strap) |
| KLayout DRC on the merged GDS, LVS | clean |

- LibreLane's own report gives 0.7 mV, because the fabric has no power model there.
- The first layout failed the current check: cell rows above the fabric ran beside the bars, and
  their Metal1 rails carried up to 119% of the limit. `pdn_cfg.tcl` now cuts those rows.
- Not checked: AC and peak current, dynamic (transient) drop, current inside the tiles.

The memory, `RM_IHPSG13_1P_256x8_c3_bm_bist`, from its datasheet (`doc/*.txt` in the PDK) and Liberty files:

- `A_MEN` = 1 without `A_WEN` or `A_REN` is "No Operation" (operation table), and the clock then costs
  no internal power in any corner. So `A_MEN` is tied high: `we | re` had the worst slew violation of the layout.
- `A_DLY`: "MANDATORY setting: Tie to 1". The files name no clock frequency for it and have no arc on it.
- `A_BIST_EN` = 0 selects the normal port. Its only sequencing rule is for changing `A_BIST_EN`; it never does.
- Reading and writing at once is allowed ("Write-Through"); the recorder never does (`ReadOrWrite`).
- Power per clock with a write: 16.0 (fast), 13.5 (typical), 10.6 uW/MHz (slow), a read 12.0, 10.2, 8.3; leakage
  59, 25, 163 nW. At 50 MHz that is 0.80 mW at most, 0.83 mW with every address and data bit toggling.

### Update, 2026-12-24: sign-off of the layout with the memory's three uses

Layout of commit `6825cab` (ADR 0043), same tools and loads as on 2026-12-23. PDK `e73adb4`. `eFPGA.gds` is unchanged (SHA-256 in ADR 0043).

| Check | Result |
|---|---|
| Routing | 0 errors; global routing 1 over capacity, none after detailed routing. Metal3 28% used on average, but nearly full in the gap below the left memory (ADR 0043) |
| DRC, LVS, antenna, slew, capacitance, fanout | 0 violations |
| Tiny Tapeout's precheck | 10 of 10 |
| Power traced through the merged GDS | all 252 fabric and 112 memory power pins and 37,712 cell rails on their net; no short |
| Supply drop up to the macros' pins | 10.7 mV on `VGND`, 10.5 mV on `VPWR`, 0.9% of 1.2 V |
| Highest DC current, of IHP's limit | Metal1 27%, Metal3 49%, Metal4 87% |
| Setup at 50 MHz, slow corner | 5.77 ns to spare |
| Hold, fast corner | 0.10 ns to spare |
| Configuration data at the last latch, slow corner | 9.0 ns after the write; the latches close after 60 ns |
| Chip tests on the netlist after layout, zero delay | 33 tests, each alone, 3 seeds: 99 of 99 |

Setup and hold in this table come from LibreLane, which sees the fabric as a black box. Paths between a loaded design and the chip: ADR 0044.

## Affected Files

- `blocks/pio/docs/integration/fabulous_2_3/tt_top/`: `spi_cfg.sv`, `gen_top.py` and the top it writes,
  `pdn_cfg.tcl`, `prepare_macros.py`, `harden.sh`, `chip_sta.tcl`, `signoff/`
