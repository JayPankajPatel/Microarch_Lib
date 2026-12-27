# The chip fuzzes a processor

`bridges/cpu_fuzzer.v` gives two processors the same instructions, partly random, compares every answer and logs the first difference of each kind in the chip's memory. No computer takes part between the start and the read-out. The chip is the submitted one; this is a bitstream and a memory content.

The processor on trial is a single-cycle RISC-V core that the author wrote for a university class ([RISC](https://github.com/JayPankajPatel/RISC), commit `e58c1cd`). The reference is [SERV](https://github.com/olofk/serv).

```
 chip (eFPGA, 58 of 64 cells, both PIOs)          outside
 random instructions, comparison, log  --serial--  fuzz_target.v: shift registers and a clock step for each
                                                   processor. No fuzzing logic
```

## Result

In simulation: 250 rounds of 24 tests, 128 ms of the chip's time at 50 MHz, about 47,000 tests a second. 12 of the 24 kinds differ. Every finding was run again alone, without the chip, and compared with SERV and with a model in Python (`iss.py`).

| After | Instruction | What the processor does |
|---|---|---|
| 0.02 ms | `lui` | wrong value |
| 0.09 ms | `sra` | wrong value, and jumps |
| 0.25 to 0.30 ms | `slli`, `srli`, `srai` | wrong value; `slli` jumps too |
| 0.32 ms | `auipc` | wrong value |
| 0.37 ms | `jalr` | jumps relative to the instruction's address, not to the register |
| 0.48, 0.97 ms | `bgeu`, `bltu` | never branch |
| 0.56 ms | `sll` | wrong value, and jumps |
| 0.70 ms | `xori` | right value, but jumps |
| 75.9 ms | `addi x1, x2, 42` | multiplies: the decoder takes seven bits of the number for a multiply, 1 number in 128 |

- **On an FPGA:** the chip and both processors on a Kintex UltraScale+ card, 200 ms at 50 MHz on 2026-12-26: the same 12 findings, with the same instructions and numbers at the same tests ([output](../../../evidence/cpu_fuzz_card.txt)). The computer loaded the chip, started and stopped it, and read its memory.
- **No false alarms:** in simulation, SERV against itself, 6,000 tests, logs nothing.
- **After layout:** the netlist logs the same first 11 at the same times (3 rounds, two sets of start values for the processor's registers).
- **Timing:** 64 MHz in the slow corner, 50 needed.

## What it does not show

- The chip was emulated on the FPGA; it is not made yet. The processors were on the same FPGA, not a separate chip on a board.
- The runs without the chip, SERV against itself and the netlist were in simulation only.
- It is not faster than software that has the processor's source: a compiled simulation (Verilator) of both processors does 22,000 tests a second on one core of a Ryzen 9 9900X. The chip needs no source, only the processor's pins.
- We had read a part of the processor's decoder before and expected the `addi` fault. The fuzzer was not told.
- Only RV32I, only aligned addresses, no byte or half word loads and stores, no registers but x1 to x3.
- For each kind only the first difference is logged. `register` stands for eight instructions; here `sll` came first.
- Two flags in the processor are driven twice, which no tool builds. `get_risc.sh` removes the second drivers. The tests do not use the register they feed.

## Again

    bridges/run.sh <FABulous project> <build>          # the bitstreams
    cpu_fuzz/get_risc.sh <risc>                         # the processor on trial
    git clone https://github.com/olofk/serv             # f200eb2 was used
    pixi run -e chip make -C cpu_fuzz BUILD=<build> RISC=<risc> SERV=<serv> ROUNDS=8
    pixi run -e chip make -C cpu_fuzz BUILD=<build> RISC=<risc> SERV=<serv> CORE_A=serv_step

A simulation in which a processor answers with an unknown value stops the fuzzer without a word, so the test looks for that.
