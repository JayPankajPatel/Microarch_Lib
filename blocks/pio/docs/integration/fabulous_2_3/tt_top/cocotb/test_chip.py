"""Chip-level tests: load a bridge's bitstream through the pins, then use it.

The bus partners are the published cocotbext-uart, -spi and -i2c packages, so they also
cross-check the library's own models. Every test keeps the design's reset and enable pads
high from power-up: only the chip itself can reset the design.
"""

from __future__ import annotations

import os
import random
from pathlib import Path

import cocotb
from cocotb.triggers import FallingEdge, RisingEdge, Timer
from cocotbext.i2c import I2cMemory
from cocotbext.spi import SpiConfig
from cocotbext.uart import UartSink, UartSource

from tt_chip_tb import SpiRecorder, TinyTapeoutTB

BUILD = Path(os.environ["BUILD"])
GATES = os.environ.get("GATES") == "yes"  # the netlist after layout
END_WORD = 1 << 20
CLK_HZ = 50_000_000
FAST, SLOW = CLK_HZ // 8, 115_200  # UART rates of the SPI and the I2C bridges


def bitstream(design: str, blank_first: bool = False) -> list[int]:
    """The design's words up to the end word.

    ``blank_first`` writes zeros to every frame before the design's own frames. Use it to
    load over another design: halfway through, old and new routing can otherwise join into
    a loop with an odd number of inversions, which oscillates (and hangs the simulator).
    """
    raw = bytes.fromhex("".join((BUILD / f"{design}.hex").read_text().split()))
    words = [int.from_bytes(raw[i : i + 4], "big") for i in range(0, len(raw), 4)]
    start = words.index(0xFAB0FAB1) + 1
    end = next(i for i in range(start, len(words), 3) if words[i] & END_WORD)
    frames = words[start:end]
    blank = (
        [w if i % 3 == 0 else 0 for i, w in enumerate(frames)] if blank_first else []
    )
    return words[:start] + blank + words[start : end + 1]


class ChipTB(TinyTapeoutTB):
    CS_N, SCK, MOSI = 1 << 5, 1 << 6, 1 << 7
    PADS = 0b11  # the bridges' rst_n and en
    used = False  # tests share one simulation, so later loads replace a design

    async def begin(self) -> None:
        await self.power_up(self.PADS | self.CS_N)

    def assert_quiet(self) -> None:
        assert int(self.dut.uio_oe.value) == 0, "PIO pin driven before the end word"
        assert int(self.dut.uo_out.value) & 0xFE == 0, "pad high before the end word"

    async def load(self, design: str, settings: int = 0) -> None:
        """Shift a bitstream in at SCK = clk/4, checking that the outputs stay off.

        ``settings`` are the recorder's bits of the last word.
        """
        words = bitstream(design, blank_first=ChipTB.used)
        words[-1] |= settings
        ChipTB.used = True
        for k, word in enumerate(words):
            for i in range(31, -1, -1):
                data = self.PADS | (self.MOSI if word >> i & 1 else 0)
                for sck in (0, self.SCK):
                    self.dut.ui_in.value = data | sck
                    for _ in range(2):
                        await FallingEdge(self.clk)
                        if k < len(words) - 1:
                            self.assert_quiet()
        self.dut.ui_in.value = self.PADS

    def spi(self, reply: bytes = b"") -> SpiRecorder:
        bus = self.spi_bus(sclk=0, mosi=1, miso=2, cs=3)
        return SpiRecorder(bus, SpiConfig(), reply)

    def i2c_memory(self) -> I2cMemory:
        d = self.dut
        return I2cMemory(
            sda=d.pad0, sda_o=d.ext0, scl=d.pad1, scl_o=d.ext1, addr=0x50, size=256
        )


async def check_uart_to_spi(tb: ChipTB, target: SpiRecorder, data: bytes) -> None:
    source = UartSource(tb.dut.ext4, baud=FAST)
    await source.write(data)
    await source.wait()
    await tb.clocks(200)
    assert target.bursts == [[b] for b in data]


