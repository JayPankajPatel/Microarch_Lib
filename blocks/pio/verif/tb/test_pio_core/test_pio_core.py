"""Lockstep tests: pio_core RTL vs the cycle-accurate golden model.

Every cycle, the same inputs go to the RTL and to ``pio_model.PioModel``.
All outputs (pins, oe, handshakes, RX beats, irq) and the architectural
state (pc, x, y) must match exactly (ADR 0030/0031). The protocol tests then
also check end-to-end results against the bus counterparts used by the ISA
gate (blocks/pio/verif/model).
"""

from __future__ import annotations

import random
from collections import Counter
from pathlib import Path

import cocotb
from cocotb.triggers import FallingEdge, ReadOnly, RisingEdge

from base_tb import BaseTB
from pin_models import (
    Env,
    I2cTarget,
    PullUps,
    SpiTarget,
    UartSource,
    decode_uart,
)
from pio_asm import PioMap, assemble
from pio_bus_models import Harness
from pio_model import PioIn, PioModel, PioOut

PROGRAMS = Path(__file__).resolve().parents[3] / "sw" / "programs"
DEPTH, IW = 16, 12


class TB(BaseTB):
    def _build_interfaces(self) -> None:
        pass

    @property
    def has_state(self) -> bool:
        """False for the gate-level netlist run (no ``r`` struct to read)."""
        try:
            self.dut.r  # noqa: B018 -- probe the handle
        except AttributeError:
            return False
        return True

    def configure(self, words: list[int], pmap: PioMap, div: int) -> None:
        vec = 0
        for i, w in enumerate(words[:DEPTH]):
            vec |= w << (i * IW)
        self.dut.cfg_prog.value = vec
        self.dut.cfg_div.value = div
        self.dut.cfg_map.value = pmap.pack()

    def drive(self, inp: PioIn) -> None:
        d = self.dut
        d.pin_in.value = inp.pin_in
        d.en.value = int(inp.en)
        d.tx_tvalid.value = int(inp.tx_tvalid)
        d.tx_tdata.value = inp.tx_tdata
        d.rx_tready.value = int(inp.rx_tready)

    def sample(self) -> PioOut:
        d = self.dut
        return PioOut(
            pin_out=int(d.pin_out.value),
            pin_oe=int(d.pin_oe.value),
            tx_tready=bool(int(d.tx_tready.value)),
            rx_tvalid=bool(int(d.rx_tvalid.value)),
            rx_tdata=int(d.rx_tdata.value),
            rx_tlast=bool(int(d.rx_tlast.value)),
            irq=int(d.irq.value),
        )

    def arch_state(self) -> tuple[int, int, int]:
        """(pc, x, y) from the MSBs of pio_core's packed state struct ``r``
        (pc[3:0], x[3:0], y[3:0] lead it), so the RTL needs no debug ports."""
        r = self.dut.r.value
        top = int(r) >> (len(r) - 12)
        return top >> 8, (top >> 4) & 0xF, top & 0xF

    async def start(self, words: list[int], pmap: PioMap, div: int) -> PioModel:
        self.configure(words, pmap, div)
        self.drive(PioIn(en=False))
        self.start_clock()
        await self.reset()
        return PioModel(words, pmap, div)

    async def lockstep_cycle(self, model: PioModel, inp: PioIn, cycle: int) -> PioOut:
        """Drive ``inp`` for one cycle; compare RTL and model; take the edge."""
        await FallingEdge(self.clk)
        self.drive(inp)
        await ReadOnly()
        rtl = self.sample()
        want_arch = (model.pc, model.x, model.y)
        want = model.step(inp)
        assert rtl == want, f"cycle {cycle}: outputs RTL {rtl} != model {want}"
        if self.has_state:
            arch = self.arch_state()
            assert arch == want_arch, (
                f"cycle {cycle}: (pc,x,y) RTL {arch} != model {want_arch}"
            )
        await RisingEdge(self.clk)
        return rtl


async def run_protocol(
    dut, name: str, env: Env, words: tuple[int, ...], cycles: int, div: int = 0
) -> Harness:
    prog = assemble((PROGRAMS / f"{name}.pio").read_text())
    tb = TB(dut)
    model = await tb.start(prog.words, prog.map, div)
    h = Harness(model, env)
    h.send(*words)
    for c in range(cycles):
        inp = h.next_inputs(int(dut.pin_out.value), int(dut.pin_oe.value))
        h.account(inp, await tb.lockstep_cycle(model, inp, c))
    return h


@cocotb.test()
async def uart_tx_lockstep(dut):
    """UART TX: RTL == model every cycle; frames decode on the TX pin."""
    data = [0x55, 0xA5, 0x00, 0xFF]
    h = await run_protocol(dut, "uart_tx", PullUps(), tuple(data), 11 * 8 * 5 + 100)
    assert decode_uart(h.pin_trace(0), 8) == data


