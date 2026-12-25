#!/usr/bin/env python3
"""Check that a formal proof notices bugs: break the design on purpose, one bug at a time.

usage: check_mutants.py <proof.sby> [task]

A proof with tasks needs one named: together, the last to finish would decide the verdict.

``<proof>.mutants`` next to the .sby lists the bugs, one per block, separated by blank lines:

    # what the bug is
    path/to/file.sv
    - text to replace (must occur exactly once)
    + replacement

A proof that still passes with a bug in the design is too weak, and this exits non-zero. The
unchanged design must pass first. Works on copies in build/mutants/; the sources are not touched.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1]


class Mutant(NamedTuple):
    what: str
    file: str
    old: str
    new: str


def read_mutants(path: Path) -> list[Mutant]:
    out = []
    for block in path.read_text().strip().split("\n\n"):
        what, file, old, new = block.split("\n")
        assert what[:2] == "# " and old[:2] == "- " and new[:2] == "+ ", block
        out.append(Mutant(what[2:], file, old[2:], new[2:]))
    return out


def run(sby: Path, task: list[str], name: str, mutant: Mutant | None) -> str:
    """Run the proof in its own directory; return sby's verdict."""
    work = ROOT / "build/mutants" / sby.stem / name
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    text = sby.read_text()
    head, files = text.split("[files]\n")
    lines = []
    for line in files.split("\n"):
        src = line.split()[-1] if line.strip() else ""
        if mutant and src == mutant.file:
            code = (ROOT / src).read_text()
            assert code.count(mutant.old) == 1, f"{mutant.what}: text not found once"
            broken = work / Path(src).name
            broken.write_text(code.replace(mutant.old, mutant.new))
            line = str(broken)
        lines.append(line)
    if mutant:
        assert any(str(work) in line for line in lines), f"{mutant.file} not in [files]"
    copy = work / sby.name
    copy.write_text(head + "[files]\n" + "\n".join(lines))
    cmd = ["sby", "-f", "--prefix", str(work / "run"), str(copy), *task]
    done = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, check=False)
    verdict = [line for line in done.stdout.split("\n") if "DONE (" in line]
    return verdict[-1].split("DONE (")[1].split(",")[0] if verdict else "NO RESULT"


def main() -> int:
    sby = Path(sys.argv[1]).resolve()
    task = sys.argv[2:3]
    if not task and "[tasks]" in sby.read_text():
        raise SystemExit(f"{sby.name} has several tasks, name one: prove, rules, ...")
    mutants = read_mutants(sby.with_suffix(".mutants"))
    clean = run(sby, task, "clean", None)
    print(f"{clean:9s} unchanged design")
    with ThreadPoolExecutor(8) as pool:
        verdicts = list(
            pool.map(lambda im: run(sby, task, f"m{im[0]}", im[1]), enumerate(mutants))
        )
    for mutant, verdict in zip(mutants, verdicts, strict=True):
        print(f"{verdict:9s} {mutant.what}")
    # FAIL: a counterexample from reset. UNKNOWN: the induction broke, so no proof. An ERROR
    # does not count: the mutant did not even compile.
    missed = [
        m
        for m, v in zip(mutants, verdicts, strict=True)
        if v not in ("FAIL", "UNKNOWN")
    ]
    print(f"{len(mutants) - len(missed)} of {len(mutants)} bugs noticed")
    return int(clean != "PASS" or bool(missed))


if __name__ == "__main__":
    sys.exit(main())
