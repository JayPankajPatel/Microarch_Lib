"""Draw the fabric: (a) the chip to scale, (b) inside the tiles, (c) spi_to_can placed on it.

Sizes are the hardened layout's (tt_top, ADR 0039). The outlines of the loader and of the
recorder's logic are approximate: their cells are spread over the strip. (c) shows the cells
spi_to_can's bitstream configures (seed 13); a new placement needs new CONSTANT and UNUSED sets.

usage: pixi run python gen_fabric_figure.py <output directory>
"""

import sys
from pathlib import Path

import matplotlib as mpl

mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import (
    FancyArrowPatch,
    Rectangle,
)

LOGIC, IO, ORANGE, DARK, FREE = "#dcdbd5", "#9c9c96", "#f0703a", "#4a4a46", "#ffffff"
GREEN = "#a9cf9a"
plt.rcParams.update(
    {"font.family": "DejaVu Sans", "font.size": 7, "hatch.linewidth": 0.7}
)

# Physical positions, um. The fabric is mirrored on the chip, so row 2 is on top.
CHIP_W, CHIP_H = 1724.16, 710.64
FX, FY, FABRIC_W, FABRIC_H = 76.8, 22.68, 1539.84, 549.36
TILE_H = 245.28
ROW_Y = {2: FY + FABRIC_H - 29.4 - TILE_H, 1: FY + FABRIC_H - 274.68 - TILE_H}
COL_X = [FX + x for x in (1.44, 56.64, 347.04, 637.44, 927.84, 1218.24)]
COL_W = [55.2, 290.4, 290.4, 290.4, 290.4, 320.16]

RAM_X, RAM_Y, RAM_W, RAM_H = (1104.48, 1401.6), 623.7, 236.8, 74.1

CONSTANT = {(1, 2, "H"), (3, 1, "G"), (3, 2, "E")}
UNUSED = {(1, 2, c) for c in "ABDEG"} | {(3, 1, "B")}


def box(ax, x, y, w, h, color, *, hatch="", lw=0.8, z=2, edge="#222222"):
    ax.add_patch(
        Rectangle((x, y), w, h, fc=color, ec=edge, lw=lw, hatch=hatch, zorder=z)
    )


def text(ax, x, y, s, *, bg="", **kw):
    if bg:
        kw["bbox"] = {"fc": bg, "ec": "none", "pad": 1.0}
    ax.text(x, y, s, **{"ha": "center", "va": "center", "zorder": 6, **kw})


def arrow(ax, a, b, *, style="-|>", color="#222222", lw=1.0, rad=0.0):
    ax.add_patch(
        FancyArrowPatch(
            a, b, arrowstyle=style, mutation_scale=7, color=color, lw=lw, zorder=5,
            shrinkA=0, shrinkB=0, connectionstyle=f"arc3,rad={rad}",
        )
    )  # fmt: skip


