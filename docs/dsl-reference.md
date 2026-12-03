# The PLC-Python DSL

A reference for the dialect Python2PLC reads. It is a contract: everything here
is implemented, and everything implemented is here.

## The shape of a program

A program is one Python file containing one or more POUs. Each POU is a class
decorated with `@plc_program`; each routine is a method decorated with
`@routine`. Nothing else is a declaration.

```python
"""A doc comment for the file."""

from p2plc import BOOL, INT, TON, TIMER, TIME, INPUT, INTERNAL, plc_program, routine, ST


@plc_program(name="Mixer", doc="Stir for two seconds after a start")
class Mixer:
    start: BOOL = INPUT(di=0, doc="Start pushbutton")
    running: BOOL = INTERNAL(initial=False)

    stir: TON = TIMER(preset=TIME(s=2))

    @routine(language=ST, doc="Stir once, then stop")
    def run(self):
        self.stir(IN=self.start)
        self.running = self.stir.Q
```

- The imports are required and come from `p2plc`. Any other import is rejected.
- `@plc_program(name=..., doc=...)` names the POU. The name reaches the emitted
  file name, so it must be a valid IEC identifier.
- `@routine(language=ST, doc=...)` marks a method as a routine. A method without
  it is not part of the program.
- The first parameter is always `self`, and every tag is reached through it.

## Tags

A tag is an annotated class attribute, or an annotated module-level assignment.

```python
    start: BOOL = INPUT(di=0, doc="Start pushbutton")
    speed: INT = INPUT(ai=0, doc="Analog input, 0-10 V")
    motor: BOOL = OUTPUT(do=0, doc="Motor contactor")
    level: INT = OUTPUT(ao=0, doc="Analog output")
    tally: INT = INTERNAL(initial=0, doc="Scan-local accumulator")
    parts: INT = RETAIN(initial=0, doc="Survives a power cycle")
```

| Constructor | Meaning |
|---|---|
| `INPUT(di=n)` | A wired digital input |
| `INPUT(ai=n)` | A wired analog input |
| `OUTPUT(do=n)` | A wired digital output |
| `OUTPUT(ao=n)` | A wired analog output |
| `INTERNAL(initial=v)` | Scan-local memory, cleared at power-up |
| `RETAIN(initial=v)` | Memory that survives a power cycle |

`doc=` is optional and becomes a comment in the emitted program. `initial=`
is optional for `INTERNAL` and `RETAIN`; a wired tag takes its value from the
hardware.

An annotated assignment at module level is a **controller tag**: one instance
shared by every POU, visible from any routine by its bare name. A tag declared
inside a class belongs to that POU and is reached through `self`.

## Types

| Type | Range or meaning |
|---|---|
| `BOOL` | `True` or `False` |
| `SINT` `INT` `DINT` `LINT` | Signed 8, 16, 32 and 64 bit integers |
| `USINT` `UINT` `UDINT` `ULINT` | Unsigned 8, 16, 32 and 64 bit integers |
| `REAL` `LREAL` | 32 and 64 bit floating point |
| `TIME` | A duration, built with `TIME(ms=500)` or `TIME(s=2, ms=50)` |
| `STRING` | A character string |
| `ARRAY[INT, n]` | A one-dimensional array of `n` integer elements, indices `0..n-1` |
| `ARRAY[BOOL, n]` | A one-dimensional array of `n` bits, indices `0..n-1` |

Assigning a narrower type into a wider one is allowed; the other direction is
rejected, and you write the conversion you mean. A signed value widens into a
wider signed type, an unsigned into a wider unsigned type, and either into a
real from 16 bits up. A tag is a scalar, a one-dimensional integer array, or a
function-block instance.

An integer literal is typed by its value: `1` is an `INT`, `40000` is a `DINT`
and `2147483648` is a `LINT`. A literal that does not fit the tag it is assigned
to is a type error, and one past 64 bits is not an IEC integer at all.
`initial=` is checked the same way, so `BOOL(initial=3)`, `INT(initial='x')` and
`TIME(initial=250.5)` are diagnosed rather than emitted. For a `TIME`,
`initial=` is a whole number of nanoseconds; the ST generator writes it as a
`T#` duration literal.

