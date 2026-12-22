"""Cycle-level protocol counterparts for exercising PIO programs.

Each environment resolves the four pin lines once per clock from the PIO's
registered ``pin_out``/``pin_oe`` plus its own drivers, and updates its own
state from the resolved lines. ``Harness`` runs any object with a
``step(PioIn) -> PioOut`` method (the Python model, or a cocotb adapter) and
also exposes the resolved line trace.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Protocol

from pio_model import PioIn, PioOut

N_PINS = 4


class Dut(Protocol):
    pin_out: int
    pin_oe: int

    def step(self, inp: PioIn) -> PioOut: ...


class Env(Protocol):
    def resolve(self, pin_out: int, pin_oe: int) -> int: ...


class PullUps:
    """Undriven lines read 1; the PIO drives where its oe is set."""

    def resolve(self, pin_out: int, pin_oe: int) -> int:
        return (pin_out & pin_oe) | (~pin_oe & 0xF)


@dataclass
class Harness:
    dut: Dut
    env: Env = field(default_factory=PullUps)
    rx_beat_bits: int = 4
    tx: deque[int] = field(default_factory=deque)
    rx: list[int] = field(default_factory=list)
    irqs: int = 0
    trace: list[int] = field(default_factory=list)
    _acc: int = 0
    _nbeat: int = 0

    def send(self, *words: int) -> None:
        self.tx.extend(words)

    def next_inputs(self, pin_out: int, pin_oe: int, en: bool = True) -> PioIn:
        """Resolve the lines for this cycle and build the DUT inputs."""
        lines = self.env.resolve(pin_out, pin_oe)
        self.trace.append(lines)
        return PioIn(
            pin_in=lines,
            en=en,
            tx_tvalid=bool(self.tx),
            tx_tdata=self.tx[0] if self.tx else 0,
            rx_tready=True,
        )

    def account(self, inp: PioIn, out: PioOut) -> None:
        """Book this cycle's handshakes (TX pop, RX beat assembly, irq)."""
        if out.tx_tready and inp.tx_tvalid:
            self.tx.popleft()
        if out.rx_tvalid and inp.rx_tready:
            self._acc |= out.rx_tdata << (self.rx_beat_bits * self._nbeat)
            self._nbeat += 1
            if out.rx_tlast:
                self.rx.append(self._acc)
                self._acc, self._nbeat = 0, 0
        self.irqs += out.irq

    def run(self, cycles: int, en: bool = True) -> None:
        for _ in range(cycles):
            inp = self.next_inputs(self.dut.pin_out, self.dut.pin_oe, en)
            self.account(inp, self.dut.step(inp))

    def pin_trace(self, pin: int) -> list[int]:
        return [(t >> pin) & 1 for t in self.trace]


def decode_uart(line: list[int], cycles_per_bit: int) -> list[int]:
    """Decode 8N1 frames from a per-cycle line trace (idle high)."""
    out, i = [], 1
    while i < len(line):
        if line[i - 1] == 1 and line[i] == 0:
            mid = i + cycles_per_bit // 2
            if mid + 9 * cycles_per_bit >= len(line):
                break
            byte = 0
            for b in range(8):
                byte |= line[mid + (b + 1) * cycles_per_bit] << b
            assert line[mid + 9 * cycles_per_bit] == 1, "framing error"
            out.append(byte)
            i = mid + 9 * cycles_per_bit
        i += 1
    return out


class UartSource(PullUps):
    """Drives 8N1 frames into ``pin`` at ``cycles_per_bit``; PIO never drives it."""

    def __init__(self, pin: int, data: list[int], cycles_per_bit: int, gap: int = 3):
        self.pin = pin
        self.levels: deque[int] = deque([1] * 20)
        for b in data:
            bits = [0] + [(b >> i) & 1 for i in range(8)] + [1] * (1 + gap)
            for bit in bits:
                self.levels.extend([bit] * cycles_per_bit)

    def resolve(self, pin_out: int, pin_oe: int) -> int:
        lines = super().resolve(pin_out, pin_oe)
        lvl = self.levels.popleft() if self.levels else 1
        return (lines & ~(1 << self.pin)) | (lvl << self.pin)


