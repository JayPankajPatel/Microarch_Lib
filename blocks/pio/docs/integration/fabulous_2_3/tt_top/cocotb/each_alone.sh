#!/usr/bin/env bash
# Run every chip test alone, in a simulation of its own, with several random seeds. Together, one
# test's design leaves the fabric's registers known for the next (which hides a missing reset), and a design loaded over
# another can form an oscillating loop (ADR 0041).
# usage: PDK_ROOT=... pixi run -e chip each_alone.sh <build dir of bridges/run.sh> [seed ...]
#        for netlists also set GATES=yes, CHIP_SOURCES and COMPILE_ARGS, see Makefile
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
BUILD=$(cd "$1" && pwd)
shift
[ $# -gt 0 ] || set -- 1 2 3
out=$(mktemp -d)
export here BUILD out
one() {
  local dir=$out/$1.$2.$3
  make -C "$here" BUILD="$BUILD" COCOTB_TEST_MODULES="$1" COCOTB_TEST_FILTER="$2\$\$" COCOTB_RANDOM_SEED="$3" \
    SIM_BUILD="$dir" COCOTB_RESULTS_FILE="$dir.xml" >"$dir.log" 2>&1 || true
  rm -rf "$dir"
  if grep -q "TESTS=1 PASS=1 " "$dir.log"; then echo "PASS $1.$2 seed $3"; else echo "FAIL $1.$2 seed $3: $dir.log"; fi
}
export -f one
for file in "$here"/test_*.py; do
  for test in $(grep -A1 '^@cocotb.test' "$file" | grep -oE 'def [a-z0-9_]+' | cut -d' ' -f2); do
    for seed in "$@"; do echo "$(basename "$file" .py) $test $seed"; done
  done
done | xargs -P "$(($(nproc) / 2))" -L1 bash -c 'one "$@"' _ | tee "$out/summary"
echo "$(grep -c ^PASS "$out/summary") of $(wc -l <"$out/summary") pass"
! grep -q ^FAIL "$out/summary"
