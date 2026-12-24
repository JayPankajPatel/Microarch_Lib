"""The player against a reference in Python, clock by clock (ADR 0043)."""

from __future__ import annotations

import random
from dataclasses import dataclass

import cocotb
from cocotb.triggers import FallingEdge
from snapshot import clocks, settings

from base_tb import BaseTB

HEADER = 255


@dataclass
class Replay:
    entries: list[tuple[int, int]]  # (time code, levels)
    mask: int = 0xFF
    loop: bool = False
    open_drain: bool = False
    last: int | None = None  # in the header, if not the number of entries minus 1

    def words(self) -> dict[int, int]:
        last = len(self.entries) - 1 if self.last is None else self.last
        words = {i: t << 8 | levels for i, (t, levels) in enumerate(self.entries)}
        return words | {HEADER: self.mask << 8 | last}

    def pins(self, n: int) -> list[tuple[int, int]]:
        """(enable, value) in each of n clocks, the first being the first a pin can be on."""
        out: list[tuple[int, int]] = []
        off = (0, 0 if self.open_drain else self.entries[0][1])
        out += [off] * clocks(self.entries[0][0])
        k = 0
        while len(out) < n:
            levels = self.entries[k][1]
            now = (self.mask & ~levels, 0) if self.open_drain else (self.mask, levels)
            if k + 1 < len(self.entries):
                k += 1
            elif self.loop:
                k = 0
            else:
                out += [now] * (n - len(out))
                break
            out += [now] * max(1, clocks(self.entries[k][0]))
        return out[:n]


class ReplayTB(BaseTB):
    def _build_interfaces(self) -> None:
        """No bus on this module."""

    async def begin(self) -> None:
        d = self.dut
        for s in (d.enable, d.run, d.loop, d.open_drain, d.fab_trigger, d.cfg, d.pins):
            s.value = 0
        for s in (d.fill, d.fill_addr, d.fill_data):
            s.value = 0
        self.start_clock()
        await self.reset(3)
        await FallingEdge(self.clk)

    async def fill(self, words: dict[int, int]) -> None:
        d = self.dut
        # Every other word is a trap: it would show on the pins.
        for addr in range(256):
            d.fill.value = 1
            d.fill_addr.value = addr
            d.fill_data.value = words.get(addr, 0x0100 | random.randrange(256))
            await FallingEdge(self.clk)
        d.fill.value = 0

    def seen(self) -> tuple[int, int]:
        return int(self.dut.pin_oe.value), int(self.dut.pin_out.value)

    async def start(self, what: Replay, cfg: int = 0) -> None:
        """Up to `run`, 16 clocks after `enable` as on the chip."""
        d = self.dut
        d.enable.value = 0
        d.run.value = 0
        d.rst_n.value = 0
        await self.fill(what.words())
        d.rst_n.value = 1
        d.loop.value = what.loop
        d.open_drain.value = what.open_drain
        d.cfg.value = cfg >> 1 & 0x3F
        await FallingEdge(self.clk)
        d.enable.value = 1
        for _ in range(16):
            await FallingEdge(self.clk)
            assert self.seen()[0] == 0, "drives before it runs"
        assert int(d.mask.value) == what.mask
        d.run.value = 1

    async def compare(self, what: Replay, n: int) -> None:
        for i, want in enumerate(what.pins(n)):
            await FallingEdge(self.clk)
            assert self.seen() == want, f"clock {i}: {self.seen()}, not {want}"

    async def check(self, what: Replay, n: int) -> None:
        await self.start(what)
        await self.compare(what, n)


def recording(rng: random.Random, n: int, longest: int) -> list[tuple[int, int]]:
    return [
        (
            0 if i == 0 else rng.randint(1, rng.choice([1, 3, longest])),
            rng.randrange(256),
        )
        for i in range(n)
    ]


