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

Assigning a narrower type into a wider one is allowed; the other direction is
rejected, and you write the conversion you mean. A signed value widens into a
wider signed type, an unsigned into a wider unsigned type, and either into a
real from 16 bits up. There is no `ARRAY` annotation in this dialect: a tag is
a scalar or a function-block instance.

An integer literal is typed by its value: `1` is an `INT`, `40000` is a `DINT`
and `2147483648` is a `LINT`. A literal that does not fit the tag it is assigned
to is a type error, and one past 64 bits is not an IEC integer at all.
`initial=` is checked the same way, so `BOOL(initial=3)`, `INT(initial='x')` and
`TIME(initial=250.5)` are diagnosed rather than emitted. For a `TIME`,
`initial=` is a whole number of nanoseconds; the ST generator writes it as a
`T#` duration literal.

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
`docs/simulator.md`; the ml1400 MicroLogix target maps the block to the SLC
`PID` instruction's 23-word PD control block, and the ml1100 has no PID
instruction and refuses it.

## Functions

| Function | Arguments | Result |
|---|---|---|
| `TO_SINT` `TO_INT` `TO_DINT` `TO_LINT` | 1 | An integer conversion, truncating toward zero; `TO_INT` of a `TIME` is whole milliseconds, and `TO_INT(SQRT(x))` is the integer square root |
| `TO_REAL` `TO_LREAL` | 1 | A real conversion, exact |
| `ABS` `SQRT` | 1 | Magnitude, square root |
| `MIN` `MAX` | 2 | The smaller, the larger |
| `LIMIT` `SEL` | 3 | `LIMIT(lo, x, hi)` clamps; `SEL(g, a, b)` picks `a` when `g` is FALSE, `b` when it is TRUE |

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
