# PIO hard primitive — design (2026-12-21)

A programmable I/O sequencer for the Jane Street Protocol Emulator eFPGA
(IHP CMOS5L, 8x4 Tiny Tapeout tiles, about 1.0 mm² nominal per the rules page;
design freeze 2027-01-18).
It is one hard BEL in the user's own FABulous fabric, next to `LUT4AB`, and
successor to `pio_seq_prim` (`Tracked_FPGA_experiments/.../Tile/PIO_SEQ2/`,
an 8-bit, UART-TX-only ISA). Mandatory protocols: UART, SPI, I2C.

Decisions: ADR 0030 (ISA), ADR 0031 (core contract). This doc is the spec
both argue from; `blocks/pio/sw/pio_model.py` is the normative executable
form, and the RTL is diffed against it cycle for cycle.

## 1. Survey (GitHub, 2026-12-20)

| Source | What it is | What was taken |
|---|---|---|
| [lawrie/fpga_pio](https://github.com/lawrie/fpga_pio) (BSD-2, 325★) | Verilog RP2040 PIO clone from the spec, with uart/spi/ws2812 programs and an assembler | Semantics of side-set, delay, WAIT polarity, blocking PULL/PUSH, and the program style |
| [buncram/cram-soc `rp_pio`](https://github.com/buncram/cram-soc) (CERN-OHL-W-2.0) | bunnie's taped-out fork of lawrie's (same submodules, +fractional divider, side_pindir, threshold-0 = 32, stall flags) | The open-drain-via-pindirs need for I2C. bunnie found the full clone "surprisingly large" on an XC7A100 and shipped BIO instead |
| [jgpeiro/axi_pio_cocotb](https://github.com/jgpeiro/axi_pio_cocotb) | lawrie-style PIO with an AXI bus and per-module cocotb tests | Test layout only (its bus layer doesn't apply to a BEL) |
| Competition entries: [PEX](https://github.com/shadow30812/tt-pex-jsc) (Apache-2.0), [PEmu](https://github.com/devanandanj/protocol-emulator-asic), [pinscript](https://github.com/LOVE4KIMCHAEWON/pinscript-asic) (Apache-2.0), [nano-pio](https://github.com/bovi/ttgf26c-nano-pio) | Small custom-ISA protocol engines, programs in SRAM or loaded over SPI | Verification pattern: custom ISA + golden model + cycle-for-cycle RTL diff + own assembler |
| [NathanY3G/rp2040-pio-emulator](https://github.com/NathanY3G/rp2040-pio-emulator) | Python RP2040 PIO emulator | Not used (custom ISA chosen); would have been the golden model for an RP2040 encoding |

**Clean room.** Ideas only; no code was copied. cram-soc is reciprocal and
several entries have no license.

## 2. Budgets (measured, `Tile/PIO_SEQ2/`)

- **Config bits**: a tile has 640 (`MaxFramesPerCol=20` × `FrameBitsPerRow=32`).
  PIO_SEQ2 uses 568 of them: 2 BELs × 80 = 160 BEL bits, leaving about 408
  for the switch matrix. That gives ~**232 BEL bits** for a single-BEL tile.
  Exceeding it means raising `MaxFramesPerCol` fabric-wide, at ~31 µm² per
  latch bit.
- **Ports**: the tile generator allows at most 32 BEL inputs and 8 outputs
  through the switch matrix.

| | bits |
|---|---|
| `prog` 16 × 12 | 192 |
| `div` | 12 |
| `map` | 16 |
| **total** | **220 ≤ 232** |

## 3. Ports

| Port | Dir | Width | Route |
|---|---|---|---|
| `UserCLK` / `clk` | in | 1 | shared external clock |
| `rst_n` | in | 1 | switch matrix (sync, active low) |
| `en` | in | 1 | switch matrix |
| `tx_tdata` | in | 11 | switch matrix |
| `tx_tvalid` | in | 1 | switch matrix |
| `rx_tready` | in | 1 | switch matrix |
| `tx_tready` | out | 1 | switch matrix |
| `rx_tvalid`, `rx_tlast` | out | 2 | switch matrix |
| `rx_tdata` | out | 4 | switch matrix |
| `irq` | out | 1 | switch matrix |
| `pin_in`, `pin_out`, `pin_oe` | in/out/out | 4 each | `EXTERNAL`: straight to pads, off the switch matrix |
| `prog`, `div`, `map` | in | 220 | `ConfigBits` (FABulous `BelMap`) |

Switch-matrix totals: **15 inputs ≤ 32, 8 outputs ≤ 8**. The PIO acts as the
I/O block for its four pins. RX values leave the tile as 4-bit beats, low
nibble first, with `rx_tlast` on the last beat, because an 8- or 9-bit
parallel RX bus would exceed the 8-output cap (the same "serialize RX"
lesson the wiki records for the PIO_SEQ experiments).

## 4. ISA (frozen by the gate in §6)

Word layout (IW = 12):

```
[11:9] op | [8] side-set value (map.sideset_en) / delay bit 2 | [7:6] delay | [5:0] arg
```

| op | mnemonic | arg | effect |
|---|---|---|---|
| 0 | `jmp [cond,] addr` | `cond[5:4]`, `addr[3:0]` | cond: 0 always, 1 `!x` (x==0), 2 `x--` (jump if x≠0; x decrements regardless), 3 `pin` (synced `jmp_pin` high) |
| 1 | `wait pol pin n` | `pol[5]`, `n[1:0]` | stall until synced `pin[n] == pol` |
| 2 | `in src, n` | `src[5:4]`, `n-1[2:0]` | src: pins (from `in_base`, wrapping) / x / y / null. LSB-first: fill at bit `isr_cnt`. MSB-first: shift left. `isr_cnt += n`, saturating at ISR_W |
| 3 | `out dst, n` | `dst[5:4]`, `n-1[2:0]` | dst: pins (from `out_base`) / pindirs / x / null. LSB-first: `osr[n-1:0]`, shift right. MSB-first: `osr[TX_W-1 -: n]`, shift left |
| 4 | `set dst, imm4` | `dst[5:4]`, `imm[3:0]` | pins (`set_count` pins from `set_base`) / pindirs (all 4, absolute) / x / y |
| 5 | `push`/`pull [noblock]` | `pull[5]`, `block[4]` | pull: OSR ← `tx_tdata` when `tx_tvalid` (`tx_tready` high while issuing). push: RX hold ← ISR, then ISR cleared, as ⌈isr_cnt/4⌉ beats; blocks while beats are pending (noblock drops the value) |
| 6 | `irq` | — | one-cycle `irq` pulse |
| 7 | `nop` | — | — |

Empty program slots are word 0, which is `jmp 0`, so a short program that
runs off its end restarts. The pc is 4 bits and wraps from 15 to 0.

**Map** (`pio_map_t`, 16 bits, MSB first): `sideset_en, open_drain,
out_lsb_first, in_lsb_first, sideset_pin[2], out_base[2], in_base[2],
set_base[2], set_count_m1[2], jmp_pin[2]`.

**Timing.** `tick = (div_cnt == 0)`. `div_cnt` reloads `div` on a tick and
counts down otherwise, so the SM advances every `div+1` cycles. A tick with
`delay_cnt ≠ 0` only decrements it. Otherwise the instruction at `pc` is
*issued*:
1. Side-set is applied, and wins over the instruction's own write to the same pin.
2. The instruction either stalls (re-issued on the next tick) or executes and loads `delay_cnt`.

Stall causes:
- WAIT condition not met
- blocking PULL with no `tx_tvalid`
- blocking PUSH while RX beats are pending
- **hardware clock stretching**: in open-drain mode, a side value of 1 (release) while the synced side pin still reads 0

**Pins.** `pin_in` passes through a 2-flop synchronizer. With `open_drain`
set, every PINS write (OUT, SET, side-set) writes `pin_oe = ~value` and
leaves `pin_out` (reset 0) alone, so an I2C program uses natural values
(1 = release). PINDIRS writes are always raw. Pins reset to `oe = 0`. A
program must write pin values *before* enabling the pins as outputs; doing
it the other way round produced a one-tick CS/TX glitch, which the gate
caught.

**`en`.** While low, pc/x/y/osr/isr/delay/div are held at reset values,
pins hold their state, and RX beats keep draining.

## 5. Programs (`blocks/pio/sw/programs/`)

| Program | Instructions | Fabric word |
|---|---|---|
| `uart_tx` | 9 | `tdata[7:0]` = byte. SM tick = 8× baud |
| `uart_rx` | 8 | — (pushes 8 bits). SM tick = 8× baud |
| `spi_mode0` | 13 | `tdata[10:3]` = byte, `tdata[2]` = last byte of burst. SCK = tick/8 |
| `spi_mode1`, `2`, `3` | 13 | as `spi_mode0`, other clock polarity and phase |
| `i2c_master` | 15 | `tdata[10:3]` = byte, `[2]` = ack-slot value, `[1]` = end after this byte, `[0]` = end with repeated START (1) or STOP (0). Pushes `{byte, ack}` (9 bits) |

**I2C repeated START.** A word with `[1]` = 1 ends the transaction after its
byte. `[0]` is then driven onto SDA while SCL is low: 0 makes the usual STOP,
1 leaves SDA released, so SCL rises with SDA high and the jump to idle makes
the next word's START a repeated START (no STOP between). Sr is legal only
after a byte whose ack slot was released (a write, or a NACKed last read),
as the I2C spec requires; SCL is high at least 10 ticks before SDA falls.

## 6. ISA gate (passed 2026-12-21)

`blocks/pio/verif/model/tests/` (pytest, also run by `pixi run run-regression`):

- `test_pio_asm.py`: encodings.
- `test_pio_model.py`: per-feature semantics.
- `test_pio_programs.py`: all four programs against cycle-level counterparts in `pio_bus_models.py`. Coverage:
  - UART TX/RX at div 0 and 3
  - SPI full duplex with two bursts
  - I2C write, read, address NACK, clock stretching (13-cycle hold) and back-to-back transactions
- Fit checks: the depth fits, and config bits come to 220 ≤ 232.

## 7. Integration (follow-on, after this block)

- **`PIO_SEQ3` tile**: `pio_bel.sv` exposes FABulous-style ports. `prog`/`div`/`map` come from `ConfigBits` through a `BelMap` attribute: 220 bits, contiguous, in the order prog, div, map. The pins are `EXTERNAL`, and the BEL is the tile's only one.
- **Before hardening, confirm**:
  - the real `NoConfigBits` stays ≤ 640 with 15 inputs / 8 outputs on the generated switch matrix
  - Yosys handles the core's struct ports, or the wrapper flattens them
- **Live reprogramming** through `Fabric/ConfigFSM.v` frame writes (wiki pivot decision log) needs `en` low during the write. That way the SM is held and can't glitch mid-instruction while the program changes.

### 7.1 Scratch integration result (2026-12-21, ADR 0031)

- **Config bits**: the generated PIO_SEQ3 tile has `NoConfigBits` = 618 of 640. 15 switch-matrix inputs and 8 outputs, `MaxFramesPerCol` unchanged at 20.
- **Struct ports**: native Yosys handles them. FABulous parsed `pio_bel` and synthesized the tile.
- **Frontend-portable subset**: the RTL needed rewrites first. The subset and the reasons are in ADR 0031.
- **Bitstream and fabric simulation**:
  - The UART TX user design goes through `synth_fabulous` → nextpnr → bit_gen → `eFPGA_top` simulation.
  - The trace matches `pio_model.py` on every cycle.
  - bit_gen needs bit 0 of each BelMap vector named bare (`PROG=0, PROG_1=1, ...`); see ADR 0031.
  - One flow issue remains before real use: `copy_files` copies `*.v` files only.
- **Area** (pre-P&R cells, identical on sg13g2 and CMOS5L): `pio_bel` is 13,675 µm², against 7,086 µm² for PIO_SEQ2's two `pio_seq_prim`s.
