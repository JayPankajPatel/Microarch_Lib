#!/usr/bin/env python3
"""The bytes that load a design into the chip, ready to send.

    chip_load.py uart_to_spi.hex out.bin                                record, no trigger
    chip_load.py can_from_sram.hex out.bin --memory                     the memory is the design's
    chip_load.py can_from_sram.hex out.bin --memory --from old.hex      while old.hex is loaded
    chip_load.py uart_listener.hex out.bin --replay --trigger pin6      play the memory on the pins

A design's .hex has a byte per line and zeros up to 16 KiB. This stops at the end word, the first
address word with bit 20 set, and puts the settings for the memory in there. Nothing may follow it:
the design then owns the loader's pins.

Send the file in SPI mode 0, first bit first, after a reset. ``--from`` orders the writes so that nothing
oscillates on the way (safe_reload.py). It must be the design that is loaded. After power-up, use the new one.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

from safe_reload import END, HEADER, load_masks, read_words, split, swap
from snapshot import TRIGGERS, memory_settings, replay_settings, settings

ROWS, COLUMNS, FRAMES = 2, 6, 20  # of the chip's fabric


def read_design(path: Path) -> list[int]:
    """The words of a .hex, with every frame of the fabric: one that is missing would keep its old bits."""
    words = read_words(path)
    frames = split(words, ROWS)[1]
    want = {(column, n) for column in range(COLUMNS) for n in range(FRAMES)}
    if set(frames) != want:
        raise ValueError(
            f"{path} has {len(want & set(frames))} of {len(want)} frames, "
            f"{len(set(frames) - want)} others"
        )
    return words


def load_words(new: Path, choice: int = 0, old: Path | None = None) -> list[int]:
    """The words to send, with ``choice`` (from snapshot.py's settings functions) in the end word."""
    words = read_design(new)
    if old is not None:
        words = swap(load_masks(), read_design(old), words)
    head, _, end = split(words, ROWS)
    if end != END or not 0 <= choice < 1 << 19:
        raise ValueError(f"end word {end:08x}, settings {choice:x}")
    last = next(i for i in range(len(head), len(words), 1 + ROWS) if words[i] & END)
    assert words[len(head) - 1] == HEADER
    return [*words[:last], END | choice]


def main(argv: Sequence[str] | None = None) -> None:
    top = argparse.ArgumentParser(description="Make the bytes that load a design.")
    top.add_argument("design", type=Path, help="the new design's .hex")
    top.add_argument("out", type=Path, help="the bytes to send")
    top.add_argument(
        "--from", dest="old", type=Path, help=".hex of the design that is loaded now"
    )
    use = top.add_mutually_exclusive_group()
    use.add_argument("--record", action="store_true", help="the pins (the default)")
    use.add_argument("--replay", action="store_true", help="the memory on the pins")
    use.add_argument(
        "--memory",
        type=lambda text: int(text, 0),
        nargs="?",
        const=0,
        metavar="START",
        help="give the memory to the design, from this word on",
    )
    top.add_argument(
        "--trigger",
        choices=TRIGGERS,
        metavar="SOURCE",
        help="record or replay: pin0 to pin7, or fabric",
    )
    top.add_argument("--falling", action="store_true", help="edge of the trigger")
    top.add_argument("--fabric", action="store_true", help="record the design's words")
    top.add_argument(
        "--post",
        type=int,
        choices=range(4),
        help="record: entries kept after the trigger: 63, 127 (default), 191 or 254",
    )
    top.add_argument("--loop", action="store_true", help="replay")
    top.add_argument("--open-drain", action="store_true", help="replay")
    args = top.parse_args(argv)

    if (args.loop or args.open_drain) and not args.replay:
        top.error("--loop and --open-drain need --replay")
    if (args.fabric or args.post is not None) and (
        args.replay or args.memory is not None
    ):
        top.error("--fabric and --post are for recording")
    if args.trigger and args.memory is not None:
        top.error("--trigger does not go with --memory")
    if (args.falling or args.post is not None) and not args.trigger:
        top.error("--falling and --post need --trigger")
    if args.falling and args.trigger == "fabric":
        top.error("--falling is for a pin: the design's own trigger has no edge")
    if args.memory is not None and not 0 <= args.memory <= 255:
        top.error("--memory starts at a word from 0 to 255")
    if args.memory is not None:
        choice = memory_settings(args.memory)
    elif args.replay:
        choice = replay_settings(
            loop=args.loop,
            open_drain=args.open_drain,
            trigger=args.trigger,
            rising=not args.falling,
        )
    else:
        post = args.post if args.post is not None else int(bool(args.trigger))
        choice = settings(
            fabric=args.fabric,
            trigger=args.trigger,
            rising=not args.falling,
            post=post,
        )
    words = load_words(args.design, choice, args.old)
    args.out.write_bytes(b"".join(w.to_bytes(4, "big") for w in words))
    print(f"{args.out}: {4 * len(words)} bytes, end word {words[-1]:08x}")


if __name__ == "__main__":
    main()
