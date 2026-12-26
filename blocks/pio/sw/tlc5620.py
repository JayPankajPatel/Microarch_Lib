"""Settings for bridges/tlc5620_from_sram.v: a list for the four channels of TI's converter TLC5620.

Fill the memory with ``tlc5620_image(settings)`` and load the bitstream with ``memory_settings()``
(snapshot.py). The chip sends the list again and again, so it plays a waveform on each channel. New values
appear at the outputs together, with the next setting that has ``update``.
"""

from __future__ import annotations

from dataclasses import dataclass

MOST = 256
CHANNELS = "ABCD"


@dataclass(frozen=True)
class Setting:
    channel: str
    value: int
    double: bool = False  # the output goes up to twice the reference
    update: bool = False  # and then all outputs change

    def __post_init__(self) -> None:
        if len(self.channel) != 1 or self.channel not in CHANNELS:
            raise ValueError(f"the channel is A, B, C or D, not {self.channel!r}")
        if not 0 <= self.value <= 0xFF:
            raise ValueError(f"the value is 0 to 255, not {self.value}")

    def word(self) -> int:
        """The 11 bits on the line: channel, range, value."""
        return CHANNELS.index(self.channel) << 9 | self.double << 8 | self.value


def tlc5620_image(settings: list[Setting]) -> bytes:
    """The chip's 512 bytes. A word is 1, update, 0, 0, the 11 bits, 0; one that starts with 0 is the end."""
    if not 1 <= len(settings) <= MOST:
        raise ValueError(f"1 to {MOST} settings, not {len(settings)}")
    words = (1 << 15 | s.update << 14 | s.word() << 1 for s in settings)
    return b"".join(w.to_bytes(2, "big") for w in words).ljust(2 * MOST, b"\0")
