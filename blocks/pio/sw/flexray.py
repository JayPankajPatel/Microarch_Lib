"""Frames for bridges/flexray_from_sram.v: a list of FlexRay frames in the chip's memory.

Fill the memory with ``flexray_image(frames)`` and load the bitstream with ``memory_settings()``
(snapshot.py). The chip sends the list again and again. As in every FlexRay controller, the header CRC
comes from here (specification 2.1A, 4.2.8) and the chip calculates the frame CRC.
"""

from __future__ import annotations

from dataclasses import dataclass

NIBBLES = 1024
# In front of every 2 bytes after a frame's first one, and in place of a frame at the end of the list.
# There a frame has its reserved bit, always 0.
MORE, CRC, END = "8", "0", "8"


def header_crc(field: int) -> int:
    """Over 20 bits: sync, startup, frame ID, payload length."""
    crc = 0x01A
    for i in range(19, -1, -1):
        flip = (crc >> 10 ^ field >> i) & 1
        crc = (crc << 1 & 0x7FF) ^ (0x385 if flip else 0)
    return crc


@dataclass(frozen=True)
class Frame:
    ident: int
    cycle: int
    payload: bytes
    preamble: bool = False  # a management vector or a message ID starts the payload
    null: bool = False  # the payload holds no data
    sync: bool = False
    startup: bool = False

    def __post_init__(self) -> None:
        if not 1 <= self.ident <= 2047:
            raise ValueError(f"the frame ID is 1 to 2047, not {self.ident}")
        if not 0 <= self.cycle <= 63:
            raise ValueError(f"the cycle count is 0 to 63, not {self.cycle}")
        if len(self.payload) % 2 or len(self.payload) > 254:
            raise ValueError(
                f"the payload has 0 to 254 bytes, an even number, not {len(self.payload)}"
            )
        if self.startup and not self.sync:
            raise ValueError("a startup frame is a sync frame too")
        if self.null and any(self.payload):
            raise ValueError("the payload of a null frame is all zeros")

    def header(self) -> bytes:
        field = (
            self.sync << 19
            | self.startup << 18
            | self.ident << 7
            | len(self.payload) // 2
        )
        first = self.preamble << 1 | (not self.null)
        bits = first << 37 | field << 17 | header_crc(field) << 6 | self.cycle
        return bits.to_bytes(5, "big")


def flexray_image(frames: list[Frame]) -> bytes:
    """The chip's 512 bytes: header and payload of every frame, with the marks."""
    if not frames:
        raise ValueError("no frame")
    image = ""
    for frame in frames:
        data = (frame.header() + frame.payload).hex()
        image += data[:2]
        image += "".join(MORE + data[i : i + 4] for i in range(2, len(data), 4)) + CRC
    image += END
    if len(image) > NIBBLES:
        raise ValueError(f"{len(image)} half bytes, the memory has {NIBBLES}")
    return bytes.fromhex(image.ljust(NIBBLES, "0"))
