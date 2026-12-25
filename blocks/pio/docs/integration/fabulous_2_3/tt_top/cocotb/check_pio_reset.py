"""Does pad 0 reset both PIOs, also one that the design does not use (ADR 0047)?

A PIO's registers have no start value, so one that is never reset can drive its pins as soon as the chip is
loaded. Not one of the chip tests: run it on every new bitstream, on RTL.

    DESIGN=spi_fault make BUILD=... COCOTB_TEST_MODULES=check_pio_reset
"""

from __future__ import annotations

import os
from typing import Any

import cocotb
from cocotb.handle import Force, Release
from cocotb.triggers import FallingEdge
from test_chip import ChipTB

PIOS = ("Tile_X5Y1_PIO_IO", "Tile_X5Y2_PIO_IO")


@cocotb.test()
async def pad_0_resets_both_pios(dut: Any) -> None:
    """With pad 0 low, both PIOs are in reset at every level of the other seven pads."""
    design = os.environ["DESIGN"]
    tb = ChipTB(dut)
    await tb.begin()
    pios = [getattr(dut.chip.fabric, name).Inst_pio_bel for name in PIOS]
    for pio in pios:  # as after a power-up with every pin on
        pio.BEL.r.value = Force((1 << len(pio.BEL.r)) - 1)
    await tb.load(design)
    for pio in pios:
        pio.BEL.r.value = Release()
    await tb.clocks(4)
    assert int(dut.chip.done.value), "coverage: not loaded"
    awake = {
        f"{name[5:9]} at {pads:08b}"
        for pads in range(0, 256, 2)
        for name, pio in zip(PIOS, pios)
        if await level(dut, pads, pio.rst_n) != "0"
    }
    assert not awake, f"{design}: not in reset: {len(awake)} cases, {sorted(awake)[:4]}"
    assert int(dut.uio_oe.value) == 0, f"{design}: drives {dut.uio_oe.value}"


async def level(dut: Any, pads: int, signal: Any) -> str:
    dut.ui_in.value = pads
    for _ in range(4):  # a design's synchronizers
        await FallingEdge(dut.clk)
    return str(signal.value)
