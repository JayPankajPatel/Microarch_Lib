---
status: accepted
date: 2026-12-24
---

# 0046. A reset may cut a replay off at an edge

## Context and Problem Statement

ADR 0043 says of a reset during a replay: "Only the enables go off, the levels stay." An outside review found an exception. If the clock edge that
sees `rst_n` low is also the one at which the player goes to its next levels, both happen, and the new levels win for an instant. On the netlist a pin
that goes from high to low shows low before it lets go. With open drain, a pin that was released is pulled low. Is that a fault to fix in the layout?

## Considered Options

1. Leave the chip as it is, and correct the statement.
2. Stop the player with `rst_n` itself, so that its levels hold at that edge.
3. Turn the pins off one clock later, after the player has stopped.

## Decision Outcome

Chosen: **option 1**.

- **It is not the fault of ADR 0040.** There, a pin that the design held high went low only because of the reset. Here the pin was due to go low at this edge.
  A reset one clock later finds it low already, for a whole clock.
- **It is not only the player.** The PIOs and logic cells also run until the reset has passed two flip-flops. `uart_to_spi`, reset at a falling edge of its
  own `SCK`, shows the same on the netlist. A change to the player alone would not make a reset in the middle of traffic clean.
- **Option 2 is worse.** `rst_n` comes from outside at any time. Each of the eight level registers would sample it for itself, so some could hold and others move. That
  is why it passes two flip-flops first, and why no next-state logic uses it.
- **Option 3** makes the pulse a whole clock long instead of 2 ns, and lets a design drive for a clock after the reset, against ADR 0035.

The contract, also in the integration README and the submission guide:

> A reset aborts traffic. At the first clock edge that sees `rst_n` low, the chip starts to release its PIO pins. A change due at the same edge can
> still reach a pin briefly, also a pull-low on an open-drain line that was released. That last pulse has no guaranteed width. Before a reset, wait
> until a finite replay is over and other driven buses are idle, or make sure that the receiving device ignores the abort. If a partial edge matters
> in a looping or triggered replay, have another way to deselect or reset the receiver.

### Consequences

- Good: the signed-off layout stays.
- Bad: a reset during traffic can leave a very short pulse on a pin, also on a clock line. A device on the bus may count it or not.
- After a finite replay nothing moves: the test `recorded_then_replayed` checks that the levels stay through the reset.

### Confirmation

2026-12-24. An independent recheck ran 17 scenarios on RTL and repeated all 17 on the zero-delay post-layout netlist `d13f4076…`, observing pin 0 at a 20 ns clock period.
The results below are the netlist's. We ran the ones marked * as well, with the same result.

| Case | Reset at the edge | Other clocks |
|---|---|---|
| push-pull replay, high to low * | low instant | from 2 before to 3 after: none * |
| `uart_to_spi`, `SCK` falling * | low instant | the same: none * |
| open-drain replay, released to pulled * | enable 0, 1, 0: low instant | 1 before and 1 after: none * |
| looping replay, first falling edge * | low instant | |
| replay with a steady high pin * | none | |

One clock after the edge the pads are low already when the reset comes. RTL shows no pulse in any case, because both change at once there.

Arrival at the chip's edge from the clock, slow corner (1.08 V, 125 C), nominal wires, 0.3 ns input transition, 0.05 pF load, pin 0:

| Path | ns |
|---|---|
| replay, value falling | 1.97 to 2.01 |
| open-drain replay, enable rising | 2.18 to 2.27 |
| `uart_to_spi`, `SCK` falling | 3.16 to 3.25 |
| reset, enable falling | 3.88 to 4.06 |

At this corner and load, the separate arrival times suggest a gap of roughly 2 ns for push-pull replay and 0.8 ns for `SCK` before the output turns off. The actual pulse width is
unmeasured and has no guaranteed bound. The timing netlists report missing parasitics on some wires.

## More Information

Corrects the row "Reset during a replay" in ADR 0043.
