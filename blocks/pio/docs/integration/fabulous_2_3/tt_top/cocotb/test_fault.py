"""The chip inside one wire of an SPI bus: it corrupts a chosen bit without delaying the rest.

MOSI goes in at pad 3 and out at pad 3 through one lookup table. Pad out 2 is the same signal
through flip-flops, the fastest a clocked design (or a processor) could safely do it.

The simulation has no wire or gate delays. So the target here reads the wire as it was PATH_NS
earlier: the layout's worst delay from pin to pin, plus the pads.
"""

from __future__ import annotations

import random

import cocotb
from cocotb.simtime import get_sim_time
from cocotb.triggers import RisingEdge, Timer
from test_chip import ChipTB

ARM, SCK, MOSI, CS_N, LOW = 1 << 1, 1 << 2, 1 << 3, 1 << 4, 1 << 5
WRITE = 0x02
PATH_NS = 22  # 11.5 (timing/pin_sta.tcl, slow corner) + about 10 for both pads
TARGET = 16  # the bit that is hit: the first one after command and address


class FaultTB(ChipTB):
    loaded = False

    def __init__(self, dut) -> None:
        super().__init__(dut)
        self.pins = 1 | ARM | CS_N

    def set(self, mask: int, value: int) -> None:
        self.pins = self.pins & ~mask | (mask if value else 0)
        self.dut.ui_in.value = self.pins

    async def start(self) -> None:
        """Load the design once; later tests only reset it (loading again needs ADR 0041)."""
        if FaultTB.loaded:
            self.start_clock()
            self.dut.ui_in.value = self.pins & ~1
            await self.clocks(4)
        else:
            await self.begin()
            await self.load("spi_fault")
            FaultTB.loaded = True
        self.dut.ui_in.value = self.pins
        await self.clocks(50)

    async def burst(self, data: bytes, half_ns: int) -> tuple[bytes, bytes]:
        """Mode 0, at a random phase to the chip's clock. What a target sees: (inline, clocked)."""
        await Timer(random.randrange(1, 20_000), "ps")
        self.set(CS_N, 0)
        seen, late = 0, 0
        for byte in data:
            for i in range(7, -1, -1):
                self.set(SCK, 0)
                self.set(MOSI, byte >> i & 1)
                await Timer(half_ns - PATH_NS, "ns")
                out = self.dut.uo_out.value
                await Timer(PATH_NS, "ns")
                seen, late = seen << 1 | int(out[3]), late << 1 | int(out[2])
                self.set(SCK, 1)
                await Timer(half_ns, "ns")
        self.set(SCK, 0)
        await Timer(half_ns, "ns")
        self.set(CS_N, 1)
        await Timer(200, "ns")
        return seen.to_bytes(len(data), "big"), late.to_bytes(len(data), "big")


def hit(data: bytes, low: bool = False) -> bytes:
    """What the target should see."""
    if data[0] != WRITE or len(data) * 8 <= TARGET:
        return data
    byte, bit = TARGET // 8, 0x80 >> TARGET % 8
    out = bytearray(data)
    out[byte] = out[byte] & ~bit if low else out[byte] ^ bit
    return bytes(out)


def message(command: int) -> bytes:
    return bytes([command]) + random.randbytes(random.randrange(1, 6))


@cocotb.test()
async def corrupts_only_the_chosen_bit(dut):
    """Up to SCK = clk/6: one bit of every write differs, everything else arrives unchanged."""
    tb = FaultTB(dut)
    await tb.start()
    for half_ns in (200, 80, 60):
        for low in (False, True):
            tb.set(LOW, low)
            await tb.clocks(3)
            for k in range(30):
                command = (
                    WRITE if k % 2 else random.choice([0x00, 0x03, 0x42, 0x82, 0x06])
                )
                data = message(command)
                seen, _ = await tb.burst(data, half_ns)
                assert seen == hit(data, low), f"{data.hex()} arrived as {seen.hex()}"


@cocotb.test()
async def disarmed_it_is_a_wire(dut):
    """Nothing is touched, also at 20 MHz, faster than the chip's clock can follow."""
    tb = FaultTB(dut)
    await tb.start()
    tb.set(ARM, 0)
    await tb.clocks(3)
    for half_ns in (60, 40, 25):
        for _ in range(20):
            data = message(WRITE)
            seen, _ = await tb.burst(data, half_ns)
            assert seen == data


@cocotb.test()
async def clocked_copy_is_too_late(dut):
    """At SCK = clk/6 a target reads the flip-flops' copy wrong, at clk/16 right."""
    tb = FaultTB(dut)
    await tb.start()
    wrong = 0
    for _ in range(20):
        data = message(0x03)
        assert (await tb.burst(data, 160))[1] == data
        wrong += (await tb.burst(data, 60))[1] != data
    assert wrong == 20


@cocotb.test()
async def acts_within_one_clock(dut):
    """The output follows the input before the next clock edge, also while it inverts."""
    tb = FaultTB(dut)
    await tb.start()
    out = dut.uo_out

    async def between_edges() -> None:
        for phase_ns in range(1, 18):
            await RisingEdge(tb.clk)
            await Timer(phase_ns, "ns")
            level = not tb.pins & MOSI
            before = int(out.value[3])
            tb.set(MOSI, level)
            await Timer(1, "ns")  # still at least 1 ns to the next rising edge
            assert int(out.value[3]) == 1 - before, (
                f"no change {phase_ns} ns after the edge"
            )

    await between_edges()
    assert int(out.value[4]) == 0
    # Stop a write at the bit that is hit.
    tb.set(CS_N, 0)
    for i in range(TARGET):
        tb.set(MOSI, WRITE >> (7 - i) & 1 if i < 8 else 0)
        for level in (0, 1):
            tb.set(SCK, level)
            await tb.clocks(8)
    tb.set(SCK, 0)
    await tb.clocks(8)
    assert int(out.value[4]) == 1
    assert int(out.value[3]) == 1 - bool(tb.pins & MOSI)
    await between_edges()
    # The clocked copy: how long it takes, over all phases.
    delays = []
    await tb.clocks(4)
    for phase_ps in range(500, 20_000, 1_000):
        await RisingEdge(tb.clk)
        await Timer(phase_ps, "ps")
        start = get_sim_time("ps")
        tb.set(MOSI, not tb.pins & MOSI)
        before = int(out.value[2])
        while int(out.value[2]) == before:
            await RisingEdge(tb.clk)
            await Timer(1, "ps")
        delays.append(get_sim_time("ps") - start)
        await tb.clocks(4)
    dut._log.info(f"clocked copy: {min(delays)} to {max(delays)} ps")
    assert min(delays) > 40_000 and max(delays) < 60_100
