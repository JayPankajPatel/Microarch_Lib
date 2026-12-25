---
status: accepted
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
| First entry | Its levels are there before any enable goes on, or a pin would drive the old level for an instant. No clock is lost: the player reads the header and entry 0 while the design is held in reset. |
| Trigger | Entry 0 with time 0 is on the pins with the 3rd clock edge that sees the pin's new level (two flip-flops synchronize it), or the 2nd that sees `uo_out[5]`. |
| Changing hands | In a replay all PIO pins stay off until the player has read which ones are its own. So a pin changes hands only while it is off. |
| Reset during a replay | Only the enables go off, the levels stay (ADR 0040). One exception: ADR 0046. |
| Two drivers | A pin is the player's or the PIO's for the whole run. With open drain the player never drives high, as I2C needs. |
| Data that looks like a command | After `FAB0FABE` everything up to `CS_n` high is data, `FAB0FAB1` too. |
| Too much, too little | Words after the 256th are ignored. An unfinished word is not written. |
| `FAB0FABE` during a read | The read ends first. |
| Strobes before the design is reset | Ignored until 16 clocks after loading. Until then the fabric's flip-flops are unknown and could write anywhere. |
| Several strobes in one clock | The first of rewind, set address, write, next. So the memory never gets two accesses. |
| Counting past word 255 | On to word 0, not to the start address. |
| `ui_in[0]` resets the design alone | The address stays. The design rewinds. |
| Chip reset | Nothing is written, except by a recorder that was recording: its header, and possibly one last entry in the clock before. |
| `FAB0FABD` after any mode | Reads the memory as it is: after replay what was loaded, after a design what it wrote. The next design can use it too. |
| Memory never written | Unknown content, like after power-up. |

### Layout

The first version did not fit: 7,050 places needed more wires than there are, and 624 were left after its logic had been made smaller. All
of them were in one place. Every wire to the right memory and to the PIO tile passes below the left memory, in a gap about 50 um high,
half of it taken by the power bars. The chip with only the recorder had filled that gap already. The final layout has 1 left, and none after detailed routing.

What made it fit is fewer wires through the gap, not fewer gates:

- **The loader's registers take their bits one by one.** Before, a common 32-bit shift register held each word, and buses took it
  to the address and data registers at the far ends of the chip. Now each of them shifts by itself, and the common one is gone. The two
  columns behind the gap have a copy of the 20 frame bits beside them, fed by one wire. The first bit of a word waits for
  the second, so a finished word stands still while its frame is written (`SCK` up to clk/4).
- **The recorder does the filling.** Its 16-bit shift register and its address counter are idle while nothing is loaded. The loader hands
  over single bits instead of 16 bits of data and 8 of address.
- **The memory with the low byte is the right one.** That byte is the pin levels, and the PIO pins are on that side.
- **One pin watcher** (`pin_watch.sv`) for recorder and player: synchronizers, trigger and the count of time.
- The memories' unused self-test inputs get the signal of the pin beside them instead of a constant from far away. `A_BIST_EN` and `A_BIST_CLK` stay 0.
  IHP's files allow it: with `A_BIST_EN` = 0 the datasheet's table says "No Operation" for every other self-test input, and all their
  setup and hold checks refer to `A_BIST_CLK`, so timing analysis lists these 52 pins as unconstrained. They do cost a little power, because the Liberty files' terms for
  them depend on `A_BIST_MEN` (1 here), not on `A_BIST_EN`: at most 0.07 mW per memory if every input changes in every clock. That is
  inside the 1 mW assumed for each (ADR 0032). In simulation, random and unknown values on them changed nothing in 200,000 random clocks.
- Synthesis for area (`AREA 0`), because the strip has time to spare at 50 MHz and no room.

The gap stays nearly full, so a small change of the source can need another placement density or synthesis strategy. Expect
to try several.

One rule came out of it. **The loader's state registers are a module that synthesis must keep** (`spi_cfg_state`). Otherwise `AREA` mixes the
synchronous reset into a counter bit, as `!(b | !b)`: 0 on the chip, but unknown forever in a simulation that starts with unknown
values, and then no test runs on the netlist. No choice of settings prevented it reliably. Its width is a plain number, 15, and `spi_cfg` stops with an error if another number of rows needs more or fewer bits.

Tried without success: other places for the memories (1,890 to 4,135), less dense placement (4,694 and more). Rejected on
paper: counters built as shift registers with feedback (LFSR). They save speed, not area, and an address must count in order.

