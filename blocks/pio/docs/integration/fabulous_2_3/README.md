# PIO edge tiles for FABulous 2.3.1 / IHP CMOS5L

Two tiles: `PIO_IO` (use this one) and `PIO_SEQ3E`, the same without general pads.

The PIO's pads are EXTERNAL pins, which FABulous can only bring out from a tile
on the fabric's edge (ADR 0031). `PIO_SEQ3E` is the last column, in place of E_IO.

- `PIO_SEQ3E.csv`, `PIO_SEQ3E_switch_matrix.list`: the tile. Add `pio_bel.sv` from `../flatten_bel.sh`.
- `make_edge_list.py`: makes that list from `PIO_SEQ3E_generated_full.list`, the output of `generate_switch_matrix_list`.
- `pio3_uart_tx_edge_tb.v`: testbench for the 4-pad fabric; same user design as `../pio3_uart_tx.v`.
- `flake.nix`: the tool shell (`nix develop path:<dir> --accept-flake-config`).

The `fabric.csv` rows must end at `PIO_SEQ3E`. A trailing `NULL` column makes
FABulous treat the tile as interior and put the pins on the south side.

## PIO_IO: PIO plus two general pads

An edge tile that also carries the two pads of the old `E_IO` tile, so the fabric keeps 8 general pads.

- `PIO_IO.csv`, `PIO_IO_switch_matrix.list`; `add_pads.py` makes the list from `PIO_SEQ3E_switch_matrix.list`. 598 of 640 config bits.
- The tile needs `pio_bel.v` and `IO_1_bidirectional_frame_config_pass.v` (the stock pad BEL) next to its CSV.
- Its pads are BELs B and C, though their ports are named A_ and B_. `bridges/gen_top.py` handles this.
- It hardens at 320 um. At 300 it is 95% full and does not route.
- `fabric_6col.csv`: W_IO, four LUT4AB, PIO_IO, two rows: 64 logic cells, 2 PIOs, 8 pads, 1539.84 x 549.36 um. Tiny Tapeout's 8x4 slot on this process is 1724.16 x 710.64 um, so a third row or fifth LUT column does not fit.

## Before running `timing_model`

- Run it in a copy of the project with only this fabric's tiles. It reads every tile directory, and two that hold `pio_bel.v` clash.

- Name the flattened BEL `pio_bel.v`: `timing_model` and the Makefile's `copy_files` only collect `*.v`.
- In that copy, drop the `#(...)` on the `pio_core` instance (the values equal its defaults). FABulous's netlist parser fails on Yosys's `\$paramod` module names with "Top module not found".

## Hardening

- `gds/*.gds_config.yaml`: the PIO tiles (300 and 320 um wide) and LUT4AB (290 um), with OpenROAD's repair step added after placement. The stock tile flow never buffers high-fanout nets, and its slew checker has no corners set, so it does not report the violations either.
- `N/S_term_*` widths must match the column (290, and 300 or 320).
- Add this to `Tile/include/gds_config.yaml` (and `RT_MAX_LAYER`/`RT_CLOCK_MAX_LAYER: Metal4` to `Fabric/gds_config.yaml`). Tiny Tapeout reserves TopMetal1, and without the section the tools route on it:

  ```yaml
  pdk::ihp-sg13cmos5l:
    RT_MAX_LAYER: Metal4
    DIODE_CELL: "sg13cmos5l_antennanp/A"
  ```

## Timing

1. `gen_macro all_tile`, `gen_macro stitch`, then `timing_model --with-config-file <json>` with the corner's Liberty file.
2. `timing/pips_to_ps.py`, and `pipDelayScale=0.001` in `.FABulous/placement_estimate.txt`. As generated (ns with scale 0.05), nextpnr understates routing about 20x. `run_fab` resets both files.
3. `nextpnr-generic ... --freq <MHz> --report <json>` on a user design, e.g. `pio3_uart_echo.v` (both PIOs: UART in, echoed out; `pio3_uart_echo_tb.v` checks it). Use its Fmax only to compare placements: PIO port delays come from synthesis, not the layout.
4. Real speed of a bitstream, on the stitched layout (seconds per run):
   1. `timing/bitstream_case.py` turns the FASM into case analysis (needs `fasm` from the Nix shell).
   2. `timing/fabric_sta.tcl` with `MODE=edges` lists the arcs that bitstream makes inactive.
   3. Delete old results first: `cut_loops.py` stops on a design with a loop, and a stale cut netlist then gives a wrong speed. If the log has `differs from constraint` warnings, run `timing/drop_conflicts.py` on it and repeat step 2 until it prints 0. This happens when a design routes a constant 1.
   4. `timing/cut_loops.py` writes a copy of the fabric without the routing's structural loops.
   5. `timing/fabric_sta.tcl` with `MODE=time`. Check that it reports no loops, no `differs from constraint` warnings, and no gate with 0.000 delay on the path.
   6. `timing/pad_sta.tcl`, with the same files: the design's strobes to the memory or recorder, the memory's bits back, and the reset. A design that uses the memory can be too slow only there (ADR 0044). It ends with an error if a path misses 20 ns or a hold time.