@cocotb.test()
async def uart_to_spi(dut):
    """Every UART byte becomes one SPI burst."""
    tb = ChipTB(dut)
    await tb.begin()
    target = tb.spi()
    await tb.load("uart_to_spi")
    await tb.clocks(100)
    await check_uart_to_spi(tb, target, b"\x00\xff\xa5" + random.randbytes(20))


@cocotb.test()
async def spi_to_uart(dut):
    """The chip repeats an SPI read (command 9F, three bytes) and sends the bytes by UART."""
    tb = ChipTB(dut)
    await tb.begin()
    data = random.randbytes(30)
    reply = b"".join(b"\x00" + data[i : i + 3] for i in range(0, 30, 3))
    target = tb.spi(reply)
    sink = UartSink(dut.pad4, baud=FAST)
    await tb.load("spi_to_uart")
    await tb.clocks(6000)
    assert bytes(sink.read_nowait(30)) == data
    assert all(b[0] == 0x9F and len(b) == 4 for b in target.bursts[:10])


@cocotb.test()
async def uart_to_i2c(dut):
    """Every UART byte is an I2C write of one byte: the memory takes it as its pointer."""
    tb = ChipTB(dut)
    await tb.begin()
    memory = tb.i2c_memory()
    await tb.load("uart_to_i2c")
    await tb.clocks(500)
    source = UartSource(dut.ext4, baud=SLOW)
    for byte in b"\x00\xff\xa5\x3c":
        await source.write(bytes([byte]))
        await source.wait()
        await tb.clocks(4000)
        assert memory.ptr == byte


@cocotb.test()
async def i2c_to_uart(dut):
    """The chip repeats a read of I2C register FE and sends the byte by UART."""
    tb = ChipTB(dut)
    await tb.begin()
    memory = tb.i2c_memory()
    memory.write_mem(0xFE, b"\x5a")
    sink = UartSink(dut.pad4, baud=SLOW)
    await tb.load("i2c_to_uart")
    for value in (0x5A, 0xC3):
        memory.write_mem(0xFE, bytes([value]))
        await tb.clocks(15000)  # let the read in progress finish
        sink.clear()
        await tb.clocks(25000)  # a read and its UART byte take about 7,500
        got = bytes(sink.read_nowait(-1))
        assert len(got) >= 2 and set(got) == {value}, got.hex()


@cocotb.test()
async def reload_after_reset(dut):
    """rst_n turns the outputs off; a second bitstream then loads and runs."""
    tb = ChipTB(dut)
    await tb.begin()
    await tb.load("spi_to_uart")
    await tb.clocks(200)
    assert int(dut.uio_oe.value) != 0, "first design is not running"
    dut.ui_in.value = tb.PADS | tb.CS_N
    await tb.reset(2)
    tb.assert_quiet()
    target = tb.spi()
    await tb.load("uart_to_spi")
    await tb.clocks(100)
    await check_uart_to_spi(tb, target, b"\x12\xed")


def check_off(tb: ChipTB) -> None:
    """Outputs off, and the design in reset unless the chip is still loaded."""
    tb.assert_quiet()
    if GATES:  # a netlist has no such signals
        return
    chip = tb.dut.chip
    assert int(chip.done.value) or not int(chip.pad_in.value) & 1, "not in reset"


@cocotb.test()
async def reset_works_at_any_length(dut):
    """Outputs go off at the first clock edge, not before, and stay off after a one-edge reset."""
    tb = ChipTB(dut)
    await tb.begin()
    for low_clocks in (1, 2, 3, 6):
        await tb.load("uart_to_spi")
        await tb.clocks(100)
        enables = int(dut.uio_oe.value)
        assert enables != 0, "design is not running"
        dut.ui_in.value = tb.PADS | tb.CS_N
        dut.rst_n.value = 0  # half a clock before the next rising edge
        await Timer(1, "ns")
        assert int(dut.uio_oe.value) == enables, "reset acted without a clock edge"
        for clock in range(low_clocks + 8):
            await RisingEdge(tb.clk)
            await Timer(1, "ns")
            check_off(tb)
            if clock == low_clocks - 1:
                dut.rst_n.value = 1
                await Timer(1, "ns")
                check_off(tb)
        assert GATES or not int(dut.chip.done.value), "a short reset was missed"
        await tb.clocks(4)
