"""Drives a PIO (Python model or cocotb adapter) against the library's bus models.

``Harness`` runs any object with a ``step(PioIn) -> PioOut`` method, resolves the pin
lines once per clock through a model from ``common/verif/pin_models.py``, and keeps the
line trace.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Protocol

from pin_models import Env, PullUps
from pio_model import PioIn, PioOut

N_PINS = 4


class Dut(Protocol):
    pin_out: int
    pin_oe: int

    def step(self, inp: PioIn) -> PioOut: ...


@dataclass
class Harness:
    dut: Dut
    env: Env = field(default_factory=PullUps)
    rx_beat_bits: int = 4
    rx_ready: bool = True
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
            rx_tready=self.rx_ready,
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
