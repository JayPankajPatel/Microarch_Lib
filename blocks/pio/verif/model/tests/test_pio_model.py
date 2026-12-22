"""Per-feature tests for the cycle-accurate PIO golden model (pio_model.py).

Timing convention: each ``step`` applies inputs for one clock cycle, returns
the outputs seen during that cycle (registered state + combinational
handshakes), then takes the rising edge. After reset ``div_cnt`` is 0, so the
first enabled cycle is a tick.
"""

from pio_asm import assemble
from pio_model import PioIn, PioModel


def model(src: str, div: int = 0) -> PioModel:
    prog = assemble(src)
    return PioModel(prog.words, prog.map, div)


def test_set_pindirs_and_pins_take_effect_after_one_clock() -> None:
    m = model("set pindirs, 0b0101\nset pins, 1\nnop\n")
    assert m.step(PioIn()).pin_oe == 0
    assert m.step(PioIn()).pin_oe == 0b0101
    assert m.step(PioIn()).pin_out == 0b0001


def test_set_pins_writes_set_count_pins_from_set_base() -> None:
    m = model(".set_base 2\n.set_count 2\nset pins, 0b11\nnop\n")
    m.step(PioIn())
    assert m.step(PioIn()).pin_out == 0b1100


def test_set_pins_wraps_around_pin_vector() -> None:
    m = model(".set_base 3\n.set_count 2\nset pins, 0b11\nnop\n")
    m.step(PioIn())
    assert m.step(PioIn()).pin_out == 0b1001


def test_divider_runs_sm_every_div_plus_one_cycles() -> None:
    m = model("nop\nnop\nnop\nnop\n", div=2)
    pcs = []
    for _ in range(7):
        m.step(PioIn())
        pcs.append(m.pc)
    assert pcs == [1, 1, 1, 2, 2, 2, 3]


def test_delay_holds_next_instruction_for_delay_ticks() -> None:
    m = model("nop [3]\nirq\nnop\n")
    irqs = [m.step(PioIn()).irq for _ in range(7)]
    # nop issues cycle 0, delay cycles 1-3, irq issues cycle 4, visible cycle 5
    assert irqs == [0, 0, 0, 0, 0, 1, 0]


def test_jmp_always() -> None:
    m = model("jmp end\nnop\nnop\nend: nop\n")
    m.step(PioIn())
    assert m.pc == 3


def test_jmp_not_x_taken_only_when_x_zero() -> None:
    m = model("set x, 0\njmp !x t\nnop\nt: nop\n")
    m.step(PioIn())
    m.step(PioIn())
    assert m.pc == 3
    m = model("set x, 1\njmp !x t\nnop\nt: nop\n")
    m.step(PioIn())
    m.step(PioIn())
    assert m.pc == 2


def test_jmp_x_dec_loops_x_plus_one_times_then_falls_through() -> None:
    m = model("set x, 2\nloop: irq\njmp x-- loop\nnop\n")
    # 7 cycles: set, (irq, jmp) x3 -- empty slots decode as `jmp 0`, so stop
    # before the program would restart.
    irqs = sum(m.step(PioIn()).irq for _ in range(8))
    assert irqs == 3
    assert m.x == 0xF  # decremented regardless, wrapped


def test_jmp_pin_uses_synchronized_jmp_pin() -> None:
    m = model(".jmp_pin 2\ntop: jmp pin hit\njmp top\nhit: irq\nnop\n")
    hi = PioIn(pin_in=0b0100)
    for _ in range(2):  # two-flop synchronizer latency
        m.step(hi)
        assert m.pc != 2
    m.step(hi)  # cycle 2: pc back at 0 and the synchronized pin is high
    assert m.pc == 2


def test_wait_stalls_until_synchronized_pin_matches() -> None:
    m = model("wait 1 pin 1\nirq\nnop\n")
    for _ in range(5):
        m.step(PioIn(pin_in=0))
    assert m.pc == 0
    m.step(PioIn(pin_in=0b10))
    m.step(PioIn(pin_in=0b10))
    assert m.pc == 0  # still in synchronizer
    m.step(PioIn(pin_in=0b10))
    assert m.pc == 1


def test_pull_asserts_tready_only_while_issuing_and_loads_osr() -> None:
    m = model("pull\nnop\n")
    o = m.step(PioIn())
    assert o.tx_tready
    o = m.step(PioIn())
    assert o.tx_tready and m.pc == 0  # stalled, no data
    o = m.step(PioIn(tx_tvalid=True, tx_tdata=0x2A5))
    assert o.tx_tready and m.pc == 1 and m.osr == 0x2A5
    assert not m.step(PioIn(tx_tvalid=True)).tx_tready


def test_pull_noblock_without_data_continues() -> None:
    m = model("pull noblock\nnop\n")
    m.step(PioIn())
    assert m.pc == 1 and m.osr == 0


def test_out_lsb_first_shifts_right() -> None:
    m = model(".out_base 1\nset pindirs, 0b1111\npull\nout pins, 2\nnop\n")
    for i in range(3):
        m.step(PioIn(tx_tvalid=True, tx_tdata=0b110))
    o = m.step(PioIn())
    assert (o.pin_out >> 1) & 0b11 == 0b10
    assert m.osr == 0b1


