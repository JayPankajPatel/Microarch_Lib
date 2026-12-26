"""flexray.py: header, header CRC and the list of frames in the chip's memory."""

from __future__ import annotations

from typing import Any

import pytest
from flexray import Frame, flexray_image, header_crc


def test_header_fields_are_where_the_specification_has_them() -> None:
    # 5 indicators, 11 bits of ID, 7 of length, 11 of CRC, 6 of cycle count, first bit first.
    frame = Frame(0x555, 0x2A, bytes(range(6)), sync=True, startup=True)
    bits = "".join(f"{b:08b}" for b in frame.header())
    assert bits[:5] == "00111"  # reserved, preamble, not a null frame, sync, startup
    assert bits[5:16] == f"{0x555:011b}"
    assert bits[16:23] == f"{3:07b}"
    assert int(bits[23:34], 2) == header_crc(int(bits[3:23], 2))
    assert bits[34:] == f"{0x2A:06b}"


def test_header_crc_divides_to_zero() -> None:
    # Independent of the shift register: message and CRC are a multiple of the polynomial, when the
    # initial value is added to the first 11 bits.
    for field in (0, 1, 0x80000, 0xABCDE, 0xFFFFF):
        word = (field << 11 | header_crc(field)) ^ 0x01A << 20
        for i in range(30, 10, -1):
            if word >> i & 1:
                word ^= (1 << 11 | 0x385) << (i - 11)
        assert word == 0


def test_image_marks_every_pair_and_the_end() -> None:
    frames = [Frame(1, 0, b""), Frame(2047, 63, b"\x12\x34", null=False)]
    a, b = (f.header().hex() for f in frames)
    want = f"{a[:2]}8{a[2:6]}8{a[6:]}0" + f"{b[:2]}8{b[2:6]}8{b[6:]}812340" + "8"
    image = flexray_image(frames)
    assert len(image) == 512 and image.hex() == want.ljust(1024, "0")


@pytest.mark.parametrize(
    "bad",
    [
        {"ident": 0},
        {"ident": 2048},
        {"cycle": 64},
        {"payload": b"\0"},
        {"payload": bytes(256)},
        {"startup": True},
        {"null": True, "payload": b"\1\1"},
    ],
)
def test_refuses_frames_the_specification_forbids(bad: dict[str, Any]) -> None:
    good: dict[str, Any] = {"ident": 1, "cycle": 0, "payload": b"\0\0"}
    with pytest.raises(ValueError):
        Frame(**{**good, **bad})


@pytest.mark.parametrize("frames", [[], [Frame(1, 0, bytes(202))] * 2])
def test_refuses_an_empty_list_and_one_that_does_not_fit(frames: list[Frame]) -> None:
    with pytest.raises(ValueError):
        flexray_image(frames)
