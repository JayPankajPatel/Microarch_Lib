"""The host's side of a replay (sw/snapshot.py): times and memory content."""

import pytest
from snapshot import (
    RING,
    clocks,
    memory_settings,
    replay_image,
    replay_settings,
    time_codes,
)


def test_time_codes_are_exact_and_few() -> None:
    for n in range(1, 5_209):
        codes = time_codes(n)
        assert sum(map(clocks, codes)) == n
        assert 0 not in codes and len(codes) <= 3
    assert sum(map(clocks, time_codes(1_234_567))) == 1_234_567


def test_image_has_entries_and_header() -> None:
    image = replay_image([(0, 0xA5), (5, 0x5A), (33, 0x0F)], pins=0x3C)
    words = [int.from_bytes(image[i : i + 2], "big") for i in range(0, 512, 2)]
    # 33 clocks are 32 and 1. Meanwhile the levels stay.
    assert words[:4] == [0x00A5, 0x055A, 0x205A, 0x010F]
    assert words[RING] == 0x3C03 and not any(words[4:RING])


def test_image_too_long() -> None:
    with pytest.raises(ValueError, match="256 entries"):
        replay_image([(1, i & 1) for i in range(256)], pins=1)
    replay_image([(1, i & 1) for i in range(255)], pins=1)


def test_settings_bits() -> None:
    """ADR 0043's table: mode in bits 10 and 9."""
    assert replay_settings() == 0x200
    assert replay_settings(loop=True, open_drain=True) == 0x1A00
    assert replay_settings(trigger="pin6", rising=False) == 0x200 | 6 << 2 | 1 << 1
    assert memory_settings() == 0x400
    assert memory_settings(0xFE) == 0x400 | 0xFE << 11
