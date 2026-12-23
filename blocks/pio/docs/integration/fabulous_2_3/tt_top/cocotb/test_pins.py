"""The PIO pins while the chip is reset. Meant for the netlist: there a value and an enable
that change together arrive in some order, on RTL they arrive at once."""

from __future__ import annotations

from typing import Any

import cocotb
from cocotb.triggers import ValueChange
from test_chip import ChipTB


@cocotb.test()
async def reset_does_not_pulse_a_pin(dut):
    """Reset releases every driven pin. One that was high must not dip on the way."""
    tb = ChipTB(dut)
    tb.PADS = 0b111  # rst_n, en, UART idle
    await tb.begin()
    await tb.load("three_protocols")
    dips: list[str] = []

    async def watch(pad: Any) -> None:
        while True:
            await ValueChange(pad)
            if not int(pad.value):
                dips.append(pad._name)

    await tb.clocks(900)
    driven, levels = int(dut.uio_oe.value), int(dut.pad.value)
    high = [i for i in range(8) if driven >> i & levels >> i & 1]
    assert 7 in high, "coverage: CS_n is not driven high"
    for i in high:
        cocotb.start_soon(watch(getattr(dut, f"pad{i}")))
    dut.rst_n.value = 0
    await tb.clocks(6)
    assert int(dut.uio_oe.value) == 0
    assert not dips, f"pulsed low during reset: {dips}"
