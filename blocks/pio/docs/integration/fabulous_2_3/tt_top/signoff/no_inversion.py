"""Prove that the fabric cannot invert a signal while its lookup tables are switched off.

usage: no_inversion.py <directory with the fabric's Verilog>   (needs yosys)

This is what step 4 of safe_reload.py relies on. For every kind of block in the fabric, and for
every configuration and register content, raising inputs must never lower an output. Blocks
like that can be connected in any way, also in loops, without an odd number of inversions. In
the logic cell and behind it, the tables and the FF bits are 0, as in that step.

Not covered: the pad cell's T_top = ~T, which has no load in tt_top.
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

rtl = Path(sys.argv[1])
SOURCES = [
    f
    for f in sorted(rtl.glob("*.v"))
    if f.name.endswith("_switch_matrix.v")
    or f.name
    in {
        "models_pack.v",
        "LUT4c_frame_config_dffesr.v",
        "MUX8LUT_frame_config_mux.v",
        "pio_bel.v",
    }
]
CONFIG = {"ConfigBits", "ConfigBits_N"}
CLOCKS = {"UserCLK", "CLK"}
# (block, inputs that are 0 because of the step, configuration bits that are 0 in it)
BLOCKS = [
    *((f.stem, (), 0) for f in SOURCES if f.name.endswith("_switch_matrix.v")),
    ("LUT4c_frame_config_dffesr", (), 17),  # INIT is [15:0], FF is [16]
    ("MUX8LUT_frame_config_mux", tuple("ABCDEFGH"), 0),
    ("pio_bel", (), 0),
]


def yosys(script: str) -> str:
    run = subprocess.run(
        ["yosys", "-p", script], capture_output=True, text=True, check=False
    )
    return run.stdout + run.stderr


def check(block: str, zero: tuple[str, ...], zero_bits: int) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        read = f"read_verilog -sv {' '.join(map(str, SOURCES))}; hierarchy -top {block}; proc; flatten; opt_clean"
        # Registers become inputs and outputs: any content, the same in both copies.
        yosys(
            f"{read}; write_json {tmp}/a.json; memory_map; expose -evert-dff; opt_clean;"
            f" write_json {tmp}/b.json; write_verilog -noattr {tmp}/b.v"
        )
        ports = json.loads(Path(tmp, "b.json").read_text())["modules"][block]["ports"]
        real = json.loads(Path(tmp, "a.json").read_text())["modules"][block]["ports"]
        outputs: list[tuple[int, int, bool]] = []
        decl, low, high = [], [], []
        for i, (name, port) in enumerate(ports.items()):
            width = len(port["bits"])
            esc = f"\\\\{name} ".replace("\\\\", "\\")
            if port["direction"] == "input":
                same = name not in real or name in CONFIG | CLOCKS  # a register
                decl.append(f"input [{width - 1}:0] l{i}, r{i}")
                a, b = f"l{i}", f"l{i}" if same else f"(l{i} | r{i})"
                if name in zero:
                    a = b = f"{width}'d0"
                if name == "ConfigBits" and zero_bits:
                    a = b = f"{{l{i}[{width - 1}:{zero_bits}], {zero_bits}'d0}}"
                if name == "ConfigBits_N":
                    n = list(ports).index("ConfigBits")
                    a = b = f"~l{n}"
                low.append(f".{esc}({a})")
                high.append(f".{esc}({b})")
            else:
                outputs.append((i, width, name in real))
                low.append(f".{esc}(lo{i})")
                high.append(f".{esc}(hi{i})")
        wires = "".join(f"wire [{w - 1}:0] lo{i}, hi{i};\n" for i, w, _ in outputs)
        # Only the block's own outputs: what is inside may invert twice, and a register's next
        # value waits for the clock.
        falls = [f"|(lo{i} & ~hi{i})" for i, _, own in outputs if own]
        Path(tmp, "top.v").write_text(
            f"module top({', '.join(decl)}, output bad);\n{wires}"
            f"{block} low({', '.join(low)});\n{block} high({', '.join(high)});\n"
            f"assign bad = {' | '.join(falls)};\nendmodule\n"
        )
        out = yosys(
            f"read_verilog {tmp}/b.v {tmp}/top.v; hierarchy -top top; proc; flatten; opt;"
            " sat -prove bad 0 -set-def-inputs -show-inputs"
        )
        if "SAT proof finished - no model found: SUCCESS!" in out:
            return f"cannot invert ({len(falls)} outputs)"
        if "SAT proof finished - model found: FAIL!" in out:
            return "CAN INVERT"
        return "ERROR\n" + out[-1500:]


failed = False
for name, zeros, bits in BLOCKS:
    result = check(name, zeros, bits)
    failed |= not result.startswith("cannot")
    print(f"{name}: {result}")
sys.exit(failed)
