---
status: accepted
date: 2026-12-22
---

# 0037. A CAN transmitter from two PIOs and logic cells

## Context and Problem Statement

Every design on the fabric so far used a protocol the PIO can do alone, so nothing showed what
the logic cells are for. The demo should need both, use a protocol the competition names, and
fit the chip as it is: 64 logic cells, no new tile.

## Considered Options

1. CAN 2.0A transmitter.
2. Low-speed USB.
3. 10 Mbit/s Ethernet transmitter.
4. An existing CAN core.

## Decision Outcome

Chosen: option 1. USB needs 104 cells. Ethernet fits (60 cells) but reaches about 36 MHz and needs
40, with nothing on the chip to supply a packet. The OpenCores CAN controller, which also receives, buffers and
filters, takes 2,508 LUTs and 1,457 flip-flops. Hardening it beside the fabric would add one fixed protocol, not
show one added after fabrication.

A PIO has no way to compute a CRC, and its 16 instructions leave no room for bit stuffing. It could send
a frame whose CRC and stuff bits a host has worked out beforehand, but then the host does the protocol. So
the PIOs do timing and the cells do the protocol:

- **The SPI PIO replaces a buffer.** It pushes each bit with its place in the byte and stalls SCK until
  the bit is used. The cells need no shift register, bit counter or FIFO.
- **One rule for everything that goes wrong.** If the bus differs from what we drive, start over. This
  covers a busy bus, lost arbitration, bit errors and error frames. A missing ACK restarts too.
- **The CRC register does three jobs.** It counts recessive bits while the bus is idle, holds the CRC,
  and shifts ones out as the CRC delimiter and ACK slot.
- **The memory's idle ones and the CAN idle level are the same value,** so the design skips ones and the
  first zero is SOF.

Every register has a reset. A first version left out those that settle by themselves. It passed in
RTL, but unknown values never cleared in the netlist simulation. The resets cost two cells.

Values that settle long before their use are registered, which leaves two LUTs between most registers.

### Consequences

- Good: a protocol on the competition's list, on the unchanged chip. 6 cells stay free: 55 hold the design and 3 supply constants.
- Bad: transmit only. No receiver, error frames, 29-bit IDs or hard synchronization. A node on a real
  bus should signal errors.
- Bad: it fills the chip. No second protocol runs beside it.
- Bad: the bus partner is `cocotbext-can` 0.1.0, new, by a single author and with no license stated. It is
  pinned, used only in tests and not copied. Its source was read, and its CRC gives the published check value (059E).

### Confirmation

2026-12-22, all through the chip's pins with the design loaded as a bitstream:

- RTL: 6 of 6 cocotb tests at 500 kbit/s (50 MHz) and at 1 Mbit/s (40 MHz). They cover every length, stuffing
  corner cases, repeats without an ACK, 15 lost arbitrations, 20 starts on a busy bus, and error frames.
- Post-layout netlists of the chip and all tiles, zero delay: the same 6 tests, with all flip-flops starting at 0
  and at 1.
- 55 of 64 cells, 61 MHz at the slow corner (post-layout tiles, best of 32 placements).
- 8 of 8 injected bugs noticed, one of them a missing reset.
- Not done: real transceiver and bus, gate delays in simulation.

## Affected Files

- `blocks/pio/sw/programs/can_bit.pio`, `spi_stream.pio`
- `blocks/pio/docs/integration/fabulous_2_3/bridges/spi_to_can.v`, `run.sh`
- `blocks/pio/docs/integration/fabulous_2_3/tt_top/cocotb/test_can.py`, `common/verif/tt_chip_tb.py`
