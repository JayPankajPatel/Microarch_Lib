"""The chip's 512 bytes of memory: decode a recording, make a replay (recorder.sv, ADR 0043).

Words 0 to 254 are a ring of 16-bit entries, word 255 is the header the recorder writes when
the chip is reset: {next[7:0], wrapped, triggered, frozen, mode, nibbles[1:0], 2'b01}.
"""

from __future__ import annotations

from dataclasses import dataclass

RING = 255
POST = (63, 127, 191, 254)  # entries kept after the trigger, by settings bits [8:7]
TRIGGERS = (*(f"pin{i}" for i in range(8)), "fabric")  # by settings bits [5:2]


def settings(
    *,
    fabric: bool = False,
    trigger: str | None = None,
    rising: bool = True,
    post: int = 1,
) -> int:
    """Bits [8:0] of the bitstream's last word, to record. trigger: "pin0" to "pin7" or "fabric".

    The mode is right above them. A value that is too large must not get there: with mode 1 the chip
    drives the pins it should listen to.
    """
    if post not in range(len(POST)):
        raise ValueError(f"post is 0 to {len(POST) - 1}, not {post}")
    word = int(bool(fabric)) | post << 7
    if trigger is not None:
        if trigger not in TRIGGERS:
            raise ValueError(
                f"trigger is one of {', '.join(TRIGGERS)}, not {trigger!r}"
            )
        word |= 1 << 1 | TRIGGERS.index(trigger) << 2 | int(bool(rising)) << 6
    return word


def replay_settings(
    *,
    loop: bool = False,
    open_drain: bool = False,
    trigger: str | None = None,
    rising: bool = True,
) -> int:
    """The same, to play the memory on the PIO pins."""
    start = settings(trigger=trigger, rising=rising, post=0)
    return 1 << 9 | int(bool(loop)) << 11 | int(bool(open_drain)) << 12 | start


def memory_settings(start: int = 0) -> int:
    """The same, to give the memory to the design. It starts at this word."""
    if not 0 <= start <= 255:
        raise ValueError(f"the start word is 0 to 255, not {start}")
    return 2 << 9 | start << 11


def time_codes(n: int) -> list[int]:
    """Codes that add up to exactly n clocks, longest first."""
    assert n > 0
    codes = []
    while n:
        codes.append(max(c for c in range(256) if clocks(c) <= n))
        n -= clocks(codes[-1])
    return codes


def replay_image(changes: list[tuple[int, int]], pins: int) -> bytes:
    """Memory content that plays (clocks since the change before, levels) on some pins.

    The first time is the wait at the start; with loop, also how long the last levels stay. It must
    be a time that one entry can hold: until 32 clocks any, then every 2nd, 4th, and so on.
    """
    if not all(0 <= v <= 0xFF for v in (pins, *(levels for _, levels in changes))):
        raise ValueError("pins and levels have a bit for each of the 8 pins, no more")
    entries: list[int] = []
    before = None
    for wait, levels in changes:
        codes = time_codes(wait) if wait else [0]
        if before is None:
            if len(codes) > 1:
                # A piece in front would turn the pins on too early, and replace the last levels in a loop.
                raise ValueError(
                    f"the first wait can be {clocks(codes[0])} clocks, not {wait}. For a loop, add "
                    "the rest at the end as an entry with the last levels again"
                )
            before = levels
        entries += [c << 8 | before for c in codes[:-1]] + [codes[-1] << 8 | levels]
        before = levels
    if not 0 < len(entries) <= RING:
        raise ValueError(f"{len(entries)} entries, the memory holds {RING}")
    words = entries + [0] * (RING - len(entries)) + [pins << 8 | len(entries) - 1]
    return b"".join(w.to_bytes(2, "big") for w in words)


def clocks(code: int) -> int:
    """Clocks meant by an 8-bit time code: exact to 31, then rounded down by at most 1/17."""
    exponent, mantissa = code >> 4, code & 15
    return mantissa if exponent == 0 else (16 + mantissa) << (exponent - 1)


@dataclass
class Snapshot:
    fabric: bool  # recorded through the fabric, else raw
    triggered: bool
    frozen: bool  # the ring filled up after the trigger
    lost_nibbles: int  # sent by the design but short of a full word
    entries: list[int]  # oldest first

    def changes(self) -> list[tuple[int, int]]:
        """Raw mode: (clocks since the entry before, levels of the 8 PIO pins)."""
        assert not self.fabric
        return [(clocks(e >> 8), e & 0xFF) for e in self.entries]

    def data(self) -> bytes:
        """Fabric mode: the nibbles as bytes, first nibble high."""
        assert self.fabric
        return b"".join(e.to_bytes(2, "big") for e in self.entries)


def decode(dump: bytes) -> Snapshot:
    if len(dump) != 512:
        raise ValueError(f"{len(dump)} bytes, the memory has 512")
    words = [int.from_bytes(dump[i : i + 2], "big") for i in range(0, 512, 2)]
    header = words.pop()
    pointer = header >> 8
    fabric, triggered, frozen = header >> 4 & 1, header >> 6 & 1, header >> 5 & 1
    # What a replay or a design leaves there can still look like a recording, but not with these.
    impossible = (frozen and not triggered) or (header >> 2 & 3 and not fabric)
    if header & 3 != 1 or pointer >= RING or impossible:
        raise ValueError(f"no snapshot in memory (header {header:04x})")
    entries = words[:pointer]
    if header >> 7 & 1:
        entries = words[pointer:] + entries
    return Snapshot(
        fabric=bool(fabric),
        triggered=bool(triggered),
        frozen=bool(frozen),
        lost_nibbles=header >> 2 & 3,
        entries=entries,
    )