def test_out_msb_first_takes_top_bits_of_11_bit_osr() -> None:
    m = model(".out_shift left\npull\nout x, 3\nnop\n")
    m.step(PioIn(tx_tvalid=True, tx_tdata=0b101 << 8))
    m.step(PioIn())
    assert m.x == 0b101
    assert m.osr == 0


def test_out_pindirs_writes_oe() -> None:
    m = model(".out_base 2\npull\nout pindirs, 2\nnop\n")
    m.step(PioIn(tx_tvalid=True, tx_tdata=0b11))
    m.step(PioIn())
    assert m.step(PioIn()).pin_oe == 0b1100


def test_in_lsb_first_fills_from_bit_zero_and_push_sends_nibbles() -> None:
    m = model(".in_base 0\nin pins, 4\nin pins, 4\npush\nnop\n")
    # Pre-load the two-flop synchronizer while the SM is held (en=0): the
    # first IN then samples 0b0011, the second 0b0101.
    m.step(PioIn(en=False, pin_in=0b0011))
    m.step(PioIn(en=False, pin_in=0b0101))
    m.step(PioIn())
    m.step(PioIn())
    m.step(PioIn())  # push
    beats = []
    for _ in range(4):
        o = m.step(PioIn(rx_tready=True))
        if o.rx_tvalid:
            beats.append((o.rx_tdata, o.rx_tlast))
    assert beats == [(0b0011, False), (0b0101, True)]


def test_in_msb_first_shifts_left_and_nine_bits_make_three_beats() -> None:
    m = model(".in_shift left\nset x, 1\nin x, 1\nin null, 8\npush\nnop\n")
    for _ in range(4):
        m.step(PioIn())
    beats = []
    for _ in range(5):
        o = m.step(PioIn(rx_tready=True))
        if o.rx_tvalid:
            beats.append((o.rx_tdata, o.rx_tlast))
    assert beats == [(0, False), (0, False), (1, True)]


def test_rx_holds_beat_until_tready() -> None:
    m = model("set x, 5\nin x, 4\npush\nnop\n")
    for _ in range(3):
        m.step(PioIn())
    for _ in range(3):
        o = m.step(PioIn(rx_tready=False))
        assert o.rx_tvalid and o.rx_tdata == 5 and o.rx_tlast


def test_push_block_stalls_while_rx_busy() -> None:
    m = model("push\npush\nirq\nnop\n")
    m.step(PioIn())
    m.step(PioIn())
    m.step(PioIn())
    assert m.pc == 1
    m.step(PioIn(rx_tready=True))
    m.step(PioIn())
    assert m.pc == 2


def test_push_noblock_drops_when_busy_and_clears_isr() -> None:
    m = model("set x, 3\nin x, 2\npush\nin x, 2\npush noblock\nnop\n")
    for _ in range(5):
        m.step(PioIn())
    assert m.pc == 5 and m.isr == 0 and m.isr_cnt == 0
    assert m.rx_hold == 3


def test_side_set_drives_side_pin() -> None:
    m = model(".side_set\n.side_pin 2\nnop side 1\nnop side 0\nnop side 0\n")
    assert m.step(PioIn()).pin_out == 0
    assert m.step(PioIn()).pin_out == 0b100
    assert m.step(PioIn()).pin_out == 0


def test_open_drain_inverts_pin_writes_into_oe() -> None:
    m = model(
        ".side_set\n.side_pin 1\n.open_drain\nset pins, 0 side 1\n"
        "set pins, 1 side 0\nnop side 0\n"
    )
    # Warm the synchronizer so the side-1 (release) instruction isn't
    # stretch-stalled by the reset value of the SCL read-back.
    m.step(PioIn(en=False, pin_in=0b11))
    m.step(PioIn(en=False, pin_in=0b11))
    m.step(PioIn(pin_in=0b11))
    o = m.step(PioIn(pin_in=0b11))
    assert (o.pin_oe, o.pin_out) == (0b01, 0)  # SDA low, SCL released
    o = m.step(PioIn(pin_in=0b11))
    assert (o.pin_oe, o.pin_out) == (0b10, 0)  # SDA released, SCL low


def test_open_drain_side_release_stalls_until_pin_reads_high() -> None:
    src = ".side_set\n.side_pin 1\n.open_drain\nnop side 1\nirq side 1\nnop side 1\n"
    m = model(src)
    for _ in range(6):
        m.step(PioIn(pin_in=0b00))  # target holds SCL low
    assert m.pc == 0
    m.step(PioIn(pin_in=0b10))
    m.step(PioIn(pin_in=0b10))
    m.step(PioIn(pin_in=0b10))
    assert m.pc == 1


def test_en_low_holds_sm_in_reset_but_keeps_pins() -> None:
    m = model("set pindirs, 1\nset pins, 1\nset x, 9\nnop\n")
    for _ in range(3):
        m.step(PioIn())
    for _ in range(3):
        o = m.step(PioIn(en=False))
        assert (o.pin_oe, o.pin_out) == (1, 1)
        assert not o.tx_tready
    assert (m.pc, m.x) == (0, 0)


def test_pc_wraps_at_depth() -> None:
    m = model("\n".join(["nop"] * 16))
    for _ in range(16):
        m.step(PioIn())
    assert m.pc == 0
