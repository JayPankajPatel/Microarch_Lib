"""Sound for bridges/spdif_from_sram.v: 64 stereo samples of 24 bits in the chip's memory.

Fill the memory with ``spdif_image(samples)`` and load the bitstream with ``memory_settings()``
(snapshot.py). The chip repeats the 64 samples without a gap, so a tone needs a whole number of periods
in them: at 48 kHz any multiple of 750 Hz.
"""

from __future__ import annotations

FRAMES = 64


def spdif_image(samples: list[tuple[int, int]]) -> bytes:
    """512 bytes from 64 (left, right), two's complement or 0 to 2**24 - 1."""
    if len(samples) != FRAMES:
        raise ValueError(f"{len(samples)} samples, the design plays {FRAMES}")
    image = bytearray()
    for pair in samples:
        for value in pair:
            if not -(1 << 23) <= value < 1 << 24:
                raise ValueError(f"{value} does not fit in 24 bits")
            # The line takes the low bit first, the memory gives a byte's high half first.
            for byte in (value & 0xFFFFFF).to_bytes(3, "little"):
                image.append((byte << 4 | byte >> 4) & 0xFF)
    return bytes(image.ljust(512, b"\0"))
