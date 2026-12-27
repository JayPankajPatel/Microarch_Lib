# PIO FPGA fabric: a chip that is reprogrammed for each protocol

Entry for Jane Street's Protocol Emulator ASIC competition: IHP CMOS5L, Tiny Tapeout 8x4 slot. The evidence here is simulation, proof, layout and one FPGA run; there is no silicon yet.

**A protocol gearbox:** one bitstream takes data in on one bus, builds the frame, and sends it out on another. The PIOs handle the timing, the logic cells handle the framing, and there is no processor.

For example `spi_to_can`, from an SPI memory to a CAN bus:

| Step | Done by |
|---|---|
| Read ID, length and data from the memory, SPI at 3.125 MHz | PIO 1 |
| Add the CRC-15 and the stuff bits, wait for an idle bus, give way in arbitration, check the ACK, send again if there is none | 55 logic cells |
| Send and sample each bit at 500 kbit/s | PIO 2 |

The bridges between UART, SPI and I2C need 7 to 27 logic cells, because the PIOs do most of the work there.

## What it is

![The fabric: logic tiles, PIO tiles, loader and recorder strip](figures/fabric.svg)

The fabric and the memories are drawn to scale. The boxes of the loader and the recorder only show roughly where they are: they are ordinary standard cells, spread around the fabric.

