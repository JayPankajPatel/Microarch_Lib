"""Frames for bridges/ethernet_from_sram.v: 10BASE-T from the chip's memory.

Fill the memory with ``ethernet_image(frames)`` and load the bitstream with ``memory_settings()``
(snapshot.py). The chip sends the list again and again, and link pulses between the frames so that the
other side sees a connection. Frames are given without preamble and checksum: the chip adds the checksum.
"""

from __future__ import annotations

import socket

NIBBLES = 1024
# A block is 32 bits and a mark: what comes after it.
ADVANCE = 8  # the next kind of block: no signal, preamble, data, checksum, and again
WAIT = 4  # until the timer's next beat, every 13.3 ms
REWIND = 2  # to the start of the list
SILENCE, END_OF_FRAME, PULSE = "0" * 32, "111" + "0" * 29, "1" + "0" * 31
LEAST = 60
MOST = 428


def bits(data: bytes) -> str:
    """In the order of the line, each byte's low bit first."""
    return "".join(f"{byte:08b}"[::-1] for byte in data)


def ethernet_image(
    frames: list[bytes], *, pulses: int = 1, pause: bool = True
) -> bytes:
    """512 bytes. pulses: link pulses after each frame, 13.3 ms apart. pause: False sends the next frame
    as soon as Ethernet allows it, and only the last one is followed by the pulses."""
    if not frames:
        raise ValueError("no frame")
    blocks: list[tuple[str, int]] = [(SILENCE, ADVANCE)]
    for i, frame in enumerate(frames):
        if not LEAST <= len(frame) <= MOST or len(frame) % 4:
            raise ValueError(
                f"a frame has {LEAST} to {MOST} bytes, a multiple of 4, not {len(frame)}"
            )
        blocks += [(bits(b"\x55" * 4), 0), (bits(b"\x55\x55\x55\xd5"), ADVANCE)]
        blocks += [(bits(frame[k : k + 4]), 0) for k in range(0, len(frame), 4)]
        blocks[-1] = (blocks[-1][0], ADVANCE)
        blocks.append((SILENCE, ADVANCE))  # the chip puts the checksum here
        last = i + 1 == len(frames)
        if pause or last:
            blocks += [(END_OF_FRAME, WAIT), *[(PULSE, WAIT)] * pulses]
            blocks[-1] = (blocks[-1][0], WAIT | (REWIND if last else ADVANCE))
        else:
            blocks += [
                (END_OF_FRAME, 0),
                (SILENCE, 0),
                (SILENCE, 0),
                (SILENCE, ADVANCE),
            ]
    text = "".join(f"{int(data, 2):08x}{mark:x}" for data, mark in blocks)
    if len(text) > NIBBLES:
        raise ValueError(f"{len(blocks)} blocks, the memory has {NIBBLES // 9}")
    return bytes.fromhex(text.ljust(NIBBLES, "0"))


def padded(frame: bytes) -> bytes:
    """To the shortest length that fits. The packet inside knows its own."""
    return frame.ljust(max(LEAST, -(-len(frame) // 4) * 4), b"\0")


def arp_announcement(mac: bytes, ip: str) -> bytes:
    """Tells everybody on the network this station's addresses (RFC 5227)."""
    address = socket.inet_aton(ip)
    body = bytes.fromhex("0001080006040001") + mac + address + bytes(6) + address
    return padded(b"\xff" * 6 + mac + b"\x08\x06" + body)


def udp_packet(mac: bytes, ip: str, to: str, port: int, data: bytes) -> bytes:
    """An IPv4 UDP packet, without UDP's own checksum, to every station's MAC address."""
    udp = (
        port.to_bytes(2, "big") * 2
        + (8 + len(data)).to_bytes(2, "big")
        + b"\0\0"
        + data
    )
    start = b"\x45\0" + (20 + len(udp)).to_bytes(2, "big") + b"\0\0\x40\0\x40\x11"
    rest = socket.inet_aton(ip) + socket.inet_aton(to)
    total = sum(
        int.from_bytes((start + rest)[i : i + 2], "big") for i in range(0, 18, 2)
    )
    checksum = 0xFFFF - ((total & 0xFFFF) + (total >> 16))
    return padded(
        b"\xff" * 6 + mac + b"\x08\0" + start + checksum.to_bytes(2, "big") + rest + udp
    )
