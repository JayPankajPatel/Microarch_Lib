"""What any CAN transmitter on this chip must do, whatever supplies its frames.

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

# Defaults: 500 kbit/s at 50 MHz. The other values need a bitstream with a matching CAN_DIV.
BITRATE = int(os.environ.get("CAN_BITRATE", "500000"))
CLOCK_NS = int(os.environ.get("CAN_CLOCK_NS", "20"))
BIT_NS = 1_000_000_000 // BITRATE


class CanTB(ChipTB):
    """TXD and RXD of the CAN transceiver are pins 4 and 5. A subclass supplies the frames."""

    PADS = 0b01  # rst_n only
    REQUEST_BITS = 0  # CAN bits between offer() and the design seeing it

    def __init__(self, dut) -> None:
        super().__init__(dut, clock_period_ns=CLOCK_NS)

    async def load_design(self, frames: list[Frame]) -> None:
        """Get the design going. ``frames`` are all that will be offered, in this order."""
        raise NotImplementedError

    async def offer(self, frame: Frame) -> None:
        """Ask for a frame. It is sent until acknowledged."""
        raise NotImplementedError

    def acknowledged(self) -> bool:
        """The design says that the frame offered last was acknowledged."""
        raise NotImplementedError

    async def withdraw(self) -> None:
        """After an acknowledged frame: get ready for the next offer."""

    async def start(self, frames: list[Frame]) -> None:
        await self.load_design(frames)
        self.bus = CanBus(self.dut.pad4, self.dut.ext5)
        self.peer = self.node()
        await Timer(15 * BIT_NS, "ns")

    def node(self, **options) -> CanNode:
        timing = BitTiming(BITRATE, sample_point=0.8, sjw=0.1)
        return CanNode(self.bus, nominal=timing, **options)

    async def until_acknowledged(self) -> None:
        while not self.acknowledged():
            await self.clocks(10)

    async def finish(self) -> None:
        await with_timeout(self.until_acknowledged(), 1, "ms")
        await self.withdraw()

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
        wire = [bit.value for bit in encode(frame)]
        await self.offer(frame)
        recorded = cocotb.start_soon(self.record_wire(len(wire)))
        received = cocotb.start_soon(self.peer.recv())
        got = await with_timeout(received, 1, "ms")
        assert got.acknowledged and got.frame == frame
        assert await recorded == wire
        await self.finish()


def crc_ends_in_stuffing(frame: Frame) -> bool:
    """A stuff bit after the last CRC bit, right before the delimiter."""
    bits = encode(frame)
    return bits[[b.field for b in bits].index("crc_delimiter") - 1].field == "stuff"


async def frames_arrive(tb: CanTB) -> None:
    """Corner cases of length and stuffing, then random frames."""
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
    await tb.start(frames)
    for frame in frames:
        await tb.send(frame)


async def bit_rate(tb: CanTB) -> None:
    """Every bit has exactly the length it should."""
    frame = Frame(0x2A5, random.randbytes(8))
    await tb.start([frame])
    sending = cocotb.start_soon(tb.send(frame))
    runs = [len(list(g)) for _, g in groupby(b.value for b in encode(frame))]
    await FallingEdge(tb.dut.pad4)
    previous = get_sim_time("ns")
    for k, run in enumerate(runs[:-1]):
        await (FallingEdge if k % 2 else RisingEdge)(tb.dut.pad4)
        now = get_sim_time("ns")
        assert now - previous == run * BIT_NS
        previous = now
    await sending


async def repeats_until_acknowledged(tb: CanTB) -> None:
    """Nobody listens: the frame is repeated. Then a node appears and it stops."""
    frame = Frame(0x123, b"\x01\x02\x03")
    await tb.start([frame])
    monitor = tb.node(listen_only=True)
    await tb.offer(frame)
    for _ in range(3):
        got = await with_timeout(monitor.recv(), 1, "ms")
        assert got.frame == frame and not got.acknowledged
        assert not tb.acknowledged()
    assert (await with_timeout(tb.peer.recv(), 1, "ms")).acknowledged
    await with_timeout(tb.until_acknowledged(), 1, "ms")
    # Not withdrawn yet: the frame must not be sent a second time.
    for _ in range(30):
        await Timer(BIT_NS, "ns")
        assert int(tb.dut.pad4.value) == 1
    await tb.withdraw()


async def loses_arbitration(tb: CanTB) -> None:
    """A frame with a lower ID starts with ours: it must survive, ours follows."""
    ids = [(0x123, 0x122), (0x7FF, 0x000), (0x400, 0x3FF)]
    for _ in range(12):
        low, high = sorted(random.sample(range(2048), 2))
        ids.append((high, low))
    pairs = [(Frame(a, b"\xab"), Frame(b, b"\xcd\xef")) for a, b in ids]
    await tb.start([mine for mine, _ in pairs])
    listener = tb.node()  # acknowledges the winner
    for mine, other in pairs:
        await tb.offer(mine)
        first = cocotb.start_soon(listener.recv())
        await FallingEdge(tb.dut.pad4)
        sent = cocotb.start_soon(send_now(tb, other))
        assert (await with_timeout(first, 1, "ms")).frame == other
        await sent
        assert (await with_timeout(tb.peer.recv(), 1, "ms")).frame == mine
        await tb.finish()


async def send_now(tb: CanTB, frame: Frame) -> None:
    """Join a SOF that has just started, as a node does whose own frame is waiting."""
    await tb.peer._transfer(frame, None)
    tb.bus.drive(tb.peer, 1)


async def waits_for_a_busy_bus(tb: CanTB) -> None:
    """Asked during another node's frame: that frame stays intact, ours comes after it."""
    mine, other = Frame(0x001, b"\x11"), Frame(0x700, random.randbytes(8))
    await tb.start([mine])
    monitor = tb.node(listen_only=True)
    gaps: list[float] = []
    helper = tb.node()  # acknowledges the other node's frame
    for start_phase in range(20):
        await Timer(1 + start_phase * BIT_NS // 20, "ns")
        first = cocotb.start_soon(monitor.recv())
        acknowledged = cocotb.start_soon(helper.recv())
        # How long after the other SOF to ask. A slow request must start before it, and is seen up to
        # 1.5 UART bits (17 bits at 1 Mbit/s) before its end.
        wait = random.uniform(0.2, 100) - tb.REQUEST_BITS
        if wait < 0:
            wait = random.uniform(30, 100) - tb.REQUEST_BITS
        if wait < 0:
            await tb.offer(mine)
            await Timer(-wait * BIT_NS, "ns", round_mode="round")
        sent = cocotb.start_soon(tb.peer.send(other))
        await FallingEdge(tb.dut.ext5)
        if wait >= 0:
            await Timer(wait * BIT_NS, "ns", round_mode="round")
            await tb.offer(mine)
        assert (await with_timeout(first, 1, "ms")).frame == other
        assert (await sent).acknowledged and (await acknowledged).acknowledged
        ended = get_sim_time("ns")
        second = cocotb.start_soon(tb.peer.recv())
        await FallingEdge(tb.dut.pad4)
        # After EOF come three bits of intermission. Ours does not follow the other node's bit
        # phase, so it may start in the third, which CAN takes as a SOF. Not earlier. Later is
        # allowed: up to 3.3 bits without a delay on RXD, and up to one bit more with one.
        gaps.append((get_sim_time("ns") - ended) / BIT_NS)
        assert 2.1 < gaps[-1] < 4.5
        assert (await with_timeout(second, 1, "ms")).frame == mine
        await tb.finish()
        await Timer(15 * BIT_NS, "ns")
    tb.dut._log.info("start after EOF: %.2f to %.2f bits", min(gaps), max(gaps))


async def recovers_from_an_error_frame(tb: CanTB) -> None:
    """A node destroys our frame with six dominant bits: we stop, then send it again."""
    frame = Frame(0x3F0, b"\x0f\xf0\x55")
    await tb.start([frame])
    for at in (3, 20, 47):
        await tb.offer(frame)
        await FallingEdge(tb.dut.pad4)
        await Timer(at * BIT_NS, "ns")
        tb.bus.drive(tb.peer, 0)
        await Timer(6 * BIT_NS, "ns")
        assert int(tb.dut.pad4.value) == 1, "still sending"
        tb.bus.drive(tb.peer, 1)
        assert (await with_timeout(tb.peer.recv(), 1, "ms")).frame == frame
        await tb.finish()