@cocotb.test()
async def uart_rx_lockstep(dut):
    """UART RX: RTL == model every cycle; received bytes match."""
    data = [0x55, 0xA5, 0x3C]
    h = await run_protocol(dut, "uart_rx", UartSource(0, data, 8), (), 8 * 13 * 4)
    assert h.rx == data


def spi_word(byte: int, last: bool = False) -> int:
    return (byte << 3) | (int(last) << 2)  # tdata[10:3] byte, [2] last


def i2c_word(
    byte: int, ack_release: bool = True, end: bool = False, rstart: bool = False
) -> int:
    """tdata[10:3] byte, [2] ack-slot value, [1] end, [0] 1 = repeated START."""
    return (
        (byte << 3) | (int(ack_release) << 2) | (int(end or rstart) << 1) | int(rstart)
    )


async def check_spi(dut, mode: int) -> None:
    """Full duplex: RTL == model; target and controller data match."""
    target = SpiTarget([0xC3, 0x5A, 0x01], mode)
    words = (spi_word(0x9E), spi_word(0x01, last=True), spi_word(0xF0, last=True))
    h = await run_protocol(dut, f"spi_mode{mode}", target, words, 1200)
    assert target.received == [0x9E, 0x01, 0xF0]
    assert h.rx == [0xC3, 0x5A, 0x01]
    assert target.violations == 0


@cocotb.test()
async def spi_mode0_lockstep(dut):
    """SPI mode 0: clock idles low, data sampled on the first edge."""
    await check_spi(dut, 0)


@cocotb.test()
async def spi_mode1_lockstep(dut):
    """SPI mode 1: clock idles low, data sampled on the second edge."""
    await check_spi(dut, 1)


@cocotb.test()
async def spi_mode2_lockstep(dut):
    """SPI mode 2: clock idles high, data sampled on the first edge."""
    await check_spi(dut, 2)


@cocotb.test()
async def spi_mode3_lockstep(dut):
    """SPI mode 3: clock idles high, data sampled on the second edge."""
    await check_spi(dut, 3)


@cocotb.test()
async def i2c_write_read_with_stretch_lockstep(dut):
    """I2C write then read, target stretching SCL: RTL == model; data matches."""
    t = I2cTarget(0x42, reply=[0x77], stretch=9)
    words = (
        i2c_word(0x42 << 1),  # addr+W, release ack slot
        i2c_word(0x05, end=True),  # data, STOP
        i2c_word((0x42 << 1) | 1),  # addr+R
        i2c_word(0xFF, end=True),  # read, NACK, STOP
    )
    h = await run_protocol(dut, "i2c_master", t, words, 6000)
    assert t.written == [0x05]
    assert [v >> 1 for v in h.rx][3] == 0x77
    assert [v & 1 for v in h.rx] == [0, 0, 0, 1]
    assert (t.starts, t.stops) == (2, 2)


@cocotb.test()
async def i2c_register_read_repeated_start_lockstep(dut):
    """I2C register read with a repeated START, target stretching SCL:
    RTL == model; the bus shows S, Sr, P and the Sr setup time holds."""
    t = I2cTarget(0x42, reply=[0x9C, 0x3E], stretch=9)
    words = (
        i2c_word(0x42 << 1),
        i2c_word(0x07, rstart=True),  # register 7, then Sr
        i2c_word((0x42 << 1) | 1),
        i2c_word(0xFF, ack_release=False),  # read, ACK
        i2c_word(0xFF, end=True),  # read, NACK, STOP
    )
    h = await run_protocol(dut, "i2c_master", t, words, 8000)
    assert [e for e, _ in t.events] == ["S", "Sr", "P"]
    assert t.written == [0x07]
    assert [v >> 1 for v in h.rx][3:] == [0x9C, 0x3E]
    assert min(t.sr_setup) >= 4


# Op weights favour control flow and register writes over stall-prone ops, so
# random programs actually execute loops (e.g. reach `jmp x--` with x == 1).
OP_WEIGHTS = {0: 6, 1: 1, 2: 2, 3: 2, 4: 5, 5: 2, 6: 1, 7: 1}


def random_word(rng: random.Random) -> int:
    op = rng.choices(list(OP_WEIGHTS), weights=list(OP_WEIGHTS.values()))[0]
    arg = rng.getrandbits(6)
    if op == 4 and arg >> 4 >= 2:  # SET x/y: small loop counts
        arg = (arg & 0x30) | rng.randrange(4)
    return (op << 9) | (rng.getrandbits(1) << 8) | (rng.getrandbits(2) << 6) | arg


# Issue-coverage bins for random_programs_lockstep: (op, sub-field) as the
# RTL decodes it, plus the stall/edge events each opcode family can hit.
COVER_MIN = 20


