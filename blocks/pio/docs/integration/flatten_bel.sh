#!/usr/bin/env bash
# Flatten pio_pkg/core/bel into one FABulous BEL file (no includes).
set -euo pipefail
R=$1/blocks/pio/rtl; OUT=$2
{ echo '// Scratch flattened BEL for PIO_SEQ3 (generated from Microarch_Lib blocks/pio/rtl; do not edit).'
  echo '`define MA_ASSERT_ELABOR(__name, __cond)'
  cat $R/pio_pkg.sv
  grep -v '^`include "ma_assert.svh"' $R/pio_core.sv
  grep -v '^`include "ma_assert.svh"' $R/pio_bel.sv; } > $OUT
