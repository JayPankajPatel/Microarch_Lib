"""The recorder and IHP's memory model against a reference in Python, with random traffic."""

from __future__ import annotations

import random
from dataclasses import dataclass, field

import cocotb
from cocotb.triggers import FallingEdge
from snapshot import POST, RING, Snapshot, clocks, decode, settings

from base_tb import BaseTB


def time_code(n: int) -> int:
    """The largest code that stands for at most n clocks."""
    return max(c for c in range(256) if clocks(c) <= n)


@dataclass
class Reference:
    """What the recorder should keep, fed with the inputs of each clock."""

    cfg: int
    entries: list[int] = field(default_factory=list)
    nibbles: list[int] = field(default_factory=list)
    levels: int | None = None
    age: int = 0
    left: int | None = None  # entries until it freezes, once triggered

    def clock(self, pins: int, strobe: int, data: int, fab_trigger: int) -> None:
        fabric, enabled = self.cfg & 1, self.cfg >> 1 & 1
        source, rising = self.cfg >> 2 & 15, self.cfg >> 6 & 1
        self.age += 1
        frozen = self.left == 0
        entry = None
        first = self.levels is None
        before = pins if self.levels is None else self.levels
        if fabric:
            if strobe and not frozen:
                self.nibbles.append(data)
                if len(self.nibbles) == 4:
                    a, b, c, d = self.nibbles
                    entry, self.nibbles = a << 12 | b << 8 | c << 4 | d, []
        elif first or pins != before:
            entry = (0 if first else time_code(self.age)) << 8 | pins
            self.age = 0
        if source & 8:
            fires = fab_trigger
        else:
            bit = 1 << (source & 7)
            fires = (pins ^ before) & bit and bool(pins & bit) == bool(rising)
        if entry is not None and not frozen:
            self.entries.append(entry)
            if self.left is not None:
                self.left -= 1
        if enabled and fires and self.left is None:
            self.left = POST[self.cfg >> 7]
        self.levels = pins

    def snapshot(self) -> Snapshot:
        return Snapshot(
            fabric=bool(self.cfg & 1),
            triggered=self.left is not None,
            frozen=self.left == 0,
            lost_nibbles=len(self.nibbles),
            entries=self.entries[-RING:],
        )


