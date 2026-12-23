"""Reusable cocotb bench for a whole Tiny Tapeout chip (toplevel: ``tt_tb.v``).

Connect bus partners to the pads, for example::

    UartSource(dut.ext4, baud=115200)
    UartSink(dut.pad4, baud=115200)
    SpiRecorder(tb.spi_bus(sclk=0, mosi=1, miso=2, cs=3), SpiConfig())
    I2cMemory(sda=dut.pad0, sda_o=dut.ext0, scl=dut.pad1, scl_o=dut.ext1)

Use a simulator that keeps X (Icarus): a register without a reset then shows on the pads.
"""

from __future__ import annotations

from typing import Any

from cocotb.triggers import FallingEdge, First
from cocotbext.spi import SpiBus, SpiConfig, SpiSlaveBase

from base_tb import BaseTB


class TinyTapeoutTB(BaseTB):
    def __init__(self, dut: Any, *, clock_period_ns: int = 20) -> None:
        super().__init__(dut, clock_period_ns=clock_period_ns)

    def _build_interfaces(self) -> None:
        """Bus partners are connected by the test."""

    async def power_up(self, ui_in: int = 0) -> None:
        self.dut.ena.value = 1
        self.dut.ui_in.value = ui_in
        for i in range(8):  # an earlier test's partner may have left a pad pulled low
            getattr(self.dut, f"ext{i}").value = 1
        self.start_clock()
        await self.reset(4)

    async def clocks(self, n: int) -> None:
        for _ in range(n):
            await FallingEdge(self.clk)

    def spi_bus(self, *, sclk: int, mosi: int, miso: int, cs: int) -> SpiBus:
        """The chip is the controller on these pads."""
        return SpiBus(
            self.dut,
            sclk_name=f"pad{sclk}",
            mosi_name=f"pad{mosi}",
            miso_name=f"ext{miso}",
            cs_name=f"pad{cs}",
        )


class SpiRecorder(SpiSlaveBase):
    """SPI target for bursts of any length: records them and answers from ``reply``."""

    def __init__(self, bus: SpiBus, config: SpiConfig, reply: bytes = b"") -> None:
        self._config = config
        self.reply = list(reply)
        self.bursts: list[list[int]] = []
        super().__init__(bus)

    async def _transaction(self, frame_start: Any, frame_end: Any) -> None:
        await frame_start
        cpol, cpha = int(self._config.cpol), int(self._config.cpha)
        assert int(self._sclk.value) == cpol, "SCK not idle when CS_n falls"
        burst: list[int] = []
        self.bursts.append(burst)
        nbits, word = 0, 0
        level = cpol

        def present() -> None:
            # A reply byte is used up once its last bit has been clocked, not when shown.
            byte = self.reply[0] if self.reply else 0xFF
            self._miso.value = byte >> (7 - nbits % 8) & 1

        if not cpha:
            present()
        while True:
            await First(self._sclk.value_change, frame_end)
            if int(self._cs.value):
                break
            level ^= 1
            if (level != cpol) != bool(cpha):  # sampling edge
                word = word << 1 | int(self._mosi.value)
                nbits += 1
                if nbits % 8 == 0:
                    burst.append(word & 0xFF)
                    del self.reply[:1]
            else:
                present()
        assert int(self._sclk.value) == cpol, "SCK not idle when CS_n rises"
        assert nbits % 8 == 0, f"burst of {nbits} bits"


class SpiFlash(SpiSlaveBase):
    """SPI memory, mode 0, with the READ command (03 and a 24-bit address).

    MISO stays high (released, pulled up) until the first data bit. A read may stop at any
    bit. ``reads`` holds each read's address, ``bits`` how many data bits it took.
    """

    def __init__(self, bus: SpiBus, image: bytes = b"") -> None:
        self._config = SpiConfig()
        self.image = image
        self.reads: list[int] = []
        self.bits: list[int] = []
        super().__init__(bus)

    async def _transaction(self, frame_start: Any, frame_end: Any) -> None:
        await frame_start
        command, clocked = 0, 0
        while True:
            await First(self._sclk.value_change, frame_end)
            if int(self._cs.value):
                break
            if int(self._sclk.value):
                if clocked < 32:
                    command = command << 1 | int(self._mosi.value)
                clocked += 1
                if clocked == 32:
                    assert command >> 24 == 0x03, f"command {command >> 24:02x}"
                    self.reads.append(command & 0xFFFFFF)
                    self.bits.append(0)
                elif clocked > 32:
                    self.bits[-1] += 1
            elif clocked >= 32:
                byte, bit = divmod(clocked - 32, 8)
                byte += self.reads[-1]
                data = self.image[byte] if byte < len(self.image) else 0xFF
                self._miso.value = data >> (7 - bit) & 1
        self._miso.value = 1
