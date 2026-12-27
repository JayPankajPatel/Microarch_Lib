# Where each number comes from

For the claims in the [submission guide](../submission.md). Everything in the tables is simulation, proof or analysis of the layout; there is no silicon yet. The chip also ran on an FPGA card, see the end.

- **Library** is this repository. The chip tests below ran on commit `1b11b01` with the changes of the commit after it: the read test and stricter host tools. CAN at 1 Mbit/s ran on `7e82637`; the design and its tests are the same.
- **Build** is the Tiny Tapeout build of the submission repository, commit `949af75`, GitHub run 51715807276. That repository is private for now.
- **Layout** is the signed-off one: netlist SHA-256 `d13f4076…`, `eFPGA.gds` `febac62a…`. The Build made the same netlist, and the same GDS except for the dates inside.

## Protocols and speed

| Claim | Kind | Evidence | Repeat it |
|---|---|---|---|
| Logic cells of each design, 0 to 55 of 64 | placed | nextpnr's report, in the [build guide](../integration/fabulous_2_3/README.md#bridges-spi-and-i2c-on-the-fabric) | `bridges/run.sh` |
| Slow-corner limits, 52 to 82 MHz | timing analysis | [design_speed.txt](design_speed.txt) | `timing/fabric_sta.tcl`, `pad_sta.tcl` |
| All designs run at 50 MHz | timing analysis | the same. Exception: the reset of `spi_to_uart`, 20.43 of 20 ns, harmless | the same |
| CAN at 1 Mbit/s, clock 40 MHz | simulated, RTL only | [chip_tests.txt](chip_tests.txt), `can_1mbit`: 22 of 22 | `CAN_BITRATE`, `CAN_CLOCK_NS` |
| A complete CAN controller needs about 2,500 lookup tables | synthesized | [opencores_can.txt](opencores_can.txt): 2,508. It also receives, filters and buffers; ours only transmits | the command is in the file |
| `spi_fault`: 13.1 ns through the chip | timing analysis, without pads | [pin_delay.txt](pin_delay.txt) | `timing/pin_sta.tcl` |
| Flip-flops on this chip: 40 to 60 ns | simulated | `test_fault.clocked_copy_is_too_late` in [chip_tests.txt](chip_tests.txt) | `COCOTB_TEST_MODULES=test_fault` |
| A 50 MHz processor: at least 100 ns | **counted, not measured** | the count is in the [build guide](../integration/fabulous_2_3/README.md#changing-a-bit-while-it-passes) | |

## Verification

| Claim | Evidence | Repeat it |
|---|---|---|
| Whole chip, RTL: 150 of 150 | [chip_tests.txt](chip_tests.txt), `rtl`. One run, 50 tests, seeds 101 to 103 | `tt_top/cocotb/` |
| Whole chip, netlist after layout: 150 of 150 | the same, `gl`. Zero delay, unknown start values. The Build ran the 49 that existed then | `tt_top/cocotb/each_alone.sh` |
| 10 ns in the pads of the PIO pins: 50 of 50 | the same, `pads`. One seed | `PAD_NS` |
| Reading the memory at 6.25 MHz, with 70 ns for the chip's output, pads and wires | `test_memory.read_with_pads_and_a_host_of_its_own` in the same file | `COCOTB_TEST_MODULES=test_memory` |
| PIO in lockstep with its model: 9 of 9, on RTL and on the Yosys netlist | `run-regression` | `pixi run run-regression` |
| Proofs of loader, chip, recorder, replay, memory and UART | `run-formal`, 31 runs in 10 files, other blocks of the library included | `pixi run run-formal` |
| Planted bugs noticed: 37, 49, 26, 23, 21 and 20 | [planted_bugs.txt](planted_bugs.txt) | `scripts/check_mutants.py <proof>.sby <task>` |
| Swapping designs: 121 of 121 | [design_swaps.txt](design_swaps.txt). A plain load completes 75 | `blocks/pio/sw/safe_reload.py`, ADR 0041 |
| The fabric cannot invert a signal while its tables are off | proof, ADR 0041 | `tt_top/signoff/no_inversion.py` |

"Noticed" means the proof no longer passes. For some bugs it gives a counterexample, for the others the induction does not close. The file has both counts.

## Layout

| Claim | Evidence | Repeat it |
|---|---|---|
| Tiny Tapeout's precheck: 10 of 10 | Build, job `precheck` | `tt_top/harden.sh` |
| Routing, antenna and LVS: 0 errors. Setup and hold: 0 violations | Build, `metrics.json`. For timing it sees the fabric as a black box, so 5.77 ns of setup and 0.10 ns of hold in ADR 0032 are the loader's and the recorder's only | the same |
| Hold with the real tiles and a design loaded: 0 violations, at least 0.150 ns | [design_speed.txt](design_speed.txt), all eleven designs, fast corner | `timing/pad_sta.tcl` |
| Supply drop 10.7 mV, current at most 87% of the limit, power traced in the GDS | [power.txt](power.txt), ADR 0032 | `tt_top/signoff/` |

## Not shown by any of this

- Silicon, a real board, a real bus. That includes the read rate: no delay was measured.
- Simulation with gate delays; supply drop that changes with time.
- The run on the Kintex card (2026-12-25, 13 of 13 tests) shows the logic working on an FPGA. It says nothing about the chip's speed, missing resets or real wiring. The tests passed again on 2026-12-26, with the two processors for `cpu_fuzzer` beside the chip: [card_test.txt](card_test.txt).
- On 2026-12-26 `cpu_fuzzer` ran on the same card for 200 ms and logged the same 12 faults as in simulation: [cpu_fuzz_card.txt](cpu_fuzz_card.txt).
- The blind draw (#39): the [rules and results](../blind_draw/README.md). All five pass; the FlexRay design only transmits.