class RecorderTB(BaseTB):
    def _build_interfaces(self) -> None:
        """No bus on this module."""

    async def begin(self) -> None:
        d = self.dut
        for s in (d.run, d.dump, d.dump_tick, d.stop_dump, d.cfg, d.pins):
            s.value = 0
        for s in (d.fab_data, d.fab_strobe, d.fab_trigger):
            s.value = 0
        for s in (d.fill, d.fill_we, d.host_bit):
            s.value = 0
        self.start_clock()
        await self.reset(3)
        await FallingEdge(self.clk)

    async def record(
        self, cfg: int, steps: list[tuple[int, int, int, int, int]]
    ) -> Reference:
        """steps: (clocks to hold, pins, strobe, data, fabric trigger); strobe lasts a clock."""
        d, ref = self.dut, Reference(cfg)
        d.cfg.value = cfg
        _, d.pins.value, *_ = steps[0]
        for _ in range(4):  # through the synchronizers
            await FallingEdge(self.clk)
        d.run.value = 1
        delay: list[tuple[int, int, int, int]] = [(steps[0][1], 0, 0, 0)]
        for hold, pins, strobe, data, trigger in steps:
            for k in range(hold):
                now = (pins, strobe if k == 0 else 0, data, trigger)
                (
                    d.pins.value,
                    d.fab_strobe.value,
                    d.fab_data.value,
                    d.fab_trigger.value,
                ) = now
                await FallingEdge(self.clk)
                # Pins pass two flip-flops, the fabric's signals one.
                delay.append(now)
                old = delay[-3] if len(delay) >= 3 else delay[0]
                ref.clock(old[0], *delay[-2][1:])
        return ref

    async def stop(self, low_clocks: int = 1) -> None:
        d = self.dut
        d.run.value = 0
        d.rst_n.value = 0
        for _ in range(low_clocks):
            await FallingEdge(self.clk)
        d.rst_n.value = 1
        await FallingEdge(self.clk)

    async def read(self) -> bytes:
        """One bit per tick, a tick every 4 clocks: the fastest SCK the loader takes."""
        d = self.dut
        d.dump.value = 1
        await FallingEdge(self.clk)
        d.dump.value = 0
        value = 0
        for _ in range(4096):
            for _ in range(3):
                await FallingEdge(self.clk)
            # Never-written words are unknown: any value may come out of a real memory.
            sout = d.sout.value
            value = value << 1 | (
                int(sout) if sout.is_resolvable else random.getrandbits(1)
            )
            d.dump_tick.value = 1
            await FallingEdge(self.clk)
            d.dump_tick.value = 0
        for _ in range(3):
            await FallingEdge(self.clk)
        assert int(d.sout.value) == 0, "still sending"
        return value.to_bytes(512, "big")

    async def fill(self, words: list[int], extra_bits: int = 0) -> None:
        """What the loader does for the word FAB0FABE: 16 bits, then `fill_we`."""
        d = self.dut
        d.fill.value = 1
        await FallingEdge(self.clk)
        for k in range(16 * len(words) + extra_bits):
            word = words[k // 16] if k // 16 < len(words) else 0xFFFF
            d.host_bit.value = word >> (15 - k % 16) & 1
            d.dump_tick.value = 1
            await FallingEdge(self.clk)
            d.dump_tick.value = 0
            d.host_bit.value = random.getrandbits(1)
            d.fill_we.value = int(k % 16 == 15)
            await FallingEdge(self.clk)
            d.fill_we.value = 0
        d.fill.value = 0
        await FallingEdge(self.clk)


def traffic(
    rng: random.Random, n: int, longest: int = 40
) -> list[tuple[int, int, int, int, int]]:
    steps, pins, trigger = [], rng.randrange(256), 0
    for _ in range(n):
        if rng.random() < 0.7:
            pins ^= 1 << rng.randrange(8) if rng.random() < 0.8 else rng.randrange(256)
        if rng.random() < 0.02:
            trigger ^= 1
        steps.append(
            (
                rng.randint(1, rng.choice([1, 3, longest])),
                pins,
                int(rng.random() < 0.6),
                rng.randrange(16),
                trigger,
            )
        )
    return steps


async def check(tb: RecorderTB, cfg: int, steps, low_clocks: int = 1) -> Snapshot:
    ref = await tb.record(cfg, steps)
    await tb.stop(low_clocks)
    got = decode(await tb.read())
    assert got == ref.snapshot(), f"settings {cfg:03x}"
    return got


@cocotb.test()
async def every_change_is_kept(dut):
    """Fewer changes than the ring holds: all are there, with levels and time."""
    tb = RecorderTB(dut)
    await tb.begin()
    got = await check(
        tb,
        settings(),
        [(5, 0x0F, 0, 0, 0), (1, 0xF0, 0, 0, 0), (31, 0xF1, 0, 0, 0), (9, 0, 0, 0, 0)],
    )
    # The first time is 2 longer: changes arrive through two flip-flops, `run` does not.
    assert got.changes() == [(0, 0x0F), (7, 0xF0), (1, 0xF1), (31, 0x00)]


@cocotb.test()
async def last_changes_without_trigger(dut):
    """More changes than fit: the last 255 stay, whatever the reset's length."""
    tb = RecorderTB(dut)
    await tb.begin()
    for low in (1, 2, 5):
        got = await check(tb, settings(), traffic(random.Random(low), 900), low)
        assert len(got.entries) == RING and not got.triggered


@cocotb.test()
async def long_gaps(dut):
    """Gaps around every power of two, up to the longest one that can be told apart."""
    tb = RecorderTB(dut)
    await tb.begin()
    gaps = [n for k in range(4, 15) for n in ((1 << k) - 1, 1 << k, (1 << k) + 1)]
    await check(tb, settings(), [(g, i & 1, 0, 0, 0) for i, g in enumerate(gaps)])


@cocotb.test()
async def longest_gap(dut):
    """The time stops at its largest value."""
    tb = RecorderTB(dut)
    await tb.begin()
    got = await check(
        tb, settings(), [(3, 0, 0, 0, 0), (530_000, 1, 0, 0, 0), (3, 0, 0, 0, 0)]
    )
    assert got.changes()[-1][0] == clocks(255)


@cocotb.test()
async def triggers(dut):
    """Random traffic with every trigger source, edge, and share after the trigger."""
    tb = RecorderTB(dut)
    await tb.begin()
    rng = random.Random(1)
    seen = {"frozen": 0, "waiting": 0, "never": 0}
    for fabric in (False, True):
        for i, source in enumerate([*(f"pin{k}" for k in range(8)), "fabric"]):
            cfg = settings(
                fabric=fabric, trigger=source, rising=bool(i & 1), post=i % 4
            )
            length = rng.choice([4, 120, 1400])
            got = await check(tb, cfg, traffic(rng, length, 6))
            seen[
                "frozen" if got.frozen else "waiting" if got.triggered else "never"
            ] += 1
    dut._log.info(f"coverage: {seen}")
    assert all(seen.values()), seen


@cocotb.test()
async def fabric_data(dut):
    """Fabric mode keeps the nibbles in order and counts those short of a word."""
    tb = RecorderTB(dut)
    await tb.begin()
    for extra in range(4):
        data = [random.randrange(16) for _ in range(40 + extra)]
        got = await check(
            tb,
            settings(fabric=True),
            [(1, 0, 0, 0, 0)] + [(1, 0, 1, n, 0) for n in data] + [(3, 0, 0, 0, 0)],
        )
        assert got.lost_nibbles == extra
        assert got.data().hex() == "".join(f"{n:x}" for n in data[:40])


@cocotb.test()
async def read_twice_and_abort(dut):
    """The memory can be read again; loading a bitstream ends a read."""
    tb = RecorderTB(dut)
    await tb.begin()
    ref = await tb.record(settings(), traffic(random.Random(9), 300))
    await tb.stop()
    first = await tb.read()
    assert await tb.read() == first and decode(first) == ref.snapshot()
    dut.dump.value = 1
    await FallingEdge(dut.clk)
    dut.dump.value = 0
    dut.stop_dump.value = 1
    await FallingEdge(dut.clk)
    dut.stop_dump.value = 0
    dut.dump_tick.value = 1
    for _ in range(64):
        assert int(dut.sout.value) == 0
        await FallingEdge(dut.clk)
    dut.dump_tick.value = 0
    await check(tb, settings(), traffic(random.Random(10), 50))


@cocotb.test()
async def the_host_fills(dut):
    """Words go to 0, 1 and so on; the 257th and an unfinished one nowhere. Then it records as ever."""
    tb = RecorderTB(dut)
    await tb.begin()
    rng = random.Random(3)
    old = [rng.getrandbits(16) for _ in range(257)]
    await tb.fill(old)
    want = old[:256]
    assert await tb.read() == b"".join(w.to_bytes(2, "big") for w in want)
    new = [rng.getrandbits(16) for _ in range(40)]
    await tb.fill(new, extra_bits=15)
    want[:40] = new
    assert await tb.read() == b"".join(w.to_bytes(2, "big") for w in want)
    await tb.fill(old)  # full again: the recording must not start as wrapped
    got = await check(tb, settings(), traffic(rng, 60))
    assert len(got.entries) < RING
    await check(tb, settings(fabric=True), traffic(rng, 60))