### Arrays

```python
    values: ARRAY[INT, 4] = INTERNAL(initial=(1, 2, 3, 4))
    total: INT = INTERNAL(initial=0)
    index: INT = INTERNAL(initial=0)

    def run(self):
        self.total = 0
        for self.index in range(0, 4):
            self.total = self.total + self.values[self.index]
```

An array tag is declared with `ARRAY[ELEMENT, LENGTH]`. The element is `BOOL`
or an integer type. A `BOOL` array holds 1 to 4096 bits; an integer array holds
1 to 256 words. The initial value is a tuple or list with exactly one literal
per element.

An element is read and written with an index. A literal index is checked
against the length when the program is translated; an integer-array tag or
expression index uses the controller's indirect addressing, whose bounds only
the simulator checks at run time. A `BOOL` array element is normally addressed
by a literal bit; the MicroLogix ladder pack refuses a dynamic bit index, while
the ST and L5X outputs keep the `bits[index]` spelling. Indices run from `0` to
`length - 1`. An array tag is `INTERNAL` or `RETAIN`; wired I/O is scalar.

The ST and L5X generators emit the array as a declaration and its elements as
`values[0]`. The MicroLogix ladder pack allocates an integer array as a
contiguous `N`-file run and a `BOOL` array as a `B`-file bit run starting on a
16-bit boundary. A literal index compiles to that element's address, and an
integer-array tag index to the controller's `N7:[N7:0]` indirect form.

### File instructions

```python
    COP(self.source, self.copied, 4)
    CPW(self.source, self.copied, 4)
    FLL(7, self.filled, 4)
    SWP(self.copied, 4)
```

A file instruction is a statement, not a value: write it on its own line with
positional operands in the instruction's order.

| Instruction | Operands | Meaning |
|---|---|---|
| `COP` | source array, destination array, length | Copy `length` elements |
| `CPW` | source array, destination array, length | Copy words; the same form as `COP` |
| `FLL` | value, destination array, length | Fill the first `length` elements with `value` |
| `SWP` | source array, length | Swap the two bytes of each of the first `length` words, in place |

The length is a positive literal and cannot exceed any array it addresses.
`COP`/`CPW` require two different arrays with the same element type. These are
MicroLogix file instructions and have no IEC Structured Text spelling: the
MicroLogix ladder target emits them with `#` file addresses, while the ST
generator and the L5X pack refuse them.

### Strings

```python
    text: STRING = INTERNAL(initial="ABC 123")
    dest: STRING = INTERNAL(initial="")
    value: INT = INTERNAL(initial=0)
    found: INT = INTERNAL(initial=0)

    @routine(language=ST)
    def run(self):
        ACI(self.text, self.value)          # "ABC 123" -> 123
        AIC(self.value, self.dest)          # 123 -> "123"
        ACN(self.text, self.dest, self.dest)
        AEX(self.text, 1, 3, self.dest)     # first three characters
        ASC(self.dest, 1, self.text, self.found)
        if ASR(self.text, "ABC 123"):
            self.dest = self.text
```

A `STRING` tag is a plain value: it can be compared for equality with `==` and
`!=`, assigned, and passed to the instructions below. The MicroLogix pack gives
it an element in an `ST` data file, which holds at most 82 characters; the ST
generator writes an IEC `STRING`, and the L5X pack writes a `STRING` tag. The
MicroLogix pack refuses a literal or initial value longer than 82 characters,
and one holding a character above U+00FF, because an SLC string is a byte
string.

`ASR(a, b)` is an equality contact: it is true when the two strings have the
same length and the same characters, including case. In the ladder it is an
input instruction, so it can be combined with other contacts; a string `a == b`
is emitted as `ASR`, and `a != b` latches an `ASR` into a helper bit and
examines that bit open. The simulator evaluates both the same way.

The string instructions are statements with positional operands:

