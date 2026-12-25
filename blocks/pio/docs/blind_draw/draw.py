#!/usr/bin/env python3
"""Draw the protocols of the blind trial (issue #39). The rules are in README.md beside this file.

usage: draw.py                       print the pool
       draw.py --randomness <hex>    draw with the value of drand's round ROUND
       draw.py --fetch               get that value from api.drand.sh, then draw
       draw.py --check <decoders>    compare the pool with a libsigrokdecode `decoders` folder
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import urllib.request
from pathlib import Path

CHAIN = "52db9ba70e0cc0f6eaf7803dd07447a1f5477735fd3f661792ba94600c84e971"  # drand "quicknet"
GENESIS, PERIOD = 1692803367, 3
DRAW_AT = 1798286400  # 2026-12-26 12:00:00 UTC
ROUND = (DRAW_AT - GENESIS) // PERIOD + 1
DRAWS = 5

# sigrok's name of every eligible decoder, by its first tag. At most one is drawn per tag.
POOL = {
    "Analog/digital": ["caliper"],
    "Audio": ["ac97", "i2s", "spdif", "tdm_audio"],
    "Automotive": ["flexray", "sae_j1850_vpw"],
    "Debug/trace": ["aud", "avr_pdi", "cjtag", "swim"],
    "Display": ["cec", "rgb_led_ws281x"],
    "Embedded/industrial": [
        "dali", "dsi", "lfast", "microwire", "onewire_link", "pjdl", "qi", "sdq", "wiegand", "xy2-100",
    ],
    "IC": ["am230x", "em4100", "em4305", "rc_encode", "sda2506", "t55xx", "tlc5620"],
    "IR": ["ir_nec", "ir_rc5", "ir_rc6", "ir_sirc"],
    "Memory": ["sdcard_sd", "sle44xx"],
    "Networking": ["mdio"],
    "PC": ["lpc", "usb_power_delivery"],
    "Retro computing": ["maple_bus"],
}  # fmt: skip

# Every other decoder that reads pins, and the number of the rule that leaves it out.
LEFT_OUT = {
    1: ["counter", "graycode", "guess_bitrate", "jitter", "miller", "morse", "numbers_and_state", "ook",
        "parallel", "pwm", "signature", "timing", "seven_segment", "stepper_motor"],
    2: ["can", "i2c", "spi", "uart", "st7735"],
    3: ["usb_signalling", "jtag", "swd", "ps2"],
    4: ["ieee488", "mcs48", "z80"],
    5: ["dcf77"],
    6: ["ir_irmp"],
}  # fmt: skip


def draw(randomness: str, count: int = DRAWS) -> list[str]:
    """Order the pool by SHA-256 of "<randomness>:<name>" and take the first of each tag."""
    bytes.fromhex(randomness)
    tag = {name: t for t, names in POOL.items() for name in names}
    order = sorted(
        tag, key=lambda n: hashlib.sha256(f"{randomness.lower()}:{n}".encode()).digest()
    )
    drawn: dict[str, str] = {}
    for name in order:
        drawn.setdefault(tag[name], name)
    return list(drawn.values())[:count]


def pin_decoders(folder: Path) -> dict[str, str]:
    """Return the first tag of every decoder in the folder that reads pins."""
    found = {}
    for source in sorted(folder.glob("*/pd.py")):
        for node in ast.walk(ast.parse(source.read_text(errors="replace"))):
            if isinstance(node, ast.ClassDef) and node.name == "Decoder":
                values = {
                    s.targets[0].id: ast.literal_eval(s.value)
                    for s in node.body
                    if isinstance(s, ast.Assign)
                    and isinstance(s.targets[0], ast.Name)
                    and s.targets[0].id in ("inputs", "tags")
                }
                if values.get("inputs") == ["logic"]:
                    found[source.parent.name] = values["tags"][0]
    return found


def check(folder: Path) -> None:
    """Fail unless pool and left-out list together are exactly sigrok's pin decoders, tags included."""
    found = pin_decoders(folder)
    pool = {name: tag for tag, names in POOL.items() for name in names}
    left = [name for names in LEFT_OUT.values() for name in names]
    if (
        set(pool) & set(left)
        or set(pool) | set(left) != set(found)
        or len(left) != len(set(left))
    ):
        raise SystemExit(
            f"lists differ from sigrok: {sorted((set(pool) | set(left)) ^ set(found))}"
        )
    if wrong := [n for n, tag in pool.items() if found[n] != tag]:
        raise SystemExit(f"wrong tag: {wrong}")
    print(
        f"{len(found)} decoders read pins: {len(pool)} in the pool, {len(left)} left out"
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Draw the protocols of the blind trial."
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--randomness")
    group.add_argument("--fetch", action="store_true")
    group.add_argument("--check", type=Path)
    args = parser.parse_args()
    if args.check:
        check(args.check)
        return
    randomness = args.randomness
    if args.fetch:
        url = f"https://api.drand.sh/{CHAIN}/public/{ROUND}"
        with urllib.request.urlopen(url, timeout=20) as reply:
            randomness = json.load(reply)["randomness"]
        print(f"round {ROUND}: {randomness}")
    if randomness:
        print("\n".join(f"{i}. {name}" for i, name in enumerate(draw(randomness), 1)))
        return
    print(f"round {ROUND}, {DRAWS} draws from {sum(map(len, POOL.values()))} protocols")
    for tag, names in POOL.items():
        print(f"{tag}: {', '.join(names)}")


if __name__ == "__main__":
    main()
