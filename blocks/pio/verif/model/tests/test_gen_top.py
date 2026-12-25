"""bridges/gen_top.py: a PIO that the design does not use still gets the design's reset (ADR 0047)."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

GEN_TOP = (
    Path(__file__).resolve().parents[3]
    / "docs/integration/fabulous_2_3/bridges/gen_top.py"
)
BELS = """X5Y1,X5,Y1,A,pio_bel,rst_n,en
X5Y2,X5,Y2,A,pio_bel,rst_n,en
X5Y1,X5,Y1,B,IO_1_bidirectional_frame_config_pass,I,T
"""


def pio(tile: str) -> str:
    return f'pio_unit #(.LOC("{tile}.A"), .DIV(3)) u_{tile} (.clk(clk));\n'


@pytest.mark.parametrize(
    ("source", "idle"),
    [
        ("", {"X5Y1", "X5Y2"}),
        (pio("X5Y1"), {"X5Y2"}),
        (pio("X5Y1") + pio("X5Y2"), set()),
        ("// " + pio("X5Y1") + "/* " + pio("X5Y2") + "*/", {"X5Y1", "X5Y2"}),
    ],
)
@pytest.mark.parametrize("leave", [False, True])
def test_idle_pios_get_pad_0(
    tmp_path: Path, source: str, idle: set[str], leave: bool
) -> None:
    (tmp_path / ".FABulous").mkdir()
    (tmp_path / "Fabric").mkdir()
    (tmp_path / ".FABulous/bel.txt").write_text(BELS)
    (tmp_path / "Fabric/eFPGA_top.v").write_text(".Tile_X5Y1_A_I_top(I_top[0])\n")
    (tmp_path / "mine.v").write_text(source)
    options = ["--leave-idle-pios"] if leave else []
    top = subprocess.run(
        [sys.executable, str(GEN_TOP), str(tmp_path), "mine", *options],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    found = re.findall(r'pio_unit #\(\.LOC\("(\w+)\.A"\)\).*\.rst_n\(i\[0\]\)', top)
    assert len(found) == len(set(found))
    assert set(found) == (set() if leave else idle)
    assert top.count("pio_unit") == len(found)
