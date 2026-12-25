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

None yet: the draw has not happened.