| Instruction | Operands | Meaning |
|---|---|---|
| `ACI` | source string, destination `INT` tag | Find the first number and store it |
| `AIC` | source `INT`, destination string tag | Convert the integer to decimal text |
| `ACN` | source A string, source B string, destination string tag | Concatenate A and B, truncated to 82 characters |
| `AEX` | source string, index, number, destination string tag | Extract `number` characters starting at 1-based `index` |
| `ASC` | source string, index, search string, result `INT` tag | Find `source` in `search` from 1-based `index`; 0 if absent |

`AEX`'s index and number are whole-number literals from 1 to 82; `ASC`'s index is
the same. The MicroLogix ladder target emits `ACI`, `AIC`, `ACN`, `AEX`, `ASC`
and `ASR`; the other SLC ASCII instructions need serial-channel configuration,
and the pack refuses them by name. A string assignment is emitted as `ACN` with
an empty source, because the ladder has no word copy that spans an ST element.
String literals are placed in compiler-owned ST elements and seeded at first
scan, as are tag initial values.

### Stack instructions

```python
    FFL(self.value, self.fifo)       # length defaults to the array's length
    FFU(self.fifo, self.out)
    LFL(self.value, self.lifo, 8)    # explicit length
    LFU(self.lifo, self.out, 8)
```

`FFL`/`FFU` are a FIFO pair; `LFL`/`LFU` are a LIFO pair. A load takes a scalar
value and a stack array; an unload takes a stack array and a scalar `INT`
destination. The optional trailing length is a positive literal, defaults to
the array's declared length, and cannot exceed it or the instruction's
128-word limit. A pair shares one length.

A stack instruction acts on the false-to-true transition of its rung, so put it
under an `if` — for example `if self.push: FFL(self.value, self.fifo)`. The
controller's `R6` control block is allocated by the compiler and shared by the
pair; its status bits are not exposed to the DSL. The simulator models the
position, full and empty behavior.

### Sequencer instructions

```python
    SQO(self.steps, -1, self.output)
    SQC(self.steps, 255, self.source, self.found)
    SQL(self.loaded, self.source)
```

| Instruction | Operands | Meaning |
|---|---|---|
| `SQO` | file, mask, destination, optional length | Write the current step through the mask to the destination word |
| `SQC` | file, mask, source, found, optional length | Compare the current step through the mask with the source; set the `BOOL` found tag |
| `SQL` | file, source, optional length | Load the source into the current step |

The sequencer file is an `ARRAY[INT, n]`. Position 0 is the startup element, so
the array needs at least two elements; the length counts the steps after
position 0 and defaults to `n - 1`. `SQO` and `SQL` allow up to 104 steps;
`SQC` allows up to 255. The mask is a 16-bit literal (`-1` is `FFFF`) or an
`INT` word. `SQO` keeps the destination's unmasked bits, `SQC` compares only the
masked bits, and `SQL` loads the whole word.

A sequencer instruction acts on the false-to-true transition of its rung, so
put it under an `if`. The compiler allocates its `R6` control block and, for
`SQC`, emits a rung that reads the control block's found bit into the found
tag. The remaining status bits are not exposed.

### Bit-shift instructions

```python
    BSL(self.bits, self.data)
    BSR(self.bits, self.data, 8)
```

`BSL` and `BSR` take a `BOOL` array, a `BOOL` tag or member to enter at the
shifted end, and an optional length. The length defaults to the array's length
and cannot exceed it. The bit array starts on a 16-bit boundary; `BSL` shifts
towards bit 0 and `BSR` towards the highest bit, discarding the bit that leaves
the array.

Like the stack and sequencer instructions, a bit shift acts on the false-to-
true transition of its rung and belongs under an `if`. The compiler allocates
its `R6` control block; the control block's unload, error and done bits are not
exposed.

### Program control

```python
    if self.fault:
        TND()
    if self.pause:
        SUS(7)
```

