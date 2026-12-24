"""The memory as a stream of 4 bits, against a reference in Python (ADR 0043)."""

from __future__ import annotations

import random
from collections.abc import Sequence

import cocotb
from cocotb.triggers import FallingEdge

from base_tb import BaseTB

# Clocks from a strobe to the bits at the new address, as this bench sees them: one less than
# the clock edge with which a design's flip-flop can take them.
READ, WRITE = 3, 4


class Reference:
    def __init__(self, nibbles: list[int], start: int) -> None:
        self.memory, self.start = nibbles, start * 4
        self.at = self.start

    def strobe(self, data: int, write: int, step: int, set_: int, rewind: int) -> None:
        """The first of rewind, set, write, next counts."""
        if rewind:
            self.at = self.start
        elif set_:
            self.at = ((self.at // 4 << 4 | data) & 0xFF) * 4
        elif write:
            self.memory[self.at] = data
            self.at = (self.at + 1) % 1024
        elif step:
            self.at = (self.at + 1) % 1024


class StreamTB(BaseTB):
    def _build_interfaces(self) -> None:
        """No bus on this module."""

    async def begin(self) -> None:
        d = self.dut
        for s in (d.enable, d.run, d.start, d.fill, d.fill_addr, d.fill_data):
            s.value = 0
        self.drive()
        self.start_clock()
        await self.reset(3)
        await FallingEdge(self.clk)

    def drive(self, data=0, write=0, step=0, set_=0, rewind=0) -> None:
        d = self.dut
        d.data.value, d.write.value, d.next.value = data, write, step
        d.set.value, d.rewind.value = set_, rewind

    async def start(self, start: int) -> Reference:
        """Random content; `run` 16 clocks after `enable`, as on the chip."""
        d = self.dut
        d.enable.value = d.run.value = d.rst_n.value = 0
        words = [random.randrange(1 << 16) for _ in range(256)]
        d.fill.value = 1
        for addr, word in enumerate(words):
            d.fill_addr.value, d.fill_data.value = addr, word
            await FallingEdge(self.clk)
        d.fill.value = 0
        d.start.value = start
        d.rst_n.value = 1
        await FallingEdge(self.clk)
        d.enable.value = 1
        for _ in range(16):  # the design is not reset yet: its strobes mean nothing
            self.drive(*(random.randrange(k) for k in (16, 2, 2, 2, 2)))
            await FallingEdge(self.clk)
            assert int(d.mem_we.value) == 0
        self.drive()
        d.run.value = 1
        ref = Reference([w >> s & 15 for w in words for s in (12, 8, 4, 0)], start)
        assert int(d.q.value) == ref.memory[ref.at], "the first bits are not ready"
        return ref

    async def same_memory(self, ref: Reference) -> None:
        for _ in range(6):
            await FallingEdge(self.clk)
        for addr in range(256):
            self.dut.fill_addr.value = addr
            await FallingEdge(self.clk)
            a, b, c, d = ref.memory[addr * 4 : addr * 4 + 4]
            assert int(self.dut.peek.value) == a << 12 | b << 8 | c << 4 | d


async def run(tb: StreamTB, ref: Reference, strobes: Sequence[tuple[int, ...]]) -> None:
    """One strobe per clock (all 0: none). Checks q wherever the ADR says what it is."""
    due: dict[int, int] = {}
    for t, s in enumerate([*strobes, *[(0, 0, 0, 0, 0)] * 6]):
        tb.drive(*s)
        ref.strobe(*s)
        _, write, step, set_, rewind = s
        if rewind or set_ or (step and not write):
            due[t + READ] = ref.memory[ref.at]
        elif write and not any(strobes[t + 1][1:] if t + 1 < len(strobes) else ()):
            due[t + WRITE] = ref.memory[ref.at]
        await FallingEdge(tb.clk)
        if t + 1 in due:
            assert int(tb.dut.q.value) == due.pop(t + 1), f"clock {t}"
    assert not due


@cocotb.test()
async def reads_everything_in_order(dut):
    """All 1024 nibbles, a strobe in every clock, high ones first, past word 255 to word 0."""
    tb = StreamTB(dut)
    await tb.begin()
    ref = await tb.start(200)
    await run(tb, ref, [(0, 0, 1, 0, 0)] * 1100)


@cocotb.test()
async def rewind_and_set(dut):
    """Back to the start address, or to any other in two strobes."""
    tb = StreamTB(dut)
    await tb.begin()
    ref = await tb.start(0x37)
    for word in (0x00, 0xFF, 0xA5, 0x5A):
        await run(tb, ref, [(word >> 4, 0, 0, 1, 0), (word & 15, 0, 0, 1, 0)])
        assert ref.at == word * 4
        await run(tb, ref, [(0, 0, 1, 0, 0)] * 7 + [(0, 0, 0, 0, 1)])
        assert ref.at == 0x37 * 4


@cocotb.test()
async def write_then_read(dut):
    """A log of 40 nibbles from the start address; its neighbours keep their content."""
    tb = StreamTB(dut)
    await tb.begin()
    ref = await tb.start(0x80)
    await run(tb, ref, [(0, 0, 1, 0, 0)])  # begins in the middle of a word
    await run(tb, ref, [(random.randrange(16), 1, 0, 0, 0) for _ in range(40)])
    await run(tb, ref, [(0, 0, 0, 0, 1)] + [(0, 0, 1, 0, 0)] * 44)
    await tb.same_memory(ref)


@cocotb.test()
async def random_strobes(dut):
    """Any mix, several at once too, dense and sparse."""
    tb = StreamTB(dut)
    await tb.begin()
    for density in (0.1, 0.5, 1.0):
        for _ in range(4):
            ref = await tb.start(random.choice([0, 255, random.randrange(256)]))
            strobes = []
            for _ in range(1500):
                kind = random.choices(
                    [(1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 1, 0), (0, 0, 0, 1), None],
                    [30, 40, 8, 4, 5],
                )[0] or tuple(random.randrange(2) for _ in range(4))
                on = random.random() < density
                strobes.append((random.randrange(16), *(kind if on else (0, 0, 0, 0))))
            await run(tb, ref, strobes)
            await tb.same_memory(ref)


@cocotb.test()
async def enable_off_stops_writing(dut):
    """A strobe in the clock before the reset, or during it, writes nothing afterwards."""
    tb = StreamTB(dut)
    await tb.begin()
    ref = await tb.start(5)
    tb.drive(9, 1)
    await FallingEdge(tb.clk)  # taken, not yet written
    dut.enable.value = dut.run.value = 0
    for _ in range(4):
        await FallingEdge(tb.clk)
        assert int(dut.mem_we.value) == 0 and int(dut.mem_re.value) == 0
    tb.drive()
    await tb.same_memory(ref)
