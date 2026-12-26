"""Blind draw 1 (#39), S/PDIF: sigrok reads what spdif_from_sram sends through the chip's pins.

A message is a frame: a left and a right sample of 24 random bits. Not one of the chip tests, because it
needs sigrok-cli (or its path in SIGROK):

    make BUILD=... COCOTB_TEST_MODULES=blind_spdif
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
from spdif import FRAMES, spdif_image
from test_memory import MemoryTB

F_CLK = 49_152_000  # for 48 kHz. The simulation counts clocks, so its own 50 MHz does not matter.
CELL = 8  # clocks for half a bit
BLOCK = 192  # frames
SENT = BLOCK + 12  # so the second block's start is in it
LINE = 1 << 4
STATUS = {2, 25, 32, 33, 35}  # the ones: no copyright, 48 kHz, 24 bits (IEC 60958-3)
PREAMBLES = {"11101000": "B", "11100010": "M", "11100100": "W"}


@cocotb.test()
async def sigrok_reads_every_frame(dut: Any) -> None:
    tb = MemoryTB(dut)
    await tb.begin()
    sound = [(random.getrandbits(24), random.getrandbits(24)) for _ in range(FRAMES)]
    await tb.fill(spdif_image(sound))
    await tb.load("spdif_from_sram", memory_settings())
    while int(dut.uio_oe.value) == 0:
        await FallingEdge(dut.clk)
    assert int(dut.uio_oe.value) == LINE
    edges: list[float] = []  # in ps
    watch = cocotb.start_soon(line_edges(dut, edges))
    await tb.clocks(SENT * 128 * CELL + 200)
    assert int(dut.uio_oe.value) == LINE
    watch.cancel()

    clock = 20_000  # ps
    times = [t / clock for t in edges]
    assert all(t == int(t) for t in times), "an edge between two clock edges"
    widths = [round(b - a) for a, b in pairwise(times)]
    assert set(widths) == {CELL, 2 * CELL, 3 * CELL}, "the line is not on the grid"
    levels = "".join(
        str((i + 1) % 2) * (w // CELL) for i, w in enumerate(widths)
    )  # the first edge rises

    want = [
        (
            ("B" if n % BLOCK == 0 else "M") if side == 0 else "W",
            sound[n % FRAMES][side],
            int(n % BLOCK in STATUS),
        )
        for n in range(SENT)
        for side in (0, 1)
    ]
    own = strict(levels)
    assert own == want[: len(own)] and len(own) >= 2 * SENT - 2
    got = sigrok(levels)
    # sigrok first measures the pulses, which takes it a few subframes. From then on it must read all.
    skipped = len(own) - len(got)
    dut._log.info(
        f"coverage: sigrok read {len(got)} subframes, {skipped} for its start"
    )
    assert skipped <= 12
    assert got == own[skipped:]


async def line_edges(dut: Any, edges: list[float]) -> None:
    while True:
        await ValueChange(dut.uio_out)
        if int(dut.uio_out.value) & LINE == (0 if len(edges) % 2 else LINE):
            edges.append(get_sim_time("ps"))


def strict(levels: str) -> list[tuple[str, int, int]]:
    """(preamble, sample, channel status) of every whole subframe, by the text of the standard."""
    out = []
    for i in range(0, len(levels) - 63, 64):
        frame = levels[i : i + 64]
        kind = PREAMBLES[frame[:8]]
        pairs = [frame[k : k + 2] for k in range(8, 64, 2)]
        assert all(frame[k - 1] != frame[k] for k in range(8, 64, 2)), (
            "no edge at a bit"
        )
        bits = [int(p[0] != p[1]) for p in pairs]
        assert sum(bits) % 2 == 0, "parity"
        assert bits[24] == bits[25] == 0, "V or U is not 0"
        out.append((kind, sum(b << k for k, b in enumerate(bits[:24])), bits[26]))
    return out


def sigrok(levels: str) -> list[tuple[str, int, int]]:
    """The same as sigrok's decoder reads it. It does not check the parity, so that is done here."""
    with TemporaryDirectory() as folder:
        path = Path(folder, "line.bin")
        path.write_bytes(b"\0" * 64 + b"".join(bytes([int(v)]) * CELL for v in levels))
        text = subprocess.run(
            [
                os.environ.get("SIGROK", "sigrok-cli"),
                *("-I", f"binary:numchannels=1:samplerate={F_CLK}", "-i", str(path)),
                *("-P", "spdif:data=0", "-A", "spdif"),
            ],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    keep = os.environ.get("TRACE_DIR")
    if keep:
        Path(keep, "spdif_sigrok.txt").write_text(text)
    lines = [line.split(": ", 1)[1] for line in text.splitlines()]
    assert not any("Unknown" in line for line in lines)
    assert any("48.00 kHz" in line for line in lines), "sigrok finds another frequency"
    out: list[tuple[str, int, int]] = []
    kind, sample, ones = "", 0, 0
    for line in lines:
        if line.startswith("Preamble"):
            kind, sample, ones = line[-1], -1, 0
        elif kind and line in ("0", "1"):
            ones += int(line)
        elif kind and line.startswith("Audio 0x"):
            sample = int(line[6:], 16)
        elif kind and line == "E":
            raise AssertionError("sigrok: sample marked as not valid")
        elif kind and line == "S: 1":
            raise AssertionError("sigrok: user data")
        elif kind and line.startswith("C: "):
            status = int(line[3:])
        elif kind and line.startswith("P: "):
            assert ones % 2 == 0, "parity"
            out.append((kind, sample, status))
            kind = ""
    return out
