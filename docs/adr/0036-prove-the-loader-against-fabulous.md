---
status: accepted
date: 2026-12-22
---

# 0036. The bitstream loader is proven against FABulous's own configuration logic

## Context and Problem Statement

The chip loads its bitstream with our own SPI loader (ADR 0032). A wrong idea of the frame
format would brick every chip, and tests only show the bitstreams that were tried. A proof
needs a reference, and a reference written by the loader's author can share its mistakes.

## Considered Options

1. Tests only.
2. A proof against our own second description of the format.
3. A proof against the logic FABulous generates for its own fabrics.

## Decision Outcome

Chosen: option 3. `ConfigFSM.v`, `Frame_Select.v` and `Frame_Data_Reg.v` are copied unchanged
to `blocks/pio/verif/formal/fabulous/`. The loader's strobes must equal theirs on every clock,
and the data whenever a strobe is on. Two parts have no FABulous counterpart and are ours:
turning SPI pins into words, and staying locked after the end word.

- The loader proof assumes nothing about the pins. Its rules hold after the first reset.
- The chip proof replaces the fabric with one whose outputs are free, so it covers every
  bitstream and design. It assumes only that `rst_n` is low at the first clock edge.
- Its clock counts are those of the timing diagrams `blocks/pio/docs/waveforms/chip_*`.
- Both proofs live beside the chip's files, in `tt_top/verif/formal/`, not in the block's
  `verif/formal/`: they need modules that are not in `Bender.yml`, whose `formal` target takes
  every bind file of a block by wildcard.
- Covers show that what the rules talk about can happen. A whole load is over 300 clocks, too
  far for a free search, so for those the pins send one fixed short bitstream.
- `scripts/check_mutants.py` puts bugs in the design one at a time; the proof must stop passing.

### Consequences

- Good: the format is checked against its source, for every possible bitstream.
- Bad: proven is the RTL with whole clocks. Gate delays, metastability on the pins and the
  content of a bitstream file are outside it; layout checks and simulation cover the first
  and last.
- Bad: a new FABulous version needs new copies.

### Confirmation

2026-12-22:

- Loader: 22 asserts (11 rules, 11 helpers) proven by k-induction; 6 covers reached, up to a frame
  written and the load completed (clock 328).
- Chip: 17 asserts (15 rules, 2 helpers) proven by k-induction; 3 covers reached, up to a second load
  after a reset (clock 326).
- Injected bugs: 24 of 24 noticed in the loader, 20 of 20 in the chip's top. About half give a
  counterexample; for the rest the induction no longer closes. The first runs missed one each:
  an asynchronous reset, and swapped SCK and MOSI. Both now break a rule.
- `pixi run run-formal`: all five proofs of the library pass, in about 3 minutes.

## Affected Files

- `blocks/pio/verif/formal/fabulous/`
- `blocks/pio/docs/integration/fabulous_2_3/tt_top/verif/formal/`: `test_spi_cfg/`, `test_tt_top/`
- `scripts/check_mutants.py`
