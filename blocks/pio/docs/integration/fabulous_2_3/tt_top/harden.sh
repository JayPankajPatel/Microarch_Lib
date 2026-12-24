#!/usr/bin/env bash
# Lay out the chip with Tiny Tapeout's own build, in a project folder made from
# ttihp-verilog-template (a git repository with a commit) with tt-support-tools in tt/.
# info.yaml must list tt_um_jaypankajpatel_pio_fabric.v, spi_cfg.sv, pin_watch.sv, recorder.sv, replay.sv,
# mem_stream.sv, recorder_ram.v and 8x4 tiles.
# Needs Docker, tt/requirements.txt and the LibreLane that tt-gds-action pins (3.1.0).
# usage: harden.sh <FABulous project> <PDK libs.ref/sg13cmos5l_sram> <project folder>
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
cp "$here"/{tt_um_jaypankajpatel_pio_fabric.v,spi_cfg.sv,recorder_ram.v,pdn_cfg.tcl,config.json} "$3/src/"
cp "$here"/../../../../rtl/{pin_watch,recorder,replay,mem_stream}.sv "$3/src/"
python3 "$here/prepare_macros.py" "$1/Fabric/macro/final_views" "$2" "$3/macros"
cd "$3"
python tt/tt_tool.py --create-user-config --pdk ihp-sg13cmos5l
python tt/tt_tool.py --harden --pdk ihp-sg13cmos5l
python tt/tt_tool.py --create-tt-submission --pdk ihp-sg13cmos5l
