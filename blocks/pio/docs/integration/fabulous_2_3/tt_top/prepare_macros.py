#!/usr/bin/env python3
"""Copy the macros of tt_um_jaypankajpatel_pio_fabric into a Tiny Tapeout project and open two blockages.

usage: prepare_macros.py <Fabric/macro/final_views> <PDK libs.ref/sg13cmos5l_sram> <project>/macros
"""

import re
import shutil
import sys
from pathlib import Path

RAM = "RM_IHPSG13_1P_256x8_c3_bm_bist"
RECT = re.compile(r"RECT ([\d. ]+) ;")


def fabric_lef(text: str) -> str:
    """Leave a Metal4 track open in the corners above and below W_IO: a VGND strap passes."""
    for y0, y1 in (("520.170", "546.985"), ("1.535", "29.190")):
        old = f"        RECT 15.260 {y0} 68.810 {y1} ;\n"
        assert text.count(old) == 1, "Metal4 blockage of the corners has moved"
        new = f"        RECT 15.260 {y0} 16.610 {y1} ;\n        RECT 18.030 {y0} 68.810 {y1} ;\n"
        text = text.replace(old, new)
    return text


def ram_lef(text: str) -> str:
    """Open the 6.6 um between the VDD and VDDARRAY straps, where the GDS has no Metal4."""
    pin = re.search(r"  PIN VDDARRAY!\n(.*?)  END VDDARRAY!", text, re.DOTALL)
    assert pin, "no VDDARRAY! pin"
    boxes = [tuple(map(float, b.split())) for b in RECT.findall(pin[1])]
    straps = sorted({(b[0], b[2]) for b in boxes})

    def split(m: re.Match[str]) -> str:
        x, end = float(m[1]), float(m[2])
        out = []
        for left, right in straps:
            if left > end or right < x:
                continue
            if left - 0.21 > x:
                out.append((x, left - 0.21))
            x = max(x, right + 0.21)
        if x < end:
            out.append((x, end))
        return "".join(f"      RECT {a:.3f} 30.685 {b:.3f} 36.805 ;\n" for a, b in out)

    blockage = r"      RECT ([\d.]+) 30\.685 ([\d.]+) 36\.805 ;\n"
    text, n = re.subn(blockage, split, text)
    assert n, "Metal4 blockage of the memory has moved"
    return text


def ram_blackbox(text: str) -> str:
    body = text[text.index(f"module {RAM}") :]
    ports = re.findall(r"^\s*(?:input|output)[^;]*;", body, re.MULTILINE)
    head = body[: body.index(";") + 1]
    return "(* blackbox *)\n" + head + "\n" + "\n".join(ports) + "\nendmodule\n"


views, sram, out = map(Path, sys.argv[1:])
out.mkdir(exist_ok=True)
shutil.copy(views / "gds/eFPGA.gds", out)
shutil.copy(views / "vh/eFPGA.vh", out)
(out / "eFPGA.lef").write_text(fabric_lef((views / "lef/eFPGA.lef").read_text()))
(out / "sram.lef").write_text(ram_lef((sram / f"lef/{RAM}.lef").read_text()))
(out / "sram_bb.v").write_text(ram_blackbox((sram / f"verilog/{RAM}.v").read_text()))
