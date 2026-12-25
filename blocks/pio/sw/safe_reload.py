#!/usr/bin/env python3
"""Bitstream that swaps one loaded design for another without oscillating on the way.

chip_load.py --from uses this. Run by itself, it writes the masks for another fabric:

    safe_reload.py <project>/.FABulous/bitStreamSpec.bin cell_masks.json

cell_masks.json holds the ones of the chip's fabric: which bits of which frame are lookup tables, and which
choose a cell's output.

Loading over another design passes through a mix of old and new, which can close a loop that
oscillates. Two things are needed for that: a loop, and an odd number of inversions in it. In
this fabric only a lookup table can invert, or a wide multiplexer that selects between two
tables. A table is also spread over several frames, and half of one reacts to inputs that the
whole one ignores. So the frames are written in this order:

  1. old design, every cell's output taken from its flip-flop: one bit per cell, no half states
  2. old design, tables 0 (nobody sees them)
  3. old design, outputs from the tables again: all 0
  4. new routing, tables 0: any mix of routing, but nothing inverts
  5. new design, every cell's output from its flip-flop
  6. new design with its tables (nobody sees them)
  7. new design: each cell's output goes where it belongs, now that the tables are complete

The old bitstream must be the one that is loaded. After power-up nothing is known about the
latches; use the output for old = new then: steps 4 to 7 still help.
"""

from __future__ import annotations

import json
import pickle
import re
import sys
from pathlib import Path

HEADER, END = 0xFAB0FAB1, 1 << 20
Frame = tuple[int, int]  # column, frame number
Frames = dict[Frame, list[int]]  # one word per row, last row first
Masks = tuple[Frames, Frames]  # lookup tables, output from the flip-flop
MASKS = Path(__file__).with_name("cell_masks.json")


def read_words(path: Path) -> list[int]:
    raw = bytes.fromhex("".join(path.read_text().split()))
    return [int.from_bytes(raw[i : i + 4], "big") for i in range(0, len(raw), 4)]


def split(words: list[int], rows: int) -> tuple[list[int], Frames, int]:
    """(words up to the header, frames, end word) of a bitstream."""
    start = words.index(HEADER) + 1
    frames: Frames = {}
    i = start
    while not words[i] & END:
        column, strobes = words[i] >> 27, words[i] & 0xFFFFF
        assert strobes.bit_count() == 1, f"address word {words[i]:08x}"
        frames[column, strobes.bit_length() - 1] = words[i + 1 : i + 1 + rows]
        i += 1 + rows
    return words[:start], frames, words[i]


def cell_bits(spec: dict, rows: int, pattern: str) -> Frames:
    """The bits of the logic cells' features that match, in every frame that has any."""
    masks: Frames = {}
    for tile, features in spec["TileSpecs"].items():
        found = re.fullmatch(r"X(\d+)Y(\d+)", tile)
        assert found, tile
        column, row = int(found[1]), int(found[2])
        for name, bits in features.items():
            if re.fullmatch(r"[A-H]\." + pattern, name):
                for bit in bits:
                    words = masks.setdefault((column, bit // 32), [0] * rows)
                    words[rows - row] |= 1 << bit % 32
    assert masks, f"no {pattern} in the specification"
    return masks


def masks_of(spec: dict, rows: int = 2) -> Masks:
    return cell_bits(spec, rows, r"INIT(\[\d+\])?"), cell_bits(spec, rows, "FF")


def save_masks(masks: Masks, path: Path) -> None:
    """Frames by "column.number", a hex word per row."""
    text = {
        name: {f"{c}.{n}": [f"{w:08x}" for w in ws] for (c, n), ws in frames.items()}
        for name, frames in zip(("tables", "from_ff"), masks, strict=True)
    }
    path.write_text(json.dumps(text, indent=1) + "\n")


def load_masks(path: Path = MASKS) -> Masks:
    text = json.loads(path.read_text())

    def frames(name: str) -> Frames:
        out: Frames = {}
        for key, words in text[name].items():
            column, number = key.split(".")
            out[int(column), int(number)] = [int(w, 16) for w in words]
        return out

    return frames("tables"), frames("from_ff")


def change(
    frames: Frames, *, clear: Frames | None = None, put: Frames | None = None
) -> Frames:
    """The frames with some bits cleared and some set."""
    out = {f: list(words) for f, words in frames.items()}
    for f, words in (clear or {}).items():
        out[f] = [w & ~m for w, m in zip(out[f], words, strict=True)]
    for f, words in (put or {}).items():
        out[f] = [w | m for w, m in zip(out[f], words, strict=True)]
    return out


def swap(masks: Masks, old: list[int], new: list[int]) -> list[int]:
    tables, from_ff = masks
    rows = len(next(iter(tables.values())))
    head, new_frames, end = split(new, rows)
    _, old_frames, _ = split(old, rows)
    steps = [
        (from_ff, change(old_frames, put=from_ff)),
        (tables, change(old_frames, clear=tables, put=from_ff)),
        (from_ff, change(change(old_frames, clear=tables), clear=from_ff)),
        (new_frames, change(change(new_frames, clear=tables), clear=from_ff)),
        (from_ff, change(new_frames, clear=tables, put=from_ff)),
        (tables, change(new_frames, put=from_ff)),
        (from_ff, new_frames),
    ]
    out = list(head)
    for which, frames in steps:
        for column, number in which:
            out += [column << 27 | 1 << number, *frames[column, number]]
    return [*out, end]


if __name__ == "__main__":
    spec_path, out_path = map(Path, sys.argv[1:])
    # The specification is a pickle: use only the one from your own FABulous project.
    save_masks(masks_of(pickle.loads(spec_path.read_bytes())), out_path)
