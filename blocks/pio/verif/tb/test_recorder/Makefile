GIT_TOP := $(shell git rev-parse --show-toplevel)
SIM           ?= verilator
TOPLEVEL_LANG ?= verilog
COCOTB_TOPLEVEL     := recorder_tb
COCOTB_TEST_MODULES := test_recorder
VERILOG_SOURCES := $(CURDIR)/recorder_tb.v $(CURDIR)/recorder_ram.v $(GIT_TOP)/blocks/pio/rtl/pin_watch.sv $(GIT_TOP)/blocks/pio/rtl/recorder.sv
ifeq ($(SIM),verilator)
EXTRA_ARGS += --timing -Wno-fatal
else
COMPILE_ARGS += -g2012
endif
export PYTHONPATH := $(GIT_TOP)/blocks/pio/sw:$(GIT_TOP)/common/verif:$(PYTHONPATH)
include $(shell cocotb-config --makefiles)/Makefile.sim
