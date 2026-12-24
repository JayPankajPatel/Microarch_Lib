"""can_from_sram through the chip's pins: frames in the chip's own memory, chosen over a UART.

It must do all that spi_to_can does (can_checks.py), without a memory chip. The UART is
cocotbext-uart's.
"""

from __future__ import annotations

import random

import can_checks
import cocotb
from can_checks import BIT_NS, CLOCK_NS, CanTB
from can_slots import SLOTS, can_image, request
from cocotb.triggers import FallingEdge, with_timeout
from cocotb.utils import get_sim_time
from cocotbext.can import Frame
from cocotbext.uart import UartSource
from snapshot import memory_settings
from test_chip import ChipTB
from test_memory import MemoryTB

BAUD = 115_200 * 20 // CLOCK_NS
WAITING = 1 << 3  # pads out: a request is not done yet
FREE = 0b1111  # the second PIO's pins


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
        await self.clocks(100)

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
    order = [n for a in range(SLOTS) for b in range(a, SLOTS) for n in (a, b)]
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
