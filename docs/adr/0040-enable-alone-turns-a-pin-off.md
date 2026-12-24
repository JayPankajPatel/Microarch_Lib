---
status: accepted
date: 2026-12-23
---

# 0040. The enable alone turns a PIO pin off

## Context and Problem Statement

While no design runs, the chip forced both the value (`uio_out`) and the enable (`uio_oe`) of the
PIO pins to 0 (ADR 0032). In a reset both change at the same clock edge. If the value arrives
first, a pin that was high drives 0 for an instant before it lets go. The tests on the
post-layout netlist showed it on an SPI chip select. RTL cannot: there both arrive at once.

## Considered Options

1. Leave it. It is short, but how short depends on the layout.
2. A flip-flop, so that the value goes to 0 one clock after the enable, and comes one clock before it.
3. Gate the enable only.

## Decision Outcome

Chosen: option 3. Nothing outside the chip sees a value whose enable is off, so forcing it was
of no use. Option 2 works too, but adds hardware and delays the pins' start by a clock.

### Consequences

- Good: one signal changes, so nothing can race. Eight gates fewer.
- Bad: `uio_out` may hold any value while the pins are off. "Off" now means enable off.

### Confirmation

2026-12-23: `cocotb/test_pins.py` fails on the netlist of the layout before the change. The chip proof
now requires that the chip never changes a pin's value; a mutant that gates it again is noticed.
The new layout is clean and the test passes on its netlist, with the 13 others.

## Affected Files

- `blocks/pio/docs/integration/fabulous_2_3/tt_top/gen_top.py`, `cocotb/test_pins.py`
- `blocks/pio/docs/integration/fabulous_2_3/tt_top/verif/formal/test_tt_top/`
