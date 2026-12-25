"""The memory's other uses through the chip's pins (ADR 0043): fill it, read it back, replay."""

from __future__ import annotations

import random
from itertools import pairwise

import cocotb
from cocotb.triggers import FallingEdge, RisingEdge, Timer
from cocotbext.uart import UartSink, UartSource
from snapshot import (
    RING,
    clocks,
    decode,
    memory_settings,
    replay_image,
    replay_settings,
    settings,
)
from test_chip import FAST
from test_snapshot import FILL, READ, SnapshotTB, spi_bytes

HEADER = 0xFAB0_FAB1


class MemoryTB(SnapshotTB):
    async def pins(self, n: int) -> list[tuple[int, int]]:
        """(enable, value) in each of n clocks, from the first enable on."""
        while int(self.dut.uio_oe.value) == 0:
            await FallingEdge(self.clk)
        out = []
        for _ in range(n):
            out.append((int(self.dut.uio_oe.value), int(self.dut.uio_out.value)))
            await FallingEdge(self.clk)
        return out

    async def host_read(
        self, sck_ns: int, phase_ns: float, delay_ns: int, bits: int = 4096
    ) -> bytes:
        """FAB0FABD from a host with its own clock: SCK rises at the chip ``phase_ns`` after a system
        clock edge. The host samples as it raises SCK, so it sees uo_out[1] as it was ``delay_ns``
        before: the pads and wires both ways, the chip's output delay and the host's setup time."""
        await RisingEdge(self.clk)
        await Timer(round((phase_ns + 20) * 1000), "ps")
        got = []
        for i in range(32 + bits):
            data = self.PADS | (self.MOSI if i < 32 and READ >> (31 - i) & 1 else 0)
            self.dut.ui_in.value = data
            await Timer(sck_ns // 2 - delay_ns, "ns")
            got.append(int(self.dut.uo_out.value[1]))
            await Timer(delay_ns, "ns")
            self.dut.ui_in.value = data | self.SCK
            await Timer(sck_ns // 2, "ns")
        self.dut.ui_in.value = self.PADS | self.CS_N
        await self.clocks(8)
        return int("".join(map(str, got[32:])), 2).to_bytes(bits // 8, "big")


def played(changes: list[tuple[int, int]]) -> list[int]:
    """The levels in every clock, from the first change to the last."""
    out: list[int] = []
    for (_, levels), (wait, _) in pairwise(changes):
        out += [levels] * wait
    return [*out, changes[-1][1]]


@cocotb.test()
async def filled_and_read_back(dut):
    """512 bytes, commands among them, survive; more than 512 change nothing."""
    tb = MemoryTB(dut)
    await tb.begin()
    words = [random.getrandbits(32) for _ in range(128)]
    words[0], words[60], words[61], words[127] = HEADER, FILL, 0xFAB0_FABD, HEADER
    image = b"".join(w.to_bytes(4, "big") for w in words)
    await tb.fill(image + random.randbytes(24))
    assert await tb.read() == image
    # Cut off in the middle of the second word: only the first is new.
    await tb.word(FILL)
    await tb.word(0x1234_5678)
    dut.ui_in.value = tb.PADS | tb.CS_N
    await tb.clocks(8)
    assert await tb.read() == bytes.fromhex("12345678") + image[4:]


@cocotb.test()
async def first_bit_at_full_speed(dut):
    """At SCK = clk/4 the first bit is word 0's, not one the memory's output still held."""
    tb = MemoryTB(dut)
    await tb.begin()
    for first, rest in ((0x80, 0x00), (0x7F, 0xFF)):
        image = bytes([first]) + bytes([rest]) * 511
        await tb.fill(image)
        for _ in range(2):  # the second time the output holds the last word
            assert await tb.read(half=2) == image


@cocotb.test()
async def read_with_pads_and_a_host_of_its_own(dut):
    """SCK = clk/8, the rate in the guide, gives every bit at any phase, with 70 ns of pads and wires.

    The first bit of a word is at the pin 3 to 4 clocks after the SCK edge before it. At clk/4 the host
    samples 4 clocks after that edge, so any delay can give it the bit of the word before."""
    tb = MemoryTB(dut)
    await tb.begin()
    image = bytes.fromhex("aaaa5555") * 128  # the first bit changes with every word
    await tb.fill(image)
    phases = [i + 0.5 for i in range(20)]
    for phase in phases:
        assert await tb.host_read(160, phase, 70, bits=64) == image[:8], phase
    wrong = [p for p in phases if await tb.host_read(80, p, 20, bits=64) != image[:8]]
    assert wrong == phases, "clk/4 works with 20 ns of delay: the guide can allow it"

    # A recording of 149 entries. With the first bit of its last word wrong it passes as one of 21.
    await tb.fill(bytes(512))
    await tb.load("uart_listener", settings())
    await tb.clocks(20)
    for i in range(148):
        dut.ext0.value = i & 1
        await tb.clocks(10)
    await tb.stop()
    dump = await tb.read()
    snapshot = decode(dump)
    assert len(snapshot.entries) == 149 and dump[510] & 0x80
    for phase in random.sample(phases, 2):
        assert await tb.host_read(160, phase, 70) == dump
    short = decode(await tb.host_read(80, 1, 10))
    assert short.entries == snapshot.entries[:21], "clk/4 works with 10 ns of delay"


@cocotb.test()
async def recorded_then_replayed(dut):
    """An SPI burst is recorded, one byte of it changed, and played back clock for clock."""
    tb = MemoryTB(dut)
    await tb.begin()
    target = tb.spi()
    await tb.load("uart_to_spi", settings())
    await tb.clocks(100)
    source = UartSource(dut.ext4, baud=FAST)
    data = random.randbytes(5)
    await source.write(data)
    await source.wait()
    await tb.clocks(200)
    assert target.bursts == [[b] for b in data]
    await tb.stop()
    got = decode(await tb.read())
    assert spi_bytes(got)[0] == [[b] for b in data]
    # Only the SPI pins: 0 SCK, 1 MOSI, 3 CS_n. The UART's edges stay as entries without a change.
    changes = got.changes()
    assert len(changes) <= RING
    flipped = [(wait, levels ^ 2) for wait, levels in changes]
    for version in (changes, flipped):
        await tb.fill(replay_image(version, pins=0b1011))
        target.bursts.clear()
        await tb.load("uart_listener", replay_settings())
        want = played(version)
        for (oe, value), levels in zip(await tb.pins(len(want)), want, strict=True):
            assert oe == 0b1011 and value & 0b1011 == levels & 0b1011
        await tb.clocks(20)
        flip = 0xFF if version is flipped else 0
        assert target.bursts == [[b ^ flip] for b in data]
        # The last levels stay until the reset. Then the enables go off, the levels do not.
        last = int(dut.uio_out.value) & 0b1011
        dut.rst_n.value = 0
        await RisingEdge(tb.clk)
        await FallingEdge(tb.clk)
        assert int(dut.uio_oe.value) == 0 and int(dut.uio_out.value) & 0b1011 == last
        await tb.stop()


@cocotb.test()
async def open_drain_loop(dut):
    """Two wires that are only ever pulled low, over and over, beside a working PIO."""
    tb = MemoryTB(dut)
    await tb.begin()
    # The last levels stay 12 + 288 = 300 clocks: the first entry cannot hold 300.
    changes = [(288, 0b11), (40, 0b10), (100, 0b00), (77, 0b01), (33, 0b11), (12, 0b11)]
    await tb.fill(replay_image(changes, pins=0b11))
    await tb.load("uart_listener", replay_settings(loop=True, open_drain=True))
    while int(dut.uio_oe.value) == 0:
        await FallingEdge(tb.clk)
    for _ in range(3):
        # From the first low level on: the times are those before each change.
        for hold, levels in [(100, 0b10), (77, 0b00), (33, 0b01), (300 + 40, 0b11)]:
            for _ in range(hold):
                assert int(dut.uio_oe.value) == ~levels & 0b11
                assert int(dut.uio_out.value) & 0b11 == 0
                await FallingEdge(tb.clk)
    await tb.stop()


@cocotb.test()
async def first_wait_and_loop(dut):
    """The first wait is exact, before the pins go on and where the loop closes."""
    tb = MemoryTB(dut)
    await tb.begin()
    starts = {}
    for first, rest in [(0, 0), (1, 0), (31, 0), (32, 0), (32, 1), (62, 3), (992, 9)]:
        ends = [(rest, 0)] if rest else []
        await tb.fill(replay_image([(first, 1), (2, 0), *ends], pins=1))
        await tb.load("uart_listener", replay_settings(loop=True))
        starts[first, rest] = 0
        while not int(dut.uio_oe.value):
            await FallingEdge(tb.clk)
            starts[first, rest] += 1
        # As the last one's successor, entry 0 comes after one clock at the earliest.
        period = [1] * 2 + [0] * max(first + rest, 1)
        want = (period * 5)[: max(3 * len(period), 10)]
        assert await tb.pins(len(want)) == [(1, v) for v in want]
        await tb.stop()
    zero = starts[0, 0]
    assert starts == {(w, r): zero + w for w, r in starts}


@cocotb.test()
async def triggered_by_a_pin(dut):
    """The answer starts 3 clock edges after another device pulls pin 6 low."""
    tb = MemoryTB(dut)
    await tb.begin()
    await tb.fill(replay_image([(0, 0), (434, 1), (clocks(0x55), 0)], pins=1))
    await tb.load("uart_listener", replay_settings(trigger="pin6", rising=False))
    for _ in range(300):
        await FallingEdge(tb.clk)
        assert int(dut.uio_oe.value) == 0
    dut.ext6.value = 0
    for k in range(1, 4):
        await FallingEdge(tb.clk)
        # The bench's pads give the level to the chip one step after the pin.
        assert int(dut.uio_oe.value) == (k == 3), f"edge {k}"
    dut.ext6.value = 1
    levels = [v & 1 for _, v in await tb.pins(434 + clocks(0x55) + 5)]
    assert levels == [0] * 434 + [1] * clocks(0x55) + [0] * 5
    await tb.stop()


def swapped(data: bytes) -> bytes:
    """The PIO gives and takes the low half of a byte first, the memory's words are high first."""
    return bytes(b << 4 & 0xF0 | b >> 4 for b in data)


@cocotb.test()
async def memory_for_the_design(dut):
    """A design plays what the host left, stores what it hears, plays that, and the host reads it."""
    tb = MemoryTB(dut)
    await tb.begin()
    sink = UartSink(dut.pad0, baud=115_200)
    source = UartSource(dut.ext4, baud=115_200)
    start, send = 0xFE, 1 << 5  # the last two words, then on from word 0
    text = b"from the host"
    image = bytearray(random.randbytes(512))
    for i, b in enumerate(swapped(text)):
        image[(2 * start + i) % 512] = b
    await tb.fill(bytes(image))
    await tb.load("uart_memo", memory_settings(start))
    await tb.clocks(100)

    async def says(want: bytes) -> None:
        sink.clear()
        dut.ui_in.value = 1 | send
        got = bytearray()
        while len(got) < len(want):
            got += await sink.read(1)
        dut.ui_in.value = 1
        assert bytes(got) == want
        await tb.clocks(12_000)  # the byte on its way, and the one after it

    await says(text)
    heard = random.randbytes(9)
    await source.write(heard)
    await source.wait()
    await tb.clocks(1000)
    await says(heard + text[len(heard) :])
    await says(heard)  # rewinds each time
    assert int(dut.uio_oe.value) == 1

    await tb.stop()
    for i, b in enumerate(swapped(heard)):
        image[(2 * start + i) % 512] = b
    assert await tb.read() == bytes(image)
