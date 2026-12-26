# Blind draw: protocols nobody chose

The question: can the finished chip speak protocols it was not designed around? If we picked them, we would pick easy ones. So this file and `draw.py` are committed first, a public random number then picks five protocols, and all five results are published, failures too. Issue [#39](https://github.com/JayPankajPatel/Microarch_Lib/issues/39).

## Pool

Every decoder of libsigrokdecode 0.5.3 (`0.5.3-unstable-2024-10-01` in nixpkgs) that reads pins: 68. Left out are 28, each by one of these rules:

1. **No message to check:** sigrok tags it `Util` or `Encoding`, or it only shows levels or counts steps.
2. **Shown already:** UART, SPI, I2C and CAN, and `st7735`, which is SPI with one more wire.
3. **Studied for this chip before:** USB signalling was sized, and JTAG, SWD and PS/2 were estimated. (10 Mbit/s Ethernet was sized too; sigrok has no decoder for it.)
4. **More than 8 signals:** the chip has 8 PIO pins.
5. **A message longer than one second:** it cannot be simulated. This is DCF77, one minute.
6. **Only a wrapper** around protocols that are in the pool.

40 are left. Some are probably too fast or too large for this chip, such as FlexRay, SD cards and USB Power Delivery. They stay in. `draw.py --check <decoders folder>` compares both lists with sigrok.

Not everything about the pool is new to us. Before the fabric was fixed we sized general blocks, such as a Manchester encoder and CRCs, and noted which protocols use them (DALI, RC-5, 1-Wire, SD cards). WS2812 came up as an example program of other PIOs. None of the 40 has been programmed or fitted on this chip.

## Draw

- Random number: [drand](https://drand.love/) "quicknet", round **35161012**, due 2026-12-26 12:00:00 UTC. Nobody knows it before then, and anyone can look it up later.
- Order the pool by SHA-256 of `<randomness>:<sigrok's name>`, randomness in lowercase hex.
- Take the first five, at most one for each first tag in sigrok. Otherwise four could be infrared remotes.
- One draw. No second one, no swaps, no additions. `draw.py --fetch` repeats it.

The commit with this file must be on GitHub before that time. If it is not, the round moves to a later one before anybody looks at the old value.

## What counts

The chip plays the side that starts a transfer: controller, host or transmitter. Bitstreams and memory contents are the only things that may change.

| Result | Means |
|---|---|
| Pass | sigrok reads 20 random messages correctly from the chip's pins, on RTL and on the netlist after layout. If the protocol has answers, the chip also receives 20 random answers correctly. The bitstream meets timing in the slow corner at the clock it needs. The bit times are within the limits of a public specification. |
| Partial | Some of that. The table says which part is missing. |
| Fail | None of it, or not finished within one day of work. The table says what stopped it: cells, speed, pins, memory or time. |

- Answers come from a published model if there is one, or from one we write from the specification. The table says which. sigrok checks those too.
- Without a public specification, sigrok's decoder is the reference, and the table says so.
- Logic levels only. Voltages, line drivers, carriers and antennas are outside the chip.
- This is simulation, like everything else here until there is silicon.

## The frozen chip

| File | SHA-256 |
|---|---|
| Top RTL, `tt_um_jaypankajpatel_pio_fabric.v` | `e64b72312b365522b076095a898de5a5f7f4bebe209e2a20f4028c6e9d9571c1` |
| Netlist after layout | `d13f407656efe4d3c636c9acb977574b6834b7f83e8ce7a481a9c955099906d7` |
| `eFPGA.gds`, the fabric | `febac62aa609398359b6404e7aa3cbb0f44ab9209fa1ab09ee8f33a87b3e737f` |
| Chip GDS with its date fields set to 0 | `fc0c4c8da5b8a131f9692d9e5ea4c89d6108306bae98d7e2b1f133c1f6a843e5` |

## Results

Drawn on 2026-12-26 at 12:04 UTC with `draw.py --fetch`, once. Round 35161012 is `bda57493345cf6f7c7a4e81c42cef4143e33c0e4f8fc1854d978f09a0b2e2416`.

| | Protocol | Result | Logic cells of 64 | Clock needed, slow-corner limit | Read by sigrok |
|---|---|---|---|---|---|
| 1 | S/PDIF, 24-bit stereo at 48 kHz | **Pass** | 54 | 49.152 MHz, 54 MHz | 407 of 408 subframes, the first one goes to its start |
| 2 | FlexRay, 10 Mbit/s, transmitter only | **Pass** | 56 | 40 MHz, 55 MHz | 23 of 23 frames |
| 3 | DALI, commands and answers | **Pass** | 54 | 50 MHz, 59 MHz | 23 commands, 21 answers |
| 4 | TLC5620, four channels | **Pass** | 29 | 50 MHz, 84 MHz | 28 of 28 settings |
| 5 | AVR PDI, instructions and answers | **Pass** | 47 | 50 MHz, 58 MHz | 46 of 46 instructions, 21 with answers |

### 1. S/PDIF

`bridges/spdif_from_sram.v` plays 64 stereo samples from the chip's memory round and round. One PIO shifts the levels out, the logic cells make the biphase mark code, the preambles, the parity and the channel status, and the other PIO is free.

- **Messages:** a message is a frame, two samples of 24 random bits. Each run sends 204 frames, so the start of the second block is among them. sigrok's preamble, sample, validity, user, status and parity bits are all compared, on RTL and on the netlist after layout, with 3 random seeds each. sigrok only marks the bits, so our test does the parity sum.
- **Specification:** [EBU Tech 3250](https://tech.ebu.ch/docs/tech/tech3250.pdf) for the code and the preambles, [IS/IEC 60958-3:2003](https://law.resource.org/pub/in/bis/S04/is.iec.60958.3.2003.pdf) for the consumer channel status and the clock.
- **Bit times:** every edge is on a grid of exactly 8 clocks, so frequency and jitter are those of the board's clock. The standard allows 1000 ppm. By calculation the demo board's RP2350 can make 49.143 MHz, 186 ppm low. That was not tried on a board, and its jitter was not measured.
- **Answers:** none, the line has one direction.
- **The check can fail:** five planted bugs (parity, block start, status bit, end of the sound, left and right swapped) are all found.
- **Not done:** user data, other sampling frequencies or word lengths in the channel status, and sound from another chip.
- **To repeat:** `bridges/run.sh`, then `tt_top/cocotb/` with `COCOTB_TEST_MODULES=blind_spdif` and `SIGROK` set to sigrok-cli's path.

### 2. FlexRay

`bridges/flexray_from_sram.v` sends a list of frames from the chip's memory again and again. One PIO drives TxD and TxEN of a bus driver, the logic cells make the start and end sequences, the frame CRC and the idle time, and the other PIO is free.

**It is a frame transmitter, not a FlexRay node.** A node also receives, joins the cluster's clock and sends each frame in its slot. None of that is here, and we did not try whether it fits.

- **Messages:** a message is a frame with random header fields and payload. Each list has 20, one with the longest payload (254 bytes) and one without any, and the first 3 are sent a second time. Every field that sigrok shows is compared, and it finds both CRCs correct, on RTL and on the netlist after layout, with 3 random seeds each. Our own check adds what sigrok does not see: TxEN, the lengths of the start sequence and of the idle time, and that all edges are on the grid.
- **Specification:** FlexRay Protocol Specification 2.1 Revision A. Its successor, [ISO 17458-2](https://www.iso.org/standard/59806.html), is not free and we did not compare with it.
- **Bit times:** every bit is exactly 4 clocks, so 10 Mbit/s needs 40 MHz. The specification allows 1500 ppm. By calculation the demo board can divide 120 MHz by 3; that was not tried on a board.
- **From the host:** the header CRC, as the specification demands (4.2.8). Also a mark in front of every 2 bytes that says whether more follow. A first version counted the payload on the chip and needed 79 logic cells.
- **Answers:** none, nobody acknowledges a FlexRay frame.
- **The check can fail:** six planted bugs (CRC start value, CRC polynomial, fixed bits in the CRC, idle time, TxEN, start sequence) are all found.
- **Not done:** receiving, slots and synchronization, the trailing sequence of the dynamic segment, channel B.
- **To repeat:** as above, with `COCOTB_TEST_MODULES=blind_flexray`.

### 3. DALI

`bridges/dali_from_sram.v` sends a list of up to 127 commands from the chip's memory, waits for a lamp's answer to each and writes it behind its command. One PIO sends and is the clock of it all, the other receives and finds its timing again in every bit.

- **Messages:** 23 random commands of 16 bits, 20 of them with a random answer. The other three get none, one that comes too late, and one that breaks off: the chip has to tell these apart from good ones, and does. sigrok reads all commands and all whole answers, also the late one.
- **Answers:** from a lamp model that we wrote from the documents below. It reads the commands with the limits of a DALI transmitter and answers with half bits of 335 to 498 us, at 2.0 to 12.4 ms after the command.
- **Specification:** IEC 62386-101 is not free. The times are from the [public part of its amendment](https://cdn.standards.iteh.ai/samples/23718/c36907f38d584010bb859aebd9217fd7/IEC-62386-101-2014-AMD1-2018.pdf) (half bit of 400.0 to 433.3 us, answers from 2.4 to 12.4 ms count, after 13.4 ms not) and from [Renesas R01AN4653](https://www.renesas.com/en/document/apn/rl78g13-dali-2-communication-driver-application-notes-rev101), which quotes its receiver table. It is not clear from them whether the time to an answer counts from the last edge or from the end of the last bit. The test takes the stricter one at both ends.
- **Bit times:** a half bit is 20,832 clocks, 416.64 us at 50 MHz.
- **Simulated time:** a run with the 50 MHz bitstream is more than a second of bus time, so there is one on RTL and one on the netlist. The other runs, 6 on RTL and 3 on the netlist, use the same placement for a 500 kHz clock: only the two clock dividers differ.
- **The check can fail:** seven planted bugs (bit order, listening too short and too long, sender and receiver too slow, a lost bit, an inverted answer) are all found.
- **Not done:** commands of 24 bits, more than one controller on the bus.
- **To repeat:** as above, with `COCOTB_TEST_MODULES=blind_dali`. It takes 17 minutes on RTL.

### 4. TLC5620

A digital-to-analog converter from Texas Instruments with four outputs. `bridges/tlc5620_from_sram.v` plays a list of up to 256 settings again and again, so the chip makes waveforms on four channels. One PIO drives all four lines, the other is free.

- **Messages:** a message is a setting: channel, range and 8 bits, random. Each list has 24, and the first 4 are sent a second time. About 40% also tell the converter to change all outputs at once.
- **Specification:** [data sheet SLAS081E](https://www.ti.com/lit/ds/symlink/tlc5620.pdf). Our own model of the converter checks all its times: clock at most 1 MHz (ours is 0.96), 50 ns of setup and hold, 250 ns pulses. A setting takes 14.3 us, or 15.3 with an update, always the same.
- **Answers:** none, the converter only listens.
- **The check can fail:** five planted bugs (clock too fast, no update, end of the list, bits shifted, half bytes swapped) are all found.
- **Not done:** the converter runs on 5 V and takes only 0.8 of that or more as high, so a board needs level shifters.
- **To repeat:** as above, with `COCOTB_TEST_MODULES=blind_tlc5620`.

### 5. AVR PDI

The programming and debugging port of Atmel's XMEGA microcontrollers. `bridges/pdi_from_sram.v` turns the port on, sends a list of instructions from the chip's memory and writes the device's answers into it. One PIO drives the clock and the data line in both directions, the other is free.

- **Messages:** 46 instructions, 21 of them with answers of 1 to 8 bytes. After the key that opens the device's memories, they come in random order with random addresses, sizes and data. sigrok's decoded text is compared with the device model's, and the answers in the chip's memory with what the model sent. At the end the model damages two answers, one with a wrong parity bit and one with a low stop bit, and the chip marks both.
- **Answers:** from a device model that we wrote from the manual. It has the eight instructions, the enabling sequence, parity and stop bits, the pause of 2 to 128 bits before an answer, and memories that remember what was written.
- **Specification:** [XMEGA AU manual, chapter 32](https://ww1.microchip.com/downloads/en/DeviceDoc/Atmel-8331-8-and-16-bit-AVR-Microcontroller-XMEGA-AU_Manual.pdf). It wants a clock above 10 kHz; ours is 1.11 MHz. The manual shows two stop bits, but sigrok's authors saw only one from real devices, so the chip takes both.
- **The check can fail:** seven planted bugs (parity made wrong, parity and stop errors not seen, a bit too late, a second stop bit expected, line never released, clock too slow) are all found.
- **Not done:** the instructions that write a program into flash were not tried as a sequence, and a device that does not answer stops the list; the memory shows where.
- **To repeat:** as above, with `COCOTB_TEST_MODULES=blind_avr_pdi`.
