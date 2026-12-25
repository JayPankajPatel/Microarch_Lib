# Architecture Decision Records

Index of design decisions for Microarch_Lib. Each record captures the
context, the alternatives considered, what was chosen and why, and how the
decision was verified — so a decision can be understood later without
asking whoever wrote it.

To add a new one: copy `template.md` (base format is [MADR](https://adr.github.io/madr/), plus an `Affected Files` field this repo adds — see the comment at the top of the template for details). Background on why this system exists: `docs/design-specs/2026-07-25-adr-system-design.md`.

| # | Title | Status |
|---|-------|--------|
| [0001](0001-elaboration-check-mechanism.md) | Elaboration-time parameter checks use the bare `$error` form, not an `initial`+`assert` macro | Accepted |
| [0002](0002-taps-lut-correctness-methodology.md) | `TAPS_LUT` correctness is established by algebraic primitivity checking, not by trusting the source table | Accepted |
| [0003](0003-pixi-toolchain.md) | Use pixi for a reproducible, cross-platform verification toolchain | Accepted |
| [0004](0004-precommit-lint-scope-svh-headers.md) | Pre-commit lint hook globs only `blocks/*/rtl/*.sv`; `.svh` headers are covered transitively, not directly | Accepted |
| [0005](0005-taps-lut-sparse-vs-dense-ppa.md) | `TAPS_LUT` uses the sparse (low Hamming-weight) replacement masks, confirmed by real LibreLane+sky130 PPA numbers | Accepted |
| [0006](0006-galois-lfsr-tap-mirroring.md) | `galois_lfsr.sv`'s distributed-tap recurrence reads `TAPS_LUT` mirrored (`TAPS_LUT[WIDTH][WIDTH-1-i]`, not `[i]`) | Accepted |
| [0007](0007-gaisler-two-process-fsm-style.md) | FSM-shaped RTL uses the Gaisler two-process style (`r`/`rin` struct, single `always_comb` + single `always_ff`) | Accepted |
| [0008](0008-taps-lut-yosys-frontend-encoding.md) | `TAPS_LUT` is encoded as a constant function, not a `localparam` array, so it parses under Yosys's native frontend | Accepted |
| [0009](0009-formal-checker-inline-not-bind.md) | The `galois_lfsr` `no_lockup` formal property is an inline `` `ifdef FORMAL `` assertion, not a `bind`-ed checker module | Accepted; superseded in part by 0024 |
| [0010](0010-formal-sby-invocation-robustness.md) | `.sby` files use repo-root-relative `[files]` paths and a dedicated `pixi run formal` task that redirects all run output to `/build/` | Accepted |
| [0011](0011-ma-macro-naming-elabor-vs-sva.md) | Verification macros are named `MA_<KIND>_ELABOR`/`MA_<KIND>_SVA`, not left unprefixed or named after their OpenTitan ancestor | Accepted; superseded in part by 0025 |
| [0012](0012-stochastic-multiplier-join-semantics.md) | `stochastic_multiplier` joins two independent valid/ready producers with `valid` never gated on `ready` | Accepted |
| [0013](0013-encoder-burst-length-and-counter-clear.md) | Fixes issue #2's burst-length mismatch; `counter` gets an explicit synchronous `clr` instead of relying on wraparound coincidence | Accepted |
| [0014](0014-stochastic-adder-mux-scaling-and-select-independence.md) | `stochastic_adder` computes `(A+B)/2` via MUX with its own internal, independently-parameterized select LFSR | Accepted |
| [0015](0015-encoder-init-seed-parameter-for-decorrelation.md) | `binary_stochastic_converter` exposes `INIT_SEED`, required to be distinct across instances sharing a consumer | Accepted |
| [0016](0016-encoder-accept-must-not-depend-on-downstream-ready.md) | Encoder's burst accept depends only on its own state and `valid_binary_in`, never on `ready_stochastic_out` -- fixes a mutual-startup deadlock when composing two encoders into one join | Accepted |
| [0017](0017-decoder-window-close-via-boundary-pulse.md) | `stochastic_to_binary` closes its window on an explicit `boundary_in` pulse from the producer, not a locally-counted length match | Accepted |
| [0018](0018-adder-integration-select-lfsr-decorrelation.md) | Adder integration test's select LFSR must be decorrelated from both operand encoders, not just the encoders from each other -- confirms ADR 0016/0017 generalize beyond the multiplier | Accepted |
| [0019](0019-minimum-width-for-seed-decorrelation.md) | Closes issue #3: no seed pair works below WIDTH=7 (hard structural threshold, not a seed-choice problem) -- WIDTH=4 integration tests are structural-verification-only | Accepted |
| [0020](0020-synchronous-reset-variants-for-fabric-targets.md) | Parallel `_sync`-suffixed RTL variants (sync-reset only) added alongside async-reset originals, for fabric FF BELs that have no async reset input | Accepted |
| [0021](0021-encoder-off-by-one-and-decoder-slot-race-fixes.md) | Fixes three independent-audit-found defects: encoder off-by-one (`<` vs `<=`), a decoder output-slot race (speculative ready decided before valid was externally visible), and encoder width-unsafe sizing (`1 << n` overflow at WIDTH>=32) | Accepted |
| [0022](0022-adder-select-bias-default-and-lint-hook-repair.md) | Adder's default `SELECT_LFSR_WIDTH` changed from 4 to 5 (was collision-prone with typical encoder defaults) and its inherent select bias documented; pre-commit lint hook repointed at the Bender-derived `pixi run lint` task with `GENUNNAMED`/`DECLFILENAME` noise suppressed so it's actually usable as a pass/fail gate | Accepted |
| [0023](0023-struct-channel-macros-instead-of-sv-interfaces.md) | Struct ports built from a valid/ready channel typedef macro, with type parameters, replace SV interfaces -- AXI-Stream is the one-channel case; AXI4/ACE are compositions | Proposed |
| [0024](0024-formal-frontend-read-slang.md) | Formal flow reads RTL through Yosys's built-in slang frontend (`read_slang -D FORMAL`) so ADR 0023's `parameter type` ports are provable; `select -assert-min 1 t:$check` guards against a hollow PASS | Accepted |
| [0025](0025-assertions-outside-rtl-sva-header-and-bind.md) | Verification assertions live outside design RTL: an always-defined `ma_sva.svh`, reusable checkers in `common/`, attached per block with `bind` files | Accepted |
| [0026](0026-python-precommit-hooks-ruff-ty.md) | Python-only pre-commit hooks (ruff check/format, ty) run from the pixi lockfile; RTL lint stays out of the hook | Accepted |
| [0030](0030-pio-custom-compact-isa.md) | PIO primitive uses a custom 12-bit ISA (8 ops, side-set/delay, open-drain map bit with hardware clock stretching) grown from `pio_seq_prim`, not RP2040 encoding or a full clone -- sized to ~232 BEL config bits | Accepted |
| [0031](0031-pio-core-contract-and-frontend-subset.md) | `pio_core` contract: one SM, program/div/map as config ports sliced from `ConfigBits`, EXTERNAL pad pins, nibble-beat RX; RTL restricted to a subset Verilator, native Yosys, slang and Icarus all accept | Accepted |
| [0032](0032-tiny-tapeout-top-around-the-pio-fabric.md) | Tiny Tapeout top: SPI loader on three borrowed inputs, outputs off until the bitstream is complete, fabric powered from wide straps beside it through Metal3 bars | Accepted; superseded in part by 0035, 0039, 0040 |
| [0033](0033-chip-resets-the-design-after-loading.md) | The chip holds pad 0 low until 16 clocks after the bitstream is loaded, because the fabric's flip-flops have no start value | Accepted |
| [0034](0034-chip-tests-in-cocotb-on-icarus.md) | Chip-level tests run in cocotb on Icarus (keeps X values) with reusable bench parts and the published cocotbext UART/SPI/I2C packages, from a separate pixi environment `chip` | Accepted |
| [0035](0035-all-chip-resets-synchronous.md) | Everything on the chip resets on the clock, the output pins included (replaces the asynchronous assert of 0032) | Accepted |
| [0036](0036-prove-the-loader-against-fabulous.md) | The bitstream loader is proven against FABulous's own configuration logic, and the chip with a fabric that may output anything | Accepted |
| [0037](0037-can-transmitter-from-pios-and-logic-cells.md) | The demo the PIO cannot do alone is a CAN transmitter: PIOs do bit timing and memory reads, logic cells do CRC, stuffing and arbitration | Accepted |
| [0038](0038-third-protocol-from-logic-cells.md) | UART, SPI and I2C at once: the UART is built from logic cells, because more PIOs would cost the cells CAN needs | Accepted |
| [0039](0039-traffic-recorder-in-the-empty-strip.md) | A traffic recorder with 512 bytes of memory fills the strip above the fabric, instead of a processor or analog parts | Accepted |
| [0040](0040-enable-alone-turns-a-pin-off.md) | Reset turns a PIO pin off by its enable alone; gating the value too let a high pin pulse low | Accepted |
| [0041](0041-reload-order-that-cannot-oscillate.md) | Designs are swapped in an order in which no half-loaded table is visible and nothing inverts while the routing is mixed, so no loop can oscillate | Accepted |
| [0042](0042-demo-board-clock-50-mhz.md) | The demo board clocks the chip at 50 MHz, exactly half of a 100 MHz system clock | Accepted |
| [0043](0043-one-memory-three-uses.md) | The recorder's memory can also replay pins or belong to the loaded design: times in the recorder's 8-bit code, a stream with a settable address, chosen by the bitstream's last word | Accepted |
| [0044](0044-can-from-the-chips-memory.md) | CAN sends one of eight frames from the chip's memory, asked for by a UART character: the frame's number is its address; designs are also timed through their pads | Accepted |
| [0045](0045-hardware-flow-control-for-can-requests.md) | The UART that asks for CAN frames drives `RTS_n`, because a falling "request waits" pad does not mean that the PIO can hear the next character | Accepted |
| [0046](0046-a-reset-cuts-a-replay-off.md) | A reset at an edge of a replay can show the next level briefly, and not only the player does that; the chip stays as it is, and a reset is defined as an abort | Accepted |
| [0047](0047-every-design-resets-both-pios.md) | A PIO that a design does not use can drive its pins after a power-up, so the build gives every PIO the design's reset; the chip stays as it is | Accepted |
