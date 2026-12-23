"""three_protocols through the chip's pins: UART, SPI and I2C at the same time.

The partners are the published cocotbext-uart, -spi and -i2c models.
"""

from __future__ import annotations

import random

import cocotb
from cocotb.triggers import Edge, FallingEdge, RisingEdge, Timer
from cocotb.utils import get_sim_time
from cocotbext.i2c import I2cMemory
from cocotbext.spi import SpiConfig
from cocotbext.uart import UartSink, UartSource
from test_chip import ChipTB

from tt_chip_tb import SpiRecorder

BAUD = 115_200
BIT_NS = 1_000_000_000 / BAUD


class ThreeTB(ChipTB):
    PADS = 0b111  # rst_n, en and an idle UART line
    loaded = False

    async def start(self, *, memory: bool = True) -> None:
        if ThreeTB.loaded:  # one load per simulation, as in test_can
            for i in range(8):
                getattr(self.dut, f"ext{i}").value = 1
            self.start_clock()
        else:
            await self.begin()
        self.spi_target = SpiRecorder(
            self.spi_bus(sclk=4, mosi=5, miso=6, cs=7), SpiConfig()
        )
        if memory:
            d = self.dut
            self.memory = I2cMemory(
                sda=d.pad0, sda_o=d.ext0, scl=d.pad1, scl_o=d.ext1, addr=0x50, size=256
            )
        self.source = UartSource(self.dut.in2, baud=BAUD)
        self.sink = UartSink(self.dut.uo3, baud=BAUD)
        if not ThreeTB.loaded:
            await self.load("three_protocols")
            ThreeTB.loaded = True

    async def settle(self) -> None:
        """Let a read and a UART byte in progress finish, then forget them."""
        await Timer(400, "us")
        self.sink.clear()
        self.spi_target.bursts.clear()


async def count_overlaps(tb: ThreeTB, counts: dict[str, int]) -> None:
    """How many SPI bursts see an I2C clock edge and a UART byte arriving meanwhile."""
    last_scl = -1.0

    async def watch_scl() -> None:
        nonlocal last_scl
        while True:
            await Edge(tb.dut.pad1)
            last_scl = get_sim_time("ns")

    cocotb.start_soon(watch_scl())
    while True:
        await FallingEdge(tb.dut.pad7)
        start = get_sim_time("ns")
        await RisingEdge(tb.dut.pad7)
        counts["bursts"] += 1
        counts["all three"] += last_scl >= start and tb.source.active


@cocotb.test(timeout_time=60, timeout_unit="ms")
async def all_at_once(dut):
    """Two independent streams: UART in to SPI, and I2C to UART out. No byte is lost."""
    tb = ThreeTB(dut)
    await tb.start()
    tb.memory.write_mem(0xFE, b"\x5a")
    await tb.settle()
    counts = {"bursts": 0, "all three": 0}
    cocotb.start_soon(count_overlaps(tb, counts))

    data = b"\x00\xff\x55\xaa\x01\x80" + random.randbytes(120)
    sending = cocotb.start_soon(tb.source.write(data))
    read_back = 0
    for value in (0x00, 0xFF, 0x55, 0x01, 0x80, *random.randbytes(5)):
        tb.memory.write_mem(0xFE, bytes([value]))
        await Timer(400, "us")  # the read in progress may still have the old value
        tb.sink.clear()
        await Timer(700, "us")
        got = bytes(tb.sink.read_nowait(-1))
        assert len(got) >= 3 and set(got) == {value}, f"{value:02x}: {got.hex()}"
        read_back += len(got)
    await sending
    await tb.source.wait()
    await Timer(50, "us")
    assert [b for burst in tb.spi_target.bursts for b in burst] == list(data)
    assert all(len(burst) == 1 for burst in tb.spi_target.bursts)
    assert not int(dut.uo2.value), "NACK flag with a target present"
    dut._log.info("UART to SPI %d bytes, I2C to UART %d bytes", len(data), read_back)
    dut._log.info("%(all three)d of %(bursts)d SPI bursts with all three busy", counts)
    assert counts["all three"] >= 20


@cocotb.test(timeout_time=60, timeout_unit="ms")
async def baud_tolerance(dut):
    """The receiver takes a sender 3% too slow or too fast, in back to back bytes."""
    tb = ThreeTB(dut)
    await tb.start()
    for baud in (BAUD * 97 // 100, BAUD * 103 // 100):
        await tb.settle()
        source = UartSource(dut.in2, baud=baud)
        data = b"\x00\xff\x55" + random.randbytes(20)
        await source.write(data)
        await source.wait()
        await Timer(50, "us")
        assert [b[0] for b in tb.spi_target.bursts] == list(data), f"at {baud} baud"


@cocotb.test(timeout_time=60, timeout_unit="ms")
async def one_bus_dead(dut):
    """No I2C target: the flag rises, and UART to SPI goes on."""
    tb = ThreeTB(dut)
    await tb.start(memory=False)
    await tb.settle()
    assert int(dut.uo2.value), "missing target not reported"
    data = random.randbytes(20)
    await tb.source.write(data)
    await tb.source.wait()
    await Timer(50, "us")
    assert [b[0] for b in tb.spi_target.bursts] == list(data)