class SpiTarget(PullUps):
    """Mode 0 SPI target: sck=0, mosi=1, miso=2, cs_n=3."""

    SCK, MOSI, MISO, CS = 0, 1, 2, 3

    def __init__(self, reply: list[int]):
        self.reply = deque(reply)
        self.received: list[int] = []
        self.cs_rises = 0
        self._prev = 0xF
        self._shout = 0
        self._shin = 0
        self._n = 0
        self._miso = 1
        self._preloaded = False  # next byte already taken at a byte boundary

    def _bit(self, lines: int, pin: int) -> int:
        return (lines >> pin) & 1

    def resolve(self, pin_out: int, pin_oe: int) -> int:
        lines = super().resolve(pin_out, pin_oe)
        cs, sck = self._bit(lines, self.CS), self._bit(lines, self.SCK)
        pcs, psck = self._bit(self._prev, self.CS), self._bit(self._prev, self.SCK)
        if pcs and not cs:  # select: present MSB of next reply byte
            if not self._preloaded:
                self._shout = self.reply.popleft() if self.reply else 0
            self._preloaded = False
            self._n, self._shin = 0, 0
            self._miso = self._shout >> 7 & 1
        elif cs and not pcs:
            self.cs_rises += 1
        elif not cs:
            if sck and not psck:  # rising: sample
                self._shin = (self._shin << 1) | self._bit(lines, self.MOSI)
                self._n += 1
                if self._n == 8:
                    self.received.append(self._shin & 0xFF)
                    self._n, self._shin = 0, 0
                else:
                    self._preloaded = False
            elif psck and not sck:  # falling: shift
                if self._n == 0:  # byte boundary: preload next reply byte
                    self._shout = self.reply.popleft() if self.reply else 0
                    self._preloaded = True
                else:
                    self._shout = (self._shout << 1) & 0xFF
                self._miso = self._shout >> 7 & 1
        self._prev = lines
        return (lines & ~(1 << self.MISO)) | (self._miso << self.MISO)


class I2cTarget:
    """Open-drain I2C target on sda=0, scl=1 with optional clock stretching."""

    SDA, SCL = 0, 1

    def __init__(self, addr: int, reply: list[int] | None = None, stretch: int = 0):
        self.addr = addr
        self.reply = deque(reply or [])
        self.stretch = stretch
        self.written: list[int] = []
        self.starts = 0
        self.stops = 0
        # Bus conditions in order: ("S" | "Sr" | "P", cycle). Sr = START while
        # the bus is busy (no STOP since the last START).
        self.events: list[tuple[str, int]] = []
        self.sr_setup: list[int] = []  # cycles SCL was high before each Sr's SDA fall
        self._busy = False
        self._t = 0
        self._scl_rose = 0
        self._state = "idle"  # idle | addr | write | read
        self._n = 0  # bits clocked in this byte (9 = ack clock)
        self._sh = 0
        self._sda_low = False
        self._hold = 0
        self._prev_sda = 1
        self._prev_scl = 1
        self._master_ack = 0

    def _load_reply(self) -> None:
        self._sh = self.reply.popleft() if self.reply else 0xFF

    def resolve(self, pin_out: int, pin_oe: int) -> int:
        scl_drv = bool(self._hold)
        if self._hold:
            self._hold -= 1
        sda = 0 if (pin_oe >> self.SDA & 1) or self._sda_low else 1
        scl = 0 if (pin_oe >> self.SCL & 1) or scl_drv else 1

        self._t += 1
        if scl and not self._prev_scl:
            self._scl_rose = self._t
        if self._prev_scl and scl:
            if self._prev_sda and not sda:
                self.starts += 1
                if self._busy:
                    self.events.append(("Sr", self._t))
                    self.sr_setup.append(self._t - self._scl_rose)
                else:
                    self.events.append(("S", self._t))
                self._busy = True
                self._state, self._n, self._sh = "addr", 0, 0
                self._sda_low = False
            elif not self._prev_sda and sda:
                self.stops += 1
                self.events.append(("P", self._t))
                self._busy = False
                self._state, self._sda_low = "idle", False
        elif not self._prev_scl and scl and self._state != "idle":  # rising
            if self._n < 8 and self._state in ("addr", "write"):
                self._sh = ((self._sh << 1) | sda) & 0xFF
            elif self._n == 8 and self._state == "read":
                self._master_ack = sda
            self._n += 1
        elif self._prev_scl and not scl and self._state != "idle":  # falling
            self._hold = self.stretch
            if self._n == 8:  # 8 bits done: ack slot starts now
                if self._state == "addr":
                    if self._sh >> 1 == self.addr:
                        self._sda_low = True
                        self._state = "read" if self._sh & 1 else "write"
                        if self._state == "read":
                            self._load_reply()
                    else:
                        self._state, self._sda_low = "idle", False
                elif self._state == "write":
                    self.written.append(self._sh)
                    self._sda_low = True
                else:  # read: release for master ack
                    self._sda_low = False
            elif self._n == 9:  # ack clock over
                self._n = 0
                if self._state == "read":
                    if self._sda_low:  # this was our address ack
                        self._sda_low = not (self._sh >> 7 & 1)
                    elif self._master_ack == 0:
                        self._load_reply()
                        self._sda_low = not (self._sh >> 7 & 1)
                    else:
                        self._state = "idle"
                else:
                    self._sda_low, self._sh = False, 0
            elif self._state == "read" and self._n < 8:
                self._sda_low = not (self._sh >> (7 - self._n) & 1)
            sda = 0 if (pin_oe >> self.SDA & 1) or self._sda_low else 1
            scl = 0 if (pin_oe >> self.SCL & 1) or self._hold else 1

        self._prev_sda, self._prev_scl = sda, scl
        return 0b1100 | (scl << self.SCL) | (sda << self.SDA)
