"""tlc5620.py: the list of converter settings in the chip's memory."""

from __future__ import annotations

from typing import Any

import pytest
from tlc5620 import MOST, Setting, tlc5620_image


def test_a_word_is_the_mark_the_channel_the_range_and_the_value() -> None:
    image = tlc5620_image(
        [Setting("A", 0x01), Setting("C", 0xA5, double=True, update=True)]
    )
    # 8 or c, then A1 A0 RNG D7..D0 and a 0.
    want = "8" + f"{0b00_0_00000001_0:03x}" + "c" + f"{0b10_1_10100101_0:03x}"
    assert len(image) == 512 and image.hex() == want.ljust(1024, "0")


def test_a_full_memory_needs_no_end() -> None:
    image = tlc5620_image([Setting("D", 0xFF)] * MOST)
    assert MOST == 256 and image == bytes.fromhex("87fe".replace("7", "d")) * 256


@pytest.mark.parametrize("bad", [{"channel": "E"}, {"value": 256}, {"value": -1}])
def test_refuses_what_the_converter_does_not_have(bad: dict[str, Any]) -> None:
    good: dict[str, Any] = {"channel": "A", "value": 0}
    with pytest.raises(ValueError):
        Setting(**{**good, **bad})


@pytest.mark.parametrize("count", [0, MOST + 1])
def test_refuses_an_empty_list_and_one_that_does_not_fit(count: int) -> None:
    with pytest.raises(ValueError):
        tlc5620_image([Setting("A", 0)] * count)