def cells(ax, x, y, w, h, color_of):
    """The eight logic cells of a tile, A to D above E to H."""
    cw, ch = w / 4, h / 2
    for i, name in enumerate("ABCDEFGH"):
        color, hatch = color_of(name)
        box(ax, x + (i % 4) * cw + 0.1 * cw, y + (1 - i // 4) * ch + 0.12 * ch,
            0.8 * cw, 0.76 * ch, color, hatch=hatch, lw=0.5, z=3)  # fmt: skip


def panel_chip(ax):
    ax.set_title("(a) the chip, to scale (1724 × 711 µm)", fontsize=8.5, pad=13)
    box(ax, 0, 0, CHIP_W, CHIP_H, FREE, lw=1.4, z=0)
    box(ax, FX, FY, FABRIC_W, FABRIC_H, "#f1f0ec", lw=0.8, z=1)
    for row, y in ROW_Y.items():
        box(ax, COL_X[0], y, COL_W[0], TILE_H, IO)
        text(
            ax,
            COL_X[0] + 28,
            y + TILE_H / 2,
            "2 pads",
            rotation=90,
            color="white",
            weight="bold",
        )
        for x, w in zip(COL_X[1:5], COL_W[1:5], strict=True):
            box(ax, x, y, w, TILE_H, LOGIC)
            cells(ax, x + 25, y + 85, w - 50, 130, lambda _: (FREE, ""))
            text(ax, x + w / 2, y + 45, "8 logic cells")
        x, w = COL_X[5], COL_W[5]
        box(ax, x, y, w, TILE_H, LOGIC)
        box(ax, x + 22, y + 82, w - 44, 140, ORANGE, hatch="///", z=3)
        text(
            ax, x + w / 2, y + 152, f"PIO {row}", bg="white", weight="bold", fontsize=9
        )
        box(ax, x + 22, y + 18, w - 44, 48, IO, z=3)
        text(ax, x + w / 2, y + 42, "2 pads", color="white", weight="bold")
    box(ax, 6, 300, 62, 385, "#8fb4dc", hatch="...", lw=0.8)
    text(ax, 37, 492, "bitstream loader", rotation=90, bg="#ffffff", fontsize=6.5)
    box(ax, 640, 596, 440, 102, GREEN, hatch="...", lw=0.8)
    text(ax, 860, 647, "recorder: watches the PIO pins", bg="#ffffff", fontsize=6.5)
    for x in RAM_X:
        box(ax, x, RAM_Y, RAM_W, RAM_H, GREEN)
        text(ax, x + RAM_W / 2, RAM_Y + RAM_H / 2, "256 × 8 memory", fontsize=6.5)
    text(
        ax,
        FX + FABRIC_W / 2,
        FY + 14,
        "fabric: 1540 × 549 µm, 64 logic cells",
        fontsize=6.5,
    )
    for i in range(12):
        box(ax, 29.8 + i * 14, CHIP_H - 9, 7, 18, "#222222", lw=0)
    text(ax, 215, CHIP_H + 27, "chip pins (all on this edge)", ha="left", fontsize=6.5)
    ax.set_xlim(-12, CHIP_W + 12)
    ax.set_ylim(-12, CHIP_H + 42)


def panel_tiles(ax):
    ax.set_title("(b) inside the two kinds of tile (not to scale)", fontsize=8.5)
    for y, h in ((5.3, 4.4), (0.2, 4.6)):
        box(ax, 0, y, 10, h, FREE, lw=1.4, z=0)
        box(ax, 0.3, y + 0.75, 2.6, h - 1.05, LOGIC)
        text(ax, 1.6, y + 0.75 + (h - 1.05) / 2, "switch\nmatrix\n+ config.\nlatches")
    text(ax, 5, 5.65, "logic tile (8 in the fabric)", weight="bold")
    for i in range(3):
        y = 8.65 - i * 1.02
        if i == 1:
            text(ax, 6.6, y + 0.36, "⋮   8 cells, A to H   ⋮", fontsize=7)
            continue
        box(ax, 4.4, y, 2.4, 0.72, FREE)
        text(ax, 5.6, y + 0.36, "4-input LUT", fontsize=6.5)
        box(ax, 7.6, y, 1.9, 0.72, FREE)
        text(ax, 8.55, y + 0.36, "flip-flop\n(optional)", fontsize=5.8)
        arrow(ax, (2.9, y + 0.5), (4.4, y + 0.5))
        text(ax, 3.65, y + 0.67, "4", fontsize=6)
        arrow(ax, (6.8, y + 0.36), (7.6, y + 0.36))
        ax.plot(
            [8.55, 8.55, 3.6], [y, y - 0.16, y - 0.16], color="#222222", lw=1, zorder=4
        )
        arrow(ax, (3.6, y - 0.16), (2.9, y - 0.16))
    text(ax, 5, 0.55, "PIO tile (2 in the fabric, on the edge)", weight="bold")
    box(ax, 4.6, 2.35, 3.3, 2.15, ORANGE, hatch="///")
    text(ax, 6.25, 3.42, "PIO engine\n16 instructions\nof 12 bits", bg="white")
    box(ax, 4.6, 1.2, 3.3, 0.7, IO)
    text(ax, 6.25, 1.55, "2 general pads", color="white", weight="bold")
    arrow(ax, (2.9, 3.9), (4.6, 3.9))
    text(ax, 3.75, 4.12, "15 in", fontsize=6)
    arrow(ax, (4.6, 2.9), (2.9, 2.9))
    text(ax, 3.75, 3.12, "8 out", fontsize=6)
    arrow(ax, (2.9, 1.55), (4.6, 1.55), style="<|-|>")
    arrow(ax, (7.9, 3.42), (9.5, 3.42), style="<|-|>")
    text(ax, 8.95, 3.85, "4 pins", fontsize=6.5)
    arrow(ax, (7.9, 1.55), (9.5, 1.55), style="<|-|>")
    text(ax, 8.95, 1.85, "pads", fontsize=6.5)
    ax.set_xlim(-0.1, 10.1)
    ax.set_ylim(0, 9.9)


def panel_can(ax):
    ax.set_title("(c) the CAN design on it (one bitstream)", fontsize=8.5)

    def color_of(col, row):
        def color(name):
            if (col, row, name) in UNUSED:
                return FREE, ""
            return (IO, "xxx") if (col, row, name) in CONSTANT else (DARK, "")

        return color

    rows = {2: 6.0, 1: 2.5}
    for row, y in rows.items():
        box(ax, 0, y, 0.55, 3.1, IO)
        for col in range(1, 5):
            x = 0.7 + (col - 1) * 1.55
            box(ax, x, y, 1.45, 3.1, LOGIC)
            cells(ax, x + 0.08, y + 0.75, 1.29, 1.6, color_of(col, row))
        box(ax, 6.95, y, 1.75, 3.1, LOGIC)
        box(ax, 7.08, y + 0.5, 1.49, 2.45, ORANGE, hatch="///", z=3)
        job = "reads SPI\nmemory" if row == 2 else "CAN bit\ntiming"
        text(ax, 7.82, y + 1.9, f"PIO {row}\n{job}", bg="white", fontsize=6.3)
        box(ax, 7.08, y + 0.1, 1.49, 0.3, IO, z=3)
    for y, label in ((6.85, "SPI\nmemory"), (3.35, "CAN\nbus")):
        box(ax, 9.75, y, 1.35, 2.1, FREE)
        text(ax, 10.42, y + 1.05, label)
    arrow(ax, (9.75, 7.9), (8.57, 7.9), lw=1.6)
    arrow(ax, (8.57, 4.4), (9.75, 4.4), lw=1.6, style="<|-|>")
    for y, label_y, label, style in (
        (8.52, 8.86, "frame bits", "-|>"),
        (5.02, 5.36, "bits to send", "<|-"),
        (3.14, 2.8, "bus level", "-|>"),
    ):
        arrow(ax, (7.08, y), (5.45, y), color=ORANGE, lw=1.8, style=style)
        text(ax, 6.07, label_y, label, bg="white", fontsize=5.5)
    for x, w, color, hatch, label in (
        (0.0, 0.5, DARK, "", "55 cells: CRC, bit stuffing, arbitration, ACK"),
        (0.0, 0.5, IO, "xxx", "3 cells: constant 0 or 1"),
        (6.2, 0.5, FREE, "", "6 cells: free"),
    ):
        y = 1.35 if color == DARK else 0.55
        box(ax, x, y, w, 0.42, color, hatch=hatch, lw=0.5)
        text(ax, x + 0.7, y + 0.2, label, ha="left", fontsize=6.6)
    ax.set_xlim(-0.1, 11.2)
    ax.set_ylim(0.2, 9.5)


def main() -> None:
    out = Path(sys.argv[1])
    fig = plt.figure(figsize=(7.4, 6.6))
    top = fig.add_axes((0.02, 0.51, 0.96, 0.44))
    left = fig.add_axes((0.02, 0.01, 0.41, 0.42))
    right = fig.add_axes((0.46, 0.01, 0.53, 0.42))
    top.set_aspect("equal")
    for ax, draw in ((top, panel_chip), (left, panel_tiles), (right, panel_can)):
        ax.axis("off")
        draw(ax)
    for suffix in ("pdf", "svg", "png"):
        fig.savefig(out / f"fabric.{suffix}", facecolor="white", dpi=220)


if __name__ == "__main__":
    main()
