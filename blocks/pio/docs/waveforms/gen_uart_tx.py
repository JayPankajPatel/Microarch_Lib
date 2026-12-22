"""Generate uart_tx.json (WaveDrom) from the golden model, so the diagram is
the model's actual cycle-level behavior, not a hand drawing.

Usage (repo root):
  PYTHONPATH=blocks/pio/sw pixi run python blocks/pio/docs/waveforms/gen_uart_tx.py
  pixi run render-waveform blocks/pio/docs/waveforms/uart_tx.json
"""

import json
from pathlib import Path

from pio_asm import assemble
from pio_model import PioIn, PioModel

HERE = Path(__file__).resolve().parent
PROGRAM = HERE.parents[1] / "sw" / "programs" / "uart_tx.pio"
WORD = 0xA5
CYCLES = 88


def bit_wave(vals: list[int]) -> str:
    out = []
    for i, v in enumerate(vals):
        out.append(str(v) if i == 0 or v != vals[i - 1] else ".")
    return "".join(out)


def data_wave(vals: list[str]) -> tuple[str, list[str]]:
    wave, data = [], []
    for i, v in enumerate(vals):
        if i and v == vals[i - 1]:
            wave.append(".")
        elif v == "":
            wave.append("x")
        else:
            wave.append("=")
            data.append(v)
    return "".join(wave), data


def main() -> None:
    prog = assemble(PROGRAM.read_text())
    m = PioModel(prog.words, prog.map, prog.div)
    rows: dict[str, list] = {
        k: [] for k in ("en", "tvalid", "tready", "pc", "oe", "tx")
    }
    sent = False
    for cyc in range(CYCLES):
        tvalid = cyc >= 2 and not sent
        pc = m.pc
        o = m.step(PioIn(en=cyc >= 1, tx_tvalid=tvalid, tx_tdata=WORD))
        sent = sent or (tvalid and o.tx_tready)
        rows["en"].append(int(cyc >= 1))
        rows["tvalid"].append(int(tvalid))
        rows["tready"].append(int(o.tx_tready))
        rows["pc"].append(str(pc))
        rows["oe"].append(o.pin_oe & 1)
        rows["tx"].append(o.pin_out & 1)
    pc_wave, pc_data = data_wave(rows["pc"])
    td_wave, td_data = data_wave(["A5" if v else "" for v in rows["tvalid"]])
    diagram = {
        "signal": [
            {"name": "clk", "wave": "p" + "." * (CYCLES - 1)},
            {"name": "en", "wave": bit_wave(rows["en"])},
            {"name": "tx_tvalid", "wave": bit_wave(rows["tvalid"])},
            {"name": "tx_tdata", "wave": td_wave, "data": td_data},
            {"name": "tx_tready", "wave": bit_wave(rows["tready"])},
            {"name": "pc (internal)", "wave": pc_wave, "data": pc_data},
            {"name": "pin_oe[0]", "wave": bit_wave(rows["oe"])},
            {"name": "pin_out[0] = TX", "wave": bit_wave(rows["tx"])},
        ],
        "head": {
            "text": "pio_core running uart_tx.pio (div=0, 8 cycles/bit): 0xA5, 8N1 LSB first",
        },
        "foot": {
            "text": "Generated from pio_model.py by gen_uart_tx.py; do not edit by hand."
        },
        "config": {"hscale": 1},
    }
    (HERE / "uart_tx.json").write_text(json.dumps(diagram, indent=2) + "\n")


if __name__ == "__main__":
    main()
