# Same lockstep tests as test_pio_core, run on the gate-level netlist that
# Yosys's *native* frontend (read_verilog -sv, the riskier one for packages,
# structs and functions) synthesizes from pio_core. Outputs are compared
# every cycle; there is no `r` struct to read pc/x/y from.
GIT_TOP := $(shell git rev-parse --show-toplevel)
RTL     := $(GIT_TOP)/blocks/pio/rtl
NETLIST := $(CURDIR)/netlist/pio_core_netlist.v

SIM           ?= verilator
TOPLEVEL_LANG ?= verilog
COCOTB_TOPLEVEL     := pio_core
COCOTB_TEST_MODULES := test_pio_core
VERILOG_SOURCES     := $(NETLIST)
COMPILE_ARGS += -Wno-fatal
EXTRA_ARGS   += --trace

export PYTHONPATH := $(GIT_TOP)/blocks/pio/verif/tb/test_pio_core:$(GIT_TOP)/blocks/pio/sw:$(GIT_TOP)/blocks/pio/verif/model:$(GIT_TOP)/common/verif:$(PYTHONPATH)

include $(shell cocotb-config --makefiles)/Makefile.sim

$(NETLIST): $(RTL)/pio_pkg.sv $(RTL)/pio_core.sv
	mkdir -p $(dir $@)
	yosys -q -p "read_verilog -sv -DSYNTHESIS -I$(GIT_TOP)/common/rtl $^; \
	  synth -flatten -top pio_core; opt_clean -purge; write_verilog -noattr $@"

clean::
	rm -rf netlist
