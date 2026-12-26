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
| 3 | DALI | not started | | | |
| 4 | TLC5620 | not started | | | |
| 5 | AVR PDI | not started | | | |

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
