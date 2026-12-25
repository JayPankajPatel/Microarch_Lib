---
status: accepted
date: 2026-12-24
---

# 0045. The UART for CAN requests has hardware flow control

## Context and Problem Statement

In `can_from_sram` (ADR 0044) one character may wait in the UART's PIO while the frame before it is on the bus. The rule for a host was: send the next one
when `uo_out[3]` falls. An outside review sent three requests by that rule and got frames 0, 1 and 6 instead of 0, 1 and 2, on RTL and on the netlist.

The pad falls when the first character is taken. The second one is then still inside the PIO, which must hand it over, jump back and see the line high
before it can notice a start bit. That takes up to three ticks of 1/8 bit. A start bit that comes earlier is missed, and the next falling edge
inside the character is taken for it. How does the host know when the PIO can hear it?

## Considered Options

1. Another rule for the same pad: one request at a time, or a pause after the pad falls.
2. A "ready" pad from the logic cells.
3. `RTS_n` from the PIO that receives, on one of its three unused pins.

## Decision Outcome

Chosen: **option 3**, as a new program `uart_rx_rts.pio`. `RTS_n` goes low after the PIO has seen the line high, just before it waits for a start
bit, and high when one came. A host's CTS input needs nothing else.

Option 1 is easy to get wrong: with a character waiting, the pad is low for between 1 and 54 clocks, so a host that looks now and then misses it. Option 2 has
no cells to spare, and the cells cannot see where the PIO is in its program.

### Consequences

- Good: no logic cell, and the same placement and wires. The bitstream differs from the one before only in this PIO's program and pin map.
- Good: the program is 12 of 16 instructions and samples at the same times as `uart_rx.pio`, which the other designs keep.
- Bad: one more wire to the host, and a pull-up, because the pin is off until the design runs. A host without CTS sends one request at a time.
- Bad: the first character must wait for `RTS_n` too. The receiver needs about 5 ticks (270 clocks) after loading.

### Confirmation

2026-12-24, netlist `d13f4076…` as in ADR 0043, `can_from_sram` with seed 51:

- `test_uart_rx_rts_never_loses_a_character` on the PIO model: three clock dividers, up to 14 delays of the host each. It fails if `RTS_n` falls before the line was seen high.
- `many_requests_with_rts` through the chip's pins: 40 random requests as fast as `RTS_n` allows, while another node wins arbitration and 30% of the
  frames get no ACK. Every request is sent once and in order. The old bitstream fails it.
- `test_can_memory.py`, 11 tests: 33 of 33 on RTL and 33 of 33 on the netlist at 500 kbit/s, and 22 of 22 on RTL at 1 Mbit/s and 40 MHz with the same placement.
- Slow corner, timed again from the new bitstream: 18.6 ns on the longest path, 20 allowed.

## More Information

Changes the host's rule in ADR 0044, whose test for all orders of two slots also lacked slot 0 after slot 7. It has it now.