`TND()` takes no argument and stops scanning the rest of the current program
file for this scan; the outputs update and the next scan starts again from the
main program. `SUS(id)` takes a suspend ID from `-32768` to `32767`, places the
controller in its Suspend Idle mode, and de-energizes all outputs. The
simulator holds the controller idle until a reset.

Both act on their rung condition, so put them under an `if`. They have no ST or
L5X spelling; the MicroLogix ladder target emits `TND` and `SUS id`.

`JMP(label)` and `LBL(label)` take a label from `0` to `999`. A jump goes
forward to its matching label in the same routine; labels are unique in the
merged ladder. `LBL` is
a top-level statement and starts its own rung, so it cannot be placed inside an
`if` or a `for`. Backward jumps are refused so every scan remains bounded like
every other construct in the dialect.

`REF()` takes no arguments and refreshes the I/O in the middle of a scan: the
outputs are written and the inputs read again. The simulator latches both
images at the instruction.

`IIM(mask)` and `IOM(mask)` read or write the embedded I/O word through a
16-bit mask, in the middle of the scan. The slot is fixed to the embedded
`I:0.0`/`O:0.0`; a mask bit selects the channel with that bit number. The
simulator refreshes only the selected channels.

`MCR(enable)` starts a master-control-reset zone and `MCR()` ends it. Both are
top-level statements in the routine; the zone has one pair and does not nest.
While the enable is false, the ladder disables the non-retentive outputs in the
zone. The simulator skips the zone body and de-energizes the `OUTPUT` tags it
writes; timer and counter state inside the zone holds.

### Subroutines

```python
    @routine(language=ST, subroutine=True)
    def inc(self):
        self.count = self.count + 1

    @routine(language=ST)
    def run(self):
        if self.go:
            JSR("inc")
```

A `@routine(subroutine=True)` routine is not scanned with the main routines;
`JSR("name")` calls it. The MicroLogix ladder target emits the main routines
into LAD 2 with `JSR <file>` and each subroutine into LAD 3 and up with `SBR`
and `RET`. Subroutine names are global, and a recursive call graph is refused.

The ST and L5X outputs refuse subroutine routines. The Starter Lite automation
creates each LAD 3+ program file and enters its rungs as well; because RSLogix
500 treats `SBR` as an input instruction, the first rung carries a spare-bit
`OTE` so that Verify Project accepts it.

### Interrupt control

```python
    if self.armed:
        UIE(36)     # enable EII events 1 and 3
        UID(4)      # disable EII event 3
        UIF(1)      # flush a pending STI
        STS(500)    # STI setpoint: 500 ms
```

`UID`, `UIE` and `UIF` disable, enable and flush the interrupt types selected by
a decimal mask. The mask is a literal; each type contributes one bit:

| Bit | Decimal | Interrupt |
|---|---|---|
| 0 | 1 | STI (selectable timed interrupt) |
| 1 | 2 | reserved |
| 2 | 4 | EII event 3 |
| 3 | 8 | EII event 2 |
| 4 | 16 | HSC (high-speed counter) |
| 5 | 32 | EII event 1 |
| 6 | 64 | EII event 0 |

Bits 7-15 are reserved, so the mask is from 0 to 127. The instructions are
output instructions; `UIE` must be the last output on its rung, which a
statement call always is because the compiler gives it its own rung.

`STS(milliseconds)` writes the selectable timed interrupt setpoint. The operand
is an immediate value from 0 to 65535 or an `INT` word; 0 disables the STI and a
nonzero value starts it. The pack does not configure the STI, EII or HSC
function files and does not model interrupt service routines, so the `INT`
label remains refused. The simulator records the enabled mask and the STI
setpoint, but no interrupt source exists to fire.

### Communications service

```python
    if self.servicing:
        SVC(1)      # service RS-232 channel 0
```

`SVC(channels)` interrupts the scan to service communications on demand. The
channel select is a literal: `1` is RS-232 channel 0, `2` is Ethernet channel 1
and `3` is both. It is an output instruction and may not appear in a fault,
DII, STI or I/O-event subroutine. The MicroLogix ladder target emits `SVC`; the
ST and L5X outputs refuse it. The simulator counts the service opportunities
(`ScanRuntime.comms_service_calls`) but models no channel queue or message
traffic.

