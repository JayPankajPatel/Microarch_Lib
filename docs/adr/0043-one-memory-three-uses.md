---
status: proposed
date: 2026-12-23
---

# 0043. The recorder's memory can also replay pins or belong to the loaded design

## Context and Problem Statement

The 512 bytes above the fabric (ADR 0039) only record. Two things are still missing: playing a
changed recording back onto a bus, and memory for a design. CAN, for example, spends a whole PIO on reading
its frame from an external memory. Both can use the same two memories, if the loaded bitstream
says who owns them.

## Decision Drivers

- `eFPGA.gds` and the tiles do not change. The memory can reach a design only through the 8
  general pads in and out, and pad in 0 stays the design's reset (ADR 0033).
- CAN needs 58 of the 64 logic cells, so using the memory must cost a design almost none.
- The strip's wiring under the memories is tight (ADR 0039). Added logic must be small.
- One access per clock: the memories have one port.

## Considered Options

Time in a replay entry:

1. The recorder's 8-bit floating-point code.
2. A plain count of clocks.

How a design uses the memory:

3. A stream: the address counts up by itself and can be set.
4. Random access: the design gives an address with every access.

## Decision Outcome

Chosen: **1 and 3**, approved by the owner on 2026-12-23.

- Option 2 needs an entry for every 255 clocks of silence: 21 for one bit of a 9600-baud UART. With
  option 1 it is 2. Codes above 31 clocks have gaps of up to 1/17, but an entry that
  repeats the levels adds its time, so any time can be made exact. All times up to 5,208 clocks need at most 3 entries.
  The entries of a recording can be replayed as they are; only the header is new, and a ring that wrapped is put in order.
- Option 4 needs cells to hold and count an address. What the designs need is in order: a frame, a table, a log.

### Who owns the memory

The bitstream's last word. Bits 8 to 0 are those of ADR 0039. A bitstream as FABulous builds it has 0 in bits 19 to 0, which
still means: record, without a trigger.

| Bits | Record | Replay | Memory for the design |
|---|---|---|---|
| 31:21 | not used | | |
| 20 | 1: last word | | |
| 19 | reserved, 0 | | |
| 18:11 | reserved, 0 | 12 open drain, 11 loop, others reserved | start address, a word 0 to 255 |
| 10:9 | 0 (3 is reserved and records too) | 1 | 2 |
| 8:7 | entries after the trigger | not used | not used |
| 6 | trigger edge, 1 rising | the same | not used |
| 5:2 | trigger source: 0 to 7 a PIO pin, 8 and up `uo_out[5]` | the same | not used |
| 1 | trigger on | wait for the trigger before the first entry | not used |
| 0 | fabric mode | not used | not used |

### Filling it: one command for both

The word `FAB0FABE` on the loader's pins writes the memory: 256 words of 16 bits from address 0, high bit first. That is
the order in which `FAB0FABD` reads it. It ends when `CS_n` rises. Then comes the bitstream, as always.

- It works only before a bitstream is complete (`done` low). After that the loader is deaf until the reset, as today.
- No frame strobe is active meanwhile, so the fabric's configuration cannot change.
- All pins stay off, as in ADR 0035.

### Replay

Entries 0 to 254 are exactly those of a raw recording: `{time[7:0], levels[7:0]}`. Word 255 is
`{oe_mask[7:0], last[7:0]}`: the pins to drive and the address of the last entry. Loop and open drain are in the
bitstream's last word, because word 255 has no bits left for them.

- **Time** is the wait before an entry, counted from the entry before it, or from the start. So an entry's levels stay for exactly
  `clocks(time of the next entry)`, for every code from 01 to FF. Recording a replay gives the same codes back.
- **Pins:** `oe = oe_mask`, `out = levels`. With open drain `oe = oe_mask & ~levels`, `out = 0`.
  Pins outside the mask stay with the PIOs, so a design can answer or listen meanwhile.
- **End:** the last levels stay until the reset. With loop, entry 0 follows the last one after entry 0's own time.

### Memory for the design

Read and write, a stream of 4 bits at a time through all 256 words. There is no header in this mode: word 255 is data like any other.

