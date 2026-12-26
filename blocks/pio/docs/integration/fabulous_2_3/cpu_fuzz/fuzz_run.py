"""The chip fuzzes two processors; then every finding runs again, alone and without the chip.

See README.md here. ROUNDS (8) rounds of 24 tests. CORE_A is the processor on trial: with serv_step, the good
one against itself, nothing may be found.
"""

from __future__ import annotations

import os
from typing import Any

import cocotb
from cocotb.triggers import ClockCycles, Timer
from cpu_fuzz import LOAD_X2, LOAD_X3, STORE_X1, TESTS, Test, findings, fuzz_image
from iss import Processor
from snapshot import memory_settings
from test_memory import MemoryTB

ROUND = 25_600  # clocks
ROUNDS = int(os.environ.get("ROUNDS", "8"))
SCK, DATA = 1 << 5, 1 << 4


@cocotb.test()
async def fuzz(dut: Any) -> None:
    tb = MemoryTB(dut.tb)
    await tb.begin()
    await tb.fill(fuzz_image())
    await tb.load("cpu_fuzzer", memory_settings())
    clocks = 0
    for _ in range(ROUNDS):
        await Timer(ROUND * 20, "ns")
        clocks += ROUND
        # A processor that answers with an unknown value would stop the fuzzer without a word.
        assert dut.a.value.is_resolvable and dut.b.value.is_resolvable, (
            "a processor gives an unknown value"
        )
    await tb.stop()
    dump = await tb.read()
    found = findings(dump)
    if os.environ.get("CORE_A") == "serv_step":
        assert not found
    for test in found:
        right, good, trial = await alone(dut, test)
        assert good == right, f"the reference is wrong: {test}"
        assert trial != right, f"a false alarm: {test}"
        dut._log.info(
            f"coverage: {test.clocks * 20e-6:7.3f} ms {test.name:9s} {test.instruction:08x} x2={test.x2:08x} "
            f"x3={test.x3:08x} right {text(right)} got {text(trial)}"
        )
    dut._log.info(
        f"coverage: {ROUNDS * len(TESTS)} tests, {clocks * 20e-6:.1f} ms, {len(found)} kinds differ"
    )


def text(answers: list[int]) -> str:
    return " ".join(f"{a:08x}" for a in answers)


async def alone(dut: Any, test: Test) -> tuple[list[int], list[int], list[int]]:
    """What iss.py, the reference and the processor on trial answer to one test."""
    store = next(k.store for k in TESTS if k.name == test.name)
    program = [(LOAD_X2, test.x2), (LOAD_X3, test.x3), (test.instruction, 0)]
    program += [(STORE_X1, 0)] if store else []
    port = dut.target
    port.by_hand.value = 1
    port.hand_sck.value = 0
    await ClockCycles(dut.tb.clk, 140)
    model = Processor()
    right = [model.step(*step) for step in program][2:]
    trial, good = [], []
    for word, data in [*program, (LOAD_X2, 0)]:
        a = b = 0
        for i in range(63, -1, -1):
            port.hand_data.value = (word << 32 | data) >> i & 1
            port.hand_sck.value = 0
            await ClockCycles(dut.tb.clk, 3)
            a, b = a << 1 | int(dut.a.value), b << 1 | int(dut.b.value)
            port.hand_sck.value = 1
            await ClockCycles(dut.tb.clk, 2)
        trial.append(a)
        good.append(b)
    return right, good[3:], trial[3:]
