"""What a user does, step by step as in the submission guide, with the bytes that chip_load.py makes."""

from __future__ import annotations

import random

import cocotb
from chip_load import load_words
from cocotb.triggers import FallingEdge
from cocotbext.can import Frame
from test_can_memory import MemoryCanTB
from test_chip import BUILD


class HostTB(MemoryCanTB):
    loaded = ""

    async def stop(self, low_clocks: int = 1) -> None:
        """CS_n high, reset for one clock edge, then three clocks."""
        self.dut.ui_in.value = self.PADS | self.CS_N
        await self.reset(low_clocks)
        await self.clocks(3)

    async def load(self, design: str, settings: int = 0) -> None:
        # After power-up the old design is not known: the guide says to use the new one.
        old = BUILD / f"{self.loaded or design}.hex"
        words = load_words(BUILD / f"{design}.hex", settings, old)
        self.loaded = design
        for k, word in enumerate(words):
            for i in range(31, -1, -1):
                data = self.PADS | (self.MOSI if word >> i & 1 else 0)
                for sck in (0, self.SCK):
                    self.dut.ui_in.value = data | sck
                    for _ in range(2):
                        await FallingEdge(self.clk)
                        if k < len(words) - 1:
                            self.assert_quiet()
        self.dut.ui_in.value = self.PADS


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def from_power_up_to_a_can_frame(dut):
    """Load a design, reset, fill the memory, swap to can_from_sram, send frames, read the memory back."""
    tb = HostTB(dut)
    await tb.begin()
    await tb.load("uart_listener")
    await tb.clocks(200)
    await tb.stop()
    frames = [Frame(0x600 | n, random.randbytes(n)) for n in range(8)]
    await tb.start(frames)
    assert tb.loaded == "can_from_sram"
    for n in (0, 7, 2):
        await tb.send(frames[n])
    await tb.stop()
    assert await tb.read() == tb.image


@cocotb.test()
async def no_read_while_reset_is_low(dut):
    """The loader is deaf then, so a host that forgets to release rst_n gets zeros."""
    tb = HostTB(dut)
    await tb.begin()
    image = random.randbytes(512)
    await tb.fill(image)
    dut.ui_in.value = tb.PADS | tb.CS_N
    dut.rst_n.value = 0
    await tb.clocks(5)
    assert not any(await tb.read())
    await tb.stop()
    assert await tb.read() == image
