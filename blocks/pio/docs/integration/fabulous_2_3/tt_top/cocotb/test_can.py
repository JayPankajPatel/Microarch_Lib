"""spi_to_can through the chip's pins: an SPI memory on one side, CAN nodes on the other.

The nodes are the published cocotbext-can package's: they check stuffing, CRC and form,
acknowledge, arbitrate and signal errors on their own. ``encode`` from the same package is
the reference for the bits on the wire.
"""

from __future__ import annotations

import os
import random
from itertools import groupby

import cocotb
from cocotb.triggers import FallingEdge, RisingEdge, Timer, with_timeout
from cocotb.utils import get_sim_time
from cocotbext.can import BitTiming, CanBus, CanNode, Frame, encode
from test_chip import ChipTB

from tt_chip_tb import SpiFlash

# Defaults: 500 kbit/s at 50 MHz. The other values need a bitstream with a matching CAN_DIV.
BITRATE = int(os.environ.get("CAN_BITRATE", "500000"))
CLOCK_NS = int(os.environ.get("CAN_CLOCK_NS", "20"))
BIT_NS = 1_000_000_000 // BITRATE
GO = 1 << 1  # pads in
SENT, BUSY = 1 << 2, 1 << 3  # pads out


def image(frame: Frame) -> bytes:
    """The memory image the design reads: five one bits, then SOF to the last data bit."""
    head = 0b11111 << 19 | frame.identifier << 7 | len(frame.data)
    return head.to_bytes(3, "big") + frame.data


