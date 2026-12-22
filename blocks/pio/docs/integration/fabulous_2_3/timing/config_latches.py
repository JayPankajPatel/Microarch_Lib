"""Map a hardened FABulous tile's config latches to frame and bit.

Net names are not reliable after flattening and buffering, so follow each latch's
D and GATE back through buffers to FrameData[bit] and FrameStrobe[frame].
"""

import re
import sys


def config_latches(netlist: str) -> dict[int, str]:
    """Return {frame * 32 + bit: latch instance}; exit if any latch is unresolved."""
    buffer_input: dict[str, str] = {}  # output net -> input net
    latches: list[tuple[str, str, str]] = []
    for kind, name, body in re.findall(
        r"sg13cmos5l_(\w+)\s+(\S+)\s*\(([^;]*)\);", netlist
    ):
        pins = dict(re.findall(r"\.(\w+)\(\s*([^)]*?)\s*\)", body))
        if re.match(r"(dly)?buf_|dlygate", kind):
            buffer_input[pins["X"]] = pins["A"]
        elif kind.startswith("dl"):
            latches.append((name, pins["D"], pins["GATE"]))

    def port_index(net: str, port: str) -> int:
        while net in buffer_input:
            net = buffer_input[net]
        m = re.fullmatch(rf"{port}\[(\d+)\]", net)
        if not m:
            sys.exit(f"config latch not traced to {port}: {net}")
        return int(m[1])

    found = {
        port_index(gate, "FrameStrobe") * 32 + port_index(d, "FrameData"): name
        for name, d, gate in latches
    }
    if len(found) != len(latches):
        sys.exit(f"{len(latches)} latches map to {len(found)} config bits")
    return found
