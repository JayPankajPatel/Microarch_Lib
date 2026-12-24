---
status: accepted
date: 2026-12-23
---

# 0039. A traffic recorder fills the empty strip above the fabric

## Context and Problem Statement

A 1724 x 139 um strip above the fabric (ADR 0032) was mostly empty, and no tile fits it. The chip
can talk on a bus but not show what happened on one, which is what reverse engineering and
debugging need first.

## Considered Options

1. Leave it empty.
2. A small processor.
3. An ADC or DAC.
4. A memory that records the pins.

## Decision Outcome

Chosen: option 4. A processor also needs memory there: SERV fits but only at 0.75 million
instructions per second, faster cores leave no room for their program. Tiny Tapeout's template
has no analog pins. Recording needs the chip's own clock, so nothing outside can replace it.

- **Always recording, as a ring.** 255 entries of 16 bits. A pin edge or the design can trigger a
  freeze 63 to 254 entries later; without a trigger the last 255 before the reset stay.
- **Raw or through the fabric.** Raw is one entry per change of the 8 PIO pins, with the time as a
  small floating-point number (10 ms range, at most 1/17 low). For more, the loaded design sends
  4 bits at a time on its pads and decides itself what is worth keeping.
- **No new pins.** Settings are unused bits of the bitstream's last word. After a reset the word
  FAB0FABD on the loader's pins makes `uo_out[1]` send the memory until `CS_n` rises.
- **The state survives the reset in the memory.** The recorder's registers all reset. In the reset
  clock it writes its pointer and flags to word 255, instead of keeping registers without a reset.
- **Two 256 x 8 memories.** The single 256 x 16 one is 119 um tall; above the power bars there is no
  room left to reach its pins.
- **Memories at the right end, 34 um above the bars.** In the middle they cut off the columns'
  configuration wires (5,500 routing violations); against the top edge or centred also fails.

### Consequences

- Good: listen, decode, answer and check with one chip. The fabric is unchanged.
- Bad: small. A few bytes of SPI in raw mode. Reading stops the design.
- Bad: one output is no longer silent before a design is loaded, only during a read.
- Bad: Tiny Tapeout calls its own way of powering these memories unproven in silicon.

### Confirmation

2026-12-23, on RTL unless said otherwise:

- 7 tests of the recorder against a reference in Python with random traffic; 6 through the chip's
  pins, one of them comparing decoded SPI bytes with what the bus partner saw while UART and I2C run too. The 15 older chip tests pass.
- Proven: 17 asserts on the recorder; 25 on the chip, 24 on the loader. 10 + 4 new covers reached,
  all four freeze lengths and the wrap included. Assumed: reset at the first clock edge.
- Injected bugs: 74 of 74 noticed by the three proofs.
- The proofs found two faults the tests had missed: a read and a write in one clock, and a read
  that started although `CS_n` had just gone high.
- Layout with Tiny Tapeout's own build (LibreLane 3.1.0): no DRC, LVS, antenna, slew or
  capacitance violations, 7 nets over the fanout guideline, precheck 10 of 10. 15 tests pass on
  its netlist (zero delay, IHP's unmodified cell models): CAN, three protocols,
  snapshots, pins in reset. Antenna repair needed more than the default 3 rounds.
- The netlist showed a fault the RTL hid: `rst_n` was also used in the next-state logic, and three
  registers stayed unknown in reset. The reset is now kept out of that logic.
- Fabric mode with a real design: `bridges/uart_listener.v` hands the PIO's received bytes to the
  recorder and uses no logic cell. 60 bytes of UART come back unchanged, and with the
  design's own trigger (`uo_out[5]`) the first 126 of 140 bytes are kept, on RTL and on the netlist.
- Not proven: the time in the entries (tests only).

## Affected Files

- `blocks/pio/rtl/recorder.sv`, `blocks/pio/sw/snapshot.py`
- `blocks/pio/verif/tb/test_recorder/`, `blocks/pio/verif/formal/test_recorder/`
- `blocks/pio/docs/integration/fabulous_2_3/tt_top/`: `spi_cfg.sv`, `gen_top.py`, `recorder_ram.v`, `cocotb/test_snapshot.py`, `verif/formal/`; `bridges/uart_listener.v`
