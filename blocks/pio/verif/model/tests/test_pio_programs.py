"""ISA gate: the protocol programs, run in the golden model
against cycle-level protocol counterparts. If any of these cannot be written
to pass within DEPTH and the config-bit budget, the ISA is not frozen."""

from pathlib import Path

import pytest

from pin_models import I2cTarget, SpiTarget, UartSource, decode_uart
from pio_asm import DEPTH, IW, assemble
from pio_bus_models import Harness
from pio_model import PioModel

PROGRAMS = Path(__file__).resolve().parents[3] / "sw" / "programs"
CONFIG_BIT_BUDGET = 232  # 640 tile bits - ~408 switch-matrix bits (PIO_SEQ2)
DIV_W, MAP_W = 12, 16


def load(name: str, div: int = 0) -> PioModel:
    prog = assemble((PROGRAMS / f"{name}.pio").read_text())
    return PioModel(prog.words, prog.map, div)


@pytest.mark.parametrize(
    "name",
    [
        "uart_tx",
        "uart_rx",
        "uart_rx_rts",
        "spi_mode0",
        "spi_mode1",
        "spi_mode2",
        "spi_mode3",
        "i2c_master",
        "can_bit",
        "spi_stream",
        "spdif_tx",
        "flexray_tx",
    ],
)
def test_program_fits_depth(name: str) -> None:
    assert len(assemble((PROGRAMS / f"{name}.pio").read_text()).words) <= DEPTH


def test_config_bits_fit_tile_budget() -> None:
    assert DEPTH * IW + DIV_W + MAP_W <= CONFIG_BIT_BUDGET


# ---- UART ---------------------------------------------------------------
@pytest.mark.parametrize("div", [0, 3])
def test_uart_tx_sends_8n1_frames(div: int) -> None:
    data = [0x55, 0xA5, 0x00, 0xFF, 0x80]
    h = Harness(load("uart_tx", div))
    h.send(*data)
    h.run(11 * 8 * (div + 1) * len(data) + 200)
    assert decode_uart(h.pin_trace(0), 8 * (div + 1)) == data
    assert not h.tx


@pytest.mark.parametrize("div", [0, 3])
def test_uart_rx_receives_8n1_frames(div: int) -> None:
    data = [0x55, 0xA5, 0x00, 0xFF, 0x3C]
    cpb = 8 * (div + 1)
    h = Harness(load("uart_rx", div), UartSource(0, data, cpb))
    h.run(cpb * 13 * len(data) + 100)
    assert h.rx == data


class RtsSource:
    """A host with a UART and hardware flow control: a character starts only while RTS_n (pin 1) is
    low, some cycles after it could."""

    def __init__(self, data: list[int], cpb: int, delay: int) -> None:
        self.frames = [[0, *(b >> i & 1 for i in range(8)), 1] for b in data]
        self.cpb, self.delay = cpb, delay
        self.left = delay
        self.bits: list[int] = []
        self.started = 0

    def resolve(self, pin_out: int, pin_oe: int) -> int:
        rts_n = (pin_out | ~pin_oe) >> 1 & 1
        if self.bits:
            line = self.bits.pop(0)
        elif self.frames and not rts_n and self.left == 0:
            self.bits = [b for b in self.frames.pop(0) for _ in range(self.cpb)]
            self.started += 1
            self.left = self.delay
            line = self.bits.pop(0)
        else:
            self.left -= bool(self.frames and not rts_n and self.left)
            line = 1
        return 0b1100 | rts_n << 1 | line


