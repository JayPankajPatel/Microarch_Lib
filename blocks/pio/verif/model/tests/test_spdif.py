"""spdif.py: the order of the bits in the chip's memory."""

from __future__ import annotations

import pytest
from spdif import FRAMES, spdif_image

SILENCE = [(0, 0)] * (FRAMES - 1)


def test_low_four_bits_come_first_in_the_high_half() -> None:
    image = spdif_image([(0x123456, -2), *SILENCE])
    assert image[:6].hex() == "654321" + "efffff"
    assert len(image) == 512 and not any(image[6:])


@pytest.mark.parametrize("samples", [SILENCE, [(1 << 24, 0), *SILENCE]])
def test_refuses_what_does_not_fit(samples: list[tuple[int, int]]) -> None:
    with pytest.raises(ValueError):
        spdif_image(samples)
