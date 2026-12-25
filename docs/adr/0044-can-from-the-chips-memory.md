---
status: accepted
date: 2026-12-24
---

# 0044. CAN from the chip's own memory, asked for over a UART

## Context and Problem Statement

`spi_to_can` (ADR 0037) fills the chip: 55 logic cells and both PIOs, one of them only to read the frame from an SPI
memory. ADR 0043 gives a design 512 bytes on the chip. How does a CAN transmitter use them, and what is the freed
PIO good for?

## Decision Drivers

- The chip is frozen. Only bitstreams and host software may change.
- 64 logic cells. The SPI PIO also did work that cells must do now: it counted the bits of a byte.
- A frame that lost the bus or got no ACK starts again, so its address must be found again.
- Eight cells share one enable and one reset wire, so few different ones fit.

## Considered Options

How a frame is found:

1. One frame, at the start address. `rewind` finds it again.
2. Several, with the address of the current one in registers.
3. Several, with the frame's number sent as the address, twice the same 4 bits.

Who asks for a frame:

4. A pad (`go`), as in `spi_to_can`.
5. A character on a UART, in the freed PIO.

## Decision Outcome

Chosen: **3 and 5**.

- **The address costs no cells.** While no frame is on the bus, the "set address" strobe is simply high, and the pads show `{1, number}`.
  Two clocks of that make the address `{1, number, 1, number}`. So there are eight frames, 17 words apart, and a repeat finds its own. Option 2
  needs 5 to 8 registers and a sequence for the two halves. Option 1 needs a reset and a new fill for every new frame.
- **The request costs one cell.** The UART's PIO keeps a character until it is taken. So the number is not copied, and the character is taken when the
  frame was acknowledged. A second one may wait in the PIO meanwhile.
- The top bit of the 4 is "a request waits", so a host sees on `uo_out[3]` when a frame was acknowledged.

The CAN part is that of `spi_to_can`. `can_checks.py` holds both to the same tests.

### Timing through the pads

Writing this design showed a gap. `timing/fabric_sta.tcl` times the paths inside the fabric. A design that uses the memory also has paths out
through the pads into the chip's logic, and back. Nobody had timed those with a design loaded. `timing/pad_sta.tcl` now does, and the reset's
release with them. Slow corner, 20 ns allowed at 50 MHz:

| Design | Inside | To the memory or recorder | Back | Reset |
|---|---|---|---|---|
| `uart_memo` as in ADR 0043 | 18.1 | **24.3** | 11.7 | 20.4 |
| `uart_memo` now | 18.6 | 19.0 | 10.9 | 16.5 |
| `can_from_sram` | 18.5 | 15.3 | 14.7 | 18.6 |
| `uart_listener` | 9.1 | 12.1 | | 8.5 |
| `i2c_to_uart`, new placement | 17.9 | | | 18.7 (was 20.2) |
| `spi_to_uart` | 18.8 | | | **20.4** |
| the other six | 16.3 to 17.4 | | | 13.2 to 17.7 |

- `uart_memo`'s "next" strobe came from the PIO's ready output in one clock. Now a flip-flop sends it. Its 55 MHz in ADR 0043 was the inside only. At
  1.2 V and 25 C the old one took 15.3 ns, so it would have worked on a desk.
- `spi_to_uart` stays as it was. In the slow corner some of its registers may leave reset a clock after the others. A flip-flop for the reset fixed
  that but left no placement that reaches 50 MHz inside. At 1.2 V and 25 C it takes 12.7 ns.

### Unknown for ever with some placements

With 2 of 6 seeds tried, every register of `can_from_sram` stayed unknown in the netlist simulation. The reset's inverter is a lookup table with one input in
use. The others hang on whatever wire is the default, and there it was the output of registers that this inverter resets. The table gives the
same value for both states of an unused input, so the chip starts. A simulator that begins with unknown values never does.
The model stays as it is. The rule is: a bitstream counts only after the chip tests pass with it on the netlist.

### Consequences

- Good: a PIO and its four pins are free. One pin is the UART, three are not used.
- Good: CAN without a memory chip, eight frames chosen at run time.
- Bad: new frames need a reset, a fill and a load, about 1 ms. The host cannot write the memory while a design runs.
- Bad: a request for a slot without a frame sends whatever is there.
- Bad: at most one character ahead. A third is cut and may ask for a wrong frame; watch `uo_out[3]`.

### Confirmation

2026-12-24, on the chip as signed off (netlist SHA-256 `d13f4076…`, ADR 0043):

- 55 of 64 logic cells, 58 with constants. 54 MHz in the slow corner over all paths above (seed 51, best of 160 that also starts in the netlist simulation).
- `test_can_memory.py`, 10 tests: the six of `spi_to_can` (every length, stuffing corner cases, no ACK, lost arbitration, busy bus, error frames), every
  slot after every other, a request ahead, silence without one, and a request in every clock of a bit. On RTL and on the netlist after layout, three seeds.
- The same 10 at 1 Mbit/s and 40 MHz (`CAN_DIV` 1), RTL, two seeds.
- 10 of 10 injected bugs noticed.
- Found on the way: a request seen at the CAN sample left the memory 4 clocks at 1 Mbit/s, and it needs 5. The frame then came from the wrong slot. Now
  it is seen when a bit goes out, a whole bit earlier.

## Affected Files

- `blocks/pio/docs/integration/fabulous_2_3/bridges/`: `can_from_sram.v`, `uart_memo.v`, `run.sh`
- `blocks/pio/docs/integration/fabulous_2_3/timing/pad_sta.tcl`
- `blocks/pio/docs/integration/fabulous_2_3/tt_top/cocotb/`: `can_checks.py`, `test_can.py`, `test_can_memory.py`
- `blocks/pio/sw/can_slots.py`

## More Information

Builds on ADR 0037 and 0043. Issue #33. ADR 0045 replaces the rule for sending the next request.
