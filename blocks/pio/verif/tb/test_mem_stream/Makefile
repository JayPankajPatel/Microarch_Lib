GIT_TOP := $(shell git rev-parse --show-toplevel)
SIM           ?= verilator
TOPLEVEL_LANG ?= verilog
COCOTB_TOPLEVEL     := mem_stream_tb
COCOTB_TEST_MODULES := test_mem_stream
VERILOG_SOURCES := $(CURDIR)/mem_stream_tb.v $(GIT_TOP)/blocks/pio/rtl/mem_stream.sv
ifeq ($(SIM),verilator)
EXTRA_ARGS += --timing -Wno-fatal
else
COMPILE_ARGS += -g2012
endif
export PYTHONPATH := $(GIT_TOP)/blocks/pio/sw:$(GIT_TOP)/common/verif:$(PYTHONPATH)
include $(shell cocotb-config --makefiles)/Makefile.sim
