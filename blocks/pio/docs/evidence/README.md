# Where each number comes from

For the claims in the [submission guide](../submission.md). Everything is simulation, proof or analysis of the layout; there is no silicon yet.

- **Library** is this repository. The chip tests below ran on commit `7e82637`; later commits change documents and host scripts only (`draw.py`, `check_mutants.py`, and `snapshot.py`, `chip_load.py` and `bus_trace.py`, which now refuse values out of range and give the same output for all others).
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
| Whole chip, RTL: 147 of 147 | [chip_tests.txt](chip_tests.txt), `rtl`. One run, 49 tests, seeds 101 to 103 | `tt_top/cocotb/` |
| Whole chip, netlist after layout: 147 of 147 | the same, `gl`. Zero delay, unknown start values. Also 49 of 49 in the Build | `tt_top/cocotb/each_alone.sh` |
| 10 ns in the pads: 49 of 49 | the same, `pads`. One seed | `PAD_NS` |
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
| Routing, antenna and LVS: 0 errors. Setup and hold: 0 violations | Build, `metrics.json`. It sees the fabric as a black box; ADR 0032 has the timing with the real tiles | the same |
| Supply drop 10.7 mV, current at most 87% of the limit, power traced in the GDS | [power.txt](power.txt), ADR 0032 | `tt_top/signoff/` |

## Not shown by any of this

- Silicon, a real board, a real bus.
- Simulation with gate delays; supply drop that changes with time.
- The fabric on the Kintex card: built, never run.
- The blind draw (#39): the [rules](../blind_draw/README.md) are fixed, there are no results yet.
