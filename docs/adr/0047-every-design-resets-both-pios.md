---
status: accepted
date: 2026-12-25
---

# 0047. Every design resets both PIOs, also one it does not use

## Context and Problem Statement

A PIO's registers have no start value, and two of them, `pin_out` and `pin_oe`, go straight to the chip's pins. Its reset comes from the fabric's
routing, through a multiplexer with four inputs. If a design does not use a PIO, nobody sets that multiplexer: all its bits are 0, which picks a
wire that may carry any signal of the design. If that signal is high while the chip holds pad 0 low (ADR 0033), the PIO is never reset. After a power-up it
can then drive its pins with random values as soon as the design starts. The bitstream loader cannot help: until then it only keeps the pins off.

A design made to provoke it, five logic cells that send pads of one PIO tile to the other, had this fault with each of 24 placement seeds. An FPGA
prototype cannot show it, because its registers start at 0.

## Considered Options

1. Give an unused PIO the design's reset when the design is built.
2. Load a design that resets both PIOs first, then the wanted one.
3. Let the chip reset the PIOs itself, or gate their pins with a bit of the bitstream.

## Decision Outcome

Chosen: **option 1**. `bridges/gen_top.py`, which writes the wrapper of every design, adds each PIO that the design does not name, with pad 0 as `rst_n`,
`en` low and an empty program. `run.sh` stops if a PIO is still unused after placement.

- **Option 2** works, but the user has to remember it after every power-up, and the design in between drives its own pins.
- **Option 3** needs a new layout of the PIO tile or of the chip. The layout is finished, and option 1 costs no logic cells.

`uart_listener` and `spi_fault` leave a PIO unused and were built before this. They are not affected, so their bitstreams stay as submitted, with the option
`--leave-idle-pios`.

### Consequences

- Good: a design's author does not have to know about this.
- Bad: it is a rule of our tools, not of the chip. A bitstream from another flow can still have the fault; `check_pio_reset.py` finds it.
- Bad: a used PIO must still get a real reset from its design. The check covers that too.

### Confirmation

2026-12-25:

- `cocotb/check_pio_reset.py` starts with every register unknown, loads a bitstream on the chip's RTL and tries all 128 levels of the other seven
  pads with pad 0 low. The provoking design fails with 64 cases. Built with the new wrapper, it passes with 8 of 8 placement seeds.
- The check's first version started both PIOs with all registers at 1. It passed a PIO whose reset is its own `rx_tlast`, which is low in that state
  but high with one beat left: from there the PIO is never reset and drives its four pins. Unknown start values catch it, with 4 of 4 seeds.
- All eleven designs pass as submitted.
- On the netlist after layout, with unknown start values and nothing forced, the provoking design leaves `uio_oe` at `XXXX0000` after loading. With the new
  wrapper it is `00000000`.
- `run.sh` with this change makes all eleven bitstreams bit for bit as before.
- `verif/model/tests/test_gen_top.py`: designs that use no, one and both PIOs, and one that only names them in comments.

## Affected Files

- `blocks/pio/docs/integration/fabulous_2_3/bridges/gen_top.py`, `run.sh`
- `blocks/pio/docs/integration/fabulous_2_3/tt_top/cocotb/check_pio_reset.py`
- `blocks/pio/verif/model/tests/test_gen_top.py`
