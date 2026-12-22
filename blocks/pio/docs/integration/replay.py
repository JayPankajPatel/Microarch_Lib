"""Replay a FABulous fabric-sim trace through the golden model.

Reads the per-cycle CSV written by pio3_uart_tx_tb.v (inputs as applied,
pin_out/pin_oe/tready as observed) and reports, for each candidate input
latency d through the fabric IO path, how many cycles the model disagrees.
Exactly one d should give zero mismatches.

Usage: PYTHONPATH=blocks/pio/sw python replay.py <trace.csv> <program.pio>
"""

import csv
import sys
from pathlib import Path

from pio_asm import assemble
from pio_model import PioIn, PioModel

TX_WORD = 0x2A5  # tx_tdata tied off in pio3_uart_tx.v
IDLE = {"rst_n": "0", "en": "0", "tvalid": "0"}


def simulate(
    rows: list[dict[str, str]], src: str, d: int
) -> list[tuple[int, int, int]]:
    """Model outputs with inputs delayed d cycles; delayed rst_n low resets it."""
    prog = assemble(src)
    out: list[tuple[int, int, int]] = []
    m = PioModel(prog.words, prog.map, prog.div)
    for i in range(len(rows)):
        inp = rows[i - d] if i >= d else IDLE
        if inp["rst_n"] == "0":
            m = PioModel(prog.words, prog.map, prog.div)
            out.append((0, 0, 0))
            continue
        o = m.step(
            PioIn(
                pin_in=0xF,
                en=inp["en"] == "1",
                tx_tvalid=inp["tvalid"] == "1",
                tx_tdata=TX_WORD,
                rx_tready=True,
            )
        )
        out.append((o.pin_out, o.pin_oe, int(o.tx_tready)))
    return out


def main() -> None:
    with Path(sys.argv[1]).open() as f:
        rows = list(csv.DictReader(f))
    src = Path(sys.argv[2]).read_text()
    got = [(int(r["pin_out"]), int(r["pin_oe"]), int(r["tready"])) for r in rows]
    first = next(i for i, r in enumerate(rows) if r["rst_n"] == "1")
    for d in range(5):
        want = simulate(rows, src, d)
        bad = [i for i in range(first, len(rows)) if got[i] != want[i]]
        msg = f"d={d}: {len(bad)} mismatching cycles"
        if bad:
            msg += f", first at {bad[0]}: fabric {got[bad[0]]} model {want[bad[0]]}"
        print(msg)


if __name__ == "__main__":
    main()
