"""chip_load.py: exactly the bytes that go to the loader's pins."""

from __future__ import annotations

import random
from pathlib import Path

import chip_load
import pytest
from safe_reload import END, HEADER, load_masks, split
from snapshot import memory_settings, replay_settings, settings

FRAMES = [(column, number) for column in range(6) for number in range(20)]


def design(path: Path) -> list[int]:
    """A file as bit_gen and makehex.py write it: a byte per line, zeros up to 16 KiB."""
    words = [0x00AAFF01, 0, 1, HEADER]
    for column, number in FRAMES:
        words += [
            column << 27 | 1 << number,
            random.getrandbits(32),
            random.getrandbits(32),
        ]
    words.append(END)
    raw = b"".join(w.to_bytes(4, "big") for w in words).ljust(16384, b"\0")
    path.write_text("".join(f"{b:02x}\n" for b in raw))
    return words


def as_words(raw: bytes) -> list[int]:
    return [int.from_bytes(raw[i : i + 4], "big") for i in range(0, len(raw), 4)]


def run(tmp_path: Path, *args: str) -> list[int]:
    chip_load.main([str(tmp_path / "new.hex"), str(tmp_path / "out.bin"), *args])
    return as_words((tmp_path / "out.bin").read_bytes())


@pytest.mark.parametrize(
    ("args", "want"),
    [
        ([], 0),
        (["--memory"], memory_settings()),
        (["--memory", "0x40"], memory_settings(0x40)),
        (["--replay"], replay_settings()),
        (
            ["--replay", "--loop", "--open-drain"],
            replay_settings(loop=True, open_drain=True),
        ),
        (
            ["--replay", "--trigger", "pin6", "--falling"],
            replay_settings(trigger="pin6", rising=False),
        ),
        (
            ["--record", "--trigger", "fabric", "--post", "3"],
            settings(trigger="fabric", post=3),
        ),
        (["--record", "--fabric"], settings(fabric=True, post=0)),
        (["--trigger", "pin0"], settings(trigger="pin0")),
    ],
)
def test_settings_go_into_the_end_word(tmp_path, args, want) -> None:
    words = design(tmp_path / "new.hex")
    assert run(tmp_path, *args) == [*words[:-1], END | want]


def test_swap_ends_with_the_same_word(tmp_path) -> None:
    new, _ = design(tmp_path / "new.hex"), design(tmp_path / "old.hex")
    out = run(tmp_path, "--from", str(tmp_path / "old.hex"), "--memory")
    assert out[-1] == END | memory_settings()
    assert split(out, 2)[1] == split(new, 2)[1]
    assert len(out) > len(new)


def test_options_that_do_not_belong_together(tmp_path) -> None:
    design(tmp_path / "new.hex")
    for args in (["--memory", "--replay"], ["--loop"], ["--memory", "--loop"]):
        with pytest.raises(SystemExit):
            run(tmp_path, *args)
        assert not (tmp_path / "out.bin").exists()


def test_masks_of_the_real_fabric() -> None:
    """64 cells: 16 table bits and one output choice each."""
    tables, from_ff = load_masks()
    for masks, bits in ((tables, 64 * 16), (from_ff, 64)):
        assert sum(w.bit_count() for words in masks.values() for w in words) == bits
        assert all(frame in FRAMES for frame in masks)
