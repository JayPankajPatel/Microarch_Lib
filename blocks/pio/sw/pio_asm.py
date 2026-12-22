"""Assembler for the Microarch_Lib PIO sequencer (ADR 0030).

Instruction word (IW = 12 bits)::

    [11:9] op | [8] side-set value (side-set mode) or delay bit 2 | [7:6] delay
    | [5:0] arg

Source is pioasm-like: one instruction per line, ``label:`` prefixes, ``;`` or
``//`` comments, ``side <v>`` and ``[<delay>]`` suffixes, and ``.directive``
lines that fill the pin map (:class:`PioMap`) and clock divisor.

Usage as a tool::

    python pio_asm.py prog.pio          # prints prog/map/div as hex
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

IW = 12
DEPTH = 16
N_PINS = 4

OP_JMP, OP_WAIT, OP_IN, OP_OUT, OP_SET, OP_PUSHPULL, OP_IRQ, OP_NOP = range(8)

JMP_COND = {"": 0, "!x": 1, "x--": 2, "pin": 3}
IN_SRC = {"pins": 0, "x": 1, "y": 2, "null": 3}
OUT_DST = {"pins": 0, "pindirs": 1, "x": 2, "null": 3}
SET_DST = {"pins": 0, "pindirs": 1, "x": 2, "y": 3}


class AsmError(ValueError):
    """Raised for any malformed source line."""


@dataclass
class PioMap:
    """Static pin/shift configuration; mirrors ``pio_pkg::pio_map_t``."""

    sideset_en: bool = False
    open_drain: bool = False
    out_lsb_first: bool = True
    in_lsb_first: bool = True
    sideset_pin: int = 0
    out_base: int = 0
    in_base: int = 0
    set_base: int = 0
    set_count: int = 1
    jmp_pin: int = 0

    def pack(self) -> int:
        """16-bit packing, MSB first, in ``pio_map_t`` field order."""
        return (
            (int(self.sideset_en) << 15)
            | (int(self.open_drain) << 14)
            | (int(self.out_lsb_first) << 13)
            | (int(self.in_lsb_first) << 12)
            | (self.sideset_pin << 10)
            | (self.out_base << 8)
            | (self.in_base << 6)
            | (self.set_base << 4)
            | ((self.set_count - 1) << 2)
            | self.jmp_pin
        )


@dataclass
class Program:
    words: list[int] = field(default_factory=list)
    map: PioMap = field(default_factory=PioMap)
    div: int = 0

    def prog_vector(self, depth: int = DEPTH) -> int:
        """Flat ``prog`` port value: instruction n at bits [n*IW +: IW]."""
        vec = 0
        for i, w in enumerate(self.words[:depth]):
            vec |= w << (i * IW)
        return vec


_LINE = re.compile(
    r"^(?P<body>.*?)"
    r"(?:\s+side\s+(?P<side>\S+))?"
    r"(?:\s*\[(?P<delay>[^\]]*)\])?\s*$"
)


def _int(tok: str, lo: int, hi: int, what: str) -> int:
    try:
        v = int(tok, 0)
    except ValueError as e:
        raise AsmError(f"bad {what}: {tok!r}") from e
    if not lo <= v <= hi:
        raise AsmError(f"{what} {v} out of range {lo}..{hi}")
    return v


def _pin(tok: str, what: str) -> int:
    return _int(tok, 0, N_PINS - 1, what)


def _directive(prog: Program, words: list[str]) -> None:
    name, args = words[0], words[1:]
    m = prog.map
    if name == ".side_set":
        m.sideset_en = True
    elif name == ".open_drain":
        m.open_drain = True
    elif name in (".side_pin", ".out_base", ".in_base", ".set_base", ".jmp_pin"):
        attr = {".side_pin": "sideset_pin"}.get(name, name[1:])
        setattr(m, attr, _pin(args[0], name))
    elif name == ".set_count":
        m.set_count = _int(args[0], 1, N_PINS, name)
    elif name in (".out_shift", ".in_shift"):
        if args[0] not in ("left", "right"):
            raise AsmError(f"{name} takes left|right")
        lsb = args[0] == "right"
        if name == ".out_shift":
            m.out_lsb_first = lsb
        else:
            m.in_lsb_first = lsb
    elif name == ".div":
        prog.div = _int(args[0], 0, (1 << 12) - 1, name)
    else:
        raise AsmError(f"unknown directive {name}")


def _encode(
    mnem: str, ops: list[str], labels: dict[str, int], lineno: int
) -> tuple[int, int]:
    """Return (op, arg) for one instruction."""

    def target(tok: str) -> int:
        if tok not in labels:
            raise AsmError(f"line {lineno}: unknown label {tok!r}")
        return labels[tok]

    if mnem == "jmp":
        if len(ops) == 1:
            return OP_JMP, target(ops[0])
        cond = ops[0]
        if cond not in JMP_COND or len(ops) != 2:
            raise AsmError(f"line {lineno}: bad jmp condition {cond!r}")
        return OP_JMP, (JMP_COND[cond] << 4) | target(ops[1])
    if mnem == "wait":
        if len(ops) != 3 or ops[1] != "pin":
            raise AsmError(f"line {lineno}: wait <pol> pin <n>")
        pol = _int(ops[0], 0, 1, "wait polarity")
        return OP_WAIT, (pol << 5) | _pin(ops[2], "wait pin")
    if mnem in ("in", "out", "set"):
        if len(ops) != 2:
            raise AsmError(f"line {lineno}: {mnem} <dst>, <n>")
        table = {"in": IN_SRC, "out": OUT_DST, "set": SET_DST}[mnem]
        if ops[0] not in table:
            raise AsmError(f"line {lineno}: bad {mnem} operand {ops[0]!r}")
        sel = table[ops[0]] << 4
        if mnem == "set":
            return OP_SET, sel | _int(ops[1], 0, 15, "set value")
        n = _int(ops[1], 1, 8, "bit count")
        return (OP_IN if mnem == "in" else OP_OUT), sel | (n - 1)
    if mnem in ("push", "pull"):
        if len(ops) > 1 or (ops and ops[0] not in ("block", "noblock")):
            raise AsmError(f"line {lineno}: {mnem} [block|noblock]")
        block = not ops or ops[0] == "block"
        return OP_PUSHPULL, (int(mnem == "pull") << 5) | (int(block) << 4)
    if mnem in ("irq", "nop"):
        if ops:
            raise AsmError(f"line {lineno}: {mnem} takes no operands")
        return (OP_IRQ if mnem == "irq" else OP_NOP), 0
    raise AsmError(f"line {lineno}: unknown mnemonic {mnem!r}")


def assemble(src: str, depth: int = DEPTH) -> Program:
    prog = Program()
    lines: list[tuple[int, str]] = []
    labels: dict[str, int] = {}
    for lineno, raw in enumerate(src.splitlines(), 1):
        text = re.split(r";|//", raw, maxsplit=1)[0].strip()
        while (lm := re.match(r"^([A-Za-z_]\w*):\s*", text)) is not None:
            labels[lm.group(1)] = len(lines)
            text = text[lm.end() :]
        if not text:
            continue
        if text.startswith("."):
            _directive(prog, text.split())
            continue
        lines.append((lineno, text))
    if len(lines) > depth:
        raise AsmError(f"program has {len(lines)} instructions, depth is {depth}")

    for lineno, text in lines:
        lm = _LINE.match(text)
        assert lm is not None
        body = lm.group("body").strip()
        mnem, _, rest = body.partition(" ")
        ops = [t for t in re.split(r"[,\s]+", rest.strip()) if t]
        op, arg = _encode(mnem.lower(), ops, labels, lineno)

        delay = 0
        if lm.group("delay") is not None:
            delay = _int(lm.group("delay").strip(), 0, 7, "delay")
        side = lm.group("side")
        if prog.map.sideset_en:
            if side is None:
                raise AsmError(f"line {lineno}: side-set mode needs 'side <v>'")
            if delay > 3:
                raise AsmError(f"line {lineno}: delay > 3 with side-set")
            ss = _int(side, 0, 1, "side value")
        else:
            if side is not None:
                raise AsmError(f"line {lineno}: 'side' needs .side_set")
            ss = delay >> 2
        prog.words.append((op << 9) | (ss << 8) | ((delay & 3) << 6) | arg)
    return prog


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: pio_asm.py <prog.pio>", file=sys.stderr)
        return 2
    prog = assemble(Path(argv[1]).read_text())
    print(f"prog = {IW * DEPTH}'h{prog.prog_vector():0{IW * DEPTH // 4}x}")
    print(f"map  = 16'h{prog.map.pack():04x}")
    print(f"div  = 12'h{prog.div:03x}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
