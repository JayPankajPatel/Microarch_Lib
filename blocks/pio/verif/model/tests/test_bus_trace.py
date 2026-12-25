"""The host's side of record, change, replay (sw/bus_trace.py)."""

import random
import shutil
import subprocess
from itertools import pairwise

import bus_trace
import pytest
from snapshot import decode, replay_image

SCK, MOSI, MISO, CS_N = 1, 2, 4, 8
SPI = ["SCK", "MOSI", "MISO", "CS_n"]


def spi_burst(data: bytes, half: int = 4) -> list[tuple[int, int]]:
    """(clocks since the change before, levels) of one mode 0 burst; MISO is MOSI inverted."""
    changes = [(0, CS_N)]
    wait = 10
    for byte in data:
        for i in range(7, -1, -1):
            low = MOSI if byte >> i & 1 else MISO
            changes += [(wait, low), (half, low | SCK)]
            wait = half
    return [*changes, (half, changes[-1][1] & ~SCK), (half, CS_N)]


def spi_read(changes: list[tuple[int, int]], pin: int) -> bytes:
    bits = [
        int(bool(b & pin))
        for (_, a), (_, b) in pairwise(changes)
        if b & SCK and not a & SCK
    ]
    return bytes(
        int("".join(map(str, bits[i : i + 8])), 2) for i in range(0, len(bits), 8)
    )


def test_flip_bit_changes_that_bit_only() -> None:
    data = random.randbytes(3)
    changes = spi_burst(data)
    for n in range(24):
        flipped = bus_trace.flip_bit(changes, clock=0, data=1, n=n)
        want = int.from_bytes(data, "big") ^ 1 << (23 - n)
        assert spi_read(flipped, MOSI) == want.to_bytes(3, "big")
        assert spi_read(flipped, MISO) == spi_read(changes, MISO)
        # Nothing moves in time, and no other wire changes.
        assert [w for w, _ in flipped] == [w for w, _ in changes]
        assert all(
            (a ^ b) & ~MOSI == 0
            for (_, a), (_, b) in zip(changes, flipped, strict=True)
        )
    with pytest.raises(ValueError, match="24 bits"):
        bus_trace.flip_bit(changes, clock=0, data=1, n=24)


