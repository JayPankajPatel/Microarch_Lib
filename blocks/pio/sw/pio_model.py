"""Cycle-accurate golden model of ``pio_core`` (ADR 0030/0031).

The RTL is diffed against this model cycle for cycle, so every rule here is
normative. One ``step`` = one clock: outputs are computed from the current
registered state and this cycle's inputs, then the next state is taken.

Rules (all evaluated on clock cycles where ``en`` is high):

* ``tick`` is ``div_cnt == 0``; ``div_cnt`` reloads ``div`` on a tick and
  counts down otherwise, so the SM advances every ``div + 1`` cycles.
* On a tick with ``delay_cnt != 0`` the SM only decrements ``delay_cnt``.
* Otherwise it *issues* the instruction at ``pc``: side-set (if enabled) is
  applied, then the instruction either stalls (re-issued next tick) or
  executes, setting ``pc`` and ``delay_cnt``.
* Stall causes: WAIT not satisfied; blocking PULL without ``tx_tvalid``;
  blocking PUSH while RX beats are pending; and, in open-drain mode, a side
  value of 1 (release) while the synchronized side pin still reads 0 --
  hardware clock stretching.
* Pin reads go through a two-flop synchronizer (``sync1`` -> ``sync2``).
* ``en`` low holds pc/x/y/osr/isr/delay/div at reset values; pins hold and
  RX beats still drain.
"""

from __future__ import annotations

from dataclasses import dataclass

from pio_asm import (
    IW,
    N_PINS,
    OP_IN,
    OP_IRQ,
    OP_JMP,
    OP_OUT,
    OP_PUSHPULL,
    OP_SET,
    OP_WAIT,
    PioMap,
)

PIN_MASK = (1 << N_PINS) - 1


@dataclass
class PioIn:
    pin_in: int = 0
    en: bool = True
    tx_tvalid: bool = False
    tx_tdata: int = 0
    rx_tready: bool = False


@dataclass
class PioOut:
    pin_out: int
    pin_oe: int
    tx_tready: bool
    rx_tvalid: bool
    rx_tdata: int
    rx_tlast: bool
    irq: int


def _mask(n: int) -> int:
    return (1 << n) - 1


