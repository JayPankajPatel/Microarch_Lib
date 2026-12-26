"""Blind draw 3 (#39), DALI: sigrok reads the commands of dali_from_sram and the answers of a lamp model,
and the chip writes the same answers into its memory.

Not one of the chip tests, because it needs sigrok-cli (or its path in SIGROK) and a second of bus time:

    make BUILD=... COCOTB_TEST_MODULES=blind_dali

DALI_CLK is the clock in Hz that the bitstream was built for, 50 MHz if it is not set. The simulation counts
clocks, so a bitstream for a slow clock runs the same test in less time.
"""

from __future__ import annotations

import os
import random
import subprocess
from itertools import pairwise
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import cocotb
from cocotb.triggers import Timer, ValueChange
from cocotb.utils import get_sim_time
from dali import Answer, answers, dali_image
from snapshot import memory_settings
from test_memory import MemoryTB

F_CLK = int(os.environ.get("DALI_CLK", "50000000"))
US = F_CLK / 1e6 * 20_000  # ps in the simulation, whose clock has 20 ns
TX, RX = 1 << 4, 1 << 0
HALF = 416.7
# IEC 62386-101, in us. What a controller sends (8.3.1, for more than one controller, the strict one),
# and what a receiver has to take (table 18 and 19, from Renesas R01AN4653).
SENT_HALF, SENT_BIT = (400.0, 433.3), (800.0, 866.7)
TAKEN_HALF, TAKEN_BIT = (333.3, 500.0), (666.7, 1000.0)
# When an answer starts, in us after the end of the command's last bit (8.2.4). After a 1 the last edge is half
# a bit earlier. Whether the standard counts from there is not in the part of it that is public, so the first
# two are for the stricter reading. Lamps answer after 5.5 to 10.5 ms.
TAKEN_START, IGNORED_START, LAMP_START = (
    (2400 - HALF, 12_400),
    13_400 - HALF,
    (5500, 10_500),
)
MESSAGES = 20

Change = tuple[float, int]  # us, level


class Bus:
    """One wire: low when the chip or the lamp pulls it low."""

    def __init__(self, dut: Any) -> None:
        self.dut = dut
        self.chip = self.lamp = 1
        self.changes: list[Change] = [(self.now(), 1)]
        cocotb.start_soon(self.follow())

    def now(self) -> float:
        return get_sim_time("ps") / US

    async def follow(self) -> None:
        while True:
            await ValueChange(self.dut.pad4)
            self.chip = int(self.dut.pad4.value)
            self.settle()

    def pull(self, level: int) -> None:
        self.lamp = level
        self.settle()

    def settle(self) -> None:
        level = self.chip & self.lamp
        self.dut.ext0.value = level
        if level != self.changes[-1][1]:
            self.changes.append((self.now(), level))


def read_frame(
    edges: list[Change], half: tuple[float, float], bit: tuple[float, float]
) -> tuple[int, float]:
    """The bits after the start bit, with a 1 in front, and when the last bit ended (us)."""
    levels = ""
    for (start, level), (end, _) in pairwise(edges):
        width = end - start
        if half[0] <= width <= half[1]:
            levels += str(level)
        else:
            assert bit[0] <= width <= bit[1], f"{width:.1f} us is no bit time"
            levels += 2 * str(level)
    assert edges[0][1] == 0 and edges[-1][1] == 1
    end = edges[-1][0]
    if len(levels) % 2:  # the last bit's second half is part of the idle time
        levels += "1"
        end += HALF
    pairs = [levels[i : i + 2] for i in range(0, len(levels), 2)]
    assert set(pairs) <= {"01", "10"} and pairs[0] == "01"
    return int("".join(p[1] for p in pairs), 2), end


async def lamp(bus: Bus, plan: list[tuple[float, str]], heard: list[int]) -> None:
    """Reads each command and answers it by the plan: (us after the command, bits), no bits for nothing."""
    for start, bits in plan:
        first = len(bus.changes)
        while len(bus.changes) == first:
            await wait(HALF)
        # 17 bits, and less than the shortest time to an answer
        await wait(17 * 2 * HALF + 1400)
        command, end = read_frame(bus.changes[first:], SENT_HALF, SENT_BIT)
        assert command >> 16 == 1, "not a frame of 16 bits"
        heard.append(command & 0xFFFF)
        if not bits:
            continue
        await wait(end + start - bus.now())
        # Anything that a receiver has to take. A whole bit gets the sum of two halves.
        short, long = random.choice([(415, 418), (367, 466), (335, 498)])
        for value in bits:
            for level in (1 - int(value), int(value)):
                bus.pull(level)
                await wait(random.uniform(short, long))
        bus.pull(1)


