# Simulator semantics

The simulator exists to answer one question: *what would the controller do?*
Every generator is checked against it, so its behaviour is a specification, not
an implementation detail. This file records each instruction's timing and the
divergences between IEC 61131-3 and the Rockwell targets, because an
undocumented divergence is a generator that is wrong in a way nothing detects.

A scan is a fixed `dt_ns`. The simulator never reads the clock, so a run is
deterministic and a test can walk a 5 s timer to its preset in five 1 s steps.

## Instruction reference

| Instruction | Inputs | Outputs | Semantics |
|---|---|---|---|
| `TON` | `IN`, `PT` | `Q`, `ET` | `ET` accumulates while `IN`; `Q` when `ET >= PT`; `IN` false clears both |
| `TOF` | `IN`, `PT` | `Q`, `ET` | `Q` true while `IN`; after `IN` drops, `Q` holds for `PT` |
| `TP` | `IN`, `PT` | `Q`, `ET` | one `PT`-long pulse per rising edge; a held input is one pulse |
| `RTO` | `IN`, `R`, `PT` | `Q`, `ET` | retentive on-delay: `R` clears, `IN` accumulates, a false `IN` holds the count |
| `CTU` | `CU`, `R`, `PV` | `Q`, `CV` | `CU` rising edges increment `CV`; `R` clears; `Q` when `CV >= PV` |
| `CTD` | `CD`, `LD`, `PV` | `Q`, `CV` | `LD` loads `PV`; `CD` rising edges decrement; `Q` when `CV <= 0` |
| `CTUD` | `CU`, `CD`, `R`, `LD`, `PV` | `QU`, `QD`, `CV` | both directions; `R` clears; `LD` loads; `QU` at `PV`, `QD` at 0 |
| `R_TRIG` | `CLK` | `Q` | one scan of `Q` per rising edge |
| `F_TRIG` | `CLK` | `Q` | one scan of `Q` per falling edge |
| `SR` | `S1`, `R` | `Q1` | set dominant: `Q1 = S1 OR (NOT R AND Q1)` |
| `RS` | `S`, `R1` | `Q1` | reset dominant: `Q1 = NOT R1 AND (S OR Q1)` |
| `PID` | `PV`, `SP`, `KC`, `TI`, `TD`, `UPDATE`, `REVERSE` | `OUT` | positional integer loop; gains in hundredths, `UPDATE` in 0.01 s |

## Decided behaviours

These are choices the standards leave open. Each is pinned here so a generator
and the simulator cannot drift apart.

**First-scan edge detection.** An edge block has no previous value on its first
scan, so it establishes one. `R_TRIG` fires if `CLK` is already true; `F_TRIG`
fires if `CLK` is already false. Each block therefore fires when its input is
already in the state it detects.

**Counter range.** `CV` saturates at the IEC `INT` bounds, `-32768..32767`. The
count stops rather than overflowing, and `Q`/`QU`/`QD` keep their meaning past
`PV`. Rockwell's `CTU.ACC` and CODESYS' `CTU.CV` do the same, so this is not a
divergence — it is the shared behaviour, recorded because it is not obvious.

**`CTUD` evaluation order.** `R` is checked before `LD`, so a reset wins when
both are asserted in the same scan. Both `CU` and `CD` edges are sampled before
that check, so an edge that arrives while `R` or `LD` is asserted is remembered
and does not fire again when the override drops; simultaneous `CU` and `CD`
edges cancel. The ladder generator samples both `ONS` pulses every scan for the
same reason.

**Timer reset.** `TON` clears `ET` to 0 when `IN` goes false, rather than holding
the elapsed time. This is IEC 61131-3; some vendor timers hold it. `RTO` is
that vendor form: it holds `ET` while `IN` is false, and only `R` clears it
and `Q`.

**Time to integer.** `TO_INT` of a `TIME` is whole milliseconds, truncating
toward zero. The MicroLogix target scales a timer's 10 ms `.ACC` ticks by 10
to match. `TO_INT(SQRT(x))` truncates the square root.

## Divergences from the Rockwell targets

**Retained tags.** The simulator seeds every tag at power-up, `RETAIN` or not.
The MicroLogix target seeds scalar tags on the first scan except `RETAIN`
tags, whose controller value is what survives the power cycle. A retained tag
therefore starts at its last controller value, not its declared initial, on
the ladder.

**PID computation.** The simulator runs a positional PID with hundredth gains
and a 0–16383 output clamp; the SLC `PID` instruction evaluates its own
velocity algorithm over a 23-word integer control block. Both use the same
scaled range, gain units and loop-update units, but the exact trajectory can
differ; a value comparison against Emulate would need the control block's
internal sums, which the target does not expose.

**SQR of a negative.** The simulator faults `E-RUN-002` (`math domain error`)
when `SQRT` sees a negative value. The SLC `SQR` instruction computes the
root of the absolute value and rounds it; the MicroLogix target refuses a
literal negative but cannot fault a runtime one. A negative source is a
recorded divergence.

When another divergence is found, it goes here with the model, firmware
revision and the observed behaviour, and the simulator keeps the IEC behaviour
unless the divergence is one the generators must reproduce.
