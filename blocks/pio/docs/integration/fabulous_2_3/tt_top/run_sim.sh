#!/usr/bin/env bash
# Run the bridge checks through the Tiny Tapeout pins, on RTL. Inside the Nix shell.
# usage: run_sim.sh <build dir of bridges/run.sh>, with PDK_ROOT set (the memory's model)
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
cd "$1"
rtl="$here"/../../../../rtl
sram=$PDK_ROOT/ihp-sg13cmos5l/libs.ref/sg13cmos5l_sram/verilog
fab=$(find fabric -name '*.v' -not -name eFPGA_top.v)
iverilog -g2012 -DTT_TOP -DFUNCTIONAL -s bridge_tb -o tb_tt.vvp $fab "$here"/spi_cfg.sv \
  "$here"/tt_um_jaypankajpatel_pio_fabric.v "$rtl"/{pin_watch,recorder,replay,mem_stream}.sv \
  "$here"/recorder_ram.v "$sram"/RM_IHPSG13_1P_{core_behavioral_bm_bist,256x8_c3_bm_bist}.v "$here"/as_efpga_top.v "$here"/../bridges/bridge_tb.v 2> >(grep -v sorry >&2)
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
