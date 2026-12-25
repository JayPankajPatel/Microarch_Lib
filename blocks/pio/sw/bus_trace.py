"""Work on a recording of the chip's PIO pins: look at it elsewhere, change it, play it back.

A trace is what ``snapshot.decode(dump).changes()`` gives: (clocks since the change before, levels
of the 8 pins). ``snapshot.replay_image`` turns a trace, changed or not, into memory content for a
replay. Waits up to 31 clocks are exact in a recording, longer ones are short by up to 1/17.

    bus_trace.py vcd dump.bin spi.vcd --names SCK MOSI MISO CS_n
    bus_trace.py copy dump.bin image.bin --pins 0 1 3
    bus_trace.py flip dump.bin image.bin --clock 0 --data 1 --select 3 --bit 12 --pins 0 1 3
    bus_trace.py move dump.bin image.bin --pin 0 --edge 5 --by -3 --pins 0

dump.bin is what FAB0FABD reads, image.bin is for FAB0FABE. Do not replay a dump itself: its last word
is the recorder's and would choose the pins. PulseView and sigrok-cli open the VCD.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from itertools import pairwise
from pathlib import Path

from snapshot import decode, replay_image

Trace = list[tuple[int, int]]
PINS = range(8)


def check_pins(*pins: int | None) -> None:
    if wrong := [p for p in pins if p is not None and p not in PINS]:
        raise ValueError(f"pins are 0 to {PINS[-1]}, not {wrong[0]}")


def vcd(changes: Trace, names: Sequence[str | None], clock_ns: int = 20) -> str:
    """The trace as a VCD file, starting at its first entry. names: pin 0 first, None leaves one out."""
    pins = [(i, name) for i, name in enumerate(names) if name]
    lines = [
        "$timescale 1 ns $end"
    ]  # no scope: sigrok would make its name part of every wire's
    lines += [f"$var wire 1 {chr(33 + i)} {name} $end" for i, name in pins]
    lines += ["$enddefinitions $end"]
    now, before = 0, None
    for k, (wait, levels) in enumerate(changes):
        now += wait if k else 0
        new = [
            f"{levels >> i & 1}{chr(33 + i)}"
            for i, _ in pins
            if before is None or (levels ^ before) >> i & 1
        ]
        if new:
            lines += [f"#{now * clock_ns}", *new]
        before = levels
    lines.append(f"#{(now + 1) * clock_ns}")  # so that the last levels last
    return "\n".join(lines) + "\n"


def flip_bit(
    changes: Trace, *, clock: int, data: int, n: int, select: int | None = None
) -> Trace:
    """Invert one bit of a clocked bus: the data pin from the clock's falling edge before the n-th
    rising edge to the next falling one. That is a bit of SPI mode 0. Counts from 0.

    ``select`` is the chip select, active low: only clocks while it is low count, and outside a burst
    nothing changes. Without it every clock counts, and the first bit of a burst also covers the idle
    time before. Other wires do not matter."""
    check_pins(clock, data, select)
    levels = [v for _, v in changes]
    off = 0 if select is None else 1 << select
    rising = [
        i + 1
        for i, (a, b) in enumerate(pairwise(levels))
        if b & ~a & 1 << clock and not b & off
    ]
    if not 0 <= n < len(rising):
        raise ValueError(f"the trace has {len(rising)} bits, no bit {n}")
    first = rising[n]
    while first > 0 and not levels[first - 1] & (1 << clock | off):
        first -= 1
    last = rising[n]
    while last < len(levels) and levels[last] & 1 << clock and not levels[last] & off:
        last += 1
    return [
        (wait, v ^ (1 << data if first <= i < last else 0))
        for i, (wait, v) in enumerate(changes)
    ]


def move_edge(changes: Trace, *, pin: int, n: int, by: int) -> Trace:
    """Move the n-th edge of one pin by some clocks, later if positive. All other edges stay."""
    check_pins(pin)
    now, levels, times = 0, {}, []
    for wait, v in changes:
        now += wait
        levels[now] = v
        times.append(now)
    edges = [b for a, b in pairwise(times) if (levels[a] ^ levels[b]) >> pin & 1]
    if not 0 <= n < len(edges):
        raise ValueError(f"pin {pin} has {len(edges)} edges, no edge {n}")
    old, new = edges[n], edges[n] + by
    if new <= (edges[n - 1] if n else times[0]) or new >= (
        edges[n + 1] if n + 1 < len(edges) else new + 1
    ):
        raise ValueError(f"moving edge {n} by {by} takes it past the one beside it")
    if new not in levels:
        levels[new] = levels[max(t for t in times if t < new)]
    for t in levels:
        if min(old, new) <= t < max(old, new):
            levels[t] ^= 1 << pin
    out: Trace = [(times[0], levels[times[0]])]
    before = times[0]
    for t in sorted(levels)[1:]:
        if t == old and levels[t] == out[-1][1]:
            continue  # only this edge was here
        out.append((t - before, levels[t]))
        before = t
    return out


def main(argv: Sequence[str] | None = None) -> None:
    top = argparse.ArgumentParser(
        description="Export or change a recording of the PIO pins."
    )
    commands = top.add_subparsers(dest="command", required=True)
    export = commands.add_parser("vcd", help="for PulseView or sigrok-cli")
    export.add_argument("dump", type=Path)
    export.add_argument("out", type=Path)
    export.add_argument(
        "--names", nargs="+", required=True, help="pin 0 first, - leaves one out"
    )
    export.add_argument("--clock-ns", type=int, default=20)
    copy = commands.add_parser("copy", help="replay it without a change")
    flip = commands.add_parser("flip", help="invert one bit of a clocked bus")
    move = commands.add_parser("move", help="move one edge")
    for command in (copy, flip, move):
        command.add_argument("dump", type=Path)
        command.add_argument("out", type=Path, help="memory content for a replay")
        command.add_argument(
            "--pins",
            type=int,
            choices=PINS,
            nargs="+",
            required=True,
            help="pins to drive",
        )
    for name in ("--clock", "--data"):
        flip.add_argument(name, type=int, choices=PINS, required=True)
    flip.add_argument("--bit", type=int, required=True)
    flip.add_argument(
        "--select",
        type=int,
        choices=PINS,
        help="chip select, active low: count and change bits only while it is low",
    )
    move.add_argument("--pin", type=int, choices=PINS, required=True)
    for name in ("--edge", "--by"):
        move.add_argument(name, type=int, required=True)
    args = top.parse_args(argv)
    if args.command == "vcd" and len(args.names) > len(PINS):
        top.error(f"--names has {len(args.names)} names, there are {len(PINS)} pins")
    if args.command == "vcd":
        named = [name for name in args.names if name != "-"]
        if len(set(named)) < len(named) or args.clock_ns < 1:
            top.error("--names must differ, and --clock-ns is at least 1")
    changed = {"flip": "data", "move": "pin"}.get(args.command)
    if changed and getattr(args, changed) not in args.pins:
        top.error(
            f"--pins does not have --{changed}, so the change would not reach a pin"
        )
    if args.command == "flip" and args.clock == args.data:
        top.error("--clock and --data are the same pin")

    changes = decode(args.dump.read_bytes()).changes()
    if args.command == "vcd":
        names = [None if name == "-" else name for name in args.names]
        args.out.write_text(vcd(changes, names, args.clock_ns))
        return
    if args.command == "flip":
        changes = flip_bit(
            changes, clock=args.clock, data=args.data, n=args.bit, select=args.select
        )
    elif args.command == "move":
        changes = move_edge(changes, pin=args.pin, n=args.edge, by=args.by)
    args.out.write_bytes(
        replay_image(changes, pins=sum(1 << p for p in set(args.pins)))
    )


if __name__ == "__main__":
    main()
