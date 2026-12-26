# Chip-level tests through the Tiny Tapeout pins, in cocotb. Icarus, not Verilator: it
# keeps unknown values, so a register without a reset shows up as X instead of 0.
# usage: pixi run -e chip make -C <here> BUILD=<build dir of bridges/run.sh>, with PDK_ROOT set
GIT_TOP := $(shell git rev-parse --show-toplevel)
TT_TOP  := $(realpath $(dir $(lastword $(MAKEFILE_LIST)))/..)
ifndef BUILD
$(error set BUILD to the build dir of bridges/run.sh)
endif
export BUILD := $(abspath $(BUILD))
SIM           ?= icarus
TOPLEVEL_LANG := verilog
COCOTB_TOPLEVEL     := $(or $(TOP_OVERRIDE),tt_tb)
COCOTB_TEST_MODULES ?= test_chip
# For the post-layout netlists: CHIP_SOURCES="<cell models> <chip and tile netlists>",
# COMPILE_ARGS=-gno-specify, GATES=yes.
SRAM_VERILOG ?= $(PDK_ROOT)/ihp-sg13cmos5l/libs.ref/sg13cmos5l_sram/verilog
SRAM := $(SRAM_VERILOG)/RM_IHPSG13_1P_core_behavioral_bm_bist.v $(SRAM_VERILOG)/RM_IHPSG13_1P_256x8_c3_bm_bist.v
CHIP_SOURCES ?= $(TT_TOP)/spi_cfg.sv $(TT_TOP)/tt_um_jaypankajpatel_pio_fabric.v \
  $(addprefix $(GIT_TOP)/blocks/pio/rtl/,pin_watch.sv recorder.sv replay.sv mem_stream.sv) $(TT_TOP)/recorder_ram.v $(SRAM) \
  $(shell find -L $(BUILD)/fabric -name '*.v' -not -name eFPGA_top.v)
VERILOG_SOURCES := $(GIT_TOP)/common/verif/tt_tb.v $(CHIP_SOURCES) $(MORE_SOURCES)
override COMPILE_ARGS += -g2012 -DFUNCTIONAL -DTT_CHIP=tt_um_jaypankajpatel_pio_fabric
export PYTHONPATH := $(GIT_TOP)/common/verif:$(GIT_TOP)/blocks/pio/sw:$(PYTHONPATH)
include $(shell cocotb-config --makefiles)/Makefile.sim
