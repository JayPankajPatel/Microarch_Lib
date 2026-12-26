"""RV32I in Python, as far as the fuzzer's tests need it: a third opinion about both processors."""

from __future__ import annotations

WORD = 0xFFFF_FFFF


def signed(value: int, bits: int = 32) -> int:
    value &= (1 << bits) - 1
    return value - (1 << bits) if value >> (bits - 1) else value


class Processor:
    def __init__(self) -> None:
        self.x = [0] * 32
        self.pc = 0

    def step(self, i: int, loaded: int) -> int:
        """Runs an instruction. A store gives data xor address, anything else the next address."""
        opcode, rd, funct3, funct7 = i & 127, i >> 7 & 31, i >> 12 & 7, i >> 25
        a, b = self.x[i >> 15 & 31], self.x[i >> 20 & 31]
        immediate, after = signed(i >> 20, 12), self.pc + 4
        result: int | None = None
        target = after
        stored: int | None = None
        if opcode == 0x37:
            result = i & 0xFFFF_F000
        elif opcode == 0x17:
            result = self.pc + (i & 0xFFFF_F000)
        elif opcode == 0x6F:
            offset = (
                (i >> 31) << 20
                | (i >> 12 & 255) << 12
                | (i >> 20 & 1) << 11
                | (i >> 21 & 1023) << 1
            )
            result, target = after, self.pc + signed(offset, 21)
        elif opcode == 0x67:
            result, target = after, (a + immediate) & ~1
        elif opcode == 0x63:
            offset = (
                (i >> 31) << 12
                | (i >> 7 & 1) << 11
                | (i >> 25 & 63) << 5
                | (i >> 8 & 15) << 1
            )
            less = signed(a) < signed(b) if funct3 < 6 else a < b
            taken = (a == b if funct3 < 2 else less) ^ bool(funct3 & 1)
            if taken:
                target = self.pc + signed(offset, 13)
        elif opcode == 0x03 and funct3 == 2:
            result = loaded
        elif opcode == 0x23 and funct3 == 2:
            stored = (a + signed(funct7 << 5 | rd, 12)) & WORD ^ b
        elif opcode in (0x13, 0x33):
            c = b if opcode == 0x33 else immediate & WORD
            shift, other = c & 31, funct7 == 0x20
            result = [
                a - c if other and opcode == 0x33 else a + c,
                a << shift,
                int(signed(a) < signed(c)),
                int(a < c),
                a ^ c,
                signed(a) >> shift if other else a >> shift,
                a | c,
                a & c,
            ][funct3]
        else:
            raise ValueError(f"{i:#010x} is not one of the fuzzer's instructions")
        if result is not None and rd:
            self.x[rd] = result & WORD
        self.pc = target & WORD
        return self.pc if stored is None else stored
