"""Blind draw 2 (#39), FlexRay: sigrok reads what flexray_from_sram sends through the chip's pins.

A message is a frame with random header fields and 0 to 254 random bytes. Not one of the chip tests,
because it needs sigrok-cli (or its path in SIGROK):

    make BUILD=... COCOTB_TEST_MODULES=blind_flexray
"""

from __future__ import annotations

import os
import random
import re
import subprocess
from itertools import pairwise
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import cocotb
from cocotb.triggers import FallingEdge, ValueChange
from cocotb.utils import get_sim_time
from flexray import NIBBLES, Frame, flexray_image
from snapshot import memory_settings
from test_memory import MemoryTB

F_CLK = 40_000_000  # for 10 Mbit/s. The simulation counts clocks, so its own 50 MHz does not matter.
BIT = 4  # clocks
FRAMES = 20
TXD, TXEN = 1 << 4, 1 << 5
# Specification 2.1A: gdTSSTransmitter at 10 Mbit/s (B.4.5), cChannelIdleDelimiter (A.1)
TSS, IDLE = range(6, 16), 11


def random_frames() -> list[Frame]:
    """20 frames that fit in the memory, the longest and an empty one among them."""
    words = [127, 0, *(random.randint(0, 8) for _ in range(FRAMES - 2))]
    while 13 * FRAMES + 5 * sum(words) + 1 > NIBBLES:
        words[words.index(max(words[1:]), 1)] -= 1
    random.shuffle(words)
    frames = []
    for n in words:
        null, sync = random.random() < 0.2, random.random() < 0.5
        frames.append(
            Frame(
                ident=random.randint(1, 2047),
                cycle=random.randint(0, 63),
                payload=bytes(2 * n) if null else random.randbytes(2 * n),
                preamble=not null and random.random() < 0.5,
                null=null,
                sync=sync,
                startup=sync and random.random() < 0.5,
            )
        )
    return frames


@cocotb.test()
async def sigrok_reads_every_frame(dut: Any) -> None:
    tb = MemoryTB(dut)
    await tb.begin()
    frames = random_frames()
    await tb.fill(flexray_image(frames))
    changes = [(get_sim_time("ps"), 3)]  # and the levels of TxD and, times 2, TxEN
    watch = [
        cocotb.start_soon(both_pins(dut, port, changes))
        for port in (dut.uio_out, dut.uio_oe)
    ]
    await tb.load("flexray_from_sram", memory_settings())
    while int(dut.uio_oe.value) == 0:
        await FallingEdge(dut.clk)
    sent = [*frames, *frames[:3]]  # the list starts again
    await tb.clocks(
        sum(9 + 1 + 10 * (len(f.payload) + 8) + 20 for f in sent) * BIT + 200
    )
    assert int(dut.uio_oe.value) == TXD | TXEN
    for task in watch:
        task.cancel()

    bits = bits_of(changes)
    assert strict(bits, len(sent)) == [f.header() + f.payload for f in sent]
    got = sigrok(bits)
    assert got == [readable(f) for f in sent]
    dut._log.info(f"coverage: sigrok read {len(got)} of {len(sent)} frames")


async def both_pins(dut: Any, port: Any, changes: list[tuple[float, int]]) -> None:
    """Write down both pins' levels whenever this port changes them. A released pin counts as high."""
    while True:
        await ValueChange(port)
        driven = int(dut.uio_oe.value) & (TXD | TXEN)
        out = int(dut.uio_out.value) if driven else 0
        now = ((out & driven) | (TXD | TXEN) & ~driven) >> 4
        if now != changes[-1][1]:
            changes.append((get_sim_time("ps"), now))


def bits_of(changes: list[tuple[float, int]]) -> list[tuple[int, int]]:
    """(TxD, TxEN) for every bit from the first frame's start on. No edge may be off the grid."""
    clock = 20_000  # ps
    out: list[tuple[int, int]] = []
    for (start, levels), (end, _) in pairwise(changes[1:]):
        n, rest = divmod(end - start, clock * BIT)
        assert rest == 0, f"an edge off the grid of {BIT} clocks"
        out += [(levels & 1, levels >> 1)] * int(n)
    return out


def strict(bits: list[tuple[int, int]], count: int) -> list[bytes]:
    """Header and payload of the first frames, by the text of the specification (3.2.1.1, 4.5)."""
    frames = []
    at = 0
    for _ in range(count):
        enabled = next(i for i in range(at, len(bits)) if bits[i][1] == 0)
        if frames:
            assert enabled - at >= IDLE, "too little idle time before a frame"
        assert all(txd for txd, _ in bits[at:enabled]), "TxD low between frames"
        done = next(i for i in range(enabled, len(bits)) if bits[i][1] == 1)
        line = "".join(str(txd) for txd, _ in bits[enabled:done])
        tss = line.index("1")
        assert tss in TSS
        body, end = line[tss + 1 : -2], line[-2:]
        assert end == "01" and len(body) % 10 == 0, "TxEN does not end with the FES"
        cells = [body[i : i + 10] for i in range(0, len(body), 10)]
        assert all(c[:2] == "10" for c in cells), "BSS"
        data = bytes(int(c[-8:], 2) for c in cells)
        # Message and CRC are a multiple of the polynomial, with the initial value on the first 24 bits.
        n = 8 * len(data)
        rest = int.from_bytes(data, "big") ^ 0xFEDCBA << (n - 24)
        for i in range(n - 1, 23, -1):
            if rest >> i & 1:
                rest ^= (1 << 24 | 0x5D6DCB) << (i - 24)
        assert rest == 0, "frame CRC"
        frames.append(data[:-3])
        at = done
    return frames


def readable(frame: Frame) -> list[str]:
    """What sigrok writes for this frame, without the CRC's value."""
    kind = "null" if frame.null else "data"
    return [
        "Transmission start sequence",
        "FSS",
        "Reserved bit: 0",
        f"Payload preamble indicator: {int(frame.preamble)}",
        f"Null frame indicator: {kind} frame",
        f"Sync frame indicator: {int(frame.sync)}",
        f"Startup frame indicator: {int(frame.startup)}",
        f"Frame ID: {frame.ident}",
        f"Payload length: {len(frame.payload) // 2}",
        "Header CRC: (OK)",
        f"Cycle: {frame.cycle}",
        *(f"Data byte {i}: 0x{b:02x}" for i, b in enumerate(frame.payload)),
        "Frame CRC: (OK)",
        "Frame end sequence",
        "Channel idle delimiter",
    ]


def sigrok(bits: list[tuple[int, int]]) -> list[list[str]]:
    """The whole frames as sigrok's decoder reads them, in the same words."""
    with TemporaryDirectory() as folder:
        path = Path(folder, "line.bin")
        levels = b"".join(bytes([txd]) * BIT for txd, _ in bits)
        path.write_bytes(b"\1" * 64 + levels)
        text = subprocess.run(
            [
                os.environ.get("SIGROK", "sigrok-cli"),
                *("-I", f"binary:numchannels=1:samplerate={F_CLK}", "-i", str(path)),
                *("-P", "flexray:channel=0", "-A", "flexray"),
            ],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    keep = os.environ.get("TRACE_DIR")
    if keep:
        Path(keep, "flexray_sigrok.txt").write_text(text)
    out: list[list[str]] = [[]]
    for line in text.splitlines():
        note = line.split(": ", 1)[1]
        if note not in ("0", "1"):  # the single bits
            out[-1].append(re.sub(r"(CRC:) 0x[0-9A-F]+", r"\1", note))
        if note == "Channel idle delimiter":
            out.append([])
    return out[:-1]
