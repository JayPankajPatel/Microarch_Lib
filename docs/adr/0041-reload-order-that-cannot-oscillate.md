---
status: accepted
date: 2026-12-23
---

# 0041. A write order that swaps designs without an oscillating loop

## Context and Problem Statement

A reset does not clear the fabric's configuration latches, so a second design is written over the
first. Halfway, old and new can join into a combinational loop that oscillates. It draws
current, and it hangs a simulation. Of the 64 ways to go from one of our eight designs to
another or to itself, 19 hang with a plain load. Writing zeros first still hangs on every load of `three_protocols`.

## Considered Options

1. Document it and advise a power cycle.
2. Zeros first (`blank_first`).
3. An order of writes in which no loop can invert.
4. A reset for the configuration latches, in the tiles.

## Decision Outcome

Chosen: option 3, `tt_top/safe_reload.py`. It needs no change to the chip.

- To oscillate, a loop needs an odd number of inversions. Here only a lookup table can invert, or
  a wide multiplexer that selects between two tables. The carry chain and the PIO's paths cannot.
- With all tables 0, any mix of routing is safe.
- A table is spread over several frames, and half of one reacts to inputs that the whole one
  ignores. That is what broke option 2. So while tables change, every cell's output is taken from
  its flip-flop: a single bit per cell, which has no half states.
- Option 1 does not help: latches come up with unknown values after a power cycle too.
- Option 4 would cost area in every tile and a new fabric layout.

### Consequences

- Good: 1,014 words instead of 366, 2.6 ms at 50 MHz.
- Bad: the host must know which bitstream is loaded.
- Bad: the first load after power-up starts from unknown latches, so a loop can exist until it is
  complete, about 1 ms. Outside, nothing shows: until the end word all pins are off and the
  design is in reset (proven, `test_tt_top`).

### Confirmation

2026-12-23, RTL of the chip, loaded through its pins: 64 of 64 swaps complete with the safe order,
45 with a plain load, 56 with zeros first. `test_safe_reload.py` checks after every frame that no
half-loaded table is visible. The current that such a loop draws was not measured.

That nothing inverts in step 4 is proven, not only read off (`signoff/no_inversion.py`, Yosys SAT, on
the fabric's Verilog). For all ten kinds of block (seven switch matrices, logic cell, wide
multiplexer, PIO), and for every configuration and register content, raising inputs never lowers an
output while the tables and FF bits are 0. Such blocks can be joined in any way without an odd
number of inversions. Three planted inversions were noticed. The only inverter in the fabric is the
pad cell's `T_top = ~T`, which has no load on this chip. A loop without inversions can still hold
an old value until step 7; it does not oscillate.

2026-12-24, RTL of the chip with ADR 0043, ten designs (five with new bitstreams, `spi_fault` and
`uart_memo` added): 100 of 100 swaps complete with the safe order, 70 with a plain load, 80 with zeros first.

## Affected Files

- `blocks/pio/docs/integration/fabulous_2_3/tt_top/safe_reload.py`, `signoff/no_inversion.py`
- `blocks/pio/verif/model/tests/test_safe_reload.py`

Since 2026-12-24 the script is `blocks/pio/sw/safe_reload.py`, used through `chip_load.py --from`. The masks it needs are in `cell_masks.json`, so a FABulous build is not.
