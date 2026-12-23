---
status: accepted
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
- **All outputs are off until the end word**, so a random or half-loaded configuration
  cannot drive a bidirectional pin against its partner.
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
signals toggling per clock at 50 MHz), 1 mW per memory. Scripts in `tt_top/signoff/`.

| Check | Result |
|---|---|
| Metal4 of `eFPGA.gds` in the gap opened in the LEF (x 16.610 to 18.030, both corners) | none; the whole original blockage is empty in the GDS |
| Power traced through the drawn metal of the merged GDS (`power_net.py`) | all 252 fabric and 112 memory power pins and 37,502 cell rails on their net; no short. With the Metal3 bars removed, the memories' 112 pins show as open |
| OpenROAD `analyze_power_grid`, connectivity | all shapes connected on `VPWR` and `VGND` |
| Supply drop up to the macros' pins | 10.0 mV on one net, 9.7 mV on the other, 0.8% of 1.2 V each |
| Inside the fabric (1 um straps, 549 um long) | about 3 to 5 mV more, calculated, not simulated |
| Highest DC current density, of the limit in the PDK's tech LEF | Metal1 24%, Metal3 47%, Metal4 84%, Via3 about 12% per cut |
| KLayout DRC on the merged GDS, LVS | clean |

- LibreLane's own report gives 0.7 mV, because the fabric has no power model there.
- The first layout failed the current check: cell rows above the fabric ran beside the bars, and
  their Metal1 rails carried up to 119% of the limit. `pdn_cfg.tcl` now cuts those rows.
- Not checked: AC and peak current, dynamic (transient) drop, current inside the tiles.
