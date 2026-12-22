"""Encoding tests for the PIO assembler (ISA spec: docs/design-specs/
2026-12-21-pio-design.md, ADR 0030)."""

import pytest

from pio_asm import AsmError, assemble

# Field layout: [11:9] op | [8] side/delay2 | [7:6] delay | [5:0] arg


def word(op: int, ss: int = 0, dly: int = 0, arg: int = 0) -> int:
    return (op << 9) | (ss << 8) | (dly << 6) | arg


def one(line: str, header: str = "") -> int:
    prog = assemble(header + "\n" + line)
    assert len(prog.words) == 1
    return prog.words[0]


@pytest.mark.parametrize(
    "src, expected",
    [
        ("top: jmp top", word(0, arg=(0 << 4) | 0)),
        ("top: jmp !x top", word(0, arg=(1 << 4) | 0)),
        ("top: jmp x-- top", word(0, arg=(2 << 4) | 0)),
        ("top: jmp pin top", word(0, arg=(3 << 4) | 0)),
        ("wait 0 pin 2", word(1, arg=(0 << 5) | 2)),
        ("wait 1 pin 3", word(1, arg=(1 << 5) | 3)),
        ("in pins, 1", word(2, arg=(0 << 4) | 0)),
        ("in x, 4", word(2, arg=(1 << 4) | 3)),
        ("in y, 8", word(2, arg=(2 << 4) | 7)),
        ("in null, 2", word(2, arg=(3 << 4) | 1)),
        ("out pins, 1", word(3, arg=(0 << 4) | 0)),
        ("out pindirs, 2", word(3, arg=(1 << 4) | 1)),
        ("out x, 1", word(3, arg=(2 << 4) | 0)),
        ("out null, 8", word(3, arg=(3 << 4) | 7)),
        ("set pins, 1", word(4, arg=(0 << 4) | 1)),
        ("set pindirs, 0b1011", word(4, arg=(1 << 4) | 0b1011)),
        ("set x, 15", word(4, arg=(2 << 4) | 15)),
        ("set y, 7", word(4, arg=(3 << 4) | 7)),
        ("push", word(5, arg=(0 << 5) | (1 << 4))),
        ("push noblock", word(5, arg=(0 << 5) | (0 << 4))),
        ("pull", word(5, arg=(1 << 5) | (1 << 4))),
        ("pull block", word(5, arg=(1 << 5) | (1 << 4))),
        ("pull noblock", word(5, arg=(1 << 5) | (0 << 4))),
        ("irq", word(6)),
        ("nop", word(7)),
    ],
)
def test_encodes_each_instruction(src: str, expected: int) -> None:
    assert one(src) == expected


def test_delay_uses_three_bits_without_side_set() -> None:
    assert one("nop [7]") == word(7, ss=1, dly=3)
    assert one("nop [2]") == word(7, ss=0, dly=2)


def test_side_set_takes_bit8_and_limits_delay_to_two_bits() -> None:
    hdr = ".side_set\n"
    assert one("nop side 1 [3]", hdr) == word(7, ss=1, dly=3)
    assert one("nop side 0", hdr) == word(7, ss=0, dly=0)
    with pytest.raises(AsmError):
        one("nop side 0 [4]", hdr)


def test_side_without_side_set_directive_is_an_error() -> None:
    with pytest.raises(AsmError):
        one("nop side 1")


def test_side_set_mode_requires_side_on_every_instruction() -> None:
    with pytest.raises(AsmError):
        one("nop", ".side_set\n")


def test_delay_over_seven_is_an_error() -> None:
    with pytest.raises(AsmError):
        one("nop [8]")


def test_forward_and_backward_labels_resolve() -> None:
    prog = assemble("a: jmp b\nnop\nb: jmp a\n")
    assert prog.words == [word(0, arg=2), word(7), word(0, arg=0)]


def test_comments_and_blank_lines_are_ignored() -> None:
    prog = assemble("; c\n\n  nop // trailing\n  nop ; trailing\n")
    assert prog.words == [word(7), word(7)]


def test_program_longer_than_depth_is_an_error() -> None:
    with pytest.raises(AsmError):
        assemble("nop\n" * 17)


def test_unknown_mnemonic_is_an_error() -> None:
    with pytest.raises(AsmError):
        assemble("mov x, y")


def test_out_of_range_immediates_are_errors() -> None:
    for bad in (
        "set x, 16",
        "in pins, 9",
        "out pins, 0",
        "wait 2 pin 0",
        "wait 1 pin 4",
    ):
        with pytest.raises(AsmError):
            assemble(bad)


def test_map_directives_fill_the_pin_map() -> None:
    prog = assemble(
        ".side_set\n.side_pin 1\n.open_drain\n.out_base 0\n.in_base 2\n"
        ".set_base 3\n.set_count 2\n.jmp_pin 1\n.out_shift left\n"
        ".in_shift right\n.div 54\nnop side 0\n"
    )
    m = prog.map
    assert m.sideset_en and m.open_drain
    assert (m.sideset_pin, m.out_base, m.in_base, m.set_base) == (1, 0, 2, 3)
    assert (m.set_count, m.jmp_pin) == (2, 1)
    assert (m.out_lsb_first, m.in_lsb_first) == (False, True)
    assert prog.div == 54


def test_map_defaults() -> None:
    m = assemble("nop").map
    assert not m.sideset_en and not m.open_drain
    assert (m.sideset_pin, m.out_base, m.in_base, m.set_base, m.jmp_pin) == (
        0,
        0,
        0,
        0,
        0,
    )
    assert m.set_count == 1
    assert m.out_lsb_first and m.in_lsb_first


def test_map_packs_to_16_bits_in_rtl_field_order() -> None:
    # pio_map_t (MSB->LSB): sideset_en, open_drain, out_lsb_first,
    # in_lsb_first, sideset_pin[2], out_base[2], in_base[2], set_base[2],
    # set_count_m1[2], jmp_pin[2]
    m = assemble(
        ".side_set\n.side_pin 1\n.open_drain\n.out_base 2\n.in_base 3\n"
        ".set_base 1\n.set_count 4\n.jmp_pin 2\n.out_shift left\nnop side 0\n"
    ).map
    expected = (
        (1 << 15)
        | (1 << 14)
        | (0 << 13)
        | (1 << 12)
        | (1 << 10)
        | (2 << 8)
        | (3 << 6)
        | (1 << 4)
        | (3 << 2)
        | 2
    )
    assert m.pack() == expected


def test_prog_vector_puts_instruction_n_at_bits_n_times_12() -> None:
    prog = assemble("nop\nirq\n")
    vec = prog.prog_vector(depth=16)
    assert vec & 0xFFF == word(7)
    assert (vec >> 12) & 0xFFF == word(6)
    assert vec >> 24 == 0
