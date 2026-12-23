"""Generate the chip's reset and configuration diagrams (WaveDrom) from its RTL.

A cocotb module: it loads a real bitstream into the whole chip, records every half clock
and writes chip_reset.json, chip_load.json and chip_start.json. The numbers in the
diagrams' labels are checked against the recording.

Usage (repo root):
  PYTHONPATH=$PWD/blocks/pio/docs/waveforms pixi run -e chip make \\
    -C blocks/pio/docs/integration/fabulous_2_3/tt_top/cocotb \\
    COCOTB_TEST_MODULES=gen_chip_config BUILD=<build dir of bridges/run.sh>
  for d in reset load start; do
    pixi run render-waveform blocks/pio/docs/waveforms/chip_$d.json
  done
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import cocotb
from cocotb.triggers import FallingEdge, Timer
from test_chip import ChipTB, bitstream

HERE = Path(__file__).resolve().parent
STATES = {"00": "HEADER", "01": "ADDR", "10": "DATA", "11": "DONE"}
GAP = None

Sample = dict[str, str]
Column = int | None


class Recorder:
    """One sample per half clock, taken 1 ns after the clock edge."""

    def __init__(self, dut: Any) -> None:
        self.dut = dut
        self.samples: list[Sample] = []
        self.word = "none"  # what the test is sending

    def take(self) -> None:
        d, chip = self.dut, self.dut.chip
        ui, pad_in = str(d.ui_in.value), str(chip.pad_in.value)
        rst_s, loader = str(chip.rst_s.value), str(chip.loader.r.value)
        self.samples.append(
            {
                "clk": str(d.clk.value),
                "rst_n": str(d.rst_n.value),
                "cs_n": ui[2],
                "sck": ui[1],
                "mosi": ui[0],
                "word": self.word,
                "rst_s0": rst_s[1],
                "rst_s1": rst_s[0],
                "state": STATES.get(loader[:2], ""),
                "done": str(chip.done.value),
                "on": str(chip.on.value),
                "oe": str(d.uio_oe.value),
                "out": str(d.uo_out.value),
                "data": str(chip.frame_data.value),
                "strobe": str(chip.frame_strobe.value),
                "design_rst_n": pad_in[7],
            }
        )

    async def run(self) -> None:
        while True:
            await self.dut.clk.value_change
            await Timer(1, "ns")
            self.take()

    def find(self, test: Callable[[Sample], bool], start: int = 0) -> int:
        return next(i for i in range(start, len(self.samples)) if test(self.samples[i]))


def hex_or_x(bits: str) -> str:
    return f"{int(bits, 2):0{len(bits) // 4}X}" if set(bits) <= {"0", "1"} else ""


class Diagram:
    def __init__(self, samples: list[Sample], columns: list[Column]) -> None:
        self.samples, self.columns = samples, columns
        self.signal: list[dict[str, Any]] = []
        self.edges: list[str] = []

    def lane(
        self,
        name: str,
        value: Callable[[Sample], str],
        *,
        bus: bool = False,
        nodes: dict[int, str] | None = None,
    ) -> None:
        wave, data, last = "", [], None
        for col in self.columns:
            if col is GAP:
                wave += "|"
                continue
            v = value(self.samples[col])
            if v == last:
                wave += "."
            elif name == "clk":
                wave += "H" if v == "1" else "l"
            elif bus and v:
                wave += "="
                data.append(v)
            else:
                wave += v if v in ("0", "1") else "x"
            last = v
        lane: dict[str, Any] = {"name": name, "wave": wave}
        if data:
            lane["data"] = data
        if nodes:
            lane["node"] = "".join(
                "." if c is GAP else nodes.get(c, ".") for c in self.columns
            )
            assert all(n in lane["node"] for n in nodes.values()), name
        self.signal.append(lane)

    def space(self) -> None:
        self.signal.append({})

    def write(self, name: str, title: str) -> None:
        diagram = {
            "signal": self.signal,
            "edge": self.edges,
            "head": {"text": title},
            "foot": {
                "text": "Recorded from the chip's RTL by gen_chip_config.py; do not edit by hand."
            },
            "config": {"hscale": 1},
        }
        (HERE / f"{name}.json").write_text(json.dumps(diagram, indent=2) + "\n")


def reset_diagram(s: list[Sample], first_edge: int, rst_low: int) -> None:
    off = next(i for i in range(rst_low, len(s)) if int(s[i]["oe"], 2) == 0)
    clear = next(i for i in range(rst_low, len(s)) if s[i]["done"] == "0")
    assert off == rst_low + 1 and s[off]["clk"] == "1", "outputs: next rising edge"
    assert clear - off == 4, "loader: two clocks after the outputs"
    d = Diagram(
        s, [*range(first_edge - 3, first_edge + 8), GAP, *range(rst_low - 9, clear + 6)]
    )
    d.lane("clk", lambda x: x["clk"])
    d.lane("rst_n", lambda x: x["rst_n"], nodes={rst_low: "A"})
    d.space()
    d.lane("rst_s[0] (internal)", lambda x: x["rst_s0"])
    d.lane("rst_s[1] (internal)", lambda x: x["rst_s1"])
    d.lane("loader state (internal)", lambda x: x["state"], bus=True)
    d.lane("done (internal)", lambda x: x["done"], nodes={clear: "C"})
    d.space()
    d.lane("design's rst_n (internal)", lambda x: x["design_rst_n"])
    d.lane("outputs on (internal)", lambda x: x["on"])
    d.lane("uio_oe", lambda x: hex_or_x(x["oe"]), bus=True, nodes={off: "B"})
    d.edges = ["A~>B off at the next clock edge", "B~>C loader clears 2 clocks later"]
    d.write(
        "chip_reset",
        "Reset: at power-up (left), and while a design is running (right)",
    )


def load_diagram(rec: Recorder, words: list[int]) -> None:
    s = rec.samples
    start = rec.find(lambda x: x["cs_n"] == "0")
    synced = rec.find(lambda x: x["state"] == "ADDR", start)
    head = words.index(0xFAB0FAB1)
    # The first frame whose two rows hold different data.
    k = next(
        i
        for i in range(head + 1, len(words) - 3, 3)
        if words[i + 1] and words[i + 2] and words[i + 1] != words[i + 2]
    )
    column = words[k] >> 27
    frame = (words[k] & 0xFFFFF).bit_length() - 1
    bit = 119 - (column * 20 + frame)
    sent = {
        n: rec.find(lambda x, n=n: x["word"].endswith(f"#{n}")) for n in range(k, k + 4)
    }
    pulse = rec.find(lambda x: x["strobe"][bit] == "1", sent[k])
    end = rec.find(lambda x: x["strobe"][bit] == "0", pulse)
    assert end - pulse == 4, "strobe is two clocks"
    last_sck = max(i for i in range(sent[k + 2], sent[k + 3]) if s[i]["sck"] == "0")
    moved = rec.find(lambda x: x["data"] != s[pulse - 5]["data"], pulse - 5)
    assert pulse - moved == 2, "strobe starts one clock after the data"
    changed = rec.find(lambda x: x["data"] != s[pulse]["data"], pulse)
    assert changed > end, "data holds during the strobe"
    d = Diagram(
        s,
        [
            *range(start - 2, start + 9),
            GAP,
            *range(synced - 10, synced + 2),
            GAP,
            *range(sent[k] + 20, sent[k] + 23),
            GAP,
            *range(sent[k + 1] + 20, sent[k + 1] + 25),
            GAP,
            *range(last_sck - 2, end + 4),
        ],
    )
    d.lane("clk", lambda x: x["clk"])
    d.lane("CS_n = ui_in[5]", lambda x: x["cs_n"])
    d.lane("SCK = ui_in[6]", lambda x: x["sck"])
    d.lane("MOSI = ui_in[7]", lambda x: x["mosi"])
    d.lane("word being sent", lambda x: x["word"].split("#")[0], bus=True)
    d.space()
    d.lane("loader state (internal)", lambda x: x["state"], bus=True)
    d.lane("uo_out[0] = header seen", lambda x: x["out"][7])
    d.lane("frame_data, row 2", lambda x: hex_or_x(x["data"][:32]), bus=True)
    d.lane(
        "frame_data, row 1",
        lambda x: hex_or_x(x["data"][32:]),
        bus=True,
        nodes={moved: "A"},
    )
    d.lane(
        f"frame_strobe[{column * 20 + frame}]",
        lambda x: x["strobe"][bit],
        nodes={pulse: "B", end: "C"},
    )
    d.space()
    d.lane("uio_oe", lambda x: hex_or_x(x["oe"]), bus=True)
    d.edges = ["A~>B 1 clock", "B<->C 2 clocks"]
    d.write(
        "chip_load",
        f"Loading: the header, then one frame (column {column}, frame {frame}). "
        "SPI mode 0, SCK = clk/4",
    )


def start_diagram(rec: Recorder) -> None:
    s = rec.samples
    done = rec.find(lambda x: x["done"] == "1")
    release = rec.find(lambda x: x["design_rst_n"] == "1", done)
    assert release - done == 32, "design's reset lasts 16 clocks"
    assert s[done - 1]["on"] == "0" and s[done]["on"] == "1"
    driven = rec.find(lambda x: int(x["oe"], 2) != 0, done)
    assert driven > release, "the design drives no pin while in reset"
    last_sck = max(
        i for i in range(done) if s[i]["sck"] == "1" and s[i - 1]["sck"] == "0"
    )
    d = Diagram(
        s, [*range(last_sck - 5, done + 7), GAP, *range(release - 5, driven + 5)]
    )
    d.lane("clk", lambda x: x["clk"])
    d.lane("SCK = ui_in[6]", lambda x: x["sck"])
    d.lane("word being sent", lambda x: x["word"].split("#")[0], bus=True)
    d.space()
    d.lane("loader state (internal)", lambda x: x["state"], bus=True)
    d.lane("done (internal)", lambda x: x["done"], nodes={done: "A"})
    d.lane("outputs on (internal)", lambda x: x["on"])
    d.lane(
        "design's rst_n (internal)", lambda x: x["design_rst_n"], nodes={release: "B"}
    )
    d.lane("uio_oe", lambda x: hex_or_x(x["oe"]), bus=True)
    d.edges = ["A~>B 16 clocks"]
    d.write(
        "chip_start",
        "Start: the end word hands the pins to the design, which leaves reset 16 clocks later",
    )


@cocotb.test()
async def generate(dut):
    tb = ChipTB(dut)
    rec = Recorder(dut)
    dut.ena.value = 1
    dut.clk.value = 0
    dut.rst_n.value = 0
    dut.ui_in.value = tb.PADS | tb.CS_N
    for _ in range(3):  # power is on, the clock is not running yet
        await Timer(10, "ns")
        rec.take()
    first_edge = len(rec.samples)
    recording = cocotb.start_soon(rec.run())
    tb.start_clock()
    await tb.clocks(3)
    dut.rst_n.value = 1
    await tb.clocks(8)

    words = bitstream("uart_to_spi")
    head = words.index(0xFAB0FAB1)
    for n, word in enumerate(words):
        kind = ("address", "row 2", "row 1")[(n - head - 1) % 3]
        if n <= head:
            kind = "header" if n == head else "filler"
        elif n == len(words) - 1:
            kind = "end word"
        rec.word = f"{kind}#{n}"
        for i in range(31, -1, -1):
            data = tb.PADS | (tb.MOSI if word >> i & 1 else 0)
            for sck in (0, tb.SCK):
                dut.ui_in.value = data | sck
                await tb.clocks(2)
    rec.word = "none"
    dut.ui_in.value = tb.PADS | tb.CS_N
    await tb.clocks(100)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 0
    rst_low = len(rec.samples)
    await tb.clocks(12)
    recording.cancel()

    reset_diagram(rec.samples, first_edge, rst_low)
    load_diagram(rec, words)
    start_diagram(rec)
