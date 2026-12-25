"""safe_reload.py on a made-up fabric: the order of the writes, checked after every frame."""

from __future__ import annotations

import random

import pytest
from safe_reload import (
    END,
    HEADER,
    load_masks,
    masks_of,
    save_masks,
    split,
    swap,
)

ROWS, COLUMNS, NUMBERS = 2, 3, 4


def make_spec(rng: random.Random) -> dict:
    """Two cells per tile, 16 table bits and an FF bit each, scattered over 4 frames."""
    tiles = {}
    for column in range(COLUMNS):
        for row in range(1, ROWS + 1):
            places = rng.sample(range(32 * NUMBERS), 34)
            names = [
                f"{c}.{n}"
                for c in "AB"
                for n in ["INIT", *(f"INIT[{i}]" for i in range(1, 16)), "FF"]
            ]
            features = {n: {p: "1"} for n, p in zip(names, places, strict=True)}
            free = next(p for p in range(32 * NUMBERS) if p not in places)
            tiles[f"X{column}Y{row}"] = {**features, "A.route": {free: "1"}}
    return {"TileSpecs": tiles}


def make_design(rng: random.Random) -> list[int]:
    words = [0x00AAFF01, HEADER]
    for column in range(COLUMNS):
        for number in range(NUMBERS):
            words += [column << 27 | 1 << number]
            words += [rng.getrandbits(32) for _ in range(ROWS)]
    return [*words, END, 0, 0]


@pytest.mark.parametrize("seed", range(5))
def test_no_half_loaded_table_is_ever_seen(seed: int) -> None:
    rng = random.Random(seed)
    spec, old, new = make_spec(rng), make_design(rng), make_design(rng)
    masks = masks_of(spec, ROWS)
    words = swap(masks, old, new)
    _, latches, _ = split(old, ROWS)
    _, old_frames, _ = split(old, ROWS)
    _, new_frames, _ = split(new, ROWS)
    everything = {f: [0xFFFFFFFF] * ROWS for f in latches}
    tables, ffs = masks
    routing = {
        f: [
            w & ~t & ~o
            for w, t, o in zip(
                everything[f],
                tables.get(f, [0] * ROWS),
                ffs.get(f, [0] * ROWS),
                strict=True,
            )
        ]
        for f in everything
    }

    def same(a: dict, b: dict, masks: dict) -> bool:
        return all(
            (x ^ y) & m == 0
            for f in masks
            for x, y, m in zip(a[f], b[f], masks[f], strict=True)
        )

    def cell(tile: str, name: str) -> tuple[int, bool]:
        """(table, output from the flip-flop) of a cell as the latches hold it now."""
        column, row = int(tile[1]), int(tile[3])

        def bit(feature: str) -> int:
            (place,) = spec["TileSpecs"][tile][feature]
            return latches[column, place // 32][ROWS - row] >> place % 32 & 1

        table = bit(f"{name}.INIT")
        for i in range(1, 16):
            table |= bit(f"{name}.INIT[{i}]") << i
        return table, bool(bit(f"{name}.FF"))

    cells = [(t, c) for t in spec["TileSpecs"] for c in "AB"]
    before = {k: cell(*k)[0] for k in cells}
    i = words.index(HEADER) + 1
    seen_tables = {k: {before[k], 0} for k in cells}
    final = dict(latches)
    final.update(new_frames)
    while words[i] != END:
        latches[words[i] >> 27, (words[i] & 0xFFFFF).bit_length() - 1] = words[
            i + 1 : i + 1 + ROWS
        ]
        i += 1 + ROWS
        mixed = not same(latches, old_frames, routing) and not same(
            latches, new_frames, routing
        )
        for key in cells:
            table, from_ff = cell(*key)
            if mixed:
                assert table == 0 and not from_ff, "inverts while the routing is mixed"
            if not from_ff and same(latches, new_frames, routing):
                seen_tables[key].add(table)
            elif not from_ff:
                assert table in (before[key], 0), "half a table is visible"
    assert latches == final, "not the new design"
    for (tile, name), tables_seen in seen_tables.items():
        assert tables_seen <= {before[tile, name], 0, cell(tile, name)[0]}


def test_every_frame_of_the_new_design_is_written() -> None:
    rng = random.Random(9)
    spec, new = make_spec(rng), make_design(rng)
    _, frames, _ = split(swap(masks_of(spec, ROWS), new, new), ROWS)
    assert frames == split(new, ROWS)[1]


def test_masks_survive_the_file(tmp_path) -> None:
    masks = masks_of(make_spec(random.Random(3)), ROWS)
    save_masks(masks, tmp_path / "masks.json")
    assert load_masks(tmp_path / "masks.json") == masks
