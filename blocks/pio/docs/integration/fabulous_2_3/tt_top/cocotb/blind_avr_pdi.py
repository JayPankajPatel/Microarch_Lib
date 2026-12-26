"""Blind draw 5 (#39), AVR PDI: sigrok reads the instructions of pdi_from_sram and the answers of a device
model, and the chip writes the same answers into its memory.

A message is an instruction with random addresses and data. The device is ours, by the XMEGA AU manual
(Atmel 8331F, chapter 32). Not one of the chip tests, because it needs sigrok-cli (or its path in SIGROK):

    make BUILD=... COCOTB_TEST_MODULES=blind_avr_pdi
"""

from __future__ import annotations

import os
import random
import subprocess
from collections.abc import Generator
from itertools import pairwise
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import cocotb
from avr_pdi import (
    KEY,
    POINTERS,
    Instruction,
    Reply,
    key,
    ld,
    ldcs,
    lds,
    pdi_image,
    repeat,
    replies,
    st,
    stcs,
    sts,
)
from cocotb.triggers import Timer, ValueChange
from cocotb.utils import get_sim_time
from snapshot import memory_settings
from test_memory import MemoryTB

CLOCK = 20  # ns: this design runs at the simulation's 50 MHz
DATA, CLK = 1 << 4, 1 << 5
# ns. The line is high for longer than the longest reset pulse a device may need, then the clock starts
# (32.3.1). A clock below about 10 kHz turns the interface off (32.3.2).
RESET_PULSE, ENABLE_START, SLOWEST = 1000, 100_000, 100_000
GUARD = (
    128,
    64,
    32,
    16,
    8,
    4,
    2,
    2,
)  # idle bits before an answer, by CTRL (table 32-1)
REGISTERS = ("status", "reset", "ctrl")

Change = tuple[float, int]  # ns, PDI_DATA and, times 2, PDI_CLK