## Blocks

A function-block instance is a tag declared with a block type and constructed
with a constructor. A timer needs its preset:

```python
    stir: TON = TIMER(preset=TIME(s=2))
    parts: CTU = COUNTER(preset=5)
    edge: R_TRIG = INSTANCE()
```

A block is called with the parameter names the block declares, and its outputs
are read as attributes with a capitalised name:

```python
    def run(self):
        self.stir(IN=self.start)
        self.parts(CU=self.start, R=self.clear)
        self.edge(CLK=self.start)
        self.running = self.stir.Q
        self.count = self.parts.CV
        self.rising = self.edge.Q
```

| Block | Constructor | Parameters |
|---|---|---|
| `TON` | `TIMER(preset=TIME(...))` | `IN`, `PT`, `Q`, `ET` |
| `TOF` | `TIMER(preset=TIME(...))` | `IN`, `PT`, `Q`, `ET` |
| `TP` | `TIMER(preset=TIME(...))` | `IN`, `PT`, `Q`, `ET` |
| `RTO` | `TIMER(preset=TIME(...))` | `IN`, `R`, `PT`, `Q`, `ET` |
| `CTU` | `COUNTER(preset=n)` | `CU`, `R`, `PV`, `Q`, `CV` |
| `CTD` | `COUNTER(preset=n)` | `CD`, `LD`, `PV`, `Q`, `CV` |
| `CTUD` | `COUNTER(preset=n)` | `CU`, `CD`, `R`, `LD`, `PV`, `QU`, `QD`, `CV` |
| `R_TRIG` | `INSTANCE()` | `CLK`, `Q` |
| `F_TRIG` | `INSTANCE()` | `CLK`, `Q` |
| `SR` | `INSTANCE()` | `S1`, `R`, `Q` |
| `RS` | `INSTANCE()` | `S`, `R1`, `Q` |
| `PID` | `INSTANCE()` | `PV`, `SP`, `KC`, `TI`, `TD`, `UPDATE`, `REVERSE`, `OUT` |

Every parameter is optional at the call — an omitted input takes the zero of its
declared type on every scan, except `PT` and `PV`, which the declaration's preset
supplies — but a call that passes *nothing* is rejected (`E-TYP-092`), so
`self.stir()` is an error and `self.stir(IN=self.start)` is not. IEC also permits
an omitted input to retain its previous value, since
function-block state persists across scans; this simulator resets it
deliberately, so a call's behaviour never depends on what an earlier scan did.
Read the semantics in
`docs/simulator.md`, including two decisions worth knowing in advance: a
`TON` reaches `PT` on the scan where `ET` equals it, and `F_TRIG` fires on the
first scan if its input is already false. `RTO` is Rockwell's retentive
on-delay: `R` clears the accumulator, `IN` accumulates it, and a false `IN`
holds it; the target emits the `RTO` instruction and a `RES` on `R`.

`PID` is an integer loop on the 0–16383 scaled range. `KC`, `TI` and `TD` are
hundredths (`KC=100` is 1.00; `TI` is minutes per repeat and `TD` minutes),
`UPDATE` is the loop period in hundredths of a second, and `REVERSE` selects
E = SP − PV (heating) or E = PV − SP (cooling). `OUT` is the control variable
0–16383. The simulator's positional model is described in
`docs/simulator.md`; both MicroLogix targets map the block to the SLC `PID`
instruction's 23-word PD control block. The 1100 reference manual
(1763-RM001D-EN-P, ch. 19) lists PID with a PD9-PD255 file; the installed
Starter Lite help page, which lists only the 1200/1400/1500, is stale.

## Functions

