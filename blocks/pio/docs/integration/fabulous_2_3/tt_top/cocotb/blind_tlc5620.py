"""Blind draw 4 (#39), TLC5620: sigrok reads the settings that tlc5620_from_sram sends to the converter.

A message is a setting: channel, range and 8 random bits. Not one of the chip tests, because it needs
sigrok-cli (or its path in SIGROK):

    make BUILD=... COCOTB_TEST_MODULES=blind_tlc5620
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
from cocotb.triggers import FallingEdge, ValueChange
from cocotb.utils import get_sim_time
from snapshot import memory_settings
from test_memory import MemoryTB
from tlc5620 import CHANNELS, Setting, tlc5620_image

CLOCK = 20  # ns: this design runs at the simulation's 50 MHz
SETTINGS = 24
DATA, CLK, LOAD, LDAC = (1 << i for i in range(4))  # on uio[7:4]
# Data sheet SLAS081E, recommended operating conditions, in ns
PERIOD, SETUP, HOLD, CLK_TO_LOAD, LOAD_TO_CLK, PULSE = 1000, 50, 50, 50, 50, 250

Change = tuple[float, int]  # ns, levels of the four pins


@cocotb.test()
async def sigrok_reads_every_setting(dut: Any) -> None:
    tb = MemoryTB(dut)
    await tb.begin()
    settings = [
        Setting(
            random.choice(CHANNELS),
            random.getrandbits(8),
            double=random.random() < 0.5,
            update=random.random() < 0.4,
        )
        for _ in range(SETTINGS)
    ]
    await tb.fill(tlc5620_image(settings))
    await tb.load("tlc5620_from_sram", memory_settings())
    while int(dut.uio_oe.value) == 0:
        await FallingEdge(dut.clk)
    assert int(dut.uio_oe.value) == 0xF0
    changes: list[Change] = [(get_sim_time("ns"), int(dut.uio_out.value) >> 4)]
    assert changes[0][1] == LOAD | LDAC
    watch = cocotb.start_soon(follow(dut, changes))
    sent = [*settings, *settings[:4]]  # the list starts again
    await tb.clocks(len(sent) * 59 * 13 + 400)
    assert int(dut.uio_oe.value) == 0xF0
    watch.cancel()

    own = converter(changes)
    want = events(sent)
    assert own[: len(want)] == want
    starts = [
        t
        for (t, new), (_, old) in zip(changes[1:], changes, strict=False)
        if old & LOAD and not new & LOAD
    ]
    ticks = [(b - a) / CLOCK / 13 for a, b in pairwise(starts)]
    assert ticks[: len(sent) - 1] == [59 if s.update else 55 for s in sent[:-1]], (
        "not a steady rate"
    )
    got = sigrok(changes)
    assert got[: len(want)] == want
    dut._log.info(
        f"coverage: sigrok read {len(sent)} of {len(sent)} settings and {len(want) - len(sent)} updates"
    )


async def follow(dut: Any, changes: list[Change]) -> None:
    while True:
        await ValueChange(dut.uio_out)
        now = int(dut.uio_out.value) >> 4
        if now != changes[-1][1]:
            changes.append((get_sim_time("ns"), now))


def events(settings: list[Setting]) -> list[str]:
    """What the converter does: "A=17*2" for a register, "update" for all outputs."""
    out = []
    for s in settings:
        out.append(f"{s.channel}={s.value}*{2 if s.double else 1}")
        if s.update:
            out.append("update")
    return out


def converter(changes: list[Change]) -> list[str]:
    """The TLC5620 by its data sheet, with the times that it asks for."""
    out: list[str] = []
    bits = ""
    last = {
        name: float("-inf")
        for name in ("data", "fall", "load rises", "load falls", "ldac falls")
    }
    for (_, old), (now, new) in pairwise(changes):
        rose, fell = new & ~old, old & ~new
        if (rose | fell) & DATA:
            assert now - last["fall"] >= HOLD
            last["data"] = now
        if fell & CLK:
            assert now - last["data"] >= SETUP and not (rose | fell) & DATA
            assert now - last["fall"] >= PERIOD, "CLK too fast"
            assert now - last["load rises"] >= LOAD_TO_CLK and new & LOAD
            last["fall"] = now
            bits += str(new & DATA)
        if fell & LOAD:
            assert now - last["fall"] >= CLK_TO_LOAD
            last["load falls"] = now
            assert len(bits) == 11, f"{len(bits)} bits"
            word = int(bits, 2)
            out.append(f"{CHANNELS[word >> 9]}={word & 0xFF}*{1 + (word >> 8 & 1)}")
            assert new & LDAC, "the output changes at once"
            bits = ""
        if rose & LOAD:
            assert now - last["load falls"] >= PULSE
            last["load rises"] = now
        if fell & LDAC:
            assert new & LOAD
            last["ldac falls"] = now
            out.append("update")
        if rose & LDAC:
            assert now - last["ldac falls"] >= PULSE
    return out


def sigrok(changes: list[Change]) -> list[str]:
    """The same events as sigrok's decoder reads them."""
    samples = bytearray(bytes([LOAD | LDAC]) * 50)
    for (start, levels), (end, _) in pairwise(changes):
        samples += bytes([levels]) * round((end - start) / CLOCK)
    with TemporaryDirectory() as folder:
        path = Path(folder, "pins.bin")
        path.write_bytes(samples)
        text = subprocess.run(
            [
                os.environ.get("SIGROK", "sigrok-cli"),
                *(
                    "-I",
                    f"binary:numchannels=4:samplerate={10**9 // CLOCK}",
                    "-i",
                    str(path),
                ),
                *("-P", "tlc5620:data=0:clk=1:load=2:ldac=3", "-A", "tlc5620"),
            ],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    keep = os.environ.get("TRACE_DIR")
    if keep:
        Path(keep, "tlc5620_sigrok.txt").write_text(text)
    out: list[str] = []
    channel, gain = "", ""
    for line in text.splitlines():
        note = line.split(": ", 1)[1]
        assert "too short" not in note
        if note.startswith("DAC select: "):
            channel = note[-1]
        elif note.startswith("Gain: x"):
            gain = note[-1]
        elif note.startswith("DAC value: "):
            out.append(f"{channel}={note[11:]}*{gain}")
        elif note.startswith("LDAC") or note == "Falling edge on LDAC":
            out.append("update")
    return out
