"""dali.py: the list of commands in the chip's memory, and the answers that the chip writes into it."""

from __future__ import annotations

import pytest
from dali import MOST, Answer, answers, dali_image


def test_image_has_a_word_for_each_command_and_ends_with_zeros() -> None:
    image = dali_image([(0xFE, 0x01), (0x03, 0xA0)])
    assert len(image) == 512
    assert image.hex() == ("8fe01000" + "803a0000").ljust(1024, "0")


@pytest.mark.parametrize("commands", [[], [(0, 0)] * (MOST + 1), [(256, 0)], [(0, -1)]])
def test_refuses_what_the_chip_cannot_send(commands: list[tuple[int, int]]) -> None:
    with pytest.raises(ValueError):
        dali_image(commands)


def test_answers_need_exactly_ten_beats() -> None:
    dump = bytes.fromhex("8fe015aa" + "803a0000" + "803a0ff4" + "803a0ffb").ljust(
        512, b"\0"
    )
    assert answers(dump) == [
        Answer.data(0x5A),
        Answer.none(),
        Answer.damaged(),
        Answer.damaged(),
    ]
