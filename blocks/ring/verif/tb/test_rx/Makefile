SIM ?= verilator
TOPLEVEL_LANG = verilog
COCOTB_TOPLEVEL = rx
COCOTB_TEST_MODULES = test_rx
VERILOG_SOURCES = $(abspath ../../../rtl/final_project_pkg.sv) $(abspath ../../../rtl/rx.sv)
COMPILE_ARGS += --Wno-fatal
include $(shell cocotb-config --makefiles)/Makefile.sim
