"""The host's side of a replay (sw/snapshot.py): times and memory content."""

import pytest
from snapshot import (
    RING,
    clocks,
    decode,
    memory_settings,
    replay_image,
    replay_settings,
    settings,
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


@pytest.mark.parametrize("wait", [0, 1, 31, 32, 34, 62, 64, 992, clocks(255)])
def test_first_wait_that_one_entry_can_hold(wait: int) -> None:
    image = replay_image([(wait, 1), (2, 0)], pins=1)
    assert clocks(image[0]) == wait and image[1] == 1
    assert image[-1] == 1, "two entries"


@pytest.mark.parametrize("wait", [33, 63, 65, 300, clocks(255) + 1])
def test_first_wait_is_never_split(wait: int) -> None:
    """The first piece would drive the pins too early, and cut the last levels short in a loop."""
    with pytest.raises(ValueError, match=f"not {wait}"):
        replay_image([(wait, 1), (2, 0)], pins=1)
    # In a loop the rest can go to the end.
    first, *rest = time_codes(wait)
    ends = [(clocks(c), 0) for c in rest]
    image = replay_image([(clocks(first), 1), (2, 0), *ends], pins=1)
    assert (
        clocks(image[0]) + sum(clocks(image[4 + 2 * i]) for i in range(len(rest)))
        == wait
    )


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


BAD_TRIGGERS = [
    "pin8",
    "pin16",
    "pin64",
    "pin128",
    "pin256",
    "pin-1",
    "pin",
    "pin07",
    "pin 1",
    "3",
    "",
]


@pytest.mark.parametrize("trigger", BAD_TRIGGERS)
def test_only_real_triggers(trigger: str) -> None:
    """The number goes in front of the mode bits: pin128 used to turn a recording into a replay."""
    for make in (settings, replay_settings):
        with pytest.raises(ValueError, match="trigger"):
            make(trigger=trigger)


@pytest.mark.parametrize("post", [-1, 4, 8])
def test_only_real_post_lengths(post: int) -> None:
    with pytest.raises(ValueError, match="post"):
        settings(trigger="pin0", post=post)


@pytest.mark.parametrize("start", [-1, 256, 1024])
def test_only_real_start_words(start: int) -> None:
    with pytest.raises(ValueError, match="start"):
        memory_settings(start)


def test_every_setting_keeps_to_its_mode() -> None:
    """Whatever is asked for, bits 10 and 9 are the mode, and a recording has no options above them."""
    triggers = [None, "fabric", *(f"pin{i}" for i in range(8))]
    seen = set()
    for trigger in triggers:
        for rising in (False, True):
            for flag in (False, True):
                for post in range(4):
                    word = settings(
                        fabric=flag, trigger=trigger, rising=rising, post=post
                    )
                    assert word >> 9 == 0
                    seen.add(word)
                for drain in (False, True):
                    word = replay_settings(
                        loop=flag, open_drain=drain, trigger=trigger, rising=rising
                    )
                    assert word >> 9 & 3 == 1 and word >> 13 == 0
    assert len(seen) == (1 + 9 * 2) * 2 * 4
    assert all(memory_settings(i) >> 9 & 3 == 2 for i in range(256))


@pytest.mark.parametrize(
    ("changes", "pins"),
    [([(1, 0x100)], 1), ([(1, -1)], 1), ([(1, 0)], 0x100), ([(1, 0)], -1)],
)
def test_image_has_8_pins(changes: list[tuple[int, int]], pins: int) -> None:
    """A ninth level bit would land in the time code."""
    with pytest.raises(ValueError, match="8 pins"):
        replay_image(changes, pins)


@pytest.mark.parametrize(
    "header",
    [0x0521, 0x0505, 0x0509, 0xFF01, 0x0500, 0x0502],
    ids=[
        "frozen, no trigger",
        "1 nibble, pins",
        "2 nibbles, pins",
        "past the ring",
        "0",
        "2",
    ],
)
def test_memory_that_is_no_recording(header: int) -> None:
    """Reading works after a replay too. The recorder never writes such a header."""
    ring = bytes(2 * RING)
    assert len(decode(ring + (0x0501).to_bytes(2, "big")).entries) == 5
    with pytest.raises(ValueError, match="no snapshot"):
        decode(ring + header.to_bytes(2, "big"))
    with pytest.raises(ValueError, match="511 bytes"):
        decode(bytes(511))