5. PIO alone, any program: `timing/routing_case.py`, then `timing/pio_tile_sta.tcl` with `TILE` set.
6. Configuration loading: `timing/config_sta.tcl` with `TILES` set.

## Bridges: SPI and I2C on the fabric

`bridges/` has eleven user designs. The first five join two protocols, one per PIO tile: the PIOs do the
protocols, and the logic cells only hand over words and collect results. In the two CAN designs and `three_protocols` the logic cells do
what the PIOs cannot (below). `uart_listener` feeds the recorder. `spi_fault` uses no PIO: it corrupts a bit of a passing SPI write.

| Design | What it does | Logic cells | Max clock, slow corner |
|---|---|---|---|
| `uart_to_spi` | each UART byte is one SPI write burst | 7 | 57 MHz |
| `spi_to_uart` | sends `9F`, reads 3 bytes, sends them over UART | 14 | 53 MHz |
| `uart_to_i2c` | each UART byte is written to I2C address 50 | 16 | 59 MHz |
| `i2c_to_uart` | register read with repeated START, sent over UART | 16 | 53 MHz |
| `i2c_to_spi` | register read, written to SPI; retries on a NACK (needs 8 pads) | 27 | 58 MHz |
| `spi_to_can` | reads a frame from an SPI memory and sends it on a CAN bus (needs 8 pads) | 55 | 58 MHz |
| `three_protocols` | UART, SPI and I2C at once, the UART made of logic cells (needs 8 pads) | 52 | 56 MHz |
| `uart_listener` | only listens to a UART line and hands the bytes to the recorder (needs 8 pads) | 0 | 82 MHz |
| `spi_fault` | sits in the MOSI wire and corrupts one chosen bit of a write (needs 8 pads) | 24 | 61 MHz |
| `uart_memo` | keeps what a UART line says in the chip's memory and says it again (needs 8 pads and the memory) | 19 | 52 MHz |
| `can_from_sram` | sends one of eight CAN frames in the chip's memory when a UART character asks for it (needs 8 pads and the memory) | 55 | 53 MHz |

Speeds are for the 6-column fabric. The counts are nextpnr's; the bitstream uses 2 to 5 more cells to supply constants (`spi_to_can`: 58 of 64). The speed is that of the slowest path a design uses, rounded down: inside the fabric, to and from the memory or the recorder if it uses them, and leaving the reset (`fabric_sta.tcl` and `pad_sta.tcl`).

**The reset of `spi_to_uart` is the exception, slower than its speed here:** two registers may leave it 0.4 ns late at 50 MHz in the slow corner (12.7 of 20 ns at 1.2 V and 25 C). That is harmless: they belong to
`step` and `low`, the only registers in its logic cells. Both reset to 0 and stay 0 until the SPI PIO has its first byte, about 70 clocks later, so leaving the reset a clock late changes nothing. `pad_sta.tcl` still reports
it. Every other design leaves the reset within 18.7 ns.