@pytest.mark.parametrize("div", [0, 3, 41])
def test_uart_rx_rts_never_loses_a_character(div: int) -> None:
    """Whenever the word before is taken, and however fast the host answers RTS."""
    data = [0x55, 0xA5, 0x00, 0xFF, 0x3C]
    cpb = 8 * (div + 1)
    for delay in range(0, cpb, max(1, cpb // 13)):
        source = RtsSource(data, cpb, delay)
        h = Harness(load("uart_rx_rts", div), source)
        h.rx_ready = False
        h.run(25 * cpb)
        assert source.started == 2, "one is waiting, one more may come, not a third"
        for _ in data:
            h.rx_ready = True
            h.run(3 + delay % 5)
            h.rx_ready = False
            h.run(12 * cpb + 2 * delay)
        h.rx_ready = True
        h.run(20 * cpb)
        assert h.rx == data


# ---- SPI ----------------------------------------------------------------
def spi_word(byte: int, last: bool) -> int:
    return (byte << 3) | (int(last) << 2)  # tdata[10:3] byte, [2] last


@pytest.mark.parametrize("mode", [0, 1, 2, 3])
@pytest.mark.parametrize("div", [0, 2])
def test_spi_full_duplex_bursts(div: int, mode: int) -> None:
    target = SpiTarget(reply=[0xC3, 0x5A, 0x01], mode=mode)
    h = Harness(load(f"spi_mode{mode}", div), target)
    h.send(spi_word(0x9E, False), spi_word(0x01, True), spi_word(0xF0, True))
    h.run(1200 * (div + 1))
    assert target.received == [0x9E, 0x01, 0xF0]
    assert h.rx == [0xC3, 0x5A, 0x01]
    assert target.cs_rises == 2  # burst of 2, then burst of 1
    assert h.pin_trace(3)[-1] == 1  # CS_n deasserted at end
    assert h.pin_trace(0)[-1] == mode >> 1  # SCK idles at CPOL
    assert target.violations == 0


@pytest.mark.parametrize("mode", [0, 1, 2, 3])
@pytest.mark.parametrize("wrong", [1, 2, 3])
def test_spi_target_of_another_mode_notices(mode: int, wrong: int) -> None:
    """Control: the target model must not accept every program."""
    target = SpiTarget(reply=[0xC3, 0x5A], mode=mode ^ wrong)
    h = Harness(load(f"spi_mode{mode}"), target)
    h.send(spi_word(0x9E, False), spi_word(0x01, True))
    h.run(1200)
    ok = target.received == [0x9E, 0x01] and h.rx == [0xC3, 0x5A]
    assert not ok or target.violations


# ---- I2C ----------------------------------------------------------------
def i2c_word(
    byte: int, ack_release: bool = True, stop: bool = False, rstart: bool = False
) -> int:
    """tdata[10:3] byte, [2] ack-slot value, [1] end, [0] 1 = repeated START."""
    end = stop or rstart
    return (byte << 3) | (int(ack_release) << 2) | (int(end) << 1) | int(rstart)


def acks(rx: list[int]) -> list[int]:
    return [v & 1 for v in rx]


def data(rx: list[int]) -> list[int]:
    return [v >> 1 for v in rx]


@pytest.mark.parametrize("stretch", [0, 13])
def test_i2c_write_transaction(stretch: int) -> None:
    t = I2cTarget(0x42, stretch=stretch)
    h = Harness(load("i2c_master"), t)
    h.send(i2c_word(0x42 << 1), i2c_word(0x12), i2c_word(0x34, stop=True))
    h.run(3000)
    assert t.written == [0x12, 0x34]
    assert (t.starts, t.stops) == (1, 1)
    assert acks(h.rx) == [0, 0, 0]
    assert h.pin_trace(0)[-1] == 1 and h.pin_trace(1)[-1] == 1  # bus free


@pytest.mark.parametrize("stretch", [0, 13])
def test_i2c_read_transaction(stretch: int) -> None:
    t = I2cTarget(0x42, reply=[0xAB, 0xCD], stretch=stretch)
    h = Harness(load("i2c_master"), t)
    h.send(
        i2c_word((0x42 << 1) | 1),
        i2c_word(0xFF, ack_release=False),  # read, ACK
        i2c_word(0xFF, ack_release=True, stop=True),  # read, NACK, STOP
    )
    h.run(3000)
    assert data(h.rx)[1:] == [0xAB, 0xCD]
    assert acks(h.rx) == [0, 0, 1]
    assert (t.starts, t.stops) == (1, 1)


def test_i2c_address_nack_is_reported() -> None:
    t = I2cTarget(0x42)
    h = Harness(load("i2c_master"), t)
    h.send(i2c_word(0x13 << 1, stop=True))
    h.run(1500)
    assert acks(h.rx) == [1]
    assert t.written == []


def test_i2c_two_transactions_back_to_back() -> None:
    t = I2cTarget(0x42, reply=[0x77])
    h = Harness(load("i2c_master"), t)
    h.send(i2c_word(0x42 << 1), i2c_word(0x05, stop=True))  # set register
    h.send(i2c_word((0x42 << 1) | 1), i2c_word(0xFF, stop=True))  # read it
    h.run(5000)
    assert t.written == [0x05]
    assert data(h.rx)[3] == 0x77
    assert (t.starts, t.stops) == (2, 2)


@pytest.mark.parametrize("stretch", [0, 13])
def test_i2c_register_read_uses_repeated_start(stretch: int) -> None:
    """Write the register pointer, repeated START, read two bytes, STOP: the
    bus must show S, Sr, P with no STOP between the phases."""
    t = I2cTarget(0x42, reply=[0x9C, 0x3E], stretch=stretch)
    h = Harness(load("i2c_master"), t)
    h.send(
        i2c_word(0x42 << 1),
        i2c_word(0x07, rstart=True),  # register 7, then Sr
        i2c_word((0x42 << 1) | 1),
        i2c_word(0xFF, ack_release=False),  # read, ACK
        i2c_word(0xFF, stop=True),  # read, NACK, STOP
    )
    h.run(6000)
    assert [e for e, _ in t.events] == ["S", "Sr", "P"]
    assert t.written == [0x07]
    assert data(h.rx)[3:] == [0x9C, 0x3E]
    assert acks(h.rx) == [0, 0, 0, 0, 1]
    assert min(t.sr_setup) >= 4  # t_SU;STA: SCL high >= a quarter period
    assert h.pin_trace(0)[-1] == 1 and h.pin_trace(1)[-1] == 1  # bus free


class _Wire:
    """RX side of a loopback: pin 0 follows the TX engine's resolved line."""

    def __init__(self) -> None:
        self.line = 1

    def resolve(self, pin_out: int, pin_oe: int) -> int:
        del pin_out, pin_oe  # the RX engine never drives
        return 0b1110 | self.line


@pytest.mark.parametrize("div", [0, 3])
def test_uart_loopback_tx_engine_to_rx_engine(div: int) -> None:
    """Two engines, uart_tx.pio feeding uart_rx.pio, back-to-back frames."""
    data = [0x55, 0xA5, 0x00, 0xFF, 0x3C, 0x81]
    tx = Harness(load("uart_tx", div))
    wire = _Wire()
    rx = Harness(load("uart_rx", div), wire)
    tx.send(*data)
    for _ in range(11 * 8 * (div + 1) * len(data) + 300):
        inp = tx.next_inputs(tx.dut.pin_out, tx.dut.pin_oe)
        tx.account(inp, tx.dut.step(inp))
        wire.line = tx.trace[-1] & 1
        rx_inp = rx.next_inputs(rx.dut.pin_out, rx.dut.pin_oe)
        rx.account(rx_inp, rx.dut.step(rx_inp))
    assert rx.rx == data


# ---- CAN bit timing and the SPI bit stream (bridges/spi_to_can.v) --------
class Loopback:
    """A CAN transceiver alone on its bus: RXD (pin 1) follows TXD (pin 0)."""

    def resolve(self, pin_out: int, pin_oe: int) -> int:
        txd = (pin_out | ~pin_oe) & 1
        return 0b1100 | txd << 1 | txd


@pytest.mark.parametrize("div", [1, 4])
def test_can_bit_is_20_ticks_and_reports_every_level(div: int) -> None:
    bits = [1, 0, 0, 1, 0, 1, 1, 1, 0, 1]
    h = Harness(load("can_bit", div), Loopback())
    h.send(*bits)
    h.run(20 * (div + 1) * (len(bits) + 1))
    assert h.rx == bits
    trace = h.pin_trace(0)
    start = trace.index(0) - 20 * (div + 1)
    middles = range(start + 10 * (div + 1), len(trace), 20 * (div + 1))
    assert [trace[i] for i in middles][: len(bits)] == bits


def test_spi_stream_pushes_each_bit_with_its_place() -> None:
    target = SpiTarget(reply=[0xFF, 0xA5, 0x3C])
    h = Harness(load("spi_stream", 1), target)
    h.send(0x03 << 3)
    h.run(3 * 8 * 16 + 60)
    expected = [
        (byte >> i & 1) << 3 | i
        for byte in (0xFF, 0xA5, 0x3C)
        for i in range(7, -1, -1)
    ]
    assert h.rx[: len(expected)] == expected
    assert target.received[:3] == [0x03, 0x00, 0x00]


# ---- S/PDIF -------------------------------------------------------------
@pytest.mark.parametrize("div", [0, 1])
def test_spdif_tx_shifts_eight_levels_per_word_without_a_gap(div: int) -> None:
    words = [0b00010111, 0b10101010, 0b01010101, 0b11110000, 0b00000001, 0b11111110]
    h = Harness(load("spdif_tx", div))
    h.send(*words)
    cell = 8 * (div + 1)
    h.run(cell * 8 * len(words))
    trace = h.pin_trace(0)
    want = [w >> i & 1 for w in words for i in range(8) for _ in range(cell)]
    start = trace.index(
        1, trace.index(0)
    )  # pulled up, driven low, then the first level
    assert trace[start:] == want[: len(trace) - start]
    assert len(trace) - start > len(want) - cell


# ---- FlexRay ------------------------------------------------------------
@pytest.mark.parametrize("div", [0, 1])
def test_flexray_tx_sends_a_bit_and_its_enable_every_four_ticks(div: int) -> None:
    words = [0b10, 0b01, 0b00, 0b01, 0b11, 0b00, 0b11]
    h = Harness(load("flexray_tx", div))
    h.send(*words)
    cell = 4 * (div + 1)
    h.run(cell * (len(words) + 4))
    data, enable = h.pin_trace(0), h.pin_trace(1)
    # Released or high until the first word: a low TxEN would switch the bus driver on.
    start = data.index(0)
    assert all(enable[:start])
    n = cell * len(words) - cell
    assert data[start : start + n] == [w & 1 for w in words[:-1] for _ in range(cell)]
    assert enable[start : start + n] == [
        w >> 1 for w in words[:-1] for _ in range(cell)
    ]
