"""Record a bus, change one thing on the host, play it back: all through the chip's pins.

The bus partners are the published cocotbext-spi and -uart models. Set TRACE_DIR to keep the memory dumps and
VCD files of the recordings and of what the pins really did during the replays, for sigrok-cli
or PulseView.
"""

from __future__ import annotations

import random

import cocotb
from bus_trace import Trace, flip_bit, move_edge
from cocotb.triggers import FallingEdge
from cocotbext.uart import UartSink, UartSource
from snapshot import decode, replay_image, replay_settings, settings
from test_chip import FAST
from test_memory import MemoryTB, played
from test_snapshot import keep

SPI = ("SCK", "MOSI", "MISO", "CS_n")
SPI_OUT = 0b1011  # what the controller drives
UART_PIN = 4
BIT = 434  # clocks, 115200 baud at 50 MHz


class PerturbTB(MemoryTB):
    async def replay(self, trace: Trace, pins: int) -> Trace:
        """Play a trace on some pins. Returns what the chip drove, checked in every clock."""
        await self.fill(replay_image(trace, pins))
        await self.load(
            "uart_listener", replay_settings()
        )  # a design that drives nothing
        want = played(trace)
        seen: Trace = []
        held = 0
        for (oe, value), levels in zip(await self.pins(len(want)), want, strict=True):
            assert oe == pins and value & pins == levels & pins
            if not seen or value & pins != seen[-1][1]:
                seen.append((held, value & pins))
                held = 0
            held += 1
        return seen


@cocotb.test()
async def one_spi_bit(dut):
    """An SPI target reads the recording as it was, then with one bit of our choice inverted."""
    tb = PerturbTB(dut)
    await tb.begin()
    target = tb.spi(reply=random.randbytes(6))
    await tb.load("uart_to_spi", settings())
    await tb.clocks(100)
    data = random.randbytes(6)
    source = UartSource(dut.ext4, baud=FAST)
    await source.write(data)
    await source.wait()
    await tb.clocks(200)
    assert target.bursts == [[b] for b in data]
    await tb.stop()
    dump = await tb.read()
    trace = decode(dump).changes()
    keep("spi_recorded", trace, SPI, dump)

    n = random.randrange(8 * len(data))
    changed = bytearray(data)
    changed[n // 8] ^= 0x80 >> n % 8
    versions = {
        "spi_replayed": (trace, data),
        "spi_one_bit_changed": (
            flip_bit(trace, clock=0, data=1, n=n, select=3),
            bytes(changed),
        ),
    }
    for name, (version, want) in versions.items():
        target.bursts.clear()
        seen = await tb.replay(version, SPI_OUT)
        await tb.clocks(20)
        assert target.bursts == [[b] for b in want], name
        keep(name, seen, ("SCK", "MOSI", None, "CS_n"))
        await tb.stop()


@cocotb.test()
async def one_uart_edge(dut):
    """A data edge of a UART byte moves by 0.3 bits: still the same byte. By 0.7 bits: one bit is wrong."""
    tb = PerturbTB(dut)
    await tb.begin()
    await tb.load("uart_listener", settings())
    await tb.clocks(500)
    source = UartSource(dut.ext4, baud=115_200)
    await source.write(b"\x0f")  # on the wire: start, four ones, four zeros, stop
    await source.wait()
    await tb.clocks(1000)
    await tb.stop()
    dump = await tb.read()
    trace = decode(dump).changes()
    names = (*[None] * UART_PIN, "UART")
    keep("uart_recorded", trace, names, dump)

    # Edge 0 is the start bit, 1 the first one, 2 lies between the fourth one and the first zero.
    small, large = 3 * BIT // 10, 7 * BIT // 10
    moves = {0: 0x0F, small: 0x0F, -small: 0x0F, large: 0x1F, -large: 0x07}
    sink = UartSink(dut.pad4, baud=115_200)
    for by, want in moves.items():
        version = move_edge(trace, pin=UART_PIN, n=2, by=by) if by else trace
        sink.clear()
        seen = await tb.replay(version, 1 << UART_PIN)
        for _ in range(12 * BIT):
            await FallingEdge(tb.clk)
        got = bytes(sink.read_nowait(-1))
        assert got == bytes([want]), f"edge moved by {by} clocks: {got.hex()}"
        keep(f"uart_edge_{by:+d}", seen, names)
        await tb.stop()
