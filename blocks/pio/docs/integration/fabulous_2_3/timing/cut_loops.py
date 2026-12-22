"""Remove the routing's structural loops for one bitstream, so OpenSTA can time it.

FPGA routing is full of structural loops. OpenSTA either cuts them at arbitrary
arcs (losing real paths) or, with dynamic loop breaking, reports 0 ns for gates
past a cut. Instead, disconnect cell inputs that close a loop and that this
bitstream makes irrelevant. Every tile instance gets its own copy of its module.

Usage: cut_loops.py <report_disabled_edges output> <out-dir> <eFPGA.nl.v> <tile.nl.v> ...
"""

import re
import sys
from pathlib import Path

report, out_dir, top_file, *tile_files = sys.argv[1:]
CELL = re.compile(r"(sg13cmos5l_\w+)(\s+)(\S+)(\s*\()([^;]*)(\);)")
PIN = re.compile(r"\.(\w+)\(\s*([^()]*?)\s*\)")
OUTPUTS = {"X", "Y"}

# (cell, input pin) -> value to tie it to: the pin's own constant if it has one.
# "constant positive_unate" only narrows an active arc, and "loop" marks OpenSTA's own
# arbitrary cut, so neither makes a pin inactive.
inactive: dict[tuple[str, str], str] = {}
for line in Path(report).read_text().splitlines():
    f = line.split()
    if len(f) > 3 and f[3] == "constant" and "/" not in f[1] and "unate" not in line:
        inactive[f[0], f[1]] = dict(re.findall(r"(\w+)=([01])", line)).get(f[1], "0")

modules = {}
for tile_file in tile_files:
    text = Path(tile_file).read_text()
    ports = {}
    for msb, name in re.findall(
        r"^\s*(?:input|output)\s+(?:\[(\d+):0\])?\s*(\w+);", text, re.MULTILINE
    ):
        ports[name] = int(msb) + 1 if msb else 1
    modules[Path(tile_file).name.split(".")[0]] = (text, ports)

parent: dict[str, str] = {}


def find(net: str) -> str:
    while parent.get(net, net) != net:
        parent[net] = parent.get(parent[net], parent[net])
        net = parent[net]
    return net


top = Path(top_file).read_text()
instances = []
for module, name, body in re.findall(
    r"^\s*(\w+)\s+(Tile_\w+)\s*\((.*?)\);", top, re.DOTALL | re.MULTILINE
):
    if module not in modules:
        sys.exit(f"no netlist given for {module}")
    instances.append((module, name))
    for port, expr in re.findall(r"\.(\w+)\(\s*(\{[^}]*\}|[^()]*?)\s*\)", body):
        nets = [n.strip() for n in expr.strip("{}").split(",") if n.strip()]
        width = modules[module][1][port]
        if width > 1 and len(nets) == 1:  # a whole bus
            nets = [f"{nets[0]}[{i}]" for i in reversed(range(width))]
        if len(nets) not in (0, width):
            sys.exit(f"{name}.{port}: {len(nets)} nets for {width} bits")
        for i, net in enumerate(reversed(nets)):
            local = f"{port}[{i}]" if width > 1 else port
            parent[find(f"{name}/{local}")] = find(f"top/{net}")

for module, name in instances:
    for lhs, rhs in re.findall(
        r"^\s*assign\s+(\S+)\s*=\s*([^;]+?)\s*;", modules[module][0], re.MULTILINE
    ):
        if "'" not in rhs:
            parent[find(f"{name}/{lhs}")] = find(f"{name}/{rhs}")

active: dict[str, list[str]] = {}
dead = []  # (from net, to net, cell, pin)
for module, name in instances:
    for _, _, inst, _, body, _ in CELL.findall(modules[module][0]):
        pins = dict(PIN.findall(body))
        outs = [n for p, n in pins.items() if p in OUTPUTS and n]
        for pin, net in pins.items():
            if not outs or pin in OUTPUTS or not net or "'" in net:
                continue
            src, dst = find(f"{name}/{net}"), find(f"{name}/{outs[0]}")
            if (f"{name}/{inst}", pin) in inactive:
                dead.append((src, dst, f"{name}/{inst}", pin))
            else:
                active.setdefault(src, []).append(dst)

order: dict[str, int] = {}
state: dict[str, int] = {}
# Depth-first order of all nets along active arcs: sources before sinks.
follow = {net: list(nxt) for net, nxt in active.items()}
for src, dst, _, _ in dead:
    follow.setdefault(src, [])
    follow.setdefault(dst, [])
for start in list(follow):
    if start in state:
        continue
    state[start] = 1
    stack = [(start, iter(follow[start]))]
    while stack:
        node, successors = stack[-1]
        for nxt in successors:
            if state.get(nxt) == 1:
                sys.exit(f"the configured design has a combinational loop at {nxt}")
            if nxt not in state:
                state[nxt] = 1
                stack.append((nxt, iter(follow.get(nxt, []))))
                break
        else:
            state[node] = 2
            order[node] = -len(order)
            stack.pop()

# Any inactive arc that runs against the order could close a loop.
cut = {
    (cell, pin): inactive[cell, pin]
    for src, dst, cell, pin in dead
    if order[src] >= order[dst]
}

out = Path(out_dir)
out.mkdir(parents=True, exist_ok=True)
for module, name in instances:

    def rewrite(m: re.Match, name: str = name) -> str:
        def tie(p: re.Match) -> str:
            value = cut.get((f"{name}/{m[3]}", p[1]))
            return p[0] if value is None else f".{p[1]}(1'b{value})"

        return m[1] + m[2] + m[3] + m[4] + PIN.sub(tie, m[5]) + m[6]

    text = CELL.sub(rewrite, modules[module][0])
    text = re.sub(rf"\bmodule {module}\b", f"module {module}__{name}", text, count=1)
    (out / f"{name}.v").write_text(text)
    top = re.sub(rf"\b{module}(\s+){name}\b", rf"{module}__{name}\1{name}", top)
(out / "eFPGA.v").write_text(top)
print(
    f"{sum(map(len, active.values()))} active arcs, {len(dead)} inactive arcs, {len(cut)} inputs disconnected"
)
