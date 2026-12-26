"""avr_pdi.py: PDI instructions as characters in the chip's memory, and the device's answers in it."""

from __future__ import annotations

import pytest
from avr_pdi import (
    KEY,
    Instruction,
    Reply,
    key,
    ld,
    ldcs,
    lds,
    pdi_image,
    repeat,
    replies,
    st,
    stcs,
    sts,
)


def test_instructions_are_those_of_the_manual() -> None:
    # XMEGA AU manual, figure 32-14; numbers go out with the low byte first.
    assert lds(0x01020304, 4, 2) == Instruction(bytes.fromhex("0d04030201"), 2)
    assert sts(0x0B, 1, 0x1234, 2) == Instruction(bytes.fromhex("410b3412"))
    assert ld("*(ptr++)", 1, times=5) == Instruction(bytes([0x24]), 5)
    assert st("ptr", 0x00800000, 4) == Instruction(bytes.fromhex("6b00008000"))
    assert ldcs(2) == Instruction(bytes([0x82]), 1)
    assert stcs(2, 7) == Instruction(bytes.fromhex("c207"))
    assert repeat(4) == Instruction(bytes.fromhex("a004"))
    assert (
        key() == Instruction(bytes.fromhex("e0ff88d8cd45ab8912"))
        and KEY == 0x1289AB45CDD888FF
    )


def test_image_is_a_list_of_characters() -> None:
    # A half byte says what it is: 7 idle, 5 send, b receive, f the end. A byte is in the order of the line.
    image = pdi_image([stcs(2, 0x01), ldcs(0), stcs(1, 0)])
    want = "7ff7ff" + "543" + "580" + "501" + "b000" + "7ff" + "583" + "500" + "f"
    assert image.hex() == want.ljust(1024, "0") and len(image) == 512


def test_replies_are_read_from_their_places() -> None:
    program = [ldcs(0), lds(0, 1, 2)]
    dump = bytearray(pdi_image(program))
    text = dump.hex()
    first = text.index("b000")
    text = text[:first] + "b408" + text[first + 4 :]  # 0x02
    second = text.index("b000")
    assert replies(bytes.fromhex(text), program) == [
        Reply(b"\x02"),
        Reply(b"", "no answer"),
    ]
    text = (
        text[:second] + "b80ab018" + text[second + 8 :]
    )  # 0x01 with a wrong parity bit, 0x80
    assert replies(bytes.fromhex(text), program) == [
        Reply(b"\x02"),
        Reply(b"\x01\x80", "damaged"),
    ]


def test_refuses_a_program_that_does_not_fit() -> None:
    with pytest.raises(ValueError):
        pdi_image([lds(0, 4, 4)] * 40)
    with pytest.raises(ValueError):
        sts(0x100, 1, 0, 1)