- `run.sh <project> <build>` builds the bitstreams and checks them on the fabric RTL. `run_gates.sh` repeats the checks on the hardened tiles' netlists.
- `bridge_tb.v` models the UART, SPI target and I2C target from the pads, with random data and clock stretching. It checks the I2C edges against the Fast-mode (400 kHz) limits at a 50 MHz fabric clock.
- `run.sh` fixes the placement seed of each design (best of 8 to 160, for the 6-column fabric; set `SEEDS` for another). Other seeds go as low as 32 MHz, so time the bitstream you use.
- Reset every register, data registers too, and let the resets use the flip-flops' reset pins (`run.sh` does). A lookup table that holds its own unknown value keeps it unknown on the netlist, also when a new one is loaded.
- Give both PIOs the design's reset, also one that the design does not use, or it can drive its pins after a power-up (ADR 0047). `gen_top.py` adds the unused ones. For a bitstream made another way, run `tt_top/cocotb/check_pio_reset.py`.
- `pio_programs.vh` comes from `gen_programs.py`. Rerun it after changing a program.
- Rule for one step counter per transaction: an engine pushes the result of word n before it pulls word n+1, so hold `tx_tvalid` low while a result is draining.
- `uart_to_i2c` does not report a NACK, and `i2c_to_uart` does not report one on its second address byte: they were made to fit 16 cells.
- To run them on real hardware, see `pio_chip/` in the AS02MC04 card repo (`Alibaba-Card-Bringup`, private for now): the whole chip emulated on a Kintex UltraScale+ and driven over PCIe.

### CAN: PIO timing plus logic cells

`spi_to_can` is a CAN 2.0A transmitter (ADR 0037). It repeats a frame until a node acknowledges it.

| Part | Done by |
|---|---|
| CAN bit timing, sampling at 80% | PIO, `can_bit.pio` |
| reading the SPI memory bit by bit, at the pace of the bus | PIO, `spi_stream.pio` |
| CRC-15, bit stuffing, waiting for an idle bus, arbitration, ACK | logic cells |

- Memory image from address 0: five 1 bits, SOF (0), 11-bit ID, three 0 bits (RTR, IDE, r0), 4-bit DLC (0 to 8), data. `image()` in `tt_top/cocotb/test_can.py` makes it.
- Pads in: 0 = `rst_n`, 1 = `go`. Hold `go` until pad 2 (`sent`) rises; lower it before the next frame. Pad 3 is high while a frame is on the bus.
- PIO pins: row 1 is TXD, RXD of a CAN transceiver; row 2 is SCK, MOSI, MISO, CS_n. MISO needs a pull-up.
- 500 kbit/s at 50 MHz. 1 Mbit/s at 40 MHz with `CAN_DIV` 1 and `SPI_DIV` 0.
- Whatever goes wrong (bus busy, arbitration lost, bit error, no ACK), it starts over: one rule instead of five.
- After another node's frame it starts 2.2 to 3.3 bits after EOF, because it does not follow that node's bit phase. CAN takes a start in the third bit of the gap as valid.
- Not done: receiving, error frames and error counters, 29-bit IDs, remote frames, hard synchronization to another node's SOF.

#### CAN without a memory chip

`can_from_sram` is the same transmitter with its frames in the chip's own memory (ADR 0044). The PIO that read the SPI memory listens to a UART instead.

| Pins | `spi_to_can` | `can_from_sram` |
|---|---|---|
| PIO row 1, `uio[5:4]` | TXD, RXD | TXD, RXD |
| PIO row 2, `uio[0]` | SCK | UART in, 115200 baud at 50 MHz |
| `uio[1]` | MOSI | `RTS_n` out, for the host's CTS: low = send the next character |
| `uio[2]`, `[3]` | MISO, CS_n | not used, never driven |
| Pads in | 1 `go` | 4 to 1 taken by the memory |
| Pads out | 2 `sent`, 3 busy | 3 a request waits, 6 low while a frame is on the bus; 2 to 0 and 5 go to the memory |

- Fill the memory with `can_image([(identifier, data), ...])` from `blocks/pio/sw/can_slots.py`, up to eight frames, then load the bitstream with `chip_load.py --memory`.
- The character `0` to `7` sends that frame until a node acknowledges it.
- **Send a character only while `RTS_n` is low, the first one too** (ADR 0045). A UART with hardware flow control does that by itself. Then every request is sent, in order, with one waiting in the PIO while the frame before it is on the bus. Put a pull-up on `RTS_n`: until the design runs, the pin is off.
- Pad out 3 falling does not mean "ready": a character may still be waiting inside. Without `RTS_n`, send one, wait until pad out 3 has risen and fallen, then the next.
- Request only slots that hold a frame.
- 1 Mbit/s at 40 MHz with `CAN_DIV` 1; the UART then needs `UART_DIV` 42 for 115200 baud.

### Three protocols at once

