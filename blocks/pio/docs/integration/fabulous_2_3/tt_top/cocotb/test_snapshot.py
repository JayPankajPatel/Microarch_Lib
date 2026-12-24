"""The recorder through the chip's pins: record a bus, reset, read the memory, decode it.

What the snapshot shows is compared with what the bus partners saw on the same pins.
"""

from __future__ import annotations

import os
import random
from collections.abc import Sequence
from pathlib import Path

import cocotb
from bus_trace import Trace, vcd
from cocotb.triggers import FallingEdge
from cocotbext.spi import SpiConfig
from cocotbext.uart import UartSource
from snapshot import RING, Snapshot, decode, settings
from test_chip import FAST, ChipTB

from tt_chip_tb import SpiRecorder

SPI_AND_I2C = ("SDA", "SCL", None, None, "SCK", "MOSI", "MISO", "CS_n")
READ, FILL = 0xFAB0_FABD, 0xFAB0_FABE
SCK, MOSI, MISO, CS_N = 1, 2, 4, 8  # pads of the SPI designs


def keep(
    name: str, trace: Trace, names: Sequence[str | None], dump: bytes = b""
) -> None:
    """With TRACE_DIR set: save a recording for sigrok-cli or PulseView, and the dump it is from."""
    folder = os.environ.get("TRACE_DIR")
    if folder:
        Path(folder, f"{name}.vcd").write_text(vcd(trace, names))
        if dump:
            Path(folder, f"{name}.bin").write_bytes(dump)


class SnapshotTB(ChipTB):
    async def word(self, word: int, half: int = 4) -> int:
        """Shift 32 bits in at SCK = clk/(2*half); returns what uo_out[1] showed."""
        got = 0
        for i in range(31, -1, -1):
            data = self.PADS | (self.MOSI if word >> i & 1 else 0)
            self.dut.ui_in.value = data
            for _ in range(half):
                await FallingEdge(self.clk)
            sout = self.dut.uo_out.value[1]
            got = got << 1 | (
                int(sout) if sout.is_resolvable else random.getrandbits(1)
            )
            self.dut.ui_in.value = data | self.SCK
            for _ in range(half):
                await FallingEdge(self.clk)
            assert int(self.dut.uio_oe.value) == 0
        return got

    async def stop(self, low_clocks: int = 2) -> None:
        self.dut.ui_in.value = self.PADS | self.CS_N
        await self.reset(low_clocks)
        await self.clocks(4)

    async def fill(self, image: bytes, half: int = 2) -> None:
        """SCK = clk/4, the fastest the loader takes. Nothing may move on the chip's pins."""
        await self.word(FILL, half)
        for i in range(0, len(image), 4):
            assert await self.word(int.from_bytes(image[i : i + 4], "big"), half) == 0
            assert int(self.dut.uo_out.value) == 0, "taken as a command"
        self.dut.ui_in.value = self.PADS | self.CS_N
        await self.clocks(8)

    async def read(self, half: int = 4) -> bytes:
        assert await self.word(READ, half) == 0
        words = [await self.word(0, half) for _ in range(128)]
        assert await self.word(0, half) == 0, "sends more than the memory"
        self.dut.ui_in.value = self.PADS | self.CS_N
        await self.clocks(8)
        return b"".join(w.to_bytes(4, "big") for w in words)


def spi_bytes(
    snapshot: Snapshot, first_pin: int = 0
) -> tuple[list[list[int]], list[list[int]]]:
    """Whole SPI bursts in a raw snapshot: (MOSI, MISO)."""
    out: list[list[int]] = []
    back: list[list[int]] = []
    bits: list[tuple[int, int]] | None = None
    before = None
    for _, levels in snapshot.changes():
        pins = levels >> first_pin
        if before is not None:
            if before & CS_N and not pins & CS_N:
                bits = []
            elif bits is not None and not before & SCK and pins & SCK:
                bits.append((int(bool(pins & MOSI)), int(bool(pins & MISO))))
            elif bits is not None and pins & CS_N and not before & CS_N:
                assert len(bits) % 8 == 0
                for lane, line in ((0, out), (1, back)):
                    value = [b[lane] for b in bits]
                    line.append(
                        [
                            int("".join(map(str, value[i : i + 8])), 2)
                            for i in range(0, len(value), 8)
                        ]
                    )
                bits = None
        before = pins
    return out, back


@cocotb.test()
async def spi_among_other_traffic(dut):
    """UART, SPI and I2C run at once: the last SPI bursts are in the snapshot, both directions."""
    tb = SnapshotTB(dut)
    tb.PADS = 0b111  # rst_n, en, UART in idle
    await tb.begin()
    replies = random.randbytes(30)
    target = SpiRecorder(tb.spi_bus(sclk=4, mosi=5, miso=6, cs=7), SpiConfig(), replies)
    memory = tb.i2c_memory()
    memory.write_mem(0xFE, b"\x5a")
    await tb.load("three_protocols")
    source = UartSource(dut.in2, baud=115_200)
    data = random.randbytes(12)
    await source.write(data)
    await source.wait()
    await tb.clocks(400)
    assert target.bursts == [[b] for b in data]
    # Reset releases SCK and CS_n at once, SCK rising to its pull-up: no traffic to model.
    target._run_coroutine_obj.cancel()
    await tb.stop()
    dump = await tb.read()
    got = decode(dump)
    keep("spi_and_i2c", got.changes(), SPI_AND_I2C, dump)
    assert len(got.entries) == RING and not got.triggered and not got.fabric
    out, back = spi_bytes(got, first_pin=4)
    dut._log.info(f"coverage: {len(out)} bursts in the snapshot")
    assert len(out) >= 2, "no whole bursts in the snapshot"
    assert out == target.bursts[-len(out) :]
    assert back == [[b] for b in replies[len(data) - len(out) : len(data)]]