| Function | Arguments | Result |
|---|---|---|
| `TO_SINT` `TO_INT` `TO_DINT` `TO_LINT` | 1 | An integer conversion, truncating toward zero; `TO_INT` of a `TIME` is whole milliseconds, and `TO_INT(SQRT(x))` is the integer square root |
| `TO_REAL` `TO_LREAL` | 1 | A real conversion, exact |
| `ABS` `SQRT` | 1 | Magnitude, square root |
| `MIN` `MAX` | 2 | The smaller, the larger |
| `LIMIT` `SEL` | 3 | `LIMIT(lo, x, hi)` clamps; `SEL(g, a, b)` picks `a` when `g` is FALSE, `b` when it is TRUE |
| `MEQ` | 3 | Rockwell masked equality: `MEQ(source, mask, compare)` is the `BOOL` `(source & mask) == (compare & mask)` |
| `SCL` `SCP` | 3, 5 | Rockwell word scaling: `SCL(source, rate, offset)` computes `rate * source / 10000 + offset`; `SCP(source, in_min, in_max, out_min, out_max)` maps between two ranges. Both are `INT`. |
| `MVM` | 3 | Rockwell masked move: `MVM(source, mask, destination)` keeps the destination's bits where the mask is 0 and takes the source's where it is 1; assign the result back to `destination` to update it in place |
| `SWP` | 1 | Rockwell swap bytes of one word: the high and low 8-bit halves exchange places |
| `DCD` `ENC` `TOD` `FRD` `GCD` | 1 | Rockwell word conversions on `INT`: 4-bit decode/encode, integer↔BCD, and Gray code to integer. These are MicroLogix instructions, not IEC functions; the target capability table decides whether the processor has them. |

The one-argument `SWP` swaps the two bytes of one word and returns the result.
The two-argument `SWP(array, length)` is the file instruction described under
Arrays above, which swaps words in place and returns nothing.

## Operators

| Operator | Meaning | Precedence |
|---|---|---|
| `~` | Bitwise NOT | 1 |
| `*` `/` `%` | Multiply, divide, modulo | 2 |
| `+` `-` | Add, subtract | 3 |
| `&` | Bitwise AND | 4 |
| `^` | Bitwise XOR | 5 |
| `\|` | Bitwise OR | 6 |
| `<` `<=` `>` `>=` | Comparison | 7 |
| `==` `!=` | Equality | 8 |