async def wait(us: float) -> None:
    await Timer(round(us * US), "ps")


@cocotb.test()
async def commands_and_answers(dut: Any) -> None:
    tb = MemoryTB(dut)
    await tb.begin()
    want: list[Answer] = []
    plan: list[tuple[float, str]] = []
    # The first and the last moment for an answer, and then as lamps do it.
    starts: list[float] = [TAKEN_START[0] + 20, TAKEN_START[1] - 20]
    starts += [random.uniform(*LAMP_START) for _ in range(MESSAGES - 2)]
    replies = [random.getrandbits(8) for _ in starts]
    whole = [
        (t, f"1{r:08b}", Answer.data(r)) for t, r in zip(starts, replies, strict=True)
    ]
    odd = [
        (0.0, "", Answer.none()),
        (IGNORED_START + 20, f"1{random.getrandbits(8):08b}", Answer.none()),
        (8000.0, "1010", Answer.damaged()),
    ]
    mixed = whole + odd
    random.shuffle(mixed)
    for start, bits, answer in mixed:
        plan.append((start, bits))
        want.append(answer)
    commands = [(random.getrandbits(8), random.getrandbits(8)) for _ in plan]
    await tb.fill(dali_image(commands))

    bus = Bus(dut)
    heard: list[int] = []
    cocotb.start_soon(lamp(bus, plan, heard))
    await tb.load("dali_from_sram", memory_settings())
    await wait(len(plan) * 52 * 2 * HALF + 60_000)
    assert int(dut.uio_oe.value) == TX
    assert heard == [a << 8 | d for a, d in commands]
    # Nothing after the list, and enough idle time between a frame and the next.
    assert bus.now() - bus.changes[-1][0] > 50_000

    got = sigrok(bus.changes, bus.now())
    lines = []
    for (address, data), (_, bits) in zip(commands, plan, strict=True):
        lines.append(f"{address:02X}{data:02X}")
        if len(bits) == 9:
            lines.append(f"{int(bits[1:], 2):02X}")
    assert got == lines
    await tb.stop()
    dump = await tb.read()
    wrong = [
        f"answer {i} at {start:.0f} us: {bits} is {got}, not {expected}"
        for i, ((start, bits), got, expected) in enumerate(
            zip(plan, answers(dump), want, strict=True)
        )
        if got != expected
    ]
    assert not wrong, wrong
    assert [
        (w >> 20 & 0xFF, w >> 12 & 0xFF) for w in words(dump, len(plan))
    ] == commands
    dut._log.info(
        f"coverage: sigrok read {len(plan)} commands and {len(got) - len(plan)} answers, "
        f"the chip {sum(a.kind == 'data' for a in answers(dump))} answers"
    )


def words(dump: bytes, count: int) -> list[int]:
    return [int.from_bytes(dump[4 * i : 4 * i + 4], "big") for i in range(count)]


def sigrok(changes: list[Change], end: float) -> list[str]:
    """Every frame's bytes in hex as sigrok's decoder reads them: 4 digits a command, 2 an answer."""
    rate = 200_000
    samples = bytearray()
    for (_, level), (until, _) in pairwise([*changes, (end, 1)]):
        samples += bytes([level]) * (
            round(until * rate / 1e6) - round(changes[0][0] * rate / 1e6) - len(samples)
        )
    with TemporaryDirectory() as folder:
        path = Path(folder, "bus.bin")
        path.write_bytes(samples)
        text = subprocess.run(
            [
                os.environ.get("SIGROK", "sigrok-cli"),
                *("-I", f"binary:numchannels=1:samplerate={rate}", "-i", str(path)),
                *("-P", "dali:dali=0", "-A", "dali=raw"),
            ],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    keep = os.environ.get("TRACE_DIR")
    if keep:
        Path(keep, "dali_sigrok.txt").write_text(text)
    out: list[str] = []
    for line in text.splitlines():
        kind, value = line.split(": ")[1:]
        if kind == "Startbit":
            assert value == "1"
            out.append("")
        else:  # "Raw data" twice for a command, "Reply" for an answer
            out[-1] += value
    return out
