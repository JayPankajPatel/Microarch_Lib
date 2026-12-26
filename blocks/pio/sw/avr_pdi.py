"""Programs for bridges/pdi_from_sram.v: instructions for an XMEGA's Program and Debug Interface (PDI).

Fill the memory with ``pdi_image(program)`` and load the bitstream with ``memory_settings()`` (snapshot.py).
The chip enables the interface, sends each instruction, waits for the answers and writes them into the
memory. Then read the memory back and give it to ``replies()``.

Names and formats as in the XMEGA AU manual (Atmel 8331F), chapter 32.
"""

from __future__ import annotations

from dataclasses import dataclass

NIBBLES = 1024
KEY = 0x1289AB45CDD888FF  # opens the memories for programming
POINTERS = ("*(ptr)", "*(ptr++)", "ptr")
# What a character is: [3] wait for a low, [2] drive the line, [1] level of the start bit, [0] of the stop bits
SEND, IDLE, BREAK, RECEIVE, END = "5", "7", "4", "b", "f"


@dataclass(frozen=True)
class Instruction:
    sent: bytes
    answers: int = 0  # bytes


@dataclass(frozen=True)
class Reply:
    data: bytes
    fault: str = (
        ""  # "no answer": the chip still waits. "damaged": wrong parity or stop bit
    )


def number(value: int, size: int) -> bytes:
    if not 1 <= size <= 4 or not 0 <= value < 1 << 8 * size:
        raise ValueError(f"{value:#x} is no number of {size} bytes")
    return value.to_bytes(size, "little")


def lds(address: int, address_size: int, data_size: int) -> Instruction:
    opcode = 0x00 | (address_size - 1) << 2 | (data_size - 1)
    return Instruction(bytes([opcode]) + number(address, address_size), data_size)


def sts(address: int, address_size: int, data: int, data_size: int) -> Instruction:
    opcode = 0x40 | (address_size - 1) << 2 | (data_size - 1)
    return Instruction(
        bytes([opcode]) + number(address, address_size) + number(data, data_size)
    )


def ld(pointer: str, size: int, times: int = 1) -> Instruction:
    """times: how often a ``repeat(times - 1)`` before it makes it run."""
    return Instruction(
        bytes([0x20 | POINTERS.index(pointer) << 2 | (size - 1)]), size * times
    )


def st(pointer: str, data: int, size: int) -> Instruction:
    return Instruction(
        bytes([0x60 | POINTERS.index(pointer) << 2 | (size - 1)]) + number(data, size)
    )


def ldcs(register: int) -> Instruction:
    return Instruction(bytes([0x80 | register]), 1)


def stcs(register: int, value: int) -> Instruction:
    return Instruction(bytes([0xC0 | register, value]))


def repeat(more: int) -> Instruction:
    """The next instruction runs this many times more."""
    return Instruction(b"\xa0" + number(more, 1))


def key(value: int = KEY) -> Instruction:
    return Instruction(b"\xe0" + value.to_bytes(8, "little"))


def turned(byte: int) -> int:
    """The line takes the low bit first, the memory gives the high one first."""
    return int(f"{byte:08b}"[::-1], 2)


def pdi_image(program: list[Instruction], *, end_with_break: bool = False) -> bytes:
    """512 bytes: two idle characters to enable the interface, then the instructions."""
    text = 2 * f"{IDLE}ff"
    for i, instruction in enumerate(program):
        text += "".join(f"{SEND}{turned(byte):02x}" for byte in instruction.sent)
        text += f"{RECEIVE}000" * instruction.answers
        # The device has to be back in its receiving mode.
        if instruction.answers and i + 1 < len(program):
            text += f"{IDLE}ff"
    if end_with_break:
        text += f"{IDLE}ff{BREAK}00{IDLE}ff"
    text += END
    if len(text) > NIBBLES:
        raise ValueError(f"{len(text)} half bytes, the memory has {NIBBLES}")
    return bytes.fromhex(text.ljust(NIBBLES, "0"))


def replies(dump: bytes, program: list[Instruction]) -> list[Reply]:
    """One for each instruction that has an answer, from the memory as the chip leaves it."""
    text = dump.hex()
    at = 6
    out = []
    for i, instruction in enumerate(program):
        at += 3 * len(instruction.sent)
        data, fault = b"", ""
        for _ in range(instruction.answers):
            byte, state = int(text[at + 1 : at + 3], 16), int(text[at + 3], 16)
            at += 4
            if not state & 8:
                fault = "no answer"
                break
            data += bytes([turned(byte)])
            if state != 8:
                fault = "damaged"
        if instruction.answers:
            out.append(Reply(data, fault))
            if i + 1 < len(program):
                at += 3
        if fault == "no answer":
            break
    return out