class Device:
    """The interface of an XMEGA. ``log`` has every instruction in sigrok's words."""

    def __init__(self, dut: Any) -> None:
        self.dut = dut
        self.memory: dict[int, int] = {}
        self.control = [0, 0, 0]
        self.pointer = 0
        self.log: list[str] = []
        self.answers: list[bytes] = []
        self.breaks = 0
        self.faults: dict[int, str] = {}  # by the number of the answer
        self.changes: list[Change] = [(get_sim_time("ns"), 3)]
        self.controller = self.instructions()
        next(self.controller)
        self.tasks = [
            cocotb.start_soon(self.watch(dut.pad4)),
            cocotb.start_soon(self.watch(dut.pad5)),
            cocotb.start_soon(self.clocked()),
        ]

    # ---- the lines
    async def watch(self, pad: Any) -> None:
        while True:
            await ValueChange(pad)
            now = int(self.dut.pad4.value) | int(self.dut.pad5.value) << 1
            if (now ^ self.changes[-1][1]) & 1 and len(self.changes) > 1:
                assert not now & 2, "PDI_DATA changes while the clock is high"
            self.changes.append((get_sim_time("ns"), now))

    async def clocked(self) -> None:
        clk = self.dut.pad5
        while int(self.dut.uio_oe.value) != DATA | CLK:
            await ValueChange(self.dut.uio_oe)
        enabled = get_sim_time("ns")
        assert int(self.dut.uio_out.value) & (DATA | CLK) == DATA | CLK
        bits: list[int] = []
        out: list[int] = []
        high = 0
        fell = enabled
        while True:
            await ValueChange(clk)
            now = get_sim_time("ns")
            assert int(clk.value) == 0
            if high == 0:
                assert RESET_PULSE < now - enabled < ENABLE_START
            else:
                assert now - fell < SLOWEST
            fell = now
            level = out.pop(0) if out else 1
            await Timer(random.randint(5, 120), "ns")
            self.dut.ext4.value = level
            await ValueChange(clk)
            sample = int(self.dut.pad4.value)
            if out or not level:
                assert sample == level and (
                    level or not int(self.dut.uio_oe.value) & DATA
                )
                continue
            high += 1
            if high <= 16:
                assert sample == 1, "not 16 clocks of high to enable"
            elif bits or sample == 0:
                bits.append(sample)
            if len(bits) == 12:
                out = self.character(bits)
                bits = []

    def character(self, bits: list[int]) -> list[int]:
        """Takes 12 bits and returns those of the answer, if this was the end of a question."""
        if not any(bits):
            self.breaks += 1
            return []
        assert bits[10:] == [1, 1], "frame error"
        assert sum(bits[1:10]) % 2 == 0, "parity error"
        answer = self.controller.send(sum(b << i for i, b in enumerate(bits[1:9])))
        if answer is None:
            return []
        self.controller.send(None)
        out = [1] * GUARD[self.control[2]]
        fault = self.faults.get(len(self.answers) - 1)
        for byte in answer:
            data = [byte >> i & 1 for i in range(8)]
            if fault:
                parity = (sum(data) + (fault == "parity")) % 2
                out += [0, *data, parity, int(fault != "stop"), 1, 1, 1]
                continue
            # Two stop bits by the manual, one by what sigrok's authors saw. Then it may need some time.
            out += [0, *data, sum(data) % 2, *[1] * random.choice([1, 2, 2, 5])]
        return out

    # ---- the controller
    def take(self, size: int) -> Generator[bytes | None, int, int]:
        value = 0
        for i in range(size):
            value |= (yield None) << 8 * i
        return value

    def load(self, address: int, size: int) -> int:
        assert self.control[0] & 2, "the memories are not open"
        return sum(
            self.memory.setdefault(address + i, random.getrandbits(8)) << 8 * i
            for i in range(size)
        )

    def store(self, address: int, value: int, size: int) -> None:
        assert self.control[0] & 2, "the memories are not open"
        for i in range(size):
            self.memory[address + i] = value >> 8 * i & 0xFF

    def instructions(self) -> Generator[bytes | None, Any, None]:
        more = 0
        while True:
            opcode = yield None
            kind, high, low = opcode >> 5, (opcode >> 2 & 3), (opcode & 3) + 1
            answer = b""
            times, more = more + 1, 0
            if kind in (0, 2):  # LDS, STS
                text = [("LDS", "STS")[kind // 2]]
                self.pointer = yield from self.take(high + 1)
                text.append(f"{self.pointer:#0{2 * high + 4}x}")
                if kind == 0:
                    value = self.load(self.pointer, low)
                    answer = value.to_bytes(low, "little")
                else:
                    value = yield from self.take(low)
                    self.store(self.pointer, value, low)
                text.append(f"{value:#0{2 * low + 2}x}")
            elif kind in (1, 3):  # LD, ST
                text = [("LD", "ST")[kind // 2], POINTERS[high]]
                for _ in range(times):
                    if kind == 1:
                        value = self.load(self.pointer, low)
                        answer += value.to_bytes(low, "little")
                    else:
                        value = yield from self.take(low)
                        if high == 2:
                            self.pointer = value
                        else:
                            self.store(self.pointer, value, low)
                    if high == 1:
                        self.pointer += low
                    text.append(f"{value:#0{2 * low + 2}x}")
            elif kind == 5:
                more = yield from self.take(low)
                text = ["REPEAT", f"{more:#04x}"]
            elif kind == 7:
                value = yield from self.take(8)
                assert value == KEY
                self.control[0] |= 2
                text = ["KEY", f"{value:#018x}"]
            else:  # LDCS, STCS
                register = opcode & 15
                if kind == 4:
                    value = self.control[register]
                    answer = bytes([value])
                else:
                    value = yield from self.take(1)
                    self.control[register] = value
                text = [
                    ("LDCS", "STCS")[kind // 6],
                    REGISTERS[register],
                    f"{value:#04x}",
                ]
            self.log.append(" ".join(text))
            if answer:
                self.answers.append(answer)
                yield answer


def random_program() -> list[Instruction]:
    """Opens the device's memories, then 8 LDS, 5 blocks of LD, 5 LDCS, 6 STS and 3 ST in any order."""

    def address(size: int) -> int:
        return random.getrandbits(8 * size - 1)

    def direct() -> list[Instruction]:
        size = random.randint(1, 4)
        return [lds(address(size), size, random.randint(1, 4))]

    def block() -> list[Instruction]:
        size, times = random.randint(1, 2), random.randint(2, 4)
        return [
            st("ptr", address(4), 4),
            repeat(times - 1),
            ld("*(ptr++)", size, times),
        ]

    def written() -> list[Instruction]:
        size, width = random.randint(1, 4), random.randint(1, 4)
        place = address(size)
        return [sts(place, size, random.getrandbits(8 * width), width)]

    def through_pointer() -> list[Instruction]:
        width = random.randint(1, 4)
        return [
            st("ptr", address(4), 4),
            st("*(ptr)", random.getrandbits(8 * width), width),
        ]

    parts = (
        [direct() for _ in range(8)]
        + [block() for _ in range(5)]
        + [[ldcs(random.randint(0, 2))] for _ in range(5)]
    )
    parts += [written() for _ in range(6)] + [through_pointer() for _ in range(3)]
    # What was written is there afterwards.
    parts.append([sts(0x1234, 2, 0xC0DE, 2), lds(0x1234, 2, 2)])
    random.shuffle(parts)
    # The first answer after the 128 idle bits of a reset, the others after a random time.
    start = [ldcs(2), stcs(2, random.randint(1, 7)), key(), ldcs(0)]
    return start + [instruction for part in parts for instruction in part]


@cocotb.test()
async def instructions_and_answers(dut: Any) -> None:
    tb = MemoryTB(dut)
    await tb.begin()
    program = random_program()
    good = len(program)
    program += [ldcs(0), ldcs(0)]  # with damaged answers
    await tb.fill(pdi_image(program, end_with_break=True))
    device = Device(dut)
    asked = [i for i in program if i.answers]
    device.faults = {len(asked) - 2: "parity", len(asked) - 1: "stop"}
    await tb.load("pdi_from_sram", memory_settings())
    for _ in range(100):
        await Timer(200, "us")
        if device.breaks:
            break
    await Timer(50, "us")
    assert int(dut.uio_oe.value) & (DATA | CLK) == DATA | CLK
    assert device.breaks == 1 and len(device.log) == len(program)
    for task in device.tasks:
        task.cancel()
    assert len(asked) == len(device.answers) >= 22
    assert "LDS 0x1234 0xc0de" in device.log

    got = sigrok(device.changes)
    assert got[:good] == device.log[:good]
    await tb.stop()
    want = [
        Reply(a, "damaged" if i in device.faults else "")
        for i, a in enumerate(device.answers)
    ]
    assert replies(await tb.read(), program) == want
    dut._log.info(
        f"coverage: sigrok read {good} instructions, {len(asked) - 2} of them with answers "
        f"({sum(map(len, device.answers[:-2]))} bytes), the chip read the same and saw both damaged ones"
    )


def sigrok(changes: list[Change]) -> list[str]:
    """Every instruction with its data, as sigrok's decoder reads them."""
    samples = bytearray()
    begin = changes[0][0]
    for (_, levels), (until, _) in pairwise(changes):
        samples += bytes([levels]) * (round((until - begin) / CLOCK) - len(samples))
    # Without the break at the end: sigrok's decoder cannot take one between two instructions.
    lows = samples.rfind(bytes([0]) * 5)
    first = lows - 11 * 45
    with TemporaryDirectory() as folder:
        path = Path(folder, "pins.bin")
        path.write_bytes(samples[:first])
        text = subprocess.run(
            [
                os.environ.get("SIGROK", "sigrok-cli"),
                *(
                    "-I",
                    f"binary:numchannels=2:samplerate={10**9 // CLOCK}",
                    "-i",
                    str(path),
                ),
                *("-P", "avr_pdi:data=0:reset=1"),
                *("-A", "avr_pdi=cmd-data:parity-err:stop-err"),
            ],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    keep = os.environ.get("TRACE_DIR")
    if keep:
        Path(keep, "avr_pdi_sigrok.txt").write_text(text)
    return [line.split(": ", 1)[1] for line in text.splitlines()]
