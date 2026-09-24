# Python2PLC

Write a controller program in Python, translate it to IEC 61131-3, and run it
before it ever reaches a PLC.

Python2PLC reads a restricted Python dialect — a Python file whose classes are
program organisation units, whose annotated attributes are tags, and whose
operators mean what they mean on a controller — and emits **Structured Text**
with a soft-PLC simulator that executes the same program so you can see what it
does, scan by scan.

It is not a Python-to-PLC transpiler for arbitrary Python. Anything outside the
dialect is rejected with a diagnostic that names the line, the rule and the
replacement, because a program that silently means something else on a
controller is worse than one that refuses to build.

## Quick start

A conveyor program, `conveyor.py`:

```python
"""Start a motor, seal the start button in, and count the parts."""

from p2plc import (
    BOOL, INT, CTU, R_TRIG, COUNTER, INSTANCE,
    INPUT, OUTPUT, INTERNAL, plc_program, routine, ST,
)


@plc_program(name="Conveyor", doc="Start, seal, count")
class Conveyor:
    start_btn: BOOL = INPUT(di=0, doc="Start pushbutton")
    stop_btn: BOOL = INPUT(di=1, doc="Stop pushbutton, wired normally closed")
    run_motor: BOOL = OUTPUT(do=0, doc="Motor contactor")
    sealed: BOOL = INTERNAL(initial=False)
    part_count: INT = INTERNAL(initial=0, doc="Parts seen")

    edge: R_TRIG = INSTANCE()
    parts: CTU = COUNTER(preset=5)

    @routine(language=ST, doc="Seal the start button in, and count while running")
    def latch(self):
        self.edge(CLK=self.start_btn)
        self.sealed = (self.edge.Q | self.sealed) & self.stop_btn
        self.run_motor = self.sealed
        self.parts(CU=self.sealed)
        self.part_count = self.parts.CV
```

Install, translate and run it:

```console
uv sync
uv run p2plc build conveyor.py -o out/
uv run p2plc sim conveyor.py -n 5 --set start_btn=True
```

`build` writes `out/Conveyor.st`, ready to paste into a controller project.
`sim` runs the program in the soft PLC and prints what every tag holds. Add
`--trace` to see every scan, and `--watch run_motor --watch part_count` to trim
the output to the tags you care about.

## Commands

| Command | What it does |
|---|---|
| `uv run p2plc build SOURCE [-l LANGUAGE] [--target TARGET] [--processor TYPE] [-o DIR] [--force]` | Translate and write one file per program organisation unit, or a controller project for `--target` |
| `uv run p2plc inspect SOURCE` | Print what the compiler understood — tags, routines, types, memory |
| `uv run p2plc targets` | List the controller targets this build can write, and what each refuses |
| `uv run p2plc sim SOURCE [-n SCANS] [--scan-ms MS] [--set NAME=VALUE] [--watch TAG] [--trace]` | Run the program in the soft PLC |

```bash
# Write a Rockwell Studio 5000 project instead of an IEC file.
# The quick start's program uses R_TRIG and CTU, which this target refuses for
# now — run `p2plc targets` to see the constructs it can spell. The line below
# is the command's shape; on a program it accepts it writes the project.
uv run p2plc build conveyor.py --target l5x --processor 1769-L33ER

# See which controller targets this build can write, and what they refuse
uv run p2plc targets
```

`build` refuses to overwrite an existing artifact unless you pass `--force`,
because the artifacts are output: a stray file in the output directory should
stop you, not be silently replaced.

`--processor` is optional, and leaving it out is the right answer when you do not
know it: the project then records no processor type, because a guessed one would
name hardware you may not own.

## The five rules that surprise Python programmers

| You might write | Write instead | Why |
|---|---|---|
| `a and b`, `a or b`, `not a` | `a & b`, `a \| b`, `~a` | PLC logic evaluates every operand on every scan. Short-circuiting would make the program's behaviour depend on the order the compiler happened to emit, so `and`, `or` and `not` are rejected |
| `count // tally` | `count / tally` | `/` on two integers already truncates toward zero, as IEC specifies. `//` is rejected so nobody assumes Python's flooring |
| `-7 / 2 == -3.5` | `-7 / 2 == -3` | IEC integer division truncates: `-7 / 2` is `-3`, and `-7 % 2` is `-1` — the remainder takes the dividend's sign, not the divisor's |
| `for i in range(1, 5)` sums 1 to 4 | the same, spelled the same way | IEC's `FOR i := 1 TO 4` is inclusive and Python's `range` is exclusive, so the emitter subtracts one from the bound. You write the Python you mean |
| `if count:` | `if count > 0:` | Conditions are `BOOL`. There is no truthiness, so an integer condition is an error rather than a non-zero test |

Two more things are rejected outright: `while` (no provable scan bound) and
`match` (use if/elif). Both give you the reason and the replacement.

## What is not here yet

The build is deliberately narrow, and this list is what it does not do:

- **Structured Text only.** The IR and the generator registry are built for the
  other four languages, but Ladder Diagram, Function Block Diagram, Sequential
  Function Chart and Instruction List are cycle 3.
- **`.L5X` for Studio 5000 only, and only for what that target can spell.**
  `build --target l5x` writes a Rockwell Studio 5000 project, and `p2plc targets`
  lists the constructs that target cannot spell: one the pack cannot express
  (most timers, counters, edge blocks and conversion functions, for now) is
  refused with a reason rather than guessed at. The CCW/Micro800 and MicroLogix
  targets are not here yet, and the format study says which language/target
  combinations are honest and which are not. Note that Instruction List has no
  `.L5X` representation at all, and that SFC needs the paid Logix 5000 target.
- **No GUI.** The Flet editor is not wired to the compiler yet; the spikes in
  `docs/spikes/` say what packaging and the code editor cost.

## Where to look next

| Document | What is in it |
|---|---|
| `docs/dsl-reference.md` | Every type, tag, block, function and operator in the dialect, and the diagnostic families |
| `docs/simulator.md` | What each instruction does, scan by scan, and where the simulator deliberately differs from Rockwell |
| `tests/golden/` | Seven worked programs with their expected output — the shortest path to seeing what the DSL looks like in practice |