@cocotb.test()
async def random_replays(dut):
    """Every length, mask, and pin type, once and looping."""
    tb = ReplayTB(dut)
    await tb.begin()
    rng = random.Random(1)
    for i in range(60):
        n = rng.choice([1, 2, 3, 5, 40, 254, 255])
        what = Replay(
            recording(rng, n, rng.choice([1, 4, 40, 70])),
            mask=rng.choice([0xFF, rng.randrange(256)]),
            loop=bool(i & 1),
            open_drain=bool(i & 2),
        )
        await tb.check(what, 700)


@cocotb.test()
async def every_time_code(dut):
    """Codes 00 to A0 between two entries: exactly clocks(code), 00 like 01."""
    tb = ReplayTB(dut)
    await tb.begin()
    codes = list(range(0xA1))
    entries = [(0, 0)] + [(c, (i + 1) & 0xFF) for i, c in enumerate(codes)]
    what = Replay(entries)
    await tb.check(what, sum(max(1, clocks(c)) for c in codes) + 20)


@cocotb.test()
async def longest_time_code(dut):
    """Code FF."""
    tb = ReplayTB(dut)
    await tb.begin()
    await tb.start(Replay([(0, 0x55), (0xFF, 0xAA)]))
    n = 0
    while tb.seen() != (0xFF, 0x55):
        await FallingEdge(tb.clk)
    while tb.seen() == (0xFF, 0x55):
        await FallingEdge(tb.clk)
        n += 1
    assert n == clocks(0xFF) and tb.seen() == (0xFF, 0xAA)


@cocotb.test()
async def first_entry_waits(dut):
    """A time in entry 0 delays the start; its levels are there already, the enable is not."""
    tb = ReplayTB(dut)
    await tb.begin()
    for code in (1, 2, 31, 40):
        await tb.check(Replay([(code, 0xA5), (1, 0x5A)], loop=True), 300)


@cocotb.test()
async def last_is_255(dut):
    """Counts as 254: the header is never played."""
    tb = ReplayTB(dut)
    await tb.begin()
    entries = recording(random.Random(4), 255, 2)
    for loop in (False, True):
        await tb.check(Replay(entries, last=255, loop=loop), 900)


@cocotb.test()
async def waits_for_the_trigger(dut):
    """Each source and edge; the wrong pin and the wrong edge do nothing."""
    tb = ReplayTB(dut)
    await tb.begin()
    what = Replay([(0, 0x0F), (3, 0xF0), (1, 0x3C)], mask=0x7E)
    for source in [*(f"pin{k}" for k in range(8)), "fabric"]:
        for rising in (False, True):
            dut.pins.value = 0
            dut.fab_trigger.value = 0
            await tb.start(what, settings(trigger=source, rising=rising))
            if source == "fabric":
                quiet, fire, level = 0xFF, dut.fab_trigger, 1
                latency = 2
            else:
                bit = 1 << int(source[3])
                quiet = 0xFF & ~bit if rising else 0xFF
                level = quiet | bit if rising else 0xFF & ~bit
                fire, latency = dut.pins, 3
            for value in (quiet, quiet):  # the others move; ours rises if it must fall
                dut.pins.value = value
                for _ in range(12):
                    await FallingEdge(tb.clk)
                    assert tb.seen() == (0, 0x0F)
            fire.value = level
            for _ in range(latency - 1):
                await FallingEdge(tb.clk)
                assert tb.seen()[0] == 0, "earlier than documented"
            await tb.compare(what, 40)


@cocotb.test()
async def enable_off_lets_go(dut):
    """The enables go off alone; the levels stay for that clock (ADR 0040)."""
    tb = ReplayTB(dut)
    await tb.begin()
    await tb.start(Replay([(0, 0xC3)], mask=0xFF))
    for _ in range(5):
        await FallingEdge(tb.clk)
    assert tb.seen() == (0xFF, 0xC3)
    dut.enable.value = 0
    dut.run.value = 0
    await FallingEdge(tb.clk)
    assert tb.seen() == (0, 0xC3)
