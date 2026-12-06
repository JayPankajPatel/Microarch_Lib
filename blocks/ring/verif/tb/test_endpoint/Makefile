SIM ?= verilator
TOPLEVEL_LANG = verilog
COCOTB_TOPLEVEL = ring_endpoint
COCOTB_TEST_MODULES = test_endpoint
VERILOG_SOURCES = $(abspath ../../../rtl/final_project_pkg.sv) $(abspath ../../../rtl/ring_endpoint.sv)
COMPILE_ARGS += --Wno-fatal -GDEVICE_ID=1
include $(shell cocotb-config --makefiles)/Makefile.sim
