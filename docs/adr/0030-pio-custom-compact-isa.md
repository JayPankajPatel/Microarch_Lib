---
status: accepted
date: 2026-12-21
---

# 0030. The PIO primitive uses a custom 12-bit ISA grown from `pio_seq_prim`, not RP2040 encoding or a full RP2040 clone

## Context and Problem Statement

The protocol-emulator eFPGA (Jane Street competition, IHP CMOS5L, 8x4
Tiny Tapeout tiles (about 1.0 mm²), freeze 2027-01-18) needs a programmable I/O hard primitive that speaks
UART, SPI and I2C. The existing BEL, `pio_seq_prim`, has an 8-bit ISA with
no input, side-set or open-drain support, so it only does UART TX. Its
program lives in `ConfigBits`, which cost area per bit (~31 µm² per latch).
Each tile has ~232 BEL config bits left over after the switch matrix
(measured from PIO_SEQ2: 640 − ~408). So the ISA's size (instruction width
× depth) is the deciding constraint, not RP2040 fidelity. The survey and
budgets are in `docs/design-specs/2026-12-21-pio-design.md` §1–2.

## Decision Drivers

- The config bits for the program plus divisor and pin map must fit ~232.
- UART TX/RX, SPI mode 0 and an I2C controller must each fit the program depth.
- I2C is open drain, and clock stretching is part of the protocol.
- Freeze in ~4 weeks, so toolchain and verification effort count.
- Clean room: several sources are reciprocal (CERN-OHL-W) or unlicensed.

## Considered Options

1. **Full RP2040 PIO clone** (4 state machines, 32×16 shared program memory, FIFOs, IRQs), as in lawrie/fpga_pio and cram-soc `rp_pio`.
2. **RP2040 16-bit encoding, one state machine, narrow datapath.** pioasm and the Python `rp2040-pio-emulator` (golden model) come for free.
3. **Custom compact ISA grown from `pio_seq_prim`**, with our own assembler and golden model.

## Decision Outcome

Chosen option: **3, custom 12-bit ISA**, chosen by the user (2026-12-21) and confirmed by the ISA gate.

- **Option 1 was rejected because it is too large.** bunnie reported the full clone "surprisingly large" on an XC7A100 and shipped a different coprocessor (BIO). Its 512-bit program memory alone is over twice the tile's BEL budget. The competition needs one engine per tile, not four.
- **Option 2 was rejected because it doesn't fit the budget.** 16 bits per instruction makes 16 entries cost 256 bits before the divisor and map, which is over 232. Narrowing the datapath does not shrink the encoding, and the RP2040 I2C program also depends on the CPU injecting instructions (`exec`), which has no fabric equivalent here.
- **Option 3 fits.** The gate shows all four protocols in 16 × 12 bits, 220 config bits in total.

The ISA (full table in the design doc §4) keeps `pio_seq_prim`'s shape (SET/OUT/WAIT/JMP X--) and adds what the three protocols need:
- `IN` and `WAIT pin`, for RX and sampling
- 1-bit side-set sharing a field with a 3-bit delay, so SPI's SCK toggles inside the data instruction
- blocking `PUSH`/`PULL` to valid/ready fabric ports
- JMP conditions `!x`/`x--`/`pin`
- an **`open_drain` map mode**: every PINS write drives `pin_oe = ~v`
- **hardware clock stretching**: a side-set release stalls until the synced pin reads high

Open-drain mode replaces the per-instruction `side_pindir` used by cram-soc, and the hardware stretching saves a WAIT on every I2C bit. Together they are what let I2C fit in 15 instructions.

### Consequences

- **I2C repeated START costs a TX bit, not instructions.** A first attempt with constant `set pins` sequences took 19 instructions. Instead, the end-of-transaction path drives SDA from the word's last bit (`out pins, 1`): 0 gives the STOP sequence, 1 releases SDA while SCL is low, so the STOP step is a no-op and the jump to idle makes a repeated START with no STOP between. The program stays at 15 instructions, and SCL is high for at least 10 ticks before the Sr's SDA fall (t_SU;STA). The rules page asks for nothing in I2C beyond suggesting 100 and 400 kHz, but of about 30 public entries checked on 2026-12-21, three advertise repeated START (tessera, Chameleon, ProtocolForge).
- **No existing PIO programs or pioasm.** `blocks/pio/sw/pio_asm.py` is the toolchain, and `pio_model.py` is both the golden model and the user's simulator.
- **Open drain is all or nothing** per state machine, which is fine for one protocol per engine.
- **The TX word is 11 bits** (I2C: data, ack slot, end flag, STOP-or-repeated-START), which costs 3 more switch-matrix inputs than 8 bits. MSB-first programs (SPI, I2C) take their byte from `tdata[10:3]`; LSB-first UART is unaffected.

### Confirmation

ISA gate, `blocks/pio/verif/model/tests/` (pytest): 81 passed on 2026-12-21. 83 passed after a two-engine UART loopback test was added (`uart_tx.pio` engine driving a `uart_rx.pio` engine at div 0 and 3). That test fails on a baud mismatch or a broken wire.
- Encodings and per-feature semantics are covered.
- UART TX/RX at div 0 and 3, and SPI full duplex across two bursts, all pass against cycle-level counterparts.
- I2C write, read, address NACK, back-to-back transactions and a 13-cycle target clock stretch all pass, with START/STOP counts checked.
- I2C register read with repeated START (85 passed after it was added): the target model logs the bus conditions in order and must see exactly S, Sr, P, with SCL high at least 4 ticks before the Sr. It failed (S, P, S) against the previous program.
- Program sizes are 9/8/13/15 out of 16, and config bits come to 220 ≤ 232.

RTL equivalence (lockstep diff), fabric integration and the real `NoConfigBits` (616/640) are confirmed under ADR 0031.

## Affected Files

- `blocks/pio/sw/pio_asm.py`
- `blocks/pio/sw/pio_model.py`
- `blocks/pio/sw/programs/*.pio`
- `blocks/pio/verif/model/pio_bus_models.py`
- `blocks/pio/verif/model/tests/*.py`
- `docs/design-specs/2026-12-21-pio-design.md`

## More Information

- Predecessor: `pio_seq_prim` (`Tracked_FPGA_experiments/.../Tile/PIO_SEQ2/`). Wiki: `protocol_emulator_asic/decision_logs/pio-architecture-pivot-instruction-sequencer-2026-09-19.md`.
- ADR 0031 covers the core's port and config contract.
