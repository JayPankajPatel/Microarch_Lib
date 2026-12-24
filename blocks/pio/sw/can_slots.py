"""Frames for bridges/can_from_sram.v: eight CAN 2.0A frames in the chip's memory.

Fill the memory with ``can_image(frames)``, load the bitstream with ``memory_settings()``
(snapshot.py), then send ``request(n)`` on the UART to get frame n onto the bus.
"""

from __future__ import annotations

SLOTS = 8


def first_word(slot: int) -> int:
    """The design sends the 4 bits {1, slot} twice as the address. So slots are 17 words apart,
    and the last one goes on in word 0."""
    return 0x11 * (SLOTS | slot)


def can_image(frames: list[tuple[int, bytes]]) -> bytes:
    """512 bytes from up to eight (identifier, data). Do not request a slot without a frame."""
    if len(frames) > SLOTS:
        raise ValueError(f"{len(frames)} frames, the memory holds {SLOTS}")
    image = bytearray(b"\xff" * 512)
    for slot, (identifier, data) in enumerate(frames):
        if not 0 <= identifier < 1 << 11:
            raise ValueError(f"identifier {identifier:#x} does not fit in 11 bits")
        if len(data) > 8:
            raise ValueError(f"{len(data)} bytes, a CAN frame holds 8")
        # A one, SOF (0), identifier, RTR, IDE and r0 (0), DLC, data. Ones fill the last byte.
        bits = 1 << 19 | identifier << 7 | len(data)
        bits = (bits << 8 * len(data) | int.from_bytes(data, "big")) << 4 | 0xF
        for i, byte in enumerate(bits.to_bytes(3 + len(data), "big")):
            image[(2 * first_word(slot) + i) % 512] = byte
    return bytes(image)


def request(slot: int) -> bytes:
    """The character that sends a slot: its digit."""
    if not 0 <= slot < SLOTS:
        raise ValueError(f"no slot {slot}")
    return b"%d" % slot
