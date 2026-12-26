"""Commands for bridges/dali_from_sram.v, and the lamps' answers.

Fill the memory with ``dali_image(commands)`` and load the bitstream with ``memory_settings()``
(snapshot.py). The chip sends each command, waits for an answer and writes it behind the command. It
needs 43.3 ms for each. Then read the memory back and give it to ``answers()``.

A command that has to be sent twice within 100 ms goes into the list twice: the pause is 29 ms.
"""

from __future__ import annotations

from dataclasses import dataclass

BYTES = 512
MOST = BYTES // 4 - 1  # the last word ends the list
BEATS = 10  # what the chip hears of a whole answer: start bit, 8 bits, stop condition


@dataclass(frozen=True)
class Answer:
    kind: str  # "none", "data" or "damaged", for example when two lamps answered at the same time
    byte: int = 0

    @staticmethod
    def none() -> Answer:
        return Answer("none")

    @staticmethod
    def data(byte: int) -> Answer:
        return Answer("data", byte)

    @staticmethod
    def damaged() -> Answer:
        return Answer("damaged")


def dali_image(commands: list[tuple[int, int]]) -> bytes:
    """512 bytes from (address byte, data byte). A word is 8, address, data, answer and beat count."""
    if not 1 <= len(commands) <= MOST:
        raise ValueError(f"1 to {MOST} commands, not {len(commands)}")
    if not all(0 <= byte <= 0xFF for command in commands for byte in command):
        raise ValueError("address and data are bytes")
    words = "".join(f"8{address:02x}{data:02x}000" for address, data in commands)
    return bytes.fromhex(words.ljust(2 * BYTES, "0"))


def answers(dump: bytes) -> list[Answer]:
    """One for each command, from the memory as the chip leaves it."""
    out = []
    for i in range(0, 4 * MOST, 4):
        word = int.from_bytes(dump[i : i + 4], "big")
        if not word >> 31:
            break
        beats = word & 0xF
        if beats == 0:
            out.append(Answer.none())
        elif beats == BEATS:
            out.append(Answer.data(word >> 4 & 0xFF))
        else:
            out.append(Answer.damaged())
    return out
