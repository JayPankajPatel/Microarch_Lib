---
status: proposed
date: 2026-12-22
---

# 0035. Everything on the chip resets on the clock, the output pins included

## Context and Problem Statement

The PIO and the fabric's flip-flops have synchronous resets. The chip's top level and its
loader asserted theirs asynchronously (ADR 0032), so that a chip without a clock would
still switch its outputs off. That mix needs reset recovery checks in timing, a special
case in assertions sampled on the clock, and it hid a flaw: when `rst_n` fell, the loaded
design's reset followed up to one clock after the chip had stopped being loaded.

## Considered Options

1. Keep the asynchronous assert.
2. Synchronous resets only.
3. Synchronous resets, with the output pins also gated by the `rst_n` pin.

## Decision Outcome

Chosen: option 2. It replaces "reset asserts at once" in ADR 0032; the rest of 0032 stands.

- `rst_n` passes two flip-flops and then resets everything on the clock.
- Outputs are on only while both flip-flops and `done` are high. So they go off at the first
  clock edge with `rst_n` low, and a reset of a single clock edge cannot switch them back on
  before it has reached `done`.
- Option 3 was built first and dropped: its output gate is an asynchronous reset in all but name.
- The design's reset (pad 0, ADR 0033) is also gated by `done`, so the design is in reset
  whenever the chip is not loaded, without exception.

### Consequences

- Good: one kind of reset in timing, simulation and formal.
- Good: `rst_n` drives one flip-flop and nothing else.
- Bad: a low pulse on `rst_n` that misses every clock edge does nothing.
- Bad: without a clock, reset does nothing. At power-up the outputs are undefined until the
  first clock edge with `rst_n` low, so start the clock before anything else drives those pins.

### Confirmation

2026-12-22:

- `reset_works_at_any_length` (cocotb) fails on option 3 ("reset acted without a clock edge")
  and passes now, for resets of 1, 2, 3 and 6 clock edges. The other five chip tests pass.
- 9 of 9 runs through the pins pass on RTL and 16 of 16 on the post-layout netlists. Their
  outputs-off check (`as_efpga_top.v`) now starts right after the first reset clock edge.
- Layout: 0 DRC, LVS and antenna errors, 0 slew and capacitance violations; Tiny Tapeout's
  precheck, run locally, passes. Cells outside the fabric: 18,558 um² (18,726 before).
- Slow corner: configuration data reaches the last latch after 9.0 ns, strobes after 8.2 ns.

## Affected Files

- `blocks/pio/docs/integration/fabulous_2_3/tt_top/spi_cfg.sv`, `gen_top.py`, `tt_um_pio_fabric.v`, `as_efpga_top.v`
- `blocks/pio/docs/integration/fabulous_2_3/tt_top/cocotb/test_chip.py`