class PioModel:
    def __init__(
        self,
        words: list[int],
        pmap: PioMap,
        div: int = 0,
        *,
        depth: int = 16,
        tx_w: int = 11,
        isr_w: int = 9,
        rx_w: int = 4,
        cnt_w: int = 4,
    ) -> None:
        self.prog = (list(words) + [0] * depth)[:depth]
        self.map = pmap
        self.div = div
        self.depth, self.tx_w, self.isr_w = depth, tx_w, isr_w
        self.rx_w, self.cnt_w = rx_w, cnt_w
        self.reset()

    def reset(self) -> None:
        self._sm_reset()
        self.pin_out = 0
        self.pin_oe = 0
        self.sync1 = 0
        self.sync2 = 0
        self.rx_hold = 0
        self.rx_beats = 0

    def _sm_reset(self) -> None:
        self.pc = 0
        self.x = 0
        self.y = 0
        self.osr = 0
        self.isr = 0
        self.isr_cnt = 0
        self.delay = 0
        self.div_cnt = 0
        self.irq = 0

    # ---- decode helpers -------------------------------------------------
    def _fields(self) -> tuple[int, int, int, int]:
        w = self.prog[self.pc]
        op, b8, dly, arg = (w >> 9) & 7, (w >> 8) & 1, (w >> 6) & 3, w & 0x3F
        delay = dly if self.map.sideset_en else (b8 << 2) | dly
        return op, b8, delay, arg

    def _issuing(self, inp: PioIn) -> bool:
        return inp.en and self.div_cnt == 0 and self.delay == 0

    def _stretch_stall(self, side: int) -> bool:
        m = self.map
        return (
            m.sideset_en
            and m.open_drain
            and side == 1
            and not (self.sync2 >> m.sideset_pin) & 1
        )

    def outputs(self, inp: PioIn) -> PioOut:
        op, side, _, arg = self._fields()
        tready = (
            self._issuing(inp)
            and op == OP_PUSHPULL
            and bool(arg >> 5 & 1)
            and not self._stretch_stall(side)
        )
        return PioOut(
            pin_out=self.pin_out,
            pin_oe=self.pin_oe,
            tx_tready=tready,
            rx_tvalid=self.rx_beats != 0,
            rx_tdata=self.rx_hold & _mask(self.rx_w),
            rx_tlast=self.rx_beats == 1,
            irq=self.irq,
        )

    # ---- pin write helpers (operate on next-state copies) ---------------
    def _write_pins(self, out: int, oe: int, base: int, n: int, data: int):
        for i in range(min(n, N_PINS)):
            p = (base + i) % N_PINS
            bit = (data >> i) & 1
            if self.map.open_drain:
                oe = (oe & ~(1 << p)) | ((bit ^ 1) << p)
            else:
                out = (out & ~(1 << p)) | (bit << p)
        return out, oe

    @staticmethod
    def _write_dirs(oe: int, base: int, n: int, data: int) -> int:
        for i in range(min(n, N_PINS)):
            p = (base + i) % N_PINS
            oe = (oe & ~(1 << p)) | (((data >> i) & 1) << p)
        return oe

    def step(self, inp: PioIn) -> PioOut:
        out = self.outputs(inp)
        pins_s = self.sync2
        m = self.map

        # Registers that run regardless of en.
        n_sync1, n_sync2 = inp.pin_in & PIN_MASK, self.sync1
        n_rx_hold, n_rx_beats = self.rx_hold, self.rx_beats
        if self.rx_beats and inp.rx_tready:
            n_rx_hold >>= self.rx_w
            n_rx_beats -= 1

        if not inp.en:
            self._sm_reset()
            self.sync1, self.sync2 = n_sync1, n_sync2
            self.rx_hold, self.rx_beats = n_rx_hold, n_rx_beats
            return out

        pc, x, y = self.pc, self.x, self.y
        osr, isr, isr_cnt = self.osr, self.isr, self.isr_cnt
        delay, irq = self.delay, 0
        pin_out, pin_oe = self.pin_out, self.pin_oe
        cmask = _mask(self.cnt_w)
        pc_mask = self.depth - 1

        tick = self.div_cnt == 0
        div_cnt = self.div if tick else self.div_cnt - 1

        if tick and self.delay != 0:
            delay = self.delay - 1
        elif tick:
            op, side, idelay, arg = self._fields()
            stall = self._stretch_stall(side)
            next_pc = (pc + 1) & pc_mask

            if not stall:
                if op == OP_JMP:
                    cond, addr = arg >> 4 & 3, arg & 0xF
                    take = (
                        cond == 0
                        or (cond == 1 and x == 0)
                        or (cond == 2 and x != 0)
                        or (cond == 3 and bool(pins_s >> m.jmp_pin & 1))
                    )
                    if cond == 2:
                        x = (x - 1) & cmask
                    if take:
                        next_pc = addr & pc_mask
                elif op == OP_WAIT:
                    pol, pin = arg >> 5 & 1, arg & 3
                    stall = (pins_s >> pin & 1) != pol
                elif op == OP_IN:
                    src, n = arg >> 4 & 3, (arg & 7) + 1
                    if src == 0:
                        data = 0
                        for i in range(min(n, N_PINS)):
                            data |= (pins_s >> ((m.in_base + i) % N_PINS) & 1) << i
                    else:
                        data = {1: x, 2: y, 3: 0}[src]
                    data &= _mask(n)
                    full = _mask(self.isr_w)
                    if m.in_lsb_first:
                        isr = (isr | (data << isr_cnt)) & full
                    else:
                        isr = ((isr << n) | data) & full
                    isr_cnt = min(isr_cnt + n, self.isr_w)
                elif op == OP_OUT:
                    dst, n = arg >> 4 & 3, (arg & 7) + 1
                    full = _mask(self.tx_w)
                    if m.out_lsb_first:
                        data = osr & _mask(n)
                        osr = osr >> n
                    else:
                        data = (osr >> (self.tx_w - n)) & _mask(n)
                        osr = (osr << n) & full
                    if dst == 0:
                        pin_out, pin_oe = self._write_pins(
                            pin_out, pin_oe, m.out_base, n, data
                        )
                    elif dst == 1:
                        pin_oe = self._write_dirs(pin_oe, m.out_base, n, data)
                    elif dst == 2:
                        x = data & cmask
                elif op == OP_SET:
                    dst, imm = arg >> 4 & 3, arg & 0xF
                    if dst == 0:
                        pin_out, pin_oe = self._write_pins(
                            pin_out, pin_oe, m.set_base, m.set_count, imm
                        )
                    elif dst == 1:
                        pin_oe = imm & PIN_MASK
                    elif dst == 2:
                        x = imm & cmask
                    else:
                        y = imm & cmask
                elif op == OP_PUSHPULL:
                    is_pull, block = bool(arg >> 5 & 1), bool(arg >> 4 & 1)
                    if is_pull:
                        if inp.tx_tvalid:
                            osr = inp.tx_tdata & _mask(self.tx_w)
                        elif block:
                            stall = True
                    elif self.rx_beats == 0:
                        n_rx_hold = isr
                        n_rx_beats = max(1, -(-isr_cnt // self.rx_w))
                        isr, isr_cnt = 0, 0
                    elif block:
                        stall = True
                    else:
                        isr, isr_cnt = 0, 0
                elif op == OP_IRQ:
                    irq = 1

            if stall:
                # Discard every effect except side-set; re-issue next tick.
                pc, x, y = self.pc, self.x, self.y
                osr, isr, isr_cnt = self.osr, self.isr, self.isr_cnt
                pin_out, pin_oe = self.pin_out, self.pin_oe
                n_rx_hold, n_rx_beats = self.rx_hold, self.rx_beats
                if self.rx_beats and inp.rx_tready:
                    n_rx_hold >>= self.rx_w
                    n_rx_beats -= 1
                irq = 0
            else:
                pc = next_pc
                delay = idelay

            if m.sideset_en:  # side-set wins over the instruction's own write
                pin_out, pin_oe = self._write_pins(
                    pin_out, pin_oe, m.sideset_pin, 1, side
                )

        self.pc, self.x, self.y = pc, x, y
        self.osr, self.isr, self.isr_cnt = osr, isr, isr_cnt
        self.delay, self.div_cnt, self.irq = delay, div_cnt, irq
        self.pin_out, self.pin_oe = pin_out & PIN_MASK, pin_oe & PIN_MASK
        self.sync1, self.sync2 = n_sync1, n_sync2
        self.rx_hold, self.rx_beats = n_rx_hold, n_rx_beats
        return out


__all__ = ["IW", "PioIn", "PioModel", "PioOut"]
