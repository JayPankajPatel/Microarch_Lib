"""can_from_sram through the chip's pins: frames in the chip's own memory, chosen over a UART.

It must do all that spi_to_can does (can_checks.py), without a memory chip. The UART is
cocotbext-uart's.
"""

from __future__ import annotations

import random
from contextlib import suppress
from itertools import count, pairwise

import can_checks
import cocotb
from can_checks import BIT_NS, CLOCK_NS, CanTB
from can_slots import SLOTS, can_image, request
from cocotb.triggers import FallingEdge, Timer, with_timeout
from cocotb.utils import get_sim_time
from cocotbext.can import Frame
from cocotbext.can.codec import CanError
from cocotbext.uart import UartSource
from snapshot import memory_settings
from test_chip import ChipTB
from test_memory import MemoryTB

BAUD = 115_200 * 20 // CLOCK_NS
WAITING = 1 << 3  # pads out: a request is not done yet
RTS_N = 1 << 1  # PIO pin: low while the UART can take a character
FREE = 0b1101  # the second PIO's other pins


class MemoryCanTB(CanTB, MemoryTB):
    REQUEST_BITS = 10 * 1_000_000_000 // BAUD // BIT_NS + 1
    offered = 0
    done = 0

    async def load_design(self, frames: list[Frame]) -> None:
        self.queue = list(frames)
        self.slots: list[Frame] = []
        await self.begin()
        self.uart = UartSource(self.dut.ext0, baud=BAUD)
        await self.refill()
        cocotb.start_soon(self.count_done())
        cocotb.start_soon(self.free_pins_stay_off())

    async def refill(self) -> None:
        """The next eight frames. Only a reset gives the memory back to the host."""
        if self.slots:
            await self.stop()
        self.slots, self.queue = self.queue[:SLOTS], self.queue[SLOTS:]
        self.image = can_image([(f.identifier, f.data) for f in self.slots])
        await self.fill(self.image)
        ChipTB.used = False  # the same design again: no need to blank the fabric first
        await self.load("can_from_sram", memory_settings())
        await with_timeout(self.ready(), 20, "us")

    async def ready(self) -> None:
        """What a host's CTS input does before every character."""
        while int(self.dut.pad1.value):
            await FallingEdge(self.dut.pad1)

    async def count_done(self) -> None:
        while True:
            await FallingEdge(self.dut.uo3)
            self.done += 1

    async def free_pins_stay_off(self) -> None:
        while True:
            await self.clocks(1)
            assert int(self.dut.uio_oe.value) & FREE == 0

    async def offer(self, frame: Frame) -> None:
        if frame not in self.slots:
            await self.refill()
            self.done = self.offered
        self.ask(frame)

    def ask(self, frame: Frame) -> None:
        self.offered += 1
        self.uart.write_nowait(request(self.slots.index(frame)))

    def acknowledged(self) -> bool:
        return self.done == self.offered

    async def withdraw(self) -> None:
        """Nothing to take back, but the character's stop bit may still be on the line."""
        await self.uart.wait()
        await self.clocks(20)
        assert self.done == self.offered and not int(self.dut.uo_out.value) & WAITING


def some_frames(n: int) -> list[Frame]:
    return [Frame(random.getrandbits(11), random.randbytes(k % 9)) for k in range(n)]


@cocotb.test(timeout_time=60, timeout_unit="ms")
async def frames_arrive(dut):
    await can_checks.frames_arrive(MemoryCanTB(dut))


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def bit_rate(dut):
    await can_checks.bit_rate(MemoryCanTB(dut))


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def repeats_until_acknowledged(dut):
    await can_checks.repeats_until_acknowledged(MemoryCanTB(dut))


@cocotb.test(timeout_time=60, timeout_unit="ms")
async def loses_arbitration(dut):
    await can_checks.loses_arbitration(MemoryCanTB(dut))


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def waits_for_a_busy_bus(dut):
    await can_checks.waits_for_a_busy_bus(MemoryCanTB(dut))


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def recovers_from_an_error_frame(dut):
    await can_checks.recovers_from_an_error_frame(MemoryCanTB(dut))


