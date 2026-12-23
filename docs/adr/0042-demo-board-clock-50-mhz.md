---
status: accepted
date: 2026-12-23
---

# 0042. The demo board clocks the chip at 50 MHz

## Context and Problem Statement

The RP2350 on Tiny Tapeout's demo board makes the project clock. Baud rates and bus timings in
the bitstreams are counted in clocks, so the frequency must be one the board makes exactly. The
slowest of our designs closes timing at 55 MHz in the slow corner.

## Considered Options

1. 60 MHz: what Tiny Tapeout measured (120 MHz system clock, divided by 2).
2. 50 MHz: 100 MHz system clock, divided by 2.
3. 40 MHz: 80 MHz system clock, divided by 2.

## Decision Outcome

Chosen: option 2, all bitstreams stay as they are.

- Tiny Tapeout's MicroPython `clock_project_PWM(50_000_000)` finds the 100 MHz itself: it searches
  system clocks for an even divider. 100 MHz is exact from the 12 MHz crystal (x100, /4, /3), and
  dividing by 2 gives a 50% duty cycle without a fractional divider.
- 60 MHz is above the slow-corner limit of six of the seven designs.
- 40 MHz has more margin, but UART and I2C timings would need new divisors and new timing runs. It
  is the fallback, and what CAN at 1 Mbit/s uses.

### Consequences

- Good: 1.8 ns of slack in the slow corner for the slowest design, `i2c_to_spi`.
- Bad: not measured on a board. The crystal's error (+92 ppm on the board they measured) adds.

| At 50 MHz | Rate | Error |
|---|---|---|
| UART, `three_protocols` | 115,740 baud | +0.47% of 115,200 |
| CAN | 500 kbit/s | 0 |
| SPI, bridges | 6.25 MHz | - |
| Bitstream load, `SCK` | at most 12.5 MHz | - |

### Confirmation

2026-12-23: their `_get_best_rp2040_freq` (main branch), run on a PC, returns 100, 80 and 120 MHz for 50, 40
and 60 MHz. Pad delay in simulation: see "Clock and pads" in `fabulous_2_3/README.md`.

## Affected Files

- `blocks/pio/docs/integration/fabulous_2_3/README.md`, `common/verif/tt_tb.v`
