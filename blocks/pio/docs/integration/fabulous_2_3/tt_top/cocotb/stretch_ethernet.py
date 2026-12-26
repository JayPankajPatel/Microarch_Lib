"""10BASE-T (#36): what ethernet_from_sram sends through the chip's pins, decoded by the standard's rules.

The frame's checksum is compared with Python's zlib. Not one of the chip tests, because 13 ms between two
link pulses are long in a simulation. Run each test alone:

    DESIGN=ethernet_from_sram make BUILD=... COCOTB_TEST_MODULES=stretch_ethernet COCOTB_TESTCASE=back_to_back

With TRACE_DIR set, every test writes its frames into a .pcap file there, for tcpdump or Wireshark.
"""

from __future__ import annotations

import os
import random
import struct
import zlib
from itertools import pairwise
from pathlib import Path
from typing import Any

import cocotb
from cocotb.triggers import FallingEdge, Timer, ValueChange
from cocotb.utils import get_sim_time
from ethernet import MOST, arp_announcement, ethernet_image, udp_packet
from snapshot import memory_settings
from test_memory import MemoryTB

CLOCK = 20  # ns in the simulation. The real clock is 40 MHz, 25 ns.
HALF = 2  # clocks for half a bit, 50 ns
PLUS, MINUS = 1, 2  # TD+ and TD-, on uio[5:4]
MS = 40_000  # clocks
MAC, IP = bytes.fromhex("020000000001"), "192.168.1.50"

Change = tuple[int, int]  # half bits since the start, levels


async def sent(dut: Any, image: bytes, clocks: int) -> list[Change]:
    """Loads the design and writes down both pins. Every edge has to be on the grid of half bits."""
    tb = MemoryTB(dut)
    await tb.begin()
    await tb.fill(image)
    await tb.load("ethernet_from_sram", memory_settings())
    while int(dut.uio_oe.value) == 0:
        await FallingEdge(dut.clk)
    assert int(dut.uio_oe.value) == (PLUS | MINUS) << 4
    assert int(dut.uio_out.value) & (PLUS | MINUS) << 4 == 0, (
        "a signal before the first frame"
    )
    seen: list[tuple[float, int]] = [(get_sim_time("ns"), 0)]

    async def follow() -> None:
        while True:
            await ValueChange(dut.uio_out)
            now = int(dut.uio_out.value) >> 4 & 3
            if now != seen[-1][1]:
                seen.append((get_sim_time("ns"), now))

    watch = cocotb.start_soon(follow())
    await Timer(clocks * CLOCK, "ns")
    watch.cancel()
    assert int(dut.uio_oe.value) == (PLUS | MINUS) << 4
    first = seen[1][0]
    out = [(0, 0)]
    for when, levels in seen[1:]:
        half, rest = divmod(when - first, HALF * CLOCK)
        assert rest == 0, "an edge off the grid"
        assert levels != PLUS | MINUS, "both wires high"
        out.append((int(half), levels))
    return out


def decode(changes: list[Change]) -> tuple[list[tuple[int, bytes]], list[int]]:
    """(end in half bits, frame without its checksum) for each whole frame, and when each link pulse began."""
    frames: list[tuple[int, bytes]] = []
    pulses: list[int] = []
    burst: list[int] = []
    begin = 0
    for (start, levels), (end, _) in pairwise(changes[1:]):
        if levels:
            if not burst:
                begin = start
            burst += [levels] * (end - start)
            continue
        assert end - start >= 2 * 96 or not burst, (
            "less than 96 bits between two frames"
        )
        if burst == [PLUS] * 2:  # 100 ns
            pulses.append(begin)
        else:
            frames.append((start, frame(burst)))
        burst = []
    return frames, pulses


def frame(burst: list[int]) -> bytes:
    """IEEE 802.3, clauses 3.2, 7.3.1.1 and 14.3.1.2.1."""
    assert burst[-6:] == [PLUS] * 6, "the end is not high for 300 ns"
    code = burst[:-6]
    assert len(code) % 2 == 0
    line = ""
    for i in range(0, len(code), 2):
        assert (code[i], code[i + 1]) in ((MINUS, PLUS), (PLUS, MINUS)), (
            "no edge in the middle of a bit"
        )
        line += "1" if code[i + 1] == PLUS else "0"
    assert line[:64] == "10" * 31 + "11", "preamble"
    assert len(line) % 8 == 0
    data = bytes(int(line[i : i + 8][::-1], 2) for i in range(64, len(line), 8))
    assert data[-4:] == zlib.crc32(data[:-4]).to_bytes(4, "little"), "checksum"
    return data[:-4]


def keep(name: str, frames: list[bytes]) -> None:
    folder = os.environ.get("TRACE_DIR")
    if folder:
        records = b"".join(
            struct.pack("<IIII", 0, i, len(f), len(f)) + f for i, f in enumerate(frames)
        )
        Path(folder, f"{name}.pcap").write_bytes(
            struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1) + records
        )


@cocotb.test()
async def packets_and_link_pulses(dut: Any) -> None:
    """An ARP announcement and a UDP packet, each with a link pulse after it, again and again."""
    text = random.randbytes(random.randint(1, 60))
    want = [
        arp_announcement(MAC, IP),
        udp_packet(MAC, IP, "255.255.255.255", 5000, text),
    ]
    changes = await sent(dut, ethernet_image(want), 70 * MS)
    frames, pulses = decode(changes)
    got = [f for _, f in frames]
    assert len(got) >= 3 and got == [want[i % 2] for i in range(len(got))]
    assert len(pulses) >= 2
    # Between the end of a frame and a pulse, and between pulses: 8 to 24 ms (14.2.1.1).
    ends = [t for t, _ in frames]
    for pulse in pulses:
        before = max(t for t in [*ends, *pulses] if t < pulse)
        assert 8 * MS < (pulse - before) * HALF < 24 * MS
    keep("packets", got)
    dut._log.info(f"coverage: {len(got)} frames and {len(pulses)} link pulses")


@cocotb.test()
async def back_to_back(dut: Any) -> None:
    """Four frames of random data as close as Ethernet allows."""
    want = [random.randbytes(random.choice([60, 64, 68, 72, 76])) for _ in range(4)]
    image = ethernet_image(want, pulses=0, pause=False)
    frames, pulses = decode(await sent(dut, image, 15 * MS))
    got = [f for _, f in frames]
    assert got[:4] == want and not pulses
    gaps = [(b - 6 - len(f) * 16 - 192) - a for (a, _), (b, f) in pairwise(frames[:4])]
    keep("back_to_back", got)
    dut._log.info(
        f"coverage: {len(want)} frames of {sorted(map(len, want))} bytes, gaps of {min(gaps) // 2} bits"
    )


@cocotb.test()
async def longest_frame(dut: Any) -> None:
    want = random.randbytes(MOST)
    frames, _ = decode(await sent(dut, ethernet_image([want]), 15 * MS))
    assert [f for _, f in frames][:1] == [want]
    dut._log.info(f"coverage: a frame of {MOST} bytes")
