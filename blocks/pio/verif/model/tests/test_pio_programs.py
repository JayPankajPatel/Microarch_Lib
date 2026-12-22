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
        "spi_mode0",
        "spi_mode1",
        "spi_mode2",
        "spi_mode3",
        "i2c_master",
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
