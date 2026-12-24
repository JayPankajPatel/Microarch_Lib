"""The host's side of can_from_sram (sw/can_slots.py): eight frames in the chip's memory."""

import random

import pytest
from can_slots import SLOTS, can_image, request


def bits(image: bytes, word: int, n: int) -> str:
    """n bits from a word on, the way the chip reads them: past the last word comes word 0."""
    ring = "".join(f"{b:08b}" for b in image) * 2
    return ring[16 * word : 16 * word + n]


def test_layout_of_one_frame() -> None:
    image = can_image([(0x2A5, b"\x12\xff")])
    want = (
        "1" + "0" + f"{0x2A5:011b}" + "000" + f"{2:04b}" + f"{0x12:08b}" + f"{0xFF:08b}"
    )
    assert len(image) == 512 and bits(image, 0x88, len(want)) == want


def test_eight_longest_frames_do_not_overlap() -> None:
    frames = [(random.getrandbits(11), random.randbytes(8)) for _ in range(SLOTS)]
    image = can_image(frames)
    for n, (identifier, data) in enumerate(frames):
        want = f"10{identifier:011b}0001000" + "".join(f"{b:08b}" for b in data)
        assert bits(image, 0x11 * (8 | n), len(want)) == want


def test_what_does_not_fit() -> None:
    with pytest.raises(ValueError, match="9 frames"):
        can_image([(0, b"")] * 9)
    with pytest.raises(ValueError, match="identifier"):
        can_image([(0x800, b"")])
    with pytest.raises(ValueError, match="9 bytes"):
        can_image([(0, bytes(9))])


def test_request_is_a_digit() -> None:
    assert [request(n) for n in range(SLOTS)] == [b"%d" % n for n in range(SLOTS)]
    with pytest.raises(ValueError, match="slot"):
        request(8)
