"""Decode the 512 bytes that the chip's recorder sends (see recorder.sv).

Words 0 to 254 are a ring of 16-bit entries, word 255 is the header the recorder writes when
the chip is reset: {next[7:0], wrapped, triggered, frozen, mode, nibbles[1:0], 2'b01}.
"""

from __future__ import annotations

from dataclasses import dataclass

RING = 255
POST = (63, 127, 191, 254)  # entries kept after the trigger, by settings bits [8:7]


def settings(
    *,
    fabric: bool = False,
    trigger: str | None = None,
    rising: bool = True,
    post: int = 1,
) -> int:
    """Bits [8:0] of the bitstream's last word. trigger: "pin0" to "pin7" or "fabric"."""
    word = int(fabric) | post << 7
    if trigger is not None:
        source = 8 if trigger == "fabric" else int(trigger.removeprefix("pin"))
        word |= 1 << 1 | source << 2 | int(rising) << 6
    return word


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
    assert len(dump) == 512, f"{len(dump)} bytes"
    words = [int.from_bytes(dump[i : i + 2], "big") for i in range(0, 512, 2)]
    header = words.pop()
    if header & 3 != 1:
        raise ValueError(f"no snapshot in memory (header {header:04x})")
    pointer = header >> 8
    entries = words[:pointer]
    if header >> 7 & 1:
        entries = words[pointer:] + entries
    return Snapshot(
        fabric=bool(header >> 4 & 1),
        triggered=bool(header >> 6 & 1),
        frozen=bool(header >> 5 & 1),
        lost_nibbles=header >> 2 & 3,
        entries=entries,
    )
