"""spi_to_can through the chip's pins: an SPI memory on one side, CAN nodes on the other."""

from __future__ import annotations

import can_checks
import cocotb
from can_checks import CanTB
from cocotbext.can import Frame

from tt_chip_tb import SpiFlash

GO = 1 << 1  # pads in
SENT, BUSY = 1 << 2, 1 << 3  # pads out


def image(frame: Frame) -> bytes:
    """The memory image the design reads: five one bits, then SOF to the last data bit."""
    head = 0b11111 << 19 | frame.identifier << 7 | len(frame.data)
    return head.to_bytes(3, "big") + frame.data


class FlashCanTB(CanTB):
    offered = 0

    async def load_design(self, frames: list[Frame]) -> None:
        await self.begin()
        self.flash = SpiFlash(self.spi_bus(sclk=0, mosi=1, miso=2, cs=3))
        await self.load("spi_to_can")

    def go(self, on: bool) -> None:
        self.dut.ui_in.value = self.PADS | (GO if on else 0)

    async def offer(self, frame: Frame) -> None:
        self.offered += 1
        self.flash.image = image(frame)
        self.go(True)

    def acknowledged(self) -> bool:
        return bool(int(self.dut.uo_out.value) & SENT)

    async def withdraw(self) -> None:
        self.go(False)
        await self.clocks(20)
        assert not int(self.dut.uo_out.value) & (SENT | BUSY)


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def frames_arrive(dut):
    tb = FlashCanTB(dut)
    await can_checks.frames_arrive(tb)
    # Nothing went wrong, so each frame was read once.
    assert set(tb.flash.reads) == {0} and len(tb.flash.reads) == tb.offered


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def bit_rate(dut):
    await can_checks.bit_rate(FlashCanTB(dut))


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def repeats_until_acknowledged(dut):
    await can_checks.repeats_until_acknowledged(FlashCanTB(dut))


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def loses_arbitration(dut):
    await can_checks.loses_arbitration(FlashCanTB(dut))


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def waits_for_a_busy_bus(dut):
    await can_checks.waits_for_a_busy_bus(FlashCanTB(dut))


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def recovers_from_an_error_frame(dut):
    await can_checks.recovers_from_an_error_frame(FlashCanTB(dut))