An FPGA whose fabric has programmable I/O engines (PIOs) as hard blocks, next to lookup tables. The [RP2040's PIO](https://magazine.raspberrypi.com/articles/what-is-programmable-i-o-on-raspberry-pi-pico) runs I/O programs beside a processor, and [PSoC's UDBs](https://infineon.com/cms/cn/design-support/tools/sdk/psoc-software/psoc-4-components/psoc-creator-universal-digital-block-udb-editor-guide) pair small PLDs with an 8-bit datapath; here the I/O sequencer is itself a tile of the FPGA, and one bitstream holds its program, the logic around it and the wires between them.

- **64 logic cells:** a 4-input lookup table and a flip-flop each.
- **2 PIOs:** each runs its own program of up to 16 instructions, held in the bitstream, on 4 pins.
- **A bitstream loader** over SPI. All pins stay off until the bitstream is complete.
- **512 bytes of memory** with three uses, chosen by the bitstream (ADR 0043): a recorder that watches the PIO pins and freezes around a trigger, a player that replays a recording or a changed one on the pins, or a stream of 4 bits at a time for the loaded design.

**Why both.** A processor shares one instruction stream between all protocols. Lookup tables alone run in parallel, but there are only 64, and a complete CAN controller (OpenCores) needs about 2,500. A PIO does the timing, shifting and pin control of a serial protocol in one tile. The logic cells then do what a PIO cannot, such as CRC and arbitration. That is how a CAN transmitter fits in 58 cells.

## Protocols shown

| Design | Protocols | Logic cells of 64 | Slow-corner limit |
|---|---|---|---|
| `spi_to_can` | SPI memory to CAN 2.0A at 500 kbit/s, transmit only, with arbitration and ACK | 55 (+ 3) | 58 MHz |
| `three_protocols` | UART (both directions), SPI and I2C, all at the same time | 52 (+ 2) | 56 MHz |
| `uart_to_spi`, `spi_to_uart` | UART, SPI mode 0 | 7, 14 (+ 4, + 4) | 57, 53 MHz |
| `uart_to_i2c`, `i2c_to_uart` | UART, I2C with clock stretching and repeated START | 16, 16 (+ 4, + 5) | 59, 53 MHz |
| `i2c_to_spi` | I2C, SPI mode 0 | 27 (+ 5) | 58 MHz |
| `uart_listener` | listens to a UART line and records up to 510 bytes of it | 0 (+ 2) | 82 MHz |
| `spi_fault` | corrupts one chosen bit of a passing SPI write | 24 (+ 2) | 61 MHz |
| `uart_memo` | keeps what a UART line says in the chip's memory and says it again on request | 19 (+ 2) | 52 MHz |
| `can_from_sram` | CAN 2.0A as above, without a memory chip: a UART character sends one of eight frames in the chip's memory | 55 (+ 3) | 53 MHz |
| `ethernet_from_sram` | 10BASE-T Ethernet, transmit only: whole frames from the chip's memory with checksum and link pulses ([more](integration/fabulous_2_3/README.md#ethernet-whole-frames-at-10-mbits)) | 60 | 64 MHz |
| `cpu_fuzzer` | fuzzes a processor against a good one and logs where they differ: 12 faults in a RISC-V core, in simulation and with the chip emulated on an FPGA ([more](integration/fabulous_2_3/cpu_fuzz/README.md)) | 58 | 64 MHz |

SPI modes 1 to 3 have PIO programs too. They are tested on the PIO itself, not in a design on the fabric. The designs run at 50 MHz, Ethernet at 40 ([one note on the reset of `spi_to_uart`](integration/fabulous_2_3/README.md#bridges-spi-and-i2c-on-the-fabric)); CAN reaches 1 Mbit/s at 40 MHz with another bitstream. "+" are cells that only supply constants.

`spi_fault` shows what a processor is too slow for: the data crosses the chip in 13.1 ns (slow corner, without pads), about half a clock. Flip-flops on the same chip take 40 to 60 ns, a 50 MHz processor at least 100 ns ([how these were found](integration/fabulous_2_3/README.md#changing-a-bit-while-it-passes)).

Five more protocols were drawn at random after the chip was finished, and work: [the blind draw](blind_draw/README.md).

Not done: receiving CAN, CAN error frames, USB, receiving Ethernet.

## Pins

All I/O is 3.3 V on the demo board. Until a bitstream is complete, only the loader's pins and `uo_out[1:0]` are used.

| Pin | Loading | With a design |
|---|---|---|
| `rst_n` | low for one clock edge or more: everything off, ready to load | the same |
| `ui_in[0]` | | the design's reset, active low |
| `ui_in[4:1]` | | general inputs 1 to 4 |
| `ui_in[5]`, `[6]`, `[7]` | `CS_n`, `SCK`, `MOSI` | general inputs 5 to 7 |
| `uo_out[0]` | header recognized | general output 0 |
| `uo_out[1]` | the recording, during a read | general output 1 |
| `uo_out[7:2]` | low | general outputs 2 to 7 |
| `uio[3:0]` | off | PIO, row 2 |
| `uio[7:4]` | off | PIO, row 1 |

| Design | `uio[3:0]` | `uio[7:4]` | General pins | Extra parts |
|---|---|---|---|---|
| `spi_to_can` | SCK, MOSI, MISO, CS_n | `[4]` TXD, `[5]` RXD | in 1 `go`; out 2 `sent`, 3 busy | SPI memory; pull-up on MISO; CAN transceiver with 3.3 V logic; a second CAN node to acknowledge; 120 ohm at each end of the bus |
| `three_protocols` | `[0]` SDA, `[1]` SCL | SCK, MOSI, MISO, CS_n | in 1 `en`, 2 UART in; out 2 no I2C answer, 3 UART out | I2C memory at address 0x50; pull-ups on SDA and SCL; SPI target; USB-UART adapter, 115,200 baud |
| `uart_to_spi`, `spi_to_uart` | SCK, MOSI, MISO, CS_n | `[4]` UART, 6.25 Mbaud | in 1 `en` | SPI target; pull-up on MISO; a UART partner that fast |
| `uart_to_i2c`, `i2c_to_uart` | `[0]` SDA, `[1]` SCL | `[4]` UART, 115,200 baud | in 1 `en` | I2C memory at address 0x50, pull-ups |
| `i2c_to_spi` | `[0]` SDA, `[1]` SCL | SCK, MOSI, MISO, CS_n | in 1 `en`, 3 and 2 register 0x28 to 0x2B; out 4 the target did not answer, 6 last bit of the byte written, 7 toggles per byte | I2C device at address 0x50, pull-ups; SPI target |
| `uart_listener` | | `[4]` the line, 115,200 baud, never driven | in 1 `en`; out 3 to 0 data and 4 strobe and 5 trigger (first byte) for the recorder | none |
| `spi_fault` | | | in 1 `arm`, 2 SCK, 3 MOSI, 4 CS_n, 5 invert or force low; out 3 MOSI to the target, 4 `hit`, 2 the flip-flops' copy | SPI controller and target, MOSI cut and led through the chip |
| `uart_memo` | `[0]` UART out, 115,200 baud | `[4]` UART in | in 5 `send`: low records, high sends from the start address; taken by the memory: in 4 to 1 the bits read, out 3 to 0 data, 4 write, 5 next, 7 rewind | none (a USB-UART adapter to test) |
| `can_from_sram` | `[0]` UART in, 115,200 baud; `[1]` `RTS_n` out: send a character only while it is low; the other two are not used | `[4]` TXD, `[5]` RXD | out 3 a request waits, 6 low during a frame; taken by the memory: in 4 to 1 the bits read, out 3 to 0 and 6 address, 5 next | CAN transceiver with 3.3 V logic; pull-up on `RTS_n`; USB-UART adapter with CTS |
| `ethernet_from_sram` | not used | `[4]` TD+, `[5]` TD- | taken by the memory: in 4 to 1 the bits read, out 5 next, 7 rewind | 40 MHz clock; line driver, resistors and transformer, never a cable directly |
| `cpu_fuzzer` | `[0]`, `[1]` the two answers | `[4]` data, `[5]` clock, 12.5 MHz | taken by the memory: in 4 to 1 the bits read, out 3 to 0 data, 4 write, 5 next | both processors behind `fuzz_target.v` |

`uio[3:0]` lists pins 0, 1, 2, 3 in that order, `uio[7:4]` pins 4, 5, 6, 7. Put a resistor in series with a pin that another device might drive as well. No Pmod is required.

## Loading a bitstream from the RP2350

On the host, make the bytes to send. A design's `.hex` is padded with zeros to 16 KiB, and the settings for the memory belong in its last real word; `chip_load.py` in `blocks/pio/sw` takes care of both:

```
chip_load.py uart_to_spi.hex out.bin                                 # record the pins
chip_load.py can_from_sram.hex out.bin --memory                      # the memory belongs to the design
chip_load.py uart_listener.hex out.bin --replay                      # play the memory on the pins
chip_load.py can_from_sram.hex out.bin --memory --from old.hex       # while old.hex is loaded
```

1. Start the clock: 50 MHz, `tt.clock_project_PWM(50_000_000)` in Tiny Tapeout's MicroPython.
2. Hold `rst_n` low for at least one clock edge, with `CS_n` high.
3. Release `rst_n`, wait at least 3 clocks (60 ns), then pull `CS_n` low. The reset passes two flip-flops, so the loader starts 2 clocks late. MicroPython is slow enough by itself.
4. Send all bytes of `out.bin` in order, and nothing after them: SPI mode 0, most significant bit first, at most a quarter of the clock (12.5 MHz at 50 MHz). 1,464 bytes, about 1 ms.
5. `uo_out[0]` goes high after the header. After the last word the design starts: the chip holds its reset for 16 clocks, then `ui_in[0]` controls it. Keep that high.
6. To change to another design, make its bytes with `--from` and the design that is loaded now (ADR 0041; 4,056 bytes). Then start again at step 2.
7. Optional for the first load after power-up: `--from` with the new design itself. The fabric's latches start with unknown values, which can form an oscillating loop inside; this file ends that partway instead of at the last word. No pin is driven either way.

**A reset aborts traffic** (ADR 0046). At the first clock edge that sees `rst_n` low, the chip starts to release its PIO pins. A change due at the same edge can still reach a pin briefly, also a pull-low on an open-drain line that was released. That last pulse has no guaranteed width.

- Before a reset, wait until a finite replay is over and other driven buses are idle, or make sure that the receiving device ignores the abort.
- If a partial edge matters in a looping or triggered replay, have another way to deselect or reset the receiver.

![Reset at power-up and while a design runs](waveforms/chip_reset.svg)
![The header and one frame](waveforms/chip_load.svg)
![The end word starts the design](waveforms/chip_start.svg)

**Your own design must reset both PIOs with `ui_in[0]`, also one that it does not use** (ADR 0047). A PIO that is never reset can drive its pins with random values after a power-up. Our `bridges/gen_top.py`, which writes the wrapper of a design, adds the PIOs that the design does not use; `check_pio_reset.py` tests any bitstream. None of the eleven designs above has the fault.

### The memory

Keep the clock running. Before reading or filling, hold `rst_n` low for at least one rising clock edge with `CS_n` high, release it and wait at least 3 clocks. While `rst_n` is low the loader hears nothing.

- **Read it, `SCK` at most an eighth of the clock (6.25 MHz at 50 MHz):** pull `CS_n` low and send `FAB0FABD`, SPI mode 0, first bit first. Keep `CS_n` low for another 4,096 `SCK` cycles and take `uo_out[1]` at each rising edge. Then raise `CS_n`. This works after any of the three uses. `snapshot.py` decodes a recording. A faster read can return wrong bits that look like a shorter recording ([why](integration/fabulous_2_3/README.md#recorder)); the memory keeps the right ones.
- **Fill it, `SCK` at most a quarter of the clock:** pull `CS_n` low, send `FAB0FABE` and 512 bytes, then raise `CS_n`. The bitstream follows, with no reset between.
- **Choose its use** with `chip_load.py`, which puts it in the bitstream's end word, the first address word with bit 20 set (word 366 of a plain load): bits 10 and 9 are the mode, 18 to 11 its options, 8 to 0 the recorder's settings and the trigger. `settings()`, `replay_settings()` and `memory_settings()` in `snapshot.py` make them. All 0 records without a trigger. Details: [ADR 0043](../../../docs/adr/0043-one-memory-three-uses.md).
- **Record, change, replay:** record with any design, read the memory, and let `blocks/pio/sw/bus_trace.py` invert one bit (`flip`; with `--select` for the chip select, bits count from the first one of that device) or move one edge (`move`). `copy` replays it unchanged; do not fill the memory with the recording itself, its last word would choose the pins. Fill the memory with its output and load a bitstream with `chip_load.py --replay`. In simulation an SPI target then reads one bit differently, and a UART receiver shows by how much an edge may move (`test_perturb.py`).
- **Look at a recording:** `bus_trace.py vcd` writes a file for sigrok or PulseView. [Samples](traces/README.md), and what sigrok reads in them.
- **CAN frames:** `can_image()` in `blocks/pio/sw/can_slots.py`, then `can_from_sram` with `chip_load.py --memory`.

## Verification

| Level | What is checked | Result |
|---|---|---|
| Instruction set | Python model of the PIO runs all programs against bus models | `verif/model/tests` pass |
| PIO RTL | in lockstep with that model on every clock: UART, SPI modes 0 to 3, I2C, random programs | 9 of 9 |
| PIO netlist | the same tests on the netlist from another Verilog frontend (Yosys) | 9 of 9 |
| Loader | proven to write the fabric exactly as FABulous's own logic does, for any bitstream | proven, 37 of 37 injected bugs noticed |
| Chip | proven for every bitstream and design: pins off until loaded, reset, no write once loaded | proven, 49 of 49 |
| Recorder | proven: order, freeze, one entry per change | proven, 26 of 26 |
| Replay, and memory for a design | proven: every entry, wait and address | proven, 23 of 23 and 21 of 21 |
| PIO UART | proven against OpenTitan's receiver and transmitter, any data, any gap | proven, 20 of 20 |
| Whole chip, RTL | 50 tests, each alone, 3 random seeds: bitstreams loaded through the pins; UART, SPI, I2C and CAN partners from published packages | 150 of 150 |
| Whole chip, after layout | the same tests and seeds on the netlist, zero delay, unknown start values | 150 of 150 |
| Pads | the same tests on RTL with 10 ns from output to input of the PIO pins, 1 seed | 50 of 50 |
| Swapping designs | all 121 pairs of our eleven designs, with the safe order; and a proof that the fabric cannot invert a signal while its tables are off | 121 of 121, proven |
| Layout | Tiny Tapeout's build and precheck, run locally and on GitHub with the same layout as result; power traced in the GDS, supply drop, current density | clean, 10 of 10, 10.7 mV, at most 87% of the limit |

**Not verified:** silicon, a real board or bus, and simulation with real gate delays. The chip was emulated on a Kintex UltraScale+ card on 2026-12-25: 13 of 13 tests passed, covering the memory, the bridges, CAN, record and replay. The chip's top level, loader and recorder were the submitted source. The fabric's configuration latches became flip-flops and the SRAMs were built from the vendor's simulation model. In those tests the SPI, I2C and CAN partners were software models on the host, which also stepped the clock. One design, `spi_to_uart`, also ran by itself at up to 62.5 MHz against an SPI target on the FPGA, 100 of 100 runs. That is the FPGA's speed, not the chip's. `cpu_fuzzer` ran by itself at 50 MHz on 2026-12-26 and found the same 12 faults as in simulation ([output](evidence/cpu_fuzz_card.txt)). The card shows nothing about missing resets (its registers start at 0) or real wiring. No video exists yet.

The reasons behind each decision are in [`docs/adr/`](../../../docs/adr/README.md), 0030 to 0047. How to rebuild everything: [`fabulous_2_3/README.md`](integration/fabulous_2_3/README.md). Instruction set: [design document](../../../docs/design-specs/2026-12-21-pio-design.md).

## How AI was used

See "AI-Assisted Development" in the [repository README](../../../README.md#ai-assisted-development).
