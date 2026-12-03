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

**Integer division.** `/` on integers truncates toward zero. The SLC `DIV`
instruction rounds its destination instead, so the MicroLogix target copies
the math register's unrounded quotient (`S:14`) over the result; a hand-written
`DIV` rung would round.

**Masked equality.** `MEQ(source, mask, compare)` is the 16-bit comparison
`(source & mask) == (compare & mask)`; the mask selects the bits that take part
and the other bits are ignored on both sides.

**Masked move.** `MVM(source, mask, destination)` is
`(source & mask) | (destination & ~mask)`: mask bits set to 1 take the source
bit, bits set to 0 keep the destination bit. The third argument is the value
whose unmasked bits survive; assigning the result back updates that tag.

**Byte swap.** `SWP` exchanges the high and low 8-bit halves of one 16-bit
word; `SWP(0x1234)` is `0x3412`.

**Strings.** `ACI` finds the first digit in the string, takes a `+` or `-`
immediately before it, and reads digits and commas until anything else; commas
are discarded and a string with no digit leaves the destination unchanged. A
value outside the INT range saturates, while the SLC processor sets its overflow
bit and stores 32,767. `AIC` writes the decimal text of the integer. `ACN`
concatenates and truncates to 82 characters. `AEX` extracts `number` characters
from 1-based `index`; an index past the end leaves the destination unchanged,
and a run past the end takes the tail. `ASC` searches for `source` in `search`
from 1-based `index` and writes the 1-based position, or 0 when there is no
match; an invalid index leaves the result unchanged. `ASR(a, b)` is exact
equality including case and length. String assignment copies the value, the
same as the MicroLogix `ACN` copy.

**Arrays.** An array tag's image is a list seeded element by element: a declared
initial tuple gives each element its value, and elements after a short tuple
take the element type's zero. A `BOOL` array holds booleans and an integer array
holds words. `values[0]` reads or writes one element. A trace snapshot flattens
an array to `values[0]`, `values[1]`, … so each element is a column. A literal
index is checked against the declared length when the program is translated. A
dynamic integer-array index is checked by the simulator at run time and an
out-of-range element faults `E-RUN-002`; the controller's indirect address has
no such check, so a generated program can address past the array if the index
tag does. A `BOOL` array uses literal bit indices only.

**File instructions.** `COP` and `CPW` snapshot the source slice before writing
the destination, so a hand-built overlapping copy cannot observe a half-written
range; the frontend refuses overlap for a program it compiles. `FLL` writes its
scalar value into the first `length` elements, and `SWP` swaps the two bytes of
each of the first `length` words in place. All three touch only that prefix.

**Stack instructions.** `FFL`/`FFU` and `LFL`/`LFU` act on a false-to-true rung
transition: the simulator treats an instruction as enabled on a scan when it did
not execute in the previous scan. A full stack inhibits loads and an empty stack
inhibits unloads. A FIFO unload takes element 0, shifts the remaining elements
down, zeroes the last, and decrements the position; a LIFO unload decrements the
position and reads that element, leaving the data in place. The controller's
`R6` status bits are not modeled; the position and the full/empty behavior are.

**Sequencer instructions.** Each `SQO`/`SQC`/`SQL` has its own control state.
Element 0 is the startup position; on a rising edge the position advances from
1 through `length` and wraps. `SQO` writes the current step through the mask
into the destination, preserving the destination's unmasked bits. `SQL` writes
its source into the current step. `SQC` compares the masked step with the masked
source and writes the result into the found tag. The remaining `R6` status bits
are not modeled.

**Bit shifts.** `BSL`/`BSR` act on the false-to-true rung transition. `BSL`
moves each bit toward index 0 and enters the input at index 0, discarding the
old last bit; `BSR` moves toward the highest index and enters at `length - 1`,
discarding the old first bit. Only the first `length` bits take part. The `R6`
status bits are not modeled.

**Program control.** `TND` ends the current scan's remaining program execution
and updates the outputs; the next step starts again from the first program.
`SUS` de-energizes every wired output and leaves the runtime suspended; `step`
returns without scanning until `reset` clears the suspended state.

**Interrupt control.** `UIE` sets and `UID` clears bits in an interrupt-enable
mask; `UIF` flushes pending interrupts; `STS(milliseconds)` writes the STI
setpoint, with 0 disabling it. No interrupt source, function-file configuration
or service routine is modeled, so nothing is ever pending and `UIF` does
nothing. The mask and setpoint are exposed as
`ScanRuntime.interrupts_enabled`/`ScanRuntime.sti_setpoint` for inspection and
are reset by `reset`; neither has an effect on the program image.

**Jumps.** `JMP` transfers execution to the matching top-level `LBL` in the
same routine. A jump inside an `if` or `for` leaves that branch or loop and
continues at the label. Backward jumps are refused when the program is
translated, so a scan cannot loop.

**Communications service.** `SVC` increments `ScanRuntime.comms_service_calls`
each time it executes. No communication channel, queue or message is modeled, so
the count is the instruction's whole observable effect; `reset` clears it.

**I/O refresh.** `REF` writes the current output image to the hardware outputs
and latches the hardware inputs into the image, in the middle of the scan. A
program therefore sees an input driven after the scan began, and an output
becomes visible before the scan ends.

**Immediate I/O.** `IIM(mask)` copies the selected input bits from the hardware
image into the program image; `IOM(mask)` copies the selected output bits to
the hardware outputs. A mask bit selects the channel with that bit number, and
the embedded `I:0.0`/`O:0.0` word is the only slot this DSL addresses.

**MCR zones.** A top-level `MCR(enable)`/`MCR()` pair is a zone. When the enable
is false, the simulator skips the top-level statements between the pair and
de-energizes every `OUTPUT` tag those statements assign. Timer and counter state
inside the zone holds across the disabled scans. An MCR zone cannot nest or sit
inside a branch or loop.

**Subroutines.** A routine marked `subroutine=True` is not executed in the main
scan. `JSR("name")` runs its body as a call; `return` returns from the
subroutine, and the caller continues. A recursive call graph is refused before
the program is translated.

**Scaling rounding.** `SCL` and `SCP` round the scaled result to the nearest
integer. The 1100 manual says "rounded" without pinning a tie, so this
simulator rounds a half away from zero: `SCL(1, 5000, 0)` is 1 and
`SCL(-1, 5000, 0)` is -1. An exactly-half result is the one place a run could
differ from the controller.

**Scaling overflow.** A scaling result outside the destination type's range
saturates at that type's extreme. The controller sets `S:0/1` and stores the
extreme value; the simulator has no status word, so only the value is modeled.
This is the instruction's rule, not the wrap that ordinary integer arithmetic
uses. `SCP` does not clamp to its scaled range; it only saturates at the type
boundary.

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

**Conversion instructions.** `DCD`, `ENC`, `TOD`, `FRD` and `GCD` are the SLC
word instructions. `FRD` faults `E-RUN-002` on a non-BCD digit, while the
controller sets arithmetic overflow and stores a value. `TOD` keeps four BCD
digits; a source above 9999 overflows on the controller. `GCD` clamps a
negative Gray input (bit 15 set) to 32767, as the instruction documents.

When another divergence is found, it goes here with the model, firmware
revision and the observed behaviour, and the simulator keeps the IEC behaviour
unless the divergence is one the generators must reproduce.
