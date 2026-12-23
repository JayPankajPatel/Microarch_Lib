---
status: proposed
date: 2026-12-22
---

# 0038. A third protocol at the same time comes from logic cells, not from more PIOs

## Context and Problem Statement

The chip has two PIOs, so it ran two protocols at once. Running UART, SPI and I2C together needs a third
engine from somewhere.

## Considered Options

1. More PIO tiles.
2. Build the UART from the fabric's logic cells.

## Decision Outcome

Chosen: option 2. A PIO tile must sit on the fabric's edge, and the right edge is full. Two on the left need the
width of a logic column, which leaves 48 cells, and the CAN transmitter uses 58. The 8 two-way pins are taken
as well. Option 2 changes only the bitstream.

UART is the one to move, because it needs no two-way pin. What makes it small:

- The transmitter has no buffer. The I2C PIO holds its result until it is taken, low bit first, which is UART order.
- The receiver shifts the start bit along with the data, so no bit counter is needed.
- The baud rate divider is an LFSR, which needs no carry.

Flip-flops use the cells' reset inputs but not the enables. All 8 cells of a tile share both, and with enables there
are too many different combinations to place.

### Consequences

- Good: three protocols at once on the unchanged chip.
- Bad: the I2C bus pauses while its byte is sent, so I2C and UART out take turns. UART in and SPI go on meanwhile.
- Bad: 10 cells are left.

### Confirmation

2026-12-22, through the chip's pins with the design loaded as a bitstream:

- 3 of 3 cocotb tests at 115200 baud: 126 bytes UART to SPI while I2C reads go out by UART (in 68 of 126 SPI bursts all
  three buses were busy), a sender 3% too slow and too fast, and a missing I2C target.
- The same tests on the post-layout netlists of the chip and all tiles, zero delay, with all flip-flops starting at 0 and at 1.
- 52 cells (54 in the bitstream, with constants), 57.6 MHz at the slow corner, best of 32 placements.
- 7 of 7 injected bugs noticed.

## Affected Files

- `blocks/pio/docs/integration/fabulous_2_3/bridges/three_protocols.v`, `run.sh`
- `blocks/pio/docs/integration/fabulous_2_3/tt_top/cocotb/test_three.py`
- `common/verif/tt_tb.v`: one-bit handles for `ui_in` and `uo_out`
