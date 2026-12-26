"""ethernet.py: frames and link pulses as blocks of 32 bits in the chip's memory."""

from __future__ import annotations

import pytest
from ethernet import MOST, arp_announcement, ethernet_image, udp_packet


def blocks(image: bytes) -> list[tuple[str, int]]:
    """(32 bits in the order of the line, mark) of every block."""
    text = image.hex()
    return [
        (f"{int(text[i : i + 8], 16):032b}", int(text[i + 8], 16))
        for i in range(0, 1017, 9)
    ]


def line(data: bytes) -> str:
    return "".join(f"{b:08b}"[::-1] for b in data)


def test_a_frame_is_preamble_data_room_for_the_crc_and_idle() -> None:
    frame = bytes(range(64))
    got = blocks(ethernet_image([frame], pulses=2))
    advance, wait, rewind = 8, 4, 2
    want = [("0" * 32, advance)]
    want += [(line(b"\x55" * 4), 0), (line(b"\x55\x55\x55\xd5"), advance)]
    want += [(line(frame[i : i + 4]), 0) for i in range(0, 60, 4)] + [
        (line(frame[60:]), advance)
    ]
    want += [("0" * 32, advance), ("111" + "0" * 29, wait), ("1" + "0" * 31, wait)]
    want += [("1" + "0" * 31, wait | rewind)]
    assert got[: len(want)] == want


def test_frames_without_a_pause_keep_96_bits_of_distance() -> None:
    frame = bytes(60)
    got = blocks(ethernet_image([frame, frame], pulses=0, pause=False))
    end = next(i for i, (bits, _) in enumerate(got) if bits.startswith("111"))
    start = next(
        i for i, (bits, _) in enumerate(got) if i > end and bits.startswith("1010")
    )
    assert 32 * (start - end) - 3 >= 96 and got[start - 1][1] == 8


@pytest.mark.parametrize("size", [56, 62, MOST + 4])
def test_refuses_a_frame_that_ethernet_or_the_memory_does_not_take(size: int) -> None:
    with pytest.raises(ValueError):
        ethernet_image([bytes(size)])
    assert len(ethernet_image([bytes(MOST)])) == 512


def test_packets_are_what_the_standards_say() -> None:
    mac, ip = bytes.fromhex("020000000001"), "192.168.1.50"
    arp = arp_announcement(mac, ip)
    assert len(arp) == 60 and arp[:14] == b"\xff" * 6 + mac + b"\x08\x06"
    assert (
        arp[14:42]
        == bytes.fromhex("0001080006040001")
        + mac
        + b"\xc0\xa8\x01\x32"
        + bytes(6)
        + b"\xc0\xa8\x01\x32"
    )
    udp = udp_packet(mac, ip, "255.255.255.255", 5000, b"hello")
    header = udp[14:34]
    total = sum(int.from_bytes(header[i : i + 2], "big") for i in range(0, 20, 2))
    assert (total & 0xFFFF) + (total >> 16) == 0xFFFF  # the checksum of the IP header
    assert (
        int.from_bytes(header[2:4], "big") == 33
        and udp[38:40] == b"\x00\x0d"
        and udp[42:47] == b"hello"
    )
    assert len(udp) == 60
