"""Tests for bridges/cpu_fuzzer.v: random RISC-V instructions for two processors, and what the log says.

Fill the memory with ``fuzz_image()`` and load the bitstream with ``memory_settings()`` (snapshot.py). Read
the memory back after any time and give it to ``findings()``: the first test of each kind in which the two
processors answered differently, with its operands and when it happened.

Every test starts at address 0: x3 gets a random word, one instruction runs with x2 and x3, x1 is stored so
that it can be seen, and x2 gets the next test's random word. Only legal RV32I instructions with aligned
addresses, so a difference is a fault and not a matter of taste.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

LOAD_X2, LOAD_X3, STORE_X1 = 0x0000_2103, 0x0000_2183, 0x0010_2023


@dataclass(frozen=True)
class Kind:
    name: str
    instruction: int
    mask: int  # f for each half byte that is random
    store: bool = True  # it writes x1
    log_at: int = 0  # half byte in the memory

    def words(self) -> list[tuple[int, int, bool]]:
        """(instruction, mask, the last one) of the whole test."""
        end = [(STORE_X1, 0, False)] if self.store else []
        return [
            (LOAD_X3, 0, False),
            (self.instruction, self.mask, False),
            *end,
            (LOAD_X2, 0, True),
        ]


def kinds() -> list[Kind]:
    def register(funct7: int, funct3: int) -> int:
        return funct7 << 25 | 3 << 20 | 2 << 15 | funct3 << 12 | 1 << 7 | 0x33

    def immediate(funct3: int, high: int = 0) -> int:
        return high << 20 | 2 << 15 | funct3 << 12 | 1 << 7 | 0x13

    def branch(funct3: int, second: int = 3) -> int:
        return second << 20 | 2 << 15 | funct3 << 12 | 0x63

    out = [
        # First, because nothing has loaded x2 yet: the processors would start with a difference
        Kind("lui", 1 << 7 | 0x37, 0xFFFFF000),
        # Any funct3 with funct7 = 0: add, sll, slt, sltu, xor, srl, or, and; the first operand is x2 or x3
        Kind("register", register(0, 0), 0x0000F000),
        Kind("sub", register(0x20, 0), 0),
        Kind("sra", register(0x20, 5), 0),
        *(
            Kind(name, immediate(funct3), 0xFFF00000)
            for name, funct3 in (
                ("addi", 0),
                ("slti", 2),
                ("sltiu", 3),
                ("xori", 4),
                ("ori", 6),
                ("andi", 7),
            )
        ),
        Kind("slli", immediate(1), 0x00F00000),
        Kind("srli", immediate(5), 0x00F00000),
        Kind("srai", immediate(5, 0x400), 0x00F00000),
        Kind("auipc", 1 << 7 | 0x17, 0xFFFFF000),
        Kind("jal", 1 << 7 | 0x6F, 0xFF0FF000),
        Kind("jalr", 1 << 7 | 0x67, 0xFF000000),
        *(
            Kind(name, branch(funct3), 0xF0000000, store=False)
            for name, funct3 in (
                ("beq", 0),
                ("bne", 1),
                ("blt", 4),
                ("bge", 5),
                ("bltu", 6),
                ("bgeu", 7),
            )
        ),
        Kind("beq x2, x2", branch(0, second=2), 0xF0000000, store=False),
        Kind("sw", 3 << 20 | 2 << 12 | 0x23, 0xF0000000, store=False),
    ]
    at, placed = 0, []
    for kind in out:
        at += 10 * len(kind.words())
        placed.append(Kind(kind.name, kind.instruction, kind.mask, kind.store, at))
        at += 6
    assert at == 1024, "the list has to fill the memory"
    return placed


TESTS = kinds()


def fuzz_image() -> bytes:
    """The chip's 512 bytes, with empty logs."""
    text = ""
    for kind in TESTS:
        for word, mask, last in kind.words():
            random = [mask >> shift & 0xF for shift in range(28, -4, -4)]
            assert set(random) <= {0, 0xF} and not any(random[6:])
            high = sum(1 << (3 - i) for i in range(4) if random[i])
            low = sum(1 << (3 - i) for i in range(2) if random[4 + i]) | last
            digits = f"{word:08x}"
            text += f"{high:x}{digits[:4]}{low:x}{digits[4:]}"
        text += "000000"
    return bytes.fromhex(text)


@dataclass(frozen=True)
class Test:
    name: str
    instruction: int
    x2: int
    x3: int
    log: str  # what the chip writes if this test finds the first difference
    clocks: int  # from the start of the design to the end of the test


class Fuzzer(Iterator[Test]):
    """The chip's tests one after the other, bit for bit as cpu_fuzzer.v makes them."""

    def __init__(self) -> None:
        self.random = 0x7FFF
        self.bits = 4  # the clock rests for 4 bits first
        self.x2 = 0
        self.kind = 0

    def step(self, run: bool) -> int:
        """One bit of the random generator."""
        out = self.random >> 14
        feedback = out ^ (self.random >> 13 & 1 if run else 0)
        self.random = (self.random << 1 | feedback) & 0x7FFF
        self.bits += 1
        return out

    def frame(self, word: int, mask: int) -> tuple[int, int]:
        """(instruction, word that a load gets)"""
        got = 0
        for i in range(31, -1, -1):
            bit = self.step(True)
            got = got << 1 | (bit if mask >> i & 1 else word >> i & 1)
        data = 0
        for _ in range(32):
            data = data << 1 | self.step(True)
        return got, data

    def __next__(self) -> Test:
        kind = TESTS[self.kind]
        self.kind = (self.kind + 1) % len(TESTS)
        frames = [self.frame(word, mask) for word, mask, _ in kind.words()]
        log = ""
        for i in range(32):
            self.step(False)
            if i % 4 == 3 and 4 <= i < 28:
                log += f"{self.random >> 11 | (8 if i == 7 else 0):x}"
        test = Test(kind.name, frames[1][0], self.x2, frames[0][1], log, 4 * self.bits)
        self.x2 = frames[-1][1]
        return test


def findings(dump: bytes, rounds: int = 32767) -> list[Test]:
    """The logged tests, in the order in which the chip found them."""
    text = dump.hex()
    open_logs = {
        k.name: text[k.log_at : k.log_at + 6]
        for k in TESTS
        if int(text[k.log_at], 16) & 8
    }
    out = []
    fuzzer = Fuzzer()
    for _ in range(rounds * len(TESTS)):
        if not open_logs:
            return out
        test = next(fuzzer)
        if open_logs.get(test.name) == test.log:
            out.append(test)
            del open_logs[test.name]
    raise ValueError(f"no test writes this log: {open_logs}")