class CanTB(ChipTB):
    PADS = 0b01  # rst_n only: `go` starts low
    loaded = False

    def __init__(self, dut) -> None:
        super().__init__(dut, clock_period_ns=CLOCK_NS)

    async def start(self) -> None:
        """Load the chip in the first test; the others go on with the running design.

        A second load can form an oscillating loop halfway, which the simulator cannot pass.
        """
        if CanTB.loaded:
            self.dut.ui_in.value = self.PADS
            for i in range(8):
                getattr(self.dut, f"ext{i}").value = 1
            self.start_clock()
        else:
            await self.begin()
        self.flash = SpiFlash(self.spi_bus(sclk=0, mosi=1, miso=2, cs=3))
        if not CanTB.loaded:
            await self.load("spi_to_can")
            CanTB.loaded = True
        self.bus = CanBus(self.dut.pad4, self.dut.ext5)
        self.peer = self.node()
        await Timer(15 * BIT_NS, "ns")

    def node(self, **options) -> CanNode:
        timing = BitTiming(BITRATE, sample_point=0.8, sjw=0.1)
        return CanNode(self.bus, nominal=timing, **options)

    def go(self, on: bool) -> None:
        self.dut.ui_in.value = self.PADS | (GO if on else 0)

    def pad(self, mask: int) -> bool:
        return bool(int(self.dut.uo_out.value) & mask)

    async def wait_sent(self) -> None:
        while not self.pad(SENT):
            await self.clocks(10)

    async def record_wire(self, nbits: int) -> list[int]:
        """The chip's TXD at the middle of each bit, from its next SOF."""
        await FallingEdge(self.dut.pad4)
        await Timer(BIT_NS // 2, "ns")
        bits = []
        for _ in range(nbits):
            bits.append(int(self.dut.pad4.value))
            await Timer(BIT_NS, "ns")
        return bits

    async def send(self, frame: Frame) -> None:
        """One frame, checked by the peer and bit by bit against the reference."""
        self.flash.image = image(frame)
        wire = [bit.value for bit in encode(frame)]
        recorded = cocotb.start_soon(self.record_wire(len(wire)))
        received = cocotb.start_soon(self.peer.recv())
        self.go(True)
        got = await with_timeout(received, 1, "ms")
        assert got.acknowledged and got.frame == frame
        assert await recorded == wire
        await with_timeout(self.wait_sent(), 1, "ms")
        self.go(False)
        await self.clocks(20)
        assert not self.pad(SENT) and not self.pad(BUSY)


def crc_ends_in_stuffing(frame: Frame) -> bool:
    """A stuff bit after the last CRC bit, right before the delimiter."""
    bits = encode(frame)
    return bits[[b.field for b in bits].index("crc_delimiter") - 1].field == "stuff"


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def frames_arrive(dut):
    """Corner cases of length and stuffing, then random frames."""
    tb = CanTB(dut)
    await tb.start()
    frames = [
        Frame(0x000),
        Frame(0x7FF),
        Frame(0x000, bytes(8)),
        Frame(0x7FF, b"\xff" * 8),
        Frame(0x078, b"\x3c\x1e\x0f\x87\xc3\xe1\xf0\x78"),  # every run is 4 or 5 long
        Frame(0x555, b"\xaa" * 8),
    ]
    frames += [Frame(random.getrandbits(11), random.randbytes(n)) for n in range(9)]
    edge = (Frame(random.getrandbits(11), random.randbytes(n % 9)) for n in range(9999))
    frames += [f for f, _ in zip(filter(crc_ends_in_stuffing, edge), range(4))]
    for frame in frames:
        await tb.send(frame)
    assert set(tb.flash.reads) == {0} and len(tb.flash.reads) == len(frames)


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def bit_rate(dut):
    """Every bit has exactly the length it should."""
    tb = CanTB(dut)
    await tb.start()
    frame = Frame(0x2A5, random.randbytes(8))
    sending = cocotb.start_soon(tb.send(frame))
    runs = [len(list(g)) for _, g in groupby(b.value for b in encode(frame))]
    await FallingEdge(dut.pad4)
    previous = get_sim_time("ns")
    for k, run in enumerate(runs[:-1]):
        await (FallingEdge if k % 2 else RisingEdge)(dut.pad4)
        now = get_sim_time("ns")
        assert now - previous == run * BIT_NS
        previous = now
    await sending


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def repeats_until_acknowledged(dut):
    """Nobody listens: the frame is repeated. Then a node appears and it stops."""
    tb = CanTB(dut)
    await tb.start()
    frame = Frame(0x123, b"\x01\x02\x03")
    tb.flash.image = image(frame)
    monitor = tb.node(listen_only=True)
    tb.go(True)
    for _ in range(3):
        got = await with_timeout(monitor.recv(), 1, "ms")
        assert got.frame == frame and not got.acknowledged
        assert not tb.pad(SENT)
    assert (await with_timeout(tb.peer.recv(), 1, "ms")).acknowledged
    await with_timeout(tb.wait_sent(), 1, "ms")
    # `go` is still high: the frame must not be sent a second time.
    for _ in range(30):
        await Timer(BIT_NS, "ns")
        assert int(dut.pad4.value) == 1
    tb.go(False)


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def loses_arbitration(dut):
    """A frame with a lower ID starts with ours: it must survive, ours follows."""
    tb = CanTB(dut)
    await tb.start()
    listener = tb.node()  # acknowledges the winner
    ids = [(0x123, 0x122), (0x7FF, 0x000), (0x400, 0x3FF)]
    for _ in range(12):
        low, high = sorted(random.sample(range(2048), 2))
        ids.append((high, low))
    for ours, theirs in ids:
        mine, other = Frame(ours, b"\xab"), Frame(theirs, b"\xcd\xef")
        tb.flash.image = image(mine)
        tb.go(True)
        first = cocotb.start_soon(listener.recv())
        await FallingEdge(dut.pad4)
        sent = cocotb.start_soon(send_now(tb, other))
        assert (await with_timeout(first, 1, "ms")).frame == other
        await sent
        assert (await with_timeout(tb.peer.recv(), 1, "ms")).frame == mine
        await with_timeout(tb.wait_sent(), 1, "ms")
        tb.go(False)
        await tb.clocks(20)


async def send_now(tb: CanTB, frame: Frame) -> None:
    """Join a SOF that has just started, as a node does whose own frame is waiting."""
    await tb.peer._transfer(frame, None)
    tb.bus.drive(tb.peer, 1)


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def waits_for_a_busy_bus(dut):
    """`go` during another node's frame: that frame stays intact, ours comes after it."""
    tb = CanTB(dut)
    await tb.start()
    monitor = tb.node(listen_only=True)
    mine, other = Frame(0x001, b"\x11"), Frame(0x700, random.randbytes(8))
    tb.flash.image = image(mine)
    gaps: list[float] = []
    helper = tb.node()  # acknowledges the other node's frame
    for start_phase in range(20):
        await Timer(1 + start_phase * BIT_NS // 20, "ns")
        first = cocotb.start_soon(monitor.recv())
        acknowledged = cocotb.start_soon(helper.recv())
        sent = cocotb.start_soon(tb.peer.send(other))
        await FallingEdge(dut.ext5)
        await Timer(random.uniform(0.2, 100) * BIT_NS, "ns", round_mode="round")
        tb.go(True)
        assert (await with_timeout(first, 1, "ms")).frame == other
        assert (await sent).acknowledged and (await acknowledged).acknowledged
        ended = get_sim_time("ns")
        second = cocotb.start_soon(tb.peer.recv())
        await FallingEdge(dut.pad4)
        # After EOF come three bits of intermission. Ours does not follow the other node's bit
        # phase, so it may start in the third, which CAN takes as a SOF. Not earlier. Later is
        # allowed: up to 3.3 bits without a delay on RXD, and up to one bit more with one.
        gaps.append((get_sim_time("ns") - ended) / BIT_NS)
        assert 2.1 < gaps[-1] < 4.5
        assert (await with_timeout(second, 1, "ms")).frame == mine
        await with_timeout(tb.wait_sent(), 1, "ms")
        tb.go(False)
        await Timer(15 * BIT_NS, "ns")
    dut._log.info("start after EOF: %.2f to %.2f bits", min(gaps), max(gaps))


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def recovers_from_an_error_frame(dut):
    """A node destroys our frame with six dominant bits: we stop, then send it again."""
    tb = CanTB(dut)
    await tb.start()
    frame = Frame(0x3F0, b"\x0f\xf0\x55")
    tb.flash.image = image(frame)
    for at in (3, 20, 47):
        tb.go(True)
        await FallingEdge(dut.pad4)
        await Timer(at * BIT_NS, "ns")
        tb.bus.drive(tb.peer, 0)
        await Timer(6 * BIT_NS, "ns")
        assert int(dut.pad4.value) == 1, "still sending"
        tb.bus.drive(tb.peer, 1)
        assert (await with_timeout(tb.peer.recv(), 1, "ms")).frame == frame
        await with_timeout(tb.wait_sent(), 1, "ms")
        tb.go(False)
        await tb.clocks(20)
