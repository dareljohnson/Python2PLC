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
| `uv run p2plc build SOURCE [-l LANGUAGE] [--target TARGET] [--processor TYPE] [--io-map CHANNEL=ADDRESS] [-o DIR] [--force]` | Translate and write one file per program organisation unit, or a controller project for `--target` |
| `uv run p2plc inspect SOURCE` | Print what the compiler understood — tags, routines, types, memory |
| `uv run p2plc targets` | List the controller targets this build can write, and what each refuses |
| `uv run p2plc gui` | Open the editor window (requires the `gui` extra) |
| `uv run p2plc sim SOURCE [-n SCANS] [--scan-ms MS] [--set NAME=VALUE] [--watch TAG] [--trace]` | Run the program in the soft PLC |

```bash
# Write a Rockwell Studio 5000 project instead of an IEC file.
# The quick start's R_TRIG and CTU are mapped to the Logix OSRI and CTUD
# instructions, so this writes a controller project. Run `p2plc targets` for the
# constructs the pack still refuses (CTD, CTUD, SR, RS, TP, conversions and
# MIN/MAX/LIMIT/SEL).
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

`--io-map` is how a wired tag becomes a real controller alias. The DSL names a
logical channel (`di=0`); the chassis address is a fact only you know:

```console
uv run p2plc build conveyor.py --target l5x \
  --io-map DI0=Local:1:I.Data.0 \
  --io-map DO0=Local:1:O.Data.0
