COCOTB_TOPLEVEL     ?= pio_core
COCOTB_TEST_MODULES ?= test_pio_core

# The ISA's assembler/golden model (sw) and bus models (verif/model) are
# shared with the pytest ISA gate (ADR 0030).
GIT_TOP := $(shell git rev-parse --show-toplevel)
export PYTHONPATH := $(GIT_TOP)/blocks/pio/sw:$(GIT_TOP)/blocks/pio/verif/model:$(PYTHONPATH)

include ../common.mk
include $(shell git rev-parse --show-toplevel)/common/verif/cocotb.mk