def cover_key(op: int, arg: int) -> tuple[int, int]:
    if op == 1:  # WAIT: polarity
        return op, arg >> 5 & 1
    if op in (6, 7):  # IRQ, NOP: no sub-field
        return op, 0
    return op, arg >> 4 & 3  # JMP cond, IN src, OUT dst, SET dst, PUSH/PULL+block


def cover_events(model: PioModel, inp: PioIn) -> list[str]:
    """Named corner cases the issuing instruction hits this cycle."""
    op, _, _, arg = model._fields()
    ev = []
    if op == 0 and arg >> 4 & 3 == 2 and model.x == 1:
        ev.append("jmp_xdec_last")
    if op == 1 and (model.sync2 >> (arg & 3) & 1) != (arg >> 5 & 1):
        ev.append("wait_stall")
    if op == 5 and arg >> 5 & 1 and not inp.tx_tvalid:
        ev.append("pull_empty_block" if arg >> 4 & 1 else "pull_empty_noblock")
    if op == 5 and not arg >> 5 & 1 and model.rx_beats:
        ev.append("push_busy_block" if arg >> 4 & 1 else "push_busy_noblock")
    if op == 2 and model.isr_cnt + (arg & 7) + 1 > 9:
        ev.append("isr_saturate")
    return ev


@cocotb.test()
async def random_programs_lockstep(dut):
    """Random instruction words, maps, dividers and input stimulus."""
    rng = random.Random(0x9105)
    tb = TB(dut)
    tb.start_clock()
    cycle = 0
    bins: Counter = Counter()
    events: Counter = Counter()
    maps: Counter = Counter()
    for trial in range(150):
        words = [random_word(rng) for _ in range(DEPTH)]
        bits = rng.getrandbits(16)
        pmap = PioMap(
            sideset_en=bool(bits >> 15 & 1),
            open_drain=bool(bits >> 14 & 1),
            out_lsb_first=bool(bits >> 13 & 1),
            in_lsb_first=bool(bits >> 12 & 1),
            sideset_pin=bits >> 10 & 3,
            out_base=bits >> 8 & 3,
            in_base=bits >> 6 & 3,
            set_base=bits >> 4 & 3,
            set_count=(bits >> 2 & 3) + 1,
            jmp_pin=bits & 3,
        )
        div = rng.choice([0, 0, 0, 1, 3])
        maps.update(
            f"{f}={int(getattr(pmap, f))}"
            for f in ("sideset_en", "open_drain", "out_lsb_first", "in_lsb_first")
        )
        maps[f"div={div}"] += 1
        # Per-trial stream pressure, so RX backpressure (PUSH while busy) and
        # TX starvation (PULL while empty) both get exercised.
        p_ready = rng.choice([0.9, 0.5, 0.1])
        p_valid = rng.choice([0.9, 0.5, 0.1])
        tb.configure(words, pmap, div)
        tb.drive(PioIn(en=False))
        await tb.reset()
        model = PioModel(words, pmap, div)
        for _ in range(500):
            inp = PioIn(
                pin_in=rng.getrandbits(4),
                en=rng.random() > 0.01,
                tx_tvalid=rng.random() < p_valid,
                tx_tdata=rng.getrandbits(11),
                rx_tready=rng.random() < p_ready,
            )
            if model._issuing(inp):
                op, _, _, arg = model._fields()
                bins[cover_key(op, arg)] += 1
                events.update(cover_events(model, inp))
            await tb.lockstep_cycle(model, inp, cycle)
            cycle += 1
        dut._log.info("trial %d ok (pc=%d)", trial, model.pc)
    dut._log.info("issue bins %s", sorted(bins.items()))
    dut._log.info("events %s", sorted(events.items()))
    dut._log.info("maps %s", sorted(maps.items()))
    want_bins = [(op, s) for op in (0, 2, 3, 4, 5) for s in range(4)]
    want_bins += [(1, 0), (1, 1), (6, 0), (7, 0)]
    thin = {b: bins[b] for b in want_bins if bins[b] < COVER_MIN}
    assert not thin, f"issue bins under {COVER_MIN}: {thin}"
    want_events = (
        "jmp_xdec_last",
        "wait_stall",
        "pull_empty_block",
        "pull_empty_noblock",
        "push_busy_block",
        "push_busy_noblock",
        "isr_saturate",
    )
    thin_ev = {e: events[e] for e in want_events if events[e] < COVER_MIN}
    assert not thin_ev, f"events under {COVER_MIN}: {thin_ev}"
    thin_maps = {k: v for k, v in maps.items() if v < 5}
    assert not thin_maps and len(maps) == 11, (
        f"map/div coverage: {sorted(maps.items())}"
    )