```

Mapped channels become `TagType="Alias" AliasFor="…"`; an unmapped one stays a
base tag and keeps the `W-CAP-013` warning that tells you to alias it in Logix
Designer. The same field is in the GUI.

For a MicroLogix 1100/1400, the target writes the rung listing, the data-file
size plan and the 13-field address/symbol CSV that RSLogix Micro's ASCII editor
and documentation database import take:

```console
uv run p2plc build conveyor.py --target ml1100 -o out/
```

`out/<project>.LAD.txt` contains the `SOR … EOR` rungs, the data-file size plan,
and the 13-field address/symbol CSV. Paste the rungs into ASCII Edit Mode and
import the CSV rows through **Tools → Database → ASCII Import** (CSV source,
Addr/Symbol Desc.); the optional GUI buttons do both automatically. The 1100 can
use free Starter Lite; the 1400 needs the paid full edition.

## The editor

```console
uv sync --extra gui --extra rockwell   # rockwell = pywinauto, for the two buttons
uv run p2plc gui
```

The window is a thin layer over the same compiler and targets the command line
uses:

- write or paste a program in Flet's `CodeEditor` — line numbers, Python
  highlighting, folding, DSL word completion and gutter error markers — or use
  **Open…** / **Save program** with a native file dialog and a persisted list of
  recent programs;
- choose **IEC 61131-3 (Structured Text)** or **Studio 5000 (.L5X)**;
  **Capabilities** beside the selector explains what the chosen target supports
  and refuses before you write against it;
- press **Translate** to see the emitted file and every diagnostic the frontend
  and the target produced; clicking a diagnostic selects its span in the editor,
  and the same diagnostics mark the gutter;
- press **Write files** to write the artifact atomically into the directory in
  the window;
- open **Simulate** to compile the same source into the built-in soft PLC, drive
  its `INPUT` tags, read its `OUTPUT` tags, record a per-scan trace of the I/O as
  a table or a scrollable waveform with every traced lane, play it back at
  0.25x–4x, detach it into a separate movable window, save it as CSV, step or
  run scans, watch every tag — including timer and counter members such as
  `parts.CV` — and open a **Chassis** tab with a quick isometric view plus a
  separate native **3D window** whose chassis can be orbited, zoomed, clicked to
  drive inputs, and run/stepped from inside the window;
- open **Ladder** to edit the generated MicroLogix 1100 main file and each
  subroutine file as an RSLogix-style diagram — contacts, coils, instruction
  boxes and `BST`/`NXB`/`BND` branches — with a program-file selector, a
  palette, an instruction editor, add/delete rungs, **Save ladder…**, **Send to
  Starter Lite**, and a separate movable **ladder window** that follows edits
  live.

It opens with the quick-start conveyor program, whose `R_TRIG` and `CTU` the L5X
target now maps, so both targets produce output on the first press. Programs using
a construct the target refuses show the refusal and its reason instead of a
document, exactly as `p2plc build` does.

On Windows, the optional `rockwell` extra adds **Send to Starter Lite** and
**Run in Emulate 500** buttons for the MicroLogix 1100 target. The first creates
the ML1100 project from the rungs, runs Verify Project, and saves a compiled
`.RSS`; the second loads that `.RSS` into RSLogix Emulate 500 and starts the
scan. Both drive the installed Rockwell applications through their own windows
and need an elevated terminal. They do not read or write Emulate's I/O; the
**Simulate** tab is Python2PLC's own `ScanRuntime`, not a connection to Emulate.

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
  `build --target l5x` writes a Rockwell Studio 5000 project. Timers, counters
  and edge triggers are mapped to the Logix instructions their manuals document
  (`TONR`, `TOFR`, `CTUD`, `OSRI`, `OSFI`); it refuses `TP`, `CTD`, `CTUD`,
  `SR`, `RS`, the conversion/compare/scaling/move functions it has no mapping
  for, and every vendor instruction the DSL cannot yet express, with the
  reason. `p2plc targets` lists the current set. The CCW/Micro800 target is not
  here yet.
- **MicroLogix 1100/1400: first ladder slice.** `build --target ml1100` or
  `--target ml1400` writes a rung listing (`SOR … EOR`), a minimum data-file size
  plan, and a 13-field address/symbol CSV for RSLogix Micro's ASCII editor and
  documentation database. It covers
  `if`/`elif`/`else` over assignments (nested branches included), `for` over a
  literal range (statically unrolled), a guarded `return`, BOOL logic with
  real `BST`/`NXB`/`BND` branch rungs, first-scan seeding of declared values,
  `TON`/`TOF`/`TP`/`RTO`, `CTU`/`CTD`/`CTUD`, `R_TRIG`, `F_TRIG`, `SR`/`RS`, integer
  arithmetic (`ADD`/`SUB`/`MUL`/`DIV`, `%` and unary minus, including nested
  expressions and comparisons; temporaries are `N7` words), and the `INT`
  standard functions `ABS`/`MIN`/`MAX`/`LIMIT`/`SEL`, the Rockwell compare,
  scaling and move instructions `MEQ`/`SCL`/`SCP`/`MVM`/`SWP`, the
  conversions `DCD`/`ENC`/`TOD`/`FRD`/`GCD`, one-dimensional `ARRAY[INT, n]`
  and `ARRAY[BOOL, n]` tags with element indices, the file instructions
  `COP`/`CPW`/`FLL` and the multi-word `SWP`, the bit shifts `BSL`/`BSR`, the
  FIFO/LIFO instructions `FFL`/`FFU`/`LFL`/`LFU`, the sequencer instructions
  `SQC`/`SQO`/`SQL`, the program-control instructions
  `TND`/`SUS`/`JMP`/`LBL`/`REF`/`IIM`/`IOM`/`MCR`, the interrupt controls
  `UID`/`UIE`/`UIF`/`STS`, `SVC` communications servicing, subroutines
  (`@routine(..., subroutine=True)` with `JSR`),
  and `STRING` tags with the ASCII instructions `ACI`/`AIC`/`ACN`/`AEX`/`ASC`/
  `ASR`, plus
  `TO_INT(SQRT(x))` (the SQR instruction) and `TO_INT(timer.ET)`
  (milliseconds); a block call
  inside a branch or loop or after a return, a for loop that is not
  statically unrollable, division or modulo by a literal zero, analog I/O,
  TIME tags, an explicit `PT=`/`PV=`, a bare `SQRT` and the other conversions
  are refused by name. The `examples/` directory has eight plant programs —
  water treatment, logistics hub, HVAC, brewery, an automotive station, a
  bottling line, a flow meter and a compressor — that compile to this target.
  The 1100 can use the free Starter Lite edition; the 1400 needs the paid full
  edition. The optional Windows GUI buttons can enter the
  listing in Starter Lite, create or grow its data files, create and fill its
  LAD 3+ subroutine program files, import its address/symbol database, and save
  a compiled `.RSS`; the target itself still writes text, and the `.RSS` writer
  through the full product remains future work. `PID` is supported by both models: the 1100 reference manual
  (1763-RM001D-EN-P) documents the same 23-word PD control block, even though
  the installed Starter Lite help page omits the 1100. Serial-channel ASCII,
  `MSG` and the configuration/function-file instructions need DSL constructs
  the dialect does not have yet; the coverage table in `docs/micrologix.md` is
  the boundary.
- **The GUI is an editor and a soft PLC.** `p2plc gui` opens and saves `.py`
  programs, compiles, shows the artifact with clickable diagnostics and gutter
  markers, and runs the soft-PLC scan in its Simulate tab with a per-scan I/O
  trace, shown as a table or a scrollable waveform with playback and a
  separately movable waveform window, and exportable as CSV. The Ladder tab
  edits the generated MicroLogix 1100 listing for sending and shows it in an
  RSLogix-style diagram; those edits do not write back to the `.py` program.
  The trace is
  capped at 1000 frames; the editor highlights the DSL as Python because there
  is no IEC grammar for it, and its issue markers are line-granular. On Windows
  the optional Rockwell buttons can load and run the generated `.RSS` in Emulate
  500, but they do not read or write its I/O. `docs/gui.md` lists the next
  slices.

## Where to look next

| Document | What is in it |
|---|---|
| `docs/dsl-reference.md` | Every type, tag, block, function and operator in the dialect, and the diagnostic families |
| `docs/simulator.md` | What each instruction does, scan by scan, and where the simulator deliberately differs from Rockwell |
| `tests/golden/` | Seven worked programs with their expected output — the shortest path to seeing what the DSL looks like in practice |
| `examples/` | Six industrial programs — water treatment, logistics, HVAC, brewery, automotive, bottling — compiled for the MicroLogix target |
