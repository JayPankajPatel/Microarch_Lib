#!/usr/bin/env bash
# Run the bridge checks through the Tiny Tapeout pins, on RTL. Inside the Nix shell.
# usage: run_sim.sh <build dir of bridges/run.sh>
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
cd "$1"
fab=$(find fabric -name '*.v' -not -name eFPGA_top.v)
iverilog -g2012 -DTT_TOP -s bridge_tb -o tb_tt.vvp $fab "$here"/spi_cfg.sv \
  "$here"/tt_um_jaypankajpatel_pio_fabric.v "$here"/as_efpga_top.v "$here"/../bridges/bridge_tb.v 2> >(grep -v sorry >&2)
{
vvp tb_tt.vvp +mode=0 +n=100 +bitstream_hex=uart_to_spi.hex
vvp tb_tt.vvp +mode=1 +n=100 +bitstream_hex=spi_to_uart.hex
vvp tb_tt.vvp +mode=2 +stretch=300 +bitstream_hex=uart_to_i2c.hex
vvp tb_tt.vvp +mode=3 +stretch=300 +bitstream_hex=i2c_to_uart.hex
vvp tb_tt.vvp +mode=3 +addr=51 +n=4 +bitstream_hex=i2c_to_uart.hex
vvp tb_tt.vvp +mode=4 +stretch=300 +bitstream_hex=i2c_to_spi.hex
vvp tb_tt.vvp +mode=4 +addr=51 +n=4 +bitstream_hex=i2c_to_spi.hex
# The chip must reset the design by itself: nothing drives the reset pad.
vvp tb_tt.vvp +mode=0 +n=100 +autoreset +bitstream_hex=uart_to_spi.hex
vvp tb_tt.vvp +mode=3 +stretch=300 +autoreset +bitstream_hex=i2c_to_uart.hex
} | tee sim_tt.log
[ "$(grep -c ': PASS$' sim_tt.log)" = 9 ] || { echo "FAILED" >&2; exit 1; }
