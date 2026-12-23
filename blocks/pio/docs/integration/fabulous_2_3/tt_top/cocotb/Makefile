# Chip-level tests through the Tiny Tapeout pins, in cocotb. Icarus, not Verilator: it
# keeps unknown values, so a register without a reset shows up as X instead of 0.
# usage: pixi run make -C <here> BUILD=<build dir of bridges/run.sh>
GIT_TOP := $(shell git rev-parse --show-toplevel)
TT_TOP  := $(realpath $(CURDIR)/..)
ifndef BUILD
$(error set BUILD to the build dir of bridges/run.sh)
endif
export BUILD := $(abspath $(BUILD))
SIM           ?= icarus
TOPLEVEL_LANG := verilog
COCOTB_TOPLEVEL     := tt_tb
COCOTB_TEST_MODULES ?= test_chip
# For the post-layout netlists: CHIP_SOURCES="<cell models> <chip and tile netlists>",
# COMPILE_ARGS=-gno-specify (see ../run_gates.sh).
CHIP_SOURCES ?= $(TT_TOP)/spi_cfg.sv $(TT_TOP)/tt_um_pio_fabric.v \
  $(shell find -L $(BUILD)/fabric -name '*.v' -not -name eFPGA_top.v)
VERILOG_SOURCES := $(GIT_TOP)/common/verif/tt_tb.v $(CHIP_SOURCES)
override COMPILE_ARGS += -g2012 -DTT_CHIP=tt_um_pio_fabric
export PYTHONPATH := $(GIT_TOP)/common/verif:$(PYTHONPATH)
include $(shell cocotb-config --makefiles)/Makefile.sim