def beside(changes: list[tuple[int, int]], pin: int) -> list[tuple[int, int]]:
    """The same with another wire that toggles at random times."""
    now, levels = 0, {}
    for wait, v in changes:
        now += wait
        levels[now] = v
    toggles = {random.randrange(1, now) for _ in range(now // 3)}
    out, before, last, other = [], 0, 0, 0
    for t in sorted(levels.keys() | toggles):
        last = levels.get(t, last)
        other ^= (t in toggles) << pin
        out.append((t - before, last | other))
        before = t
    return out


def test_flip_bit_ignores_other_wires() -> None:
    """Whatever another bus does, the new bit lasts from one falling edge of the clock to the next."""
    alone = [*spi_burst(random.randbytes(1)), *spi_burst(random.randbytes(1))[1:]]
    for n in range(16):
        # The bit's levels in every clock, with and without the other bus.
        shown = []
        for changes in (alone, beside(alone, pin=5)):
            flipped = bus_trace.flip_bit(changes, clock=0, data=1, n=n, select=3)
            assert [w for w, _ in flipped] == [w for w, _ in changes]
            assert all(
                (a ^ b) & ~MOSI == 0
                for (_, a), (_, b) in zip(changes, flipped, strict=True)
            )
            shown.append([at(flipped, pin) for pin in (0, 1, 3)])
        assert shown[0] == shown[1]


def test_flip_bit_stays_in_its_burst() -> None:
    changes = [*spi_burst(b"\x00"), *spi_burst(b"\x00")[1:]]
    for n in range(16):
        flipped = bus_trace.flip_bit(changes, clock=0, data=1, n=n, select=3)
        assert not any(v & MOSI for _, v in flipped if v & CS_N)
        want = 1 << (15 - n)
        assert spi_read(flipped, MOSI) == want.to_bytes(2, "big")


def test_flip_bit_counts_the_selected_clocks_only() -> None:
    """Clocks for another device come before, between and after the two bursts."""
    other = [
        (4, v) for _ in range(8) for v in (CS_N | SCK, CS_N)
    ]  # CS_n stays high, so not for us
    one, two = spi_burst(b"\x00")[1:], spi_burst(b"\x00")[1:]
    changes = [(0, CS_N), *other, *one, *other, *two, *other]

    def selected(trace: list[tuple[int, int]]) -> list[int]:
        return [
            int(bool(b & MOSI))
            for (_, a), (_, b) in pairwise(trace)
            if b & SCK and not a & SCK and not b & CS_N
        ]

    for n in range(16):
        flipped = bus_trace.flip_bit(changes, clock=0, data=1, n=n, select=3)
        assert selected(flipped) == [int(i == n) for i in range(16)]
        assert not any(v & MOSI for _, v in flipped if v & CS_N)
    with pytest.raises(ValueError, match="16 bits"):
        bus_trace.flip_bit(changes, clock=0, data=1, n=16, select=3)
    # Without a chip select every clock counts.
    with pytest.raises(ValueError, match="40 bits"):
        bus_trace.flip_bit(changes, clock=0, data=1, n=40)


def test_flip_bit_in_a_mixed_recording() -> None:
    """The start of docs/traces/spi_and_i2c.vcd. SCL (pin 1) falls just after SCK (pin 4)."""
    changes = [(0, 0x23), (4, 0x33), (4, 0x03), (1, 0x01), (3, 0x11), (4, 0x01)]
    flipped = bus_trace.flip_bit(changes, clock=4, data=5, n=1, select=7)
    assert [v for _, v in flipped] == [0x23, 0x33, 0x23, 0x21, 0x31, 0x01]


def at(changes: list[tuple[int, int]], pin: int) -> list[int]:
    """The times at which a pin changes."""
    now, out = 0, []
    before = changes[0][1]
    for wait, levels in changes:
        now += wait
        if (levels ^ before) >> pin & 1:
            out.append(now)
        before = levels
    return out


def test_move_edge_moves_one_edge_only() -> None:
    changes = spi_burst(b"\xa5")
    for pin in (0, 1, 3):
        times = at(changes, pin)
        for n in range(len(times)):
            for by in (-3, -1, 1, 2, 3):
                moved = bus_trace.move_edge(changes, pin=pin, n=n, by=by)
                assert at(moved, pin) == [
                    t + by * (i == n) for i, t in enumerate(times)
                ]
                for other in {0, 1, 2, 3} - {pin}:
                    assert at(moved, other) == at(changes, other)
                assert all(w > 0 for w, _ in moved[1:])
    with pytest.raises(ValueError, match="past"):
        bus_trace.move_edge(changes, pin=0, n=3, by=4)
    with pytest.raises(ValueError, match="16 edges"):
        bus_trace.move_edge(changes, pin=0, n=16, by=1)


def test_changed_trace_can_be_replayed() -> None:
    """What comes out is again a trace that replay_image takes, and that means the same."""
    changes = bus_trace.move_edge(spi_burst(b"\x3c"), pin=1, n=1, by=1)
    image = replay_image(changes, pins=0b1011)
    words = [int.from_bytes(image[i : i + 2], "big") for i in range(0, 512, 2)]
    assert words[255] == 0b1011 << 8 | len(changes) - 1


def test_vcd_text() -> None:
    text = bus_trace.vcd([(7, 0b01), (3, 0b11), (40, 0b10)], ["A", "B"], clock_ns=20)
    head, body = text.split("$enddefinitions $end\n")
    assert "$timescale 1 ns $end" in head
    assert "$var wire 1 ! A $end" in head and '$var wire 1 " B $end' in head
    # The first entry is time 0: what came before it is not in the recording.
    assert body == '#0\n1!\n0"\n#60\n1"\n#860\n0!\n#880\n'


def test_unnamed_pins_are_left_out() -> None:
    text = bus_trace.vcd([(0, 0b111), (5, 0b010)], ["A", None, "C"], clock_ns=20)
    assert " A " in text and " C " in text and text.count("$var") == 2


def test_command_line(tmp_path, capsys) -> None:
    """dump to VCD, and dump to a changed replay image."""
    changes = spi_burst(b"\x9f")
    entries = [w << 8 | v for w, v in changes]
    dump = [*entries, *[0] * (255 - len(entries)), len(entries) << 8 | 1]
    raw = b"".join(w.to_bytes(2, "big") for w in dump)
    (tmp_path / "dump.bin").write_bytes(raw)
    assert decode(raw).changes() == changes
    args = [str(tmp_path / "dump.bin")]
    bus_trace.main(["vcd", *args, str(tmp_path / "a.vcd"), "--names", *SPI])
    want = bus_trace.vcd(changes, SPI, clock_ns=20)
    assert (tmp_path / "a.vcd").read_text() == want
    out = str(tmp_path / "image.bin")
    bus_trace.main(
        [
            "flip",
            *args,
            out,
            "--clock",
            "0",
            "--data",
            "1",
            "--bit",
            "3",
            "--pins",
            "0",
            "1",
            "3",
        ]
    )
    want_image = replay_image(
        bus_trace.flip_bit(changes, clock=0, data=1, n=3), pins=0b1011
    )
    assert (tmp_path / "image.bin").read_bytes() == want_image
    bus_trace.main(
        [
            "move",
            *args,
            out,
            "--pin",
            "0",
            "--edge",
            "2",
            "--by",
            "1",
            "--pins",
            "0",
            "1",
            "3",
        ]
    )
    want_image = replay_image(
        bus_trace.move_edge(changes, pin=0, n=2, by=1), pins=0b1011
    )
    assert (tmp_path / "image.bin").read_bytes() == want_image


@pytest.mark.skipif(not shutil.which("sigrok-cli"), reason="needs sigrok-cli")
def test_sigrok_reads_the_vcd(tmp_path) -> None:
    data = random.randbytes(6)
    (tmp_path / "t.vcd").write_text(bus_trace.vcd(spi_burst(data), SPI, clock_ns=20))
    out = subprocess.run(
        [*["sigrok-cli", "-I", "vcd:downsample=20", "-P", "spi:clk=SCK:mosi=MOSI:miso=MISO:cs=CS_n", "-A", "spi=mosi-data", "-i"], str(tmp_path / "t.vcd")],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    assert "No channel" not in out.stdout + out.stderr, "sigrok guesses the wires then"
    assert bytes(int(x.split()[-1], 16) for x in out.stdout.splitlines()) == data


@pytest.mark.parametrize(
    "wrong",
    [{"data": 8}, {"data": -1}, {"clock": 8}, {"select": 8}, {"select": -1}, {"n": -1}],
)
def test_flip_bit_wants_real_pins_and_bits(wrong) -> None:
    """Pin 8 would be the time code's lowest bit, and a chip select that is not there was ignored."""
    good = {"clock": 0, "data": 1, "select": 3, "n": 0}
    bus_trace.flip_bit(spi_burst(b"\x5a"), **good)
    with pytest.raises(ValueError):
        bus_trace.flip_bit(spi_burst(b"\x5a"), **(good | wrong))


@pytest.mark.parametrize("wrong", [{"pin": 8}, {"pin": -1}, {"n": -1}])
def test_move_edge_wants_real_pins_and_edges(wrong) -> None:
    good = {"pin": 0, "n": 2, "by": 1}
    bus_trace.move_edge(spi_burst(b"\x5a"), **good)
    with pytest.raises(ValueError):
        bus_trace.move_edge(spi_burst(b"\x5a"), **(good | wrong))


def recording(changes: list[tuple[int, int]]) -> bytes:
    image = bytearray(replay_image(changes, pins=0xFF))
    image[510:] = bytes([image[511] + 1, 1])  # the recorder's header
    return bytes(image)


def test_command_line_refuses_pins_that_do_not_exist(tmp_path) -> None:
    dump, out = tmp_path / "dump.bin", tmp_path / "out"
    dump.write_bytes(recording(spi_burst(b"\x5a")))
    flip = ["flip", str(dump), str(out), "--clock", "0", "--data", "1", "--bit", "0"]
    bus_trace.main([*flip, "--pins", "0", "1"])
    out.unlink()
    for args in (
        [*flip, "--pins", "0", "8"],
        [*flip, "--select", "8", "--pins", "0"],
        ["vcd", str(dump), str(out), "--names", *"abcdefghi"],
    ):
        with pytest.raises(SystemExit):
            bus_trace.main(args)
        assert not out.exists()


def test_copy_makes_a_replay_without_a_change(tmp_path) -> None:
    """The recording itself is no replay: its last word would be read as pins and length."""
    dump, out = tmp_path / "dump.bin", tmp_path / "out"
    burst = spi_burst(b"\x5a")
    dump.write_bytes(recording(burst))
    bus_trace.main(["copy", str(dump), str(out), "--pins", "0", "1", "3"])
    assert out.read_bytes() == replay_image(burst, pins=0b1011)


@pytest.mark.parametrize(
    "args",
    [
        "flip --clock 0 --data 1 --bit 0 --pins 0 3",  # the change would not reach a pin
        "move --pin 1 --edge 0 --by 1 --pins 0 3",
        "flip --clock 0 --data 0 --bit 0 --pins 0",
        "vcd --names a a",
        "vcd --names a --clock-ns 0",
    ],
)
def test_command_line_refuses_what_makes_no_sense(tmp_path, args) -> None:
    dump, out = tmp_path / "dump.bin", tmp_path / "out"
    dump.write_bytes(recording(spi_burst(b"\x5a")))
    command, *rest = args.split()
    with pytest.raises(SystemExit):
        bus_trace.main([command, str(dump), str(out), *rest])
    assert not out.exists()