@cocotb.test()
async def uart_through_the_fabric(dut):
    """Fabric mode with a real design: a listener on a UART line, more bytes than raw mode holds."""
    tb = SnapshotTB(dut)
    await tb.begin()
    await tb.load("uart_listener", settings(fabric=True))
    await tb.clocks(500)
    source = UartSource(dut.ext4, baud=115_200)
    data = random.randbytes(60)
    await source.write(data)
    await source.wait()
    await tb.clocks(1000)
    assert int(dut.uio_oe.value) == 0, "a listener must not drive"
    await tb.stop()
    got = decode(await tb.read())
    assert got.fabric and not got.lost_nibbles
    assert not got.triggered and not got.frozen
    # The PIO hands over the low half of a byte first.
    assert bytes((b & 15) << 4 | b >> 4 for b in got.data()) == data


@cocotb.test()
async def the_design_triggers(dut):
    """Fabric mode, frozen by the design's own trigger: the start of the traffic is kept."""
    tb = SnapshotTB(dut)
    await tb.begin()
    await tb.load("uart_listener", settings(fabric=True, trigger="fabric", post=0))
    await tb.clocks(500)
    source = UartSource(dut.ext4, baud=115_200)
    data = random.randbytes(140)
    await source.write(data)
    await source.wait()
    await tb.clocks(1000)
    await tb.stop()
    got = decode(await tb.read())
    assert got.fabric and got.triggered and got.frozen
    kept = bytes((b & 15) << 4 | b >> 4 for b in got.data())
    assert len(kept) == 2 * 63, "63 entries after the trigger"
    assert kept == data[: len(kept)]


@cocotb.test()
async def around_a_trigger(dut):
    """Frozen after a trigger on CS_n: later traffic does not push out the event."""
    tb = SnapshotTB(dut)
    await tb.begin()
    target = tb.spi()
    await tb.load("uart_to_spi", settings(trigger="pin3", rising=False, post=0))
    await tb.clocks(100)
    source = UartSource(dut.ext4, baud=FAST)
    data = b"\x81" + random.randbytes(30)
    await source.write(data)
    await source.wait()
    await tb.clocks(200)
    assert target.bursts == [[b] for b in data]
    await tb.stop(1)
    got = decode(await tb.read())
    assert got.triggered and got.frozen and len(got.entries) < RING
    out, _ = spi_bytes(got)
    assert out and out == [[b] for b in data[: len(out)]], "the first burst is missing"


@cocotb.test()
async def still_loads_after_reading(dut):
    """A read, a cut-off read, then a new design: it runs, and the outputs stayed off."""
    tb = SnapshotTB(dut)
    await tb.begin()
    target = tb.spi()
    await tb.load("uart_to_spi")
    await tb.clocks(200)
    await tb.stop()
    # SCK = clk/4 is as fast as the loader takes a bitstream.
    assert decode(await tb.read(half=2)) == decode(await tb.read())
    await tb.word(READ)
    await tb.word(0)
    dut.ui_in.value = tb.PADS | tb.CS_N
    await tb.clocks(8)
    await tb.load("uart_to_spi")
    await tb.clocks(100)
    source = UartSource(dut.ext4, baud=FAST)
    await source.write(b"\x5a\xa5")
    await source.wait()
    await tb.clocks(200)
    assert target.bursts[-2:] == [[0x5A], [0xA5]]


@cocotb.test()
async def reset_without_a_recording(dut):
    """Only the reset that ends a recording writes the header."""
    tb = SnapshotTB(dut)
    await tb.begin()
    image = random.randbytes(
        512
    )  # nothing resets a memory: without this it holds anything
    await tb.fill(image)
    await tb.stop()
    assert await tb.read() == image, "a reset without a recording wrote"


@cocotb.test()
async def cs_rises_right_after_the_command(dut):
    """CS_n goes high one clock after the command's last bit: the chip must not start sending."""
    tb = SnapshotTB(dut)
    await tb.begin()
    await tb.fill(b"\xff" * 512)
    for i in range(31, -1, -1):
        data = tb.PADS | (tb.MOSI if READ >> i & 1 else 0)
        dut.ui_in.value = data
        await tb.clocks(4)
        dut.ui_in.value = data | tb.SCK
        await tb.clocks(4 if i else 1)
    dut.ui_in.value = tb.PADS | tb.CS_N
    for _ in range(10):
        await FallingEdge(dut.clk)
        assert int(dut.uo_out.value) == 0, "started to send"