@cocotb.test(timeout_time=40, timeout_unit="ms")
async def any_slot_in_any_order(dut):
    """Every slot after every other one, also twice in a row. The memory is as it was."""
    tb = MemoryCanTB(dut)
    frames = some_frames(SLOTS)
    await tb.start(frames)
    order = [n for a in range(SLOTS) for b in range(a, SLOTS) for n in (a, b)] + [0]
    assert len(set(pairwise(order))) == SLOTS**2
    for n in order:
        await tb.send(frames[n])
    await tb.stop()
    assert await tb.read() == tb.image


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def one_request_ahead(dut):
    """A second character may come while the first one's frame is on the bus."""
    tb = MemoryCanTB(dut)
    frames = [Frame(0x600 | n, random.randbytes(8)) for n in range(SLOTS)]
    await tb.start(frames)
    for _ in range(6):
        pair = random.sample(frames, 2)
        for frame in pair:
            tb.ask(frame)
        for frame in pair:
            assert (await with_timeout(tb.peer.recv(), 1, "ms")).frame == frame
        await tb.finish()


@cocotb.test(timeout_time=60, timeout_unit="ms")
async def many_requests_with_rts(dut):
    """A host that sends whenever RTS_n is low gets every frame, once and in order. Meanwhile another
    node wins arbitration, and frames stay without an ACK."""
    tb = MemoryCanTB(dut)
    frames = [Frame(0x600 | n, bytes([n]) * (n % 3)) for n in range(SLOTS)]
    await tb.start(frames)
    asked = [random.choice(frames) for _ in range(40)]

    async def host() -> None:
        for frame in asked:
            await tb.ready()
            await Timer(random.choice([1, random.randrange(1, 9000)]), "ns")
            tb.ask(frame)
            await tb.uart.wait()

    async def rival() -> None:
        """Joins some of our frames at their SOF. Its identifier is the lower one."""
        node = tb.node()
        for n in count():
            await Timer(random.randrange(1, 600) * BIT_NS, "ns")
            await node._idle(10)
            await FallingEdge(dut.pad4)
            with suppress(CanError):  # it got no ACK
                await node._transfer(Frame(n, random.randbytes(n % 4)), None)
            node.bus.drive(node, 1)

    sending = cocotb.start_soon(host())
    others = cocotb.start_soon(rival())
    got, repeated, lost = [], 0, 0
    while len(got) < len(asked):
        tb.peer.acknowledge = random.random() < 0.7
        with suppress(
            CanError
        ):  # the rival signals an error when its frame gets no ACK
            seen = await with_timeout(tb.peer.recv(), 2, "ms")
            if seen.frame.identifier >= 0x600:
                assert seen.frame == asked[len(got)]
                if seen.acknowledged:
                    got.append(seen.frame)
                else:
                    repeated += 1
            else:
                lost += 1
    others.cancel()
    assert repeated and lost
    dut._log.info("%d without an ACK, %d lost arbitration", repeated, lost)
    await sending
    await tb.finish()


@cocotb.test(timeout_time=40, timeout_unit="ms")
async def request_in_every_clock_of_a_bit(dut):
    """The memory needs some clocks to show the frame asked for. No moment is too late for that."""
    tb = MemoryCanTB(dut)
    # Bits differ from slot 0's from the start, which the memory shows while nobody asks.
    frames = [Frame(0x000), Frame(0x7FF, b"\xff")]
    await tb.start(frames)
    period = BIT_NS // CLOCK_NS
    begin = get_sim_time("ns")
    for clock in range(period):
        into = int(get_sim_time("ns") - begin) // CLOCK_NS % period
        await tb.clocks((clock - into) % period + 1)
        await tb.send(frames[1])


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def silent_without_a_request(dut):
    """Filled and running, nothing is sent until a character comes."""
    tb = MemoryCanTB(dut)
    frames = some_frames(SLOTS)
    await tb.start(frames)
    for _ in range(200):
        await tb.clocks(BIT_NS // CLOCK_NS)
        assert int(dut.pad4.value) == 1 and not int(dut.uo_out.value) & WAITING
    await tb.send(frames[3])
