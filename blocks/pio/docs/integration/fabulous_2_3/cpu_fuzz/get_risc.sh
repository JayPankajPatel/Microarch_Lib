#!/usr/bin/env bash
# The processor on trial: a single-cycle RISC-V core from a university class, not part of this library.
# Makes <out dir>/risc_netlist.v from it. usage: get_risc.sh <out dir>
set -euo pipefail
mkdir -p "$1" && cd "$1"
[ -d RISC ] || git clone -q https://github.com/JayPankajPatel/RISC
git -C RISC checkout -q e58c1cd
src=RISC/RISC.srcs/sources_1/new
mkdir -p src
for f in Single_Cycle_Core.v Core_Datapath.v Control_Unit.sv Main_Decoder.sv ALU_decoder.sv Extend.sv PC.sv PC_Plus_4.sv \
  PC_Target.sv PC_Mux.v Register_File.sv ALU_Mux.sv ALU.sv Result_Mux.sv N_bit_Adder.sv N_bit_logical.sv N_bit_compare.sv \
  One_Bit_Adder.sv; do cp "$src/$f" src/; done
# Its ALU drives Overflow and Underflow twice, which no tool builds. They only feed x15, which the tests do not use.
sed -i '/^  assign Overflow = /,/^  assign Underflow = /d' src/ALU.sv
# Its registers have no reset. Real ones start with something, so the simulation gets random values.
yosys -q -p "read_verilog -sv src/*.v src/*.sv; synth -flatten -top Single_Cycle_Core; opt_clean -purge; \
  setundef -init -random ${SEED:-1}; rename Single_Cycle_Core risc_netlist; write_verilog -noattr risc_netlist.v"