`three_protocols` runs SPI and I2C on the PIOs and a full UART, both directions, in logic cells (ADR 0038). Two independent jobs run side by side:

- UART in to SPI: each byte received is one SPI burst.
- I2C to UART out: register FE at address 50 is read again and again, and each byte is sent.

The I2C bus pauses while its byte goes out: the UART sends straight from the PIO's result register and has no buffer.

| Pins | |
|---|---|
| Pads in 0, 1, 2 | `rst_n`, `en`, UART in (115200 baud at 50 MHz) |
| Pads out 2, 3 | high while the I2C target does not answer its address, UART out |
| PIO row 1 | SCK, MOSI, MISO, CS_n |
| PIO row 2 | SDA, SCL (pull-ups) |

### Changing a bit while it passes

`spi_fault` sits in an SPI bus's MOSI wire. The data goes from pin to pin through lookup tables and wires only. Clocked logic
watches SCK, MOSI and CS_n, and sets `hit` ahead of the bit to corrupt.

| Pads | |
|---|---|
| in 0, 1 | `rst_n`, `arm` |
| in 2, 3, 4 | SCK, MOSI from the controller, CS_n |
| in 5 | 0: invert the bit, 1: force it low |
| out 3 | MOSI to the target |
| out 2, 4 | MOSI through three flip-flops, to compare; `hit`, to trigger a scope |

It hits bit 16 of every burst that starts with 02: the first data bit after an 8-bit address. Both are parameters.

| Chip pin to chip pin | Slow, 1.08 V 125 C | Typical | Fast, 1.32 V -40 C |
|---|---|---|---|
| `ui_in[3]` to `uo_out[3]` | 13.1 ns | 8.2 ns | 5.3 ns |

`timing/pin_sta.tcl` gives these numbers from the wires of the chip's and the tiles' layouts. The pads are not in them: Tiny Tapeout's
add about 10 ns for both, an estimate. At 50 MHz, others need:

| Same job, pads not counted | Delay | How it was found |
|---|---|---|
| this design | 13.1 ns or less | timing analysis of the layout |
| flip-flops on this chip: two to synchronize, one for the output | 40 to 60 ns | simulated, pad out 2 |
| a processor, one clock per instruction and pin access | 100 to 120 ns, more if it is not yet waiting in a loop | counted: 1 to 2 clocks to synchronize, then read, test, branch, write |

- The processor's count is the best case, for a 50 MHz one. At 150 MHz it would be 33 to 40 ns.
- An XOR gate on the board is faster than this chip. It does not know which bit to change.
- To hit a bit, use SCK up to clk/6 (8 MHz): `hit` settles 40 to 60 ns after the SCK edge before it. Disarmed, up to about 20 MHz passes.
- `tt_top/cocotb/test_fault.py` checks this on RTL and on the netlist, at random phases to the clock. Those have no gate delays, so its target reads the wire as it was 24 ns before.

### Ethernet: whole frames at 10 Mbit/s

`bridges/ethernet_from_sram.v` sends 10BASE-T frames of 60 to 428 bytes from the chip's memory, with the checksum made on the way (issue #36, a stretch goal of the competition). It only transmits: there is no receiver, so it neither notices a collision nor whether anybody is connected.

| | Used | Of |
|---|---|---|
| Logic cells | 60 | 64 |
| PIO 1, both wires, a bit every 4 clocks | 6 instructions | 16 |
| PIO 2, a timer of 13.3 ms for link pulses, no pins | 4 instructions | 16 |
| Memory | 9 half bytes for 4 bytes of a frame | 1,024 |
| Clock | 40 MHz | 64 MHz in the slow corner |

