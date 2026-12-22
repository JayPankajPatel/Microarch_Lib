---
status: accepted
date: 2026-12-22
---

# 0033. The chip holds pad 0 low until the bitstream is loaded, so designs start reset

## Context and Problem Statement

The fabric's flip-flops have no start value. Loading a bitstream writes the configuration
latches only, so after power-up a design's registers are random until it is reset. A
commercial FPGA sets them during configuration, which also means that an FPGA prototype
of this fabric cannot show the problem. Until now every test bench drove the design's
reset pad itself after loading, and the chip relied on the user to do the same.

## Considered Options

1. Leave it to the user, and document it.
2. The chip drives pad 0 as the design's active-low reset while it loads.
3. Wire the unused asynchronous reset of the flip-flops in `LUT4AB` to "configured".

## Decision Outcome

Chosen: option 2. The fabric's pad 0 input is `ui_in[0]` gated by a 5-bit counter that
releases 16 clocks after the end word. Designs use pad 0 as `rst_n`, as all of ours
already do. After that the pad is an ordinary input again.

Option 3 is what an FPGA does and asks nothing of the user, but it means a new layout for
the logic tile and the fabric. Do it if those are redone anyway.

### Consequences

- Good: a loaded design starts by itself with `ui_in[0]` tied high.
- Bad: only designs that use pad 0 as their reset benefit; any other register that needs
  a start value must be reset from it.
- Bad: pad 0 cannot carry data in the first 16 clocks after loading.

### Confirmation

2026-12-22, `tt_top/`:

- With the design's reset and enable pads high from power-up, the old chip never starts (its pins stay
  unknown); the new one passes: 9 of 9 runs through the chip pins on RTL, 16 of 16 on the
  post-layout netlists (zero delay, flip-flops starting at 0 and at 1), and the cocotb tests (ADR 0034).
- Layout: 0 DRC, LVS and antenna errors, 0 slew and capacitance violations. Tiny Tapeout's
  precheck, run locally, passes. The cells outside the fabric grow from 17,988 to 18,726 um².
- Slow corner: configuration data reaches the last latch 8.9 ns after the write, and the frame
  strobes 9.0 ns after theirs, one clock (20 ns) later.

## Affected Files

- `blocks/pio/docs/integration/fabulous_2_3/tt_top/gen_top.py`, `tt_um_pio_fabric.v`
- `blocks/pio/docs/integration/fabulous_2_3/tt_top/run_sim.sh`, `run_gates.sh`, `cocotb/`
- `blocks/pio/docs/integration/fabulous_2_3/bridges/bridge_tb.v` (`+autoreset`)