| Pad | Use |
|---|---|
| out 3:0 | 4 bits to write, or 4 bits of an address. Free for the design's own outputs while neither strobe is used |
| out 4 | write the 4 bits at the address, then count up |
| out 5 | next: count up |
| out 6 | set the address: shift out 3:0 into the word address from the right. Two strobes set all 8 bits, high ones first. The next 4 bits are the word's first |
| out 7 | rewind: back to the start address in the bitstream's last word, in one clock |
| in 0 | the design's reset, as always |
| in 4:1 | the 4 bits at the address |
| in 7:5 | `ui_in[7:5]`, free. `ui_in[4:1]` cannot be read in this mode |

**Order:** the high bits first, everywhere. The first 4 bits of a word are `[15:12]`, and pads out 3 and in 4 are the highest of the 4. That
is the order of SPI, CAN, `FAB0FABD` and `snapshot.data()`. The PIO's `rx_tdata` gives the *low* half of a byte
first, so bytes stored straight from it have their halves swapped, as in `uart_listener`. The host swaps them back.

After loading, the address is the start address and its bits are ready. Each strobe acts in every clock in which it is high. The bits at
the new address can be taken a fixed number of clock edges after the one that raised the strobe:

- next, set address, rewind: 4. They may come in every clock, and the results follow in the same order.
- write: 5, and only if no strobe comes in the clock after it. Until then the memory is busy writing.

### Edge cases

| Case | Rule |
|---|---|
| Time 0 | At the start: the levels come at once. Anywhere else: one clock after the entry before, the same as 1. Two entries cannot share a clock, and a recording has 0 only in its first entry. |
| Entries in successive clocks | Possible, also from the last entry back to the first. |
| Time FF | 507,904 clocks. In a recording it means "that or longer". |
| Loop | Give entry 0 the time that the last levels should stay. A recording has 0 there. |
| `last` = 255 | Counts as 254. Word 255 is never played. |
| First entry | A pin's level is there a clock before its enable, or it would drive the old level for an instant. |
| Reset during a replay | Only the enables go off, the levels stay (ADR 0040). |
| Two drivers | A pin is the player's or the PIO's for the whole run. With open drain the player never drives high, as I2C needs. |
| Data that looks like a command | After `FAB0FABE` everything up to `CS_n` high is data, `FAB0FAB1` too. |
| Too much, too little | Words after the 256th are ignored. An unfinished word is not written. |
| `FAB0FABE` during a read | The read ends first. |
| Strobes before the design is reset | Ignored until 16 clocks after loading. Until then the fabric's flip-flops are unknown and could write anywhere. |
| Several strobes in one clock | The first of rewind, set address, write, next. So the memory never gets two accesses. |
| Counting past word 255 | On to word 0, not to the start address. |
| `ui_in[0]` resets the design alone | The address stays. The design rewinds. |
| Chip reset | Nothing is written, except the recorder's header, and that only when it was recording. |
| `FAB0FABD` after any mode | Reads the memory as it is: after replay what was loaded, after a design what it wrote. The next design can use it too. |
| Memory never written | Unknown content, like after power-up. |

### Consequences

- Good: record, change, replay with one chip. CAN can give a PIO and 4 pins back.
- Good: a design can leave data for the next one.
- Good: a CAN transmitter that lost the bus starts its frame again with one strobe. It needs no cells for an address.
- Bad: one use at a time. A replay cannot be recorded by the chip that plays it.
- Bad: 4 of the 8 general inputs are gone while a design uses the memory, and `uo_out` shows its traffic.
  It is not hidden: that would put a gate into every output's path.
- Bad: a multiplexer in front of pad in 4:1 and behind the PIO pins. The delay of `spi_fault` has to be measured again.
- Bad: the layout has to be made and checked again.

### Confirmation

Not built yet. This record fixes the interfaces first. To be shown before it is accepted: unit tests against
a reference in Python, proofs, planted bugs, and the whole chip on RTL and on the netlist of a clean layout.

The fabric this is written for is that of the last layout, `eFPGA.gds` SHA-256 `febac62aa609398359b6404e7aa3cbb0f44ab9209fa1ab09ee8f33a87b3e737f`. It must be the same in the next one.

## Affected Files

- `docs/adr/0043-one-memory-three-uses.md`

Planned:

- `blocks/pio/rtl/`: a replay module and a stream module; `recorder.sv` stays as it is
- `blocks/pio/docs/integration/fabulous_2_3/tt_top/`: `spi_cfg.sv`, `gen_top.py`, `recorder_ram.v` (writes 4 bits with the memories' bit mask)
- `blocks/pio/sw/snapshot.py`

## More Information

Extends ADR 0039. Issues #29, #30 and #31.