On integers, `%` is IEC `MOD`: the remainder takes the sign of the dividend, so
`-7 % 2` is `-1`. Integer arithmetic wraps at the type's width, so `DINT_MIN /
-1` is `-2147483648` rather than Python's `2147483648`. On a `BOOL` operand, `&`,
`|`, `^` and `~` are the logical operators, and every operand is evaluated on
every scan.

## Statements

| Statement | Example |
|---|---|
| Assignment | `self.tally = self.tally + 1` |
| Branch | `if self.mode == 0:` / `elif self.mode == 1:` / `else:` |
| Bounded loop | `for self.index in range(1, 5):` — runs 1 to 4 |
| Early return | `return` — leaves the routine, not the scan |
| File instruction | `COP(self.source, self.destination, 4)` — a bare line; see the file instructions under Arrays above |
| Stack/sequencer/bit-shift instruction | `FFL(self.value, self.fifo)`, `SQO(self.steps, -1, self.output)` or `BSL(self.bits, self.data)` — a bare line; see above |
| Program control | `TND()`, `SUS(7)`, `JMP(10)`, `LBL(10)`, `REF()`, `IIM(2)`, `IOM(2)`, `MCR(enable)`, `MCR()` or `JSR("sub")` — a bare line; see above |

A loop needs a counter tag (`self.index`, not `i`), a positive literal step and
literal bounds, so the worst-case scan time is provable. IEC's `FOR` is
inclusive; you write Python's exclusive `range` and the emitter adjusts the
bound.

## What is rejected

| You wrote | Code | Instead |
|---|---|---|
| `a and b`, `a or b` | `E-SYN-010` | `a & b`, `a \| b` |
| `not a` | `E-SYN-011` | `~a` |
| `count // tally` | `E-SYN-045` | `count / tally` |
| `count ** 2` | `E-SYN-046` | multiply it out |
| `while x:` | `E-SYN-026` | `for i in range(lo, hi)` |
| `match x:` | `E-SYN-027` | `if` / `elif` |
| `del x` | `E-SYN-028` | remove the declaration |
| `yield` | `E-SYN-029` | a bounded `for` loop |
| `import os` | `E-SYN-012` | only `p2plc` may be imported |
| `if self.count:` | `E-TYP-081` | `if self.count > 0:` — a condition is a `BOOL` |
| `self.narrow = self.wide` | `E-TYP-085` | convert explicitly: `TO_INT(self.wide)` |
| `rate % wide` | `E-TYP-056` | two integers of one signedness: `INT % DINT` is fine, `INT % UINT` is not |
| `self.stir()` | `E-TYP-092` | pass at least one parameter: `self.stir(IN=self.start)` |
| `range(1, 5, 0)` | `E-TYP-094` | a positive literal step |
| `self.values[self.wide]` (DINT) | `E-TYP-072` | an `INT` index |
| `self.values[4]` (length 4) | `E-TYP-073` | an index from 0 to 3 |
| `self.values` as a scalar | `E-TYP-074` | `self.values[0]` |
| `values: ARRAY[REAL, 4]` | `E-TYP-042` | `BOOL` or an integer element |
| `self.bits[self.index]` on a `BOOL` array | `E-CAP-003` | a literal bit index; the MicroLogix target refuses a dynamic bit |
| `SUS(40000)` | `E-TYP-085` | a suspend ID from -32768 to 32767 |
| `TND(1)` | `E-TYP-068` | no arguments |
| `REF(1)` | `E-TYP-068` | no arguments |
| `IIM(70000)` | `E-TYP-085` | a 16-bit mask from -32768 to 65535 |
| `MCR()` with no start / an MCR inside `if` | `E-CAP-003` | one top-level `MCR(enable)`/`MCR()` pair |
| `JSR("missing")` | `E-CAP-003` | a routine marked `subroutine=True` |
| a subroutine that calls itself | `E-CAP-003` | an acyclic call graph |
| `subroutine=True` on the L5X or ST target | `E-CAP-003` | the MicroLogix ladder target |
| `MSG(1)` | `E-CAP-003` | a known instruction with no DSL form; the reason is in `REFUSED_INSTRUCTIONS` |
| `JMP` to an earlier label | `E-CAP-003` | a forward label; backward jumps are refused |
| `LBL` inside `if` or `for` | `E-CAP-003` | a top-level label |
| `values: ARRAY[BOOL, 4]` | `E-TYP-042` | an integer element type |
| `values: ARRAY[INT, 0]` | `E-TYP-042` | a positive length |
| `values: ARRAY[INT, 4] = INPUT(di=0)` | `E-TYP-043` | `INTERNAL` or `RETAIN` |
| `INTERNAL(initial=(1, 2))` on a 4-element array | `E-TYP-041` | one value per element |
| `COP(self.a, self.b, self.n)` | `E-TYP-098` | a positive literal length |
| `COP(self.a, self.b, 5)` (arrays of 4) | `E-TYP-099` | a length the arrays hold |
| `COP(self.a, self.a, 4)` | `E-TYP-100` | two different arrays |
| two tags with `INPUT(di=0)` | `E-TYP-096` | give each tag its own channel |
| two routines named `run` | `E-TYP-097` | give each routine a distinct name |
| `FROBNICATE(x)` | `E-TYP-066` | a function from the table above |

Diagnostics come in families: `E-SYN` for syntax and constructs outside the
profile, `E-TYP` for types and declarations, `E-CAP` for a program that asks for
something the target cannot do, `E-RUN` for a fault during a scan, and `E-IO` for
the invocation and the output filesystem. A sixth family, `E-IR`, is reserved for
inconsistencies in the translator's own intermediate representation: the frontend
diagnoses every source-level condition that would trip it, so an `E-IR` can only
mean a bug in Python2PLC, never in your program.

Every diagnostic names a file, a line and a column, states the rule, and
suggests the replacement. `uv run p2plc inspect SOURCE` prints the whole set.