- **What made it fit:** a mark behind every 4 bytes in the memory says what comes next, so nothing on the chip counts bytes or knows the frame's length. A tile's 8 cells share one enable and one reset. The 32 checksum registers need the same ones and fill 4 tiles exactly; with three other registers on enables of their own the design has 63 cells and no legal placement. An earlier estimate, with counters, was 60 cells at 36 MHz.
- **Checked on RTL and on the netlist after layout, 3 random seeds each:** an ARP announcement and a UDP packet with link pulses between them, four random frames back to back, and the longest frame. `tt_top/cocotb/stretch_ethernet.py` decodes the pins by the standard's rules and compares the checksum with Python's zlib. tcpdump reads the packets. Seven planted bugs are all found.
- **Times:** every edge is on the 50 ns grid. A frame ends with 300 ns of high (at least 250 are asked for), back to back there are 125 bits between two frames (96), and link pulses of 100 ns come 13.3 ms after a frame or a pulse (8 to 24 ms, as in [UNH's test suite](https://www.iol.unh.edu/sites/default/files/testsuites/ethernet/CL14_MAU/MAU_Test_Suite_v5.2.pdf)).
- **Clock:** Ethernet allows 100 ppm. By calculation the demo board's RP2350 makes exactly 40 MHz, 120 MHz divided by 3, so its crystal decides. The one that Raspberry Pi recommends, ABM8-272-T3, is listed with 30 ppm at 25 C and 30 more over temperature. Which one the board has was not checked, and its jitter was not measured.
- **Extra parts:** a line driver, resistors and a transformer, or a jack with one inside. The standard asks for 2.2 to 2.8 V into 100 ohm, more than 20 mA, which the chip's pads were not checked for. Never connect the pins to a cable directly.
- **Placement:** of five that were tried on the netlist, two stay unknown for ever (ADR 0044). The one in `run.sh` does not.
- **Result: GO**, as a transmitter in simulation.

## Tiny Tapeout top

`tt_top/` puts the 6-column fabric in Tiny Tapeout's 8x4 slot (ADR 0032). Tiny Tapeout supplies the pads; the design ends at 43 pins on the slot's top edge.

| Pins | While loading | After |
|---|---|---|
| `ui_in[5]`, `[6]`, `[7]` | `CS_n`, `SCK` (at most clk/4; clk/8 to read the memory), `MOSI` | general pads in |
| `ui_in[4:1]` | unused | general pads in |
| `ui_in[0]` | unused | general pad in, and the design's `rst_n`: the chip holds it low until 16 clocks after loading (ADR 0033) |
| `uo_out` | 0; bit 0 goes high once the header is seen, bit 1 sends the recording during a read | general pads out |
| `uio` | off | PIO pins: row 2 on `[3:0]`, row 1 on `[7:4]` |

To load: hold `rst_n` low for at least one clock edge with the clock running, release it, wait 3 clocks, then send the bitstream, SPI mode 0, MSB first. 366 words, about 1 ms at clk = 50 MHz. `blocks/pio/sw/chip_load.py` makes the exact bytes: without the zeros that pad the `.hex`, and with the settings for the memory in the end word.

Timing, recorded from the RTL by `blocks/pio/docs/waveforms/gen_chip_config.py`:

![Reset at power-up and while a design is running](../../waveforms/chip_reset.svg)

Nothing on the chip is defined until the first clock edge with `rst_n` low.

**A reset aborts traffic** (ADR 0046). At the first clock edge that sees `rst_n` low, the chip starts to release its PIO pins. A change due at the same edge can still reach a pin briefly, also a pull-low on an open-drain line that was released. That last pulse has no guaranteed width.

- Before a reset, wait until a finite replay is over and other driven buses are idle, or make sure that the receiving device ignores the abort.
- If a partial edge matters in a looping or triggered replay, have another way to deselect or reset the receiver.

![The header and one frame being loaded](../../waveforms/chip_load.svg)

![The end word starts the design](../../waveforms/chip_start.svg)

The fabric's flip-flops have no start value, unlike an FPGA's. Use pad 0 as an active-low reset for every register that needs one. An FPGA prototype hides a missing reset.

If another device may drive a PIO pin too (wrong bitstream, wrong wiring), put a resistor of a few hundred ohms in series with the pin: the chip cannot know, and two drivers on one wire fight. Mind bus speed and I2C's low level when choosing it.

#### Swapping designs

A reset keeps the old configuration in the fabric's latches, so a second design is written over the first. A plain load can then close a combinational loop that oscillates until the load is complete (46 of the 121 swaps between our designs). Do this instead (ADR 0041):

1. On the host: `chip_load.py new.hex swap.bin --from old.hex`, plus the options for the memory. It orders the writes so that no loop can oscillate (121 of 121 swaps pass).
2. Keep the clock running and pull `rst_n` low for at least one clock edge: all pins turn off.
3. Release `rst_n` and send `swap.bin` like any bitstream: 1,014 words, 2.6 ms at 50 MHz.

- `cell_masks.json` beside the tool says which bits are lookup tables, for the chip's fabric. For another fabric: `safe_reload.py <project>/.FABulous/bitStreamSpec.bin cell_masks.json`.
- A power cycle is not needed and is no safer: the latches come up with unknown values.
- After power-up the latches hold unknown values, so a loop may exist already. Send the plain bitstream, or the one from `chip_load.py new.hex first.bin --from new.hex`: with old = new, nothing can oscillate any more from step 4 on, while a plain load gives that only at the end. No pin shows it: all are off and the design is in reset until the end word, which is proven for every bitstream. The extra supply current was not measured.

#### Clock and pads

Run the chip at **50 MHz** (ADR 0042): `tt.clock_project_PWM(50_000_000)` on the demo board, an exact half of a 100 MHz system clock. Do not use 60 MHz: nine of the eleven designs do not meet it in the slow corner.

The competition's FAQ estimates 10 ns for the round trip through mux and pads. `tt_tb.v` can add such a delay (`PAD_NS`, and `PAD_NS_HIGH` for pins 4 to 7) to the PIO pins. The loader's pins and `uo_out` are not in it; reading the memory has its own test, below. On RTL, output to input:

| Path | Works up to | Fails at |
|---|---|---|
| all chip tests, all PIO pins | 10 ns (50 of 50 tests, each alone) | |
| SPI at clk/8 (6.25 MHz): chip, pads and the SPI device's own delay together | 40 ns | 41 ns |
| CAN 500 kbit/s: RXD against TXD | 1,550 ns | 1,600 ns |
| CAN 1 Mbit/s at 40 MHz: RXD against TXD | 750 ns, not tried further | |

So with 10 ns in the pads and 4 ns from the flip-flop to the pin (slow corner), an SPI device may take about 26 ns to answer. A CAN transceiver's loop delay is typically up to 250 ns. Not done: gate simulation with SDF delays; no measured pad numbers exist for this process yet.

### Recorder

A recorder with 512 bytes of memory watches the PIO pins while a design runs (ADR 0039, `blocks/pio/rtl/recorder.sv`). It keeps the last 255 entries, or freezes around a trigger.

- Settings are bits 8 to 0 of the bitstream's last word; `settings()` in `blocks/pio/sw/snapshot.py` makes them. 0 records the pins without a trigger.
- To read: reset the chip, release `rst_n` and wait 3 clocks (the loader hears nothing while it is low), then send FAB0FABD on the loader's pins and keep clocking, `SCK` at most clk/8 (6.25 MHz). `uo_out[1]` gives 4096 bits, the first one before the first extra rising edge of `SCK`. `CS_n` high ends the read. `snapshot.py` decodes them.
- **Why not faster:** the loader takes commands, data and bitstreams at clk/4, but the first bit of each 16-bit word comes out 3 to 4 clocks (60 to 80 ns) after the `SCK` edge before it. At clk/4 the host samples after 80 ns, so nothing is left for pads, wires and the host's setup time. It then gets the first bit of the word before, and `snapshot.py` cannot always tell: a recording of 149 entries read back as a valid one of 21. The memory itself is intact, so read it again slowly. clk/8 leaves 80 ns. The test `read_with_pads_and_a_host_of_its_own` covers both rates, at 20 phases between `SCK` and the clock, with 70 ns of delay at clk/8. Not measured on a board.
- With bit 0 set, the loaded design sends 4 bits at a time instead: `uo_out[3:0]` data, `[4]` strobe, `[5]` trigger. `bridges/uart_listener.v` is the example: it raises the trigger with the first byte and records up to 510 bytes of a UART line.

#### Replay, and memory for a design

Bits 10 and 9 of the bitstream's last word give the same memory to a player or to the design (ADR 0043).

- **Fill it first:** reset, release, 3 clocks, `FAB0FABE`, 512 bytes, `CS_n` high. Then load a bitstream with `chip_load.py --replay` or `--memory`.
- **Replay** (`replay_settings()`, `replay_image()` in `snapshot.py`): plays `(wait, levels)` on the PIO pins you choose, exact to the clock, once or in a loop, at once or after a trigger. `open_drain=True` is for I2C. The other pins stay with the loaded design, and any bitstream will do if it has nothing to say.
    - The first wait must fit one entry: any time up to 32 clocks, then every 2nd up to 64, every 4th up to 128 and so on. `replay_image()` refuses others. A recording always fits. In a loop, the rest of a longer pause goes at the end, as an entry that repeats the last levels.
    - Reset only after the end if a partial edge matters: see "A reset aborts traffic" above.
- **To change a recording and play it:** `blocks/pio/sw/bus_trace.py` inverts one bit of a clocked bus (`flip`) or moves one edge (`move`), and writes the memory content for the replay. `copy` does so without a change. A dump itself is no replay: its last word is the recorder's, and the player would take it for the pins to drive. From Python: `decode(dump).changes()`, `flip_bit()` or `move_edge()`, `replay_image(changes, pins)`. Give `flip` the chip select (`--select`): then bits count from the first one of that device, and nothing changes outside its bursts. `test_perturb.py` does both through the chip's pins.
- **To look at it:** `bus_trace.py vcd` exports a recording for sigrok or PulseView. [Samples](../../traces/README.md) with what sigrok reads in them.
- **For a design** (`memory_settings(start)`): 4 bits at a time through the pads. `uo_out[3:0]` data, `[4]` write, `[5]` next, `[6]` set address, `[7]` rewind; the bits arrive on pads in 4 to 1, 4 clock edges after a strobe. `bridges/uart_memo.v` is the example.
- `FAB0FABD` reads the memory back after any of this.

- `gen_top.py <project>` writes `tt_um_jaypankajpatel_pio_fabric.v` from the project's `eFPGA_top.v`; `spi_cfg.sv` is the loader.
- `run_sim.sh <build of bridges/run.sh>`, with `PDK_ROOT` set: the bridge checks through the chip pins, on RTL. For the post-layout netlists use `cocotb/`.
- `cocotb/`: whole-chip tests with published UART, SPI, I2C and CAN models (ADR 0034). `pixi run -e chip make -C <this dir>/tt_top/cocotb BUILD=<build of bridges/run.sh>`; add `COCOTB_TEST_MODULES=test_can`, `test_three`, `test_snapshot`, `test_pins`, `test_fault`, `test_memory`, `test_can_memory`, `test_perturb` or `test_host_tools` for the others. `CHIP_SOURCES` runs them on the post-layout netlists.
- `harden.sh`: the layout, with Tiny Tapeout's own build (LibreLane 3.1.0) in a folder made from their template. `config.json` holds the settings, `prepare_macros.py` copies the fabric and memory blocks into it.
- `pdn_cfg.tcl`: the power grid.
- `chip_sta.tcl`: timing with the real tiles. The flow itself sees the fabric as a black box, so its own report covers only the loader.

- `signoff/`: power and ground traced through the GDS (`power_net.py`), supply drop with the fabric as a load (`ir_chip.tcl`), current against IHP's limits (`em.py`), and the proof behind `safe_reload.py` (`no_inversion.py`). Results in ADR 0032 and 0041.

#### Submission build

Start from [ttihp-verilog-template](https://github.com/TinyTapeout/ttihp-verilog-template), branch `main`, which targets CMOS5L (the old `cmos5l` branch is no longer needed). Its workflow uses `TinyTapeout/tt-gds-action@ttihp27a`. The fabric and the memories go in as macros, so the normal action builds the chip and the custom GDS action is not needed: the build takes minutes, far from GitHub's 6-hour limit.

Rehearsed locally on 2026-12-24 (LibreLane 3.1.0, `tt-support-tools` `18d8371`): the build passes, precheck 10 of 10, and all 33 chip tests pass on the netlist, each alone in its own simulation with three random seeds. Run them that way (`tt_top/cocotb/each_alone.sh`): together, one test's design leaves the fabric's flip-flops known for the next, which hid registers without a reset.

The same build on GitHub (2026-12-24, sources of `a16b64d`) passes too: precheck 10 of 10, 33 of 33 tests on the netlist. Its GDS differs from the local one only in the dates stored in it, and the netlist is byte-identical.

**Known failure: the `viewer` job.** GitHub marks the whole run as failed because of this job alone. It publishes a 3D view of the layout to GitHub Pages, which is off for our private submission repository, so it gets a 404. It runs after `gds` and does not change the chip. Judge the run by `gds`, `precheck` and `gl_test`. To make it pass, enable Pages with "GitHub Actions" as source; check first who can see the page, since it shows the layout.

Not covered: gate simulation with real delays, dynamic supply drop.
