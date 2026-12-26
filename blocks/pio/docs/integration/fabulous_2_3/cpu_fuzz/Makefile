# usage: pixi run -e chip make -C <here> BUILD=<build dir of bridges/run.sh> RISC=<out dir of get_risc.sh> SERV=<github.com/olofk/serv>
#        CORE_A=serv_step for the good core against itself
here := $(CURDIR)
CORE_A ?= risc_step
export CORE_A
COCOTB_TEST_MODULES := fuzz_run
export PYTHONPATH := $(here):$(here)/../tt_top/cocotb:$(PYTHONPATH)
TOP_OVERRIDE := fuzz_tb
MORE_SOURCES := $(here)/fuzz_tb.v $(here)/fuzz_target.v $(RISC)/risc_netlist.v $(wildcard $(SERV)/rtl/*.v)
COMPILE_ARGS += -DFUZZ_CORE_A=$(CORE_A) -DFUZZ_BY_HAND
include ../tt_top/cocotb/Makefile