### Faults found on the way

- **Reading at `SCK` = clk/4 gave a wrong first bit.** The memory's data came a clock too late, and the bit was what its output still held. The
  layout before this record has it too. Now the recorder reads word 0 ahead while nothing records (`first_bit_at_full_speed`).
  Later: that test has no pads in it. A real host reads at clk/8 at most ([why](../../blocks/pio/docs/integration/fabulous_2_3/README.md#recorder)).
- **Five of the bridges kept data in registers without a reset.** On the netlist their first byte could be unknown. Now all have one, on the
  flip-flops' reset pins, and their bitstreams are new.
- The netlist tests had not shown it, because they ran one after the other in one simulation. Each now runs alone.
- The pins of a replay open one clock after the player knows which are its own. Before, both changed in the same clock, and an enable could have pulsed.

### Consequences

- Good: record, change, replay with one chip. CAN can give a PIO and 4 pins back.
- Good: a design can leave data for the next one.
- Good: a CAN transmitter that lost the bus starts its frame again with one strobe. It needs no cells for an address.
- Bad: one use at a time. A replay cannot be recorded by the chip that plays it.
- Bad: 4 of the 8 general inputs are gone while a design uses the memory, and `uo_out` shows its traffic.
  It is not hidden: that would put a gate into every output's path.
- Bad: a multiplexer in front of pad in 4:1 and behind the PIO pins. `spi_fault` now takes 13.1 ns from pin to pin (slow corner) instead of 11.5.

### Confirmation

2026-12-24, on RTL and on the netlist of a clean layout.

- Unit tests against references in Python: 7 of the player, clock by clock, with every time code from 00
  to A0 and FF, and 5 of the stream with random strobes.
- Proven by induction, for all 255 entries, all times and all 1,024 addresses: 26 asserts on the player, 19 on
  the stream, 21 on the recorder with the host's fill, 29 on the loader, 46 on the chip with a fabric and a memory that may do anything. Every cover is reached.
- Injected bugs noticed: 23 player, 21 stream, 26 recorder, 37 loader, 49 chip.
- What the player and stream proofs assume about their surroundings is proven on the chip.
- Through the chip's pins (`cocotb/test_memory.py`): fill and read back with commands among the data; an SPI burst
  recorded, changed, and replayed to an SPI target clock for clock; an open-drain loop; a start by a pin; and
  `bridges/uart_memo.v` (19 logic cells, 55 MHz at the slow corner), which plays what the host left, stores what it hears and plays that.
- All 33 chip tests pass on RTL, and on the netlist after layout with gates everywhere: each alone, with three random seeds (99 of 99).
- Layout: LibreLane 3.1.0, Tiny Tapeout's precheck 10 of 10. No routing, antenna, slew, capacitance or fanout violation, layout equals
  netlist, 5.8 ns to spare at 50 MHz in the slow corner. Supply drop 10.7 mV, currents at most 87% of IHP's limits.
- The proofs found two faults: pin values changed once more when the enable went away early, and no rule
  noticed a read that went on during a fill. Writing them showed a third: masked pins changed hands without a guarantee that they were off.
  A fourth came with the recorder's fill: a read right after a full fill would have blocked the next one.
- The loader with its new registers is still equal to FABulous's own logic, on every clock and for any traffic (ADR 0032, 0035).

The fabric this is written for is that of the last layout, `eFPGA.gds` SHA-256 `febac62aa609398359b6404e7aa3cbb0f44ab9209fa1ab09ee8f33a87b3e737f`. It must be the same in the next one.

## Affected Files

- `blocks/pio/rtl/replay.sv`, `mem_stream.sv`, `pin_watch.sv` (taken out of `recorder.sv`), `recorder.sv`
- `blocks/pio/docs/integration/fabulous_2_3/tt_top/`: `spi_cfg.sv`, `gen_top.py`, `recorder_ram.v` (writes 4 bits with the memories' bit mask), `config.json`, `verif/formal/`, `cocotb/test_memory.py`; `bridges/uart_memo.v`
- `blocks/pio/verif/tb/test_replay/`, `test_mem_stream/`, `blocks/pio/verif/formal/test_replay/`, `test_mem_stream/`
- `blocks/pio/sw/snapshot.py`

## More Information

Extends ADR 0039. Issues #29, #30 and #31. ADR 0044 corrects the speed of `uart_memo`: 55 MHz leaves out the path to the memory.
