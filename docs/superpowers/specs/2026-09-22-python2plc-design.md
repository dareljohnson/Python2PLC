# Python2PLC — Design Specification

**Date:** 2026-09-22
**Status:** Approved design, pending implementation plan
**Author:** design collaboration (darel / Claude Code)

---

## 1. Purpose

Python2PLC translates Python into IEC 61131-3 programming languages and exports
the result to controller project formats, and it translates controller projects
back into runnable Python.

The originating request asked for translation to Ladder Diagram (LD), Structured
Text (ST), Function Block Diagram (FBD), Sequential Function Chart (SFC) and
Instruction List (IL), with export to `.L5X` for RSLogix 5000, plus the reverse
direction. Investigation of the target environment (section 2) established that
these languages are not uniformly available on the controllers actually present,
and that `.L5X` cannot be consumed by the installed software. The design below
keeps the intent — a general Python-to-IEC translation engine with a rich desktop
UI — while making the target strategy honest about what each platform supports.

---

## 2. Findings that shaped the design

### 2.1 Installed software (verified on the development machine)

| Component | Version | Programs | Project format |
|---|---|---|---|
| RSLogix Micro English | 8.30.00 — **free Starter Lite edition** | MicroLogix 1000/1100 | `.RSS` (proprietary binary) |
| RSLogix Emulate 500 | 6.00.00 | Emulates SLC 500 / MicroLogix | — |
| Connected Components Workbench | **not installed** — installer media for 22.00.00 and 23.00.00 present in `C:\RA` | Micro800 | `.ccwsln` + `.7z` exchange |
| Logix Designer SDK | 2.02.00 | Inert without Logix Designer | — |
| RSLinx Classic, FactoryTalk Services Platform | — | Comms / activation | — |

**Absent:** RSLogix 5000 and Studio 5000 Logix Designer. `.L5X`, `.ACD`, `.L5K`
and `.SLC` have **no file association** on this machine — nothing installed can
open them.

### 2.2 Consequence: five requested languages, three targets, uneven support

| Language | Logix 5000 (`.L5X`) | Micro800 (CCW) | MicroLogix |
|---|---|---|---|
| Ladder Diagram | yes | yes | yes |
| Structured Text | yes | yes | **no** |
| Function Block | yes | yes | **no** |
| SFC | yes | **no** | **no** |
| Instruction List | no | no | no |

IL is unavailable on every current Rockwell platform — it is deprecated in IEC
61131-3 and unimplemented by these controllers. **IL is therefore an IR output
only:** text destined for other vendors' tooling and for documentation, never a
controller artifact. This is a hard constraint, not a scheduling decision.

SFC is reachable only via the paid Logix 5000 target.

### 2.3 Consequence: `.L5X` is the only documented format

| Target | Cost | Format | Documented? |
|---|---|---|---|
| Logix 5000 | paid | `.L5X` XML | **yes** — Rockwell publishes the schema; ref. 1756-RM084 |
| Micro800 / CCW | free | `.ccwsln`, `.7z` exchange | no — proprietary |
| MicroLogix | free | `.RSS` binary | no — proprietary |

Both free targets require **empirical format study against real files** produced
by the vendor tools. This is reverse engineering, not translation, and it is
budgeted as such. CCW's relationship to L5X is limited to tag import and offline
tag browsing, and CCW **errors on L5X v31.01 or newer**.

### 2.4 Environment

- Python **3.14.7** (current 3.14 patch, verified).
- Local `uv` is 0.7.19 (July 2025), whose bundled index only knows `3.14.0b3`.
  `uv self update` is required before `uv python install 3.14.7` will resolve.
- Dependency compatibility verified: `flet` 1.0.1 (`>=3.10`), `pyinstaller`
  6.22.3 (`<3.16,>=3.8`, classifies 3.14), `lxml` 6.1.3 (supports 3.14).

### 2.5 The central semantic constraint

IEC 61131-3 is a cyclic-scan, statically-typed, fixed-memory model with no
allocation, no exceptions and no dynamic dispatch. Python is none of those
things. A general Python-to-ladder translator that "just works" does not exist.
The design therefore defines a **restricted, typed Python dialect** whose
semantics are guaranteed, and rejects everything outside it loudly.

---

## 3. Decisions

| # | Decision | Choice |
|---|---|---|
| D1 | Input language | Restricted PLC-Python DSL |
| D2 | Targets | Vendor-neutral IR with three backends: L5X, CCW (Micro800), MicroLogix |
| D3 | Reverse direction | Runnable soft-PLC simulator; doubles as the test oracle |
| D4 | Component model | IEC 61131-3 standard core + vendor extension packs |
| D5 | First cycle | Core-first (IR + frontend + ST + simulator + CLI); format study in parallel |
| D6 | Cycle 1 spikes | PyInstaller/Flet packaging probe + Flet code-editor probe |
| D7 | Version control | `git init`, commit the spec and all subsequent work |

---

## 4. Architecture

### 4.1 The orthogonality that drives the structure

**Languages and targets are orthogonal.** Conflating them produces five
languages × three targets = fifteen hand-written traversals sharing no logic.

- **Generators** turn IR into a *language artifact* — ST text, an LD net, an SFC
  chart, Python source.
- **Targets** turn language artifacts into *files*, and own the capability
  limits — `.L5X` XML, CCW `.7z`, `.RSS`.

`ST → L5X` and `ST → CCW` therefore share one generator and differ only in the
serializer.

### 4.2 Module layout

```
Python2PLC/
├── pyproject.toml            # uv-managed, requires-python == "3.14.*"
├── src/p2plc/
│   ├── dsl/                  # THE VOCABULARY ("custom Python libraries")
│   │   ├── types.py          #   IEC data types: BOOL, INT, DINT, REAL, TIME, …
│   │   ├── io.py             #   INPUT / OUTPUT / INTERNAL / RETAIN, logical channels
│   │   ├── decorators.py     #   @plc_program, @routine, TIMER(…), COUNTER(…)
│   │   ├── stdlib.py         #   IEC standard FB: TON, TOF, TP, CTU, CTD, R_TRIG, SR, PID
│   │   └── vendor/rockwell.py#   vendor pack: MSG, RTO, vendor PID variants
│   │
│   ├── frontend/             # Python source -> IR  (parses, NEVER executes)
│   │   ├── loader.py         #   read source; resolve imports to DSL symbols
│   │   ├── passes.py         #   pipeline: symbols -> types -> order -> validate
│   │   └── diagnostics.py    #   errors as values, with precise source spans
│   │
│   ├── ir/                   # THE CORE. Depends on nothing. Knows no target.
│   │   ├── types.py          #   type system + inference rules
│   │   ├── nodes.py          #   immutable statement/expression nodes
│   │   ├── program.py        #   Pou / Routine / Tag / IoBinding / Project
│   │   ├── net.py            #   DERIVED net view   (for LD, FBD)
│   │   ├── step.py           #   DERIVED step view  (for SFC)
│   │   └── validate.py       #   invariants, checked before any generator runs
│   │
│   ├── sim/                  # SOFT-PLC: an interpreter over the same IR
│   │   ├── runtime.py        #   scan loop, I/O image latching, forcing, virtual clock
│   │   ├── instructions.py   #   TON/TOF/CTU semantics, retention, time bases
│   │   └── trace.py          #   per-scan trace capture
│   │
│   ├── generators/           # IR -> language artifact
│   │   ├── st/  ld/  fbd/  sfc/  il/  py/
│   │
│   ├── targets/              # artifact -> file, + capability descriptor
│   │   ├── base.py           #   Target protocol + Capabilities
│   │   ├── l5x/              #   writer AND reader (round-trip)
│   │   ├── ccw/              #   Micro800 (.7z exchange)
│   │   └── micrologix/       #   .RSS + ASCII symbol DB
│   │
│   ├── cli/                  # p2plc build | sim | inspect | convert | targets
│   └── gui/                  # Flet app — a view over the same API the CLI uses
```

### 4.3 Dependency direction

`ir/` imports nothing from this project. `frontend/`, `generators/`, `sim/` and
`targets/` depend on `ir/` and on abstractions, not on each other. `gui/`
depends on the same public API as `cli/`. Nothing depends on `gui/`.

This is what makes every generator, every target and the simulator testable with
no GUI present, and what makes the simulator reusable as a test oracle rather
than a bolted-on feature.

### 4.4 SOLID application

- **Single responsibility** — one job per package, one reason to change.
  `sim/` changes for scan semantics; `targets/l5x/` changes for schema
  revisions. Never for the same reason.
- **Open/closed** — a new language is a new directory under `generators/`; a new
  controller family is a new directory under `targets/`. Neither edits existing
  code. Registries are the extension points.
- **Liskov** — every generator honours one contract (IR in, artifact out,
  diagnostics out); every target honours another (artifact in, file out).
  A target that cannot do something reports it through its capability
  descriptor rather than lying or crashing.
- **Interface segregation** — three small protocols (`Generator`, `Target`,
  `Instruction`), not one god-interface.
- **Dependency inversion** — per 4.3.

### 4.5 Design patterns

**Used, because they earn their place:** Strategy (generator/target selection),
Abstract Factory (producing a coherent generator + target set for a requested
output), Builder (assembling L5X documents and IR programs), Composite (the IR
tree), Interpreter (the simulator over IR), Registry (IEC standard library and
vendor packs), Adapter (vendor packs adapting IEC vocabulary to a controller's
real instruction set).

**Deliberately not used:** the GoF **Visitor** class hierarchy — its purpose is
double-dispatch in languages without sum types, and Python 3.14's structural
pattern matching does that more readably. A `Visitor` base class plus `accept()`
on every node would be ceremony that makes the code worse. Likewise
**Singleton** — module-level registries are the Python idiom. Patterns are used
where they help, not for appearance.

---

## 5. The DSL

### 5.1 Worked example — the complete language

```python
from p2plc import (
    BOOL, INT, TIME, TON, CTU, R_TRIG,
    INPUT, OUTPUT, INTERNAL, RETAIN, plc_program, routine, ST, LD,
)

# module scope = controller-scoped tags (global across programs)
E_Stop_Healthy: BOOL = INPUT(di=0, doc="Safety chain, True = healthy")

@plc_program(name="Conveyor", doc="Conveyor start/stop with seal-in and jam timer")
class Conveyor:
    # class scope = program-scoped tags
    start_btn:  BOOL = INPUT(di=1,  doc="Start PB (NO)")
    stop_btn:   BOOL = INPUT(di=2,  doc="Stop PB (NC, wired inverted)")
    motion_ok:  BOOL = INPUT(di=3,  doc="Shaft proximity sensor")
    run_motor:  BOOL = OUTPUT(do=0, doc="Motor contactor")
    jam_lamp:   BOOL = OUTPUT(do=1)

    sealed:     BOOL = INTERNAL(initial=False)
    part_count: INT  = RETAIN(initial=0, doc="Survives power cycle")

    edge:  R_TRIG = INSTANCE()
    jam:   TON    = TIMER(preset=TIME(s=5))
    parts: CTU    = COUNTER(preset=100)

    @routine(language=ST, doc="Seal-in latch")
    def latch(self):
        """Seal-in: start latches, stop breaks, E-stop is authoritative."""
        self.edge(CLK=self.start_btn)
        self.sealed = (self.edge.Q | self.sealed) & self.stop_btn & E_Stop_Healthy
        self.run_motor = self.sealed

    @routine(language=ST, doc="Jam detection")
    def jam_detect(self):
        """Motor commanded but not turning within 5s => jam."""
        self.jam(IN=self.run_motor & ~self.motion_ok, PT=TIME(s=5))
        self.jam_lamp = self.jam.Q

    @routine(language=LD, doc="Part counting")
    def count(self):
        self.parts(CU=self.edge.Q & self.sealed, R=False, PV=100)
        self.part_count = self.parts.CV
```

### 5.2 Surface decisions and their justification

- **Module scope = controller-scoped; class scope = program-scoped.** Maps
  exactly onto Logix's controller-scoped vs program-scoped tags, so the IR needs
  no separate namespacing concept.
- **`di=1` / `do=0` — logical channels, never vendor addresses.** The DSL says
  "digital input 1"; the *target* decides that means `Local:1:I.Data.1` (Logix),
  `_IO_EM_DI_01` (Micro800) or `I:0.0/1` (MicroLogix). A program written once
  retargets across all three families without edits. This is the single most
  important surface decision.
- **`&`, `|`, `~`, `^` rather than `and`, `or`, `not`.** Python's boolean
  operators short-circuit; PLC logic is evaluated unconditionally every scan.
  Accepting `and` would silently produce logic that differs from the
  controller's. `and`/`or`/`not` are therefore *rejected with an explanation*.
- **FB instances are typed tags** (`jam: TON`) — matches IEC, where an FB
  instance is a declared variable with retained state.
- **`INSTANCE()`** marks FB instantiation where an initialiser is meaningless;
  `TIMER(preset=…)` / `COUNTER(preset=…)` where it is not.
- **`TIME(s=5, ms=500)` — never `T#5s`.** This is a hard syntactic constraint,
  not a style preference: `#` begins a comment in Python, so the IEC time
  literal `T#5s` is unparseable as Python source. The DSL therefore uses a
  constructor, and the **ST generator emits the IEC form** `T#5s`. Same for
  `TIME` in any target that wants it.
- **`doc=` on tags, docstrings on routines.** Tag docs have no Python idiom that
  a static analyser can associate reliably; routine docs use docstrings.

### 5.3 Rejected constructs

| Construct | Reason |
|---|---|
| `and` / `or` / `not` | Short-circuit semantics; PLC logic is unconditional |
| `while` / `repeat` on net targets | LD/FBD cannot express iteration |
| `try` / `except` / `raise` | No exception mechanism in a scan |
| `lambda`, closures, nested `def` | No closures or dynamic dispatch in IEC |
| `import` other than `p2plc` | Arbitrary code has no PLC meaning |
| `getattr` / `setattr` / `*args` / `**kwargs` | Dynamic access is not statically resolvable |
| Recursion | Unbounded stack; no PLC equivalent |
| Comprehensions, generators, `yield` | No lazy evaluation in a scan |
| `global` / `nonlocal` / `with` / `async` | No counterpart |
| Implicit narrowing (`INT`→`SINT`, `REAL`→`INT`) | IEC permits only widening implicitly |
| Loop bounds not statically known | Scan time must be bounded and provable |

Every rejection carries a source span **and a fix suggestion**. The diagnostic
for `and` reads: *"use `&` for logical AND; PLC logic does not short-circuit."*

### 5.4 Frontend security property

**The frontend parses the DSL with `ast` and never executes it.** A malformed or
hostile `.py` file cannot run arbitrary code during translation. `BOOL` and
`T#5s` are recognised **syntactically** as DSL vocabulary, not evaluated as
objects. Source spans come for free, which is what makes precise diagnostics
possible.

---

## 6. The IR

Immutable, slotted, fully typed dataclasses.

```python
@dataclass(frozen=True, slots=True)
class Tag:
    name: str; type: IecType; kind: TagKind      # INPUT|OUTPUT|INTERNAL|RETAIN|CONST
    channel: int | None                          # logical I/O channel; target maps it
    initial: Const | None; doc: str | None; span: SourceSpan

@dataclass(frozen=True, slots=True)
class Routine:
    name: str; language: Language; body: tuple[Stmt, ...]
    doc: str | None; span: SourceSpan

@dataclass(frozen=True, slots=True)
class Pou:
    name: str; kind: PouKind                     # PROGRAM|FUNCTION_BLOCK|FUNCTION
    tags: tuple[Tag, ...]; routines: tuple[Routine, ...]; doc: str | None

Stmt = Assign | FbInvoke | If | Case | For | Return | Exit
Expr = Ref | Lit | Unary | Binary | Call | Member
```

**Immutability is load-bearing.** Round-trip equivalence becomes `ir1 == ir2`
with no custom comparator. The simulator cannot corrupt the model it interprets.
Generators cannot mutate shared state behind each other. Nodes are hashable,
which makes trace comparison and caching trivial.

**No temporaries in the source IR.** `self.sealed = (a.Q | b) & c & d` remains a
fully-typed expression *tree*. Linearising it into temp tags is a net-target
concern (section 7), not an IR concern. Keeping it out of the IR is what lets
the ST and Python generators emit the expression naturally rather than a temp
chain.

---

## 7. Derived views

### 7.1 Net view (LD, FBD)

Two stages; the first is the one that matters.

**1. Linearisation.** Net languages have no expression temporaries — a coil
takes one condition. Expression trees flatten into compiler-generated temp tags:

```python
self.sealed = (self.edge.Q | self.sealed) & self.stop_btn & E_Stop_Healthy
# becomes
_t0 = self.edge.Q | self.sealed        # generated temp
_t1 = _t0 & self.stop_btn
self.sealed = _t1 & E_Stop_Healthy
```

Temps are introduced only where an expression nests past a depth threshold, or
where a subexpression is used more than once (common-subexpression elimination,
so `edge.Q` is read once). They are marked compiler-generated in the IR, so the
GUI can hide them and the L5X writer can place them in routine-local scope.

**2. Lowering.** Each assignment becomes a net (condition → coil).
`If`/`Elsif`/`Else` becomes branch permissives — each branch's nets ANDed with
its condition and the negations of all prior branches. FB calls become block
instructions placed ahead of the rungs consuming their outputs.

Two emergent properties worth stating: **ordering is preserved**, because
Logix's last-write-wins for repeated coils matches sequential assignment
exactly; and **`For` is rejected for net targets** as a capability check, not a
special case.

FBD shares the linearisation and differs only in lowering.

### 7.2 Step view (SFC) — DSL deferred

SFC is reachable only on the L5X target, which cannot currently be tested.
Designing its surface now would mean designing blind against an unexercisable
target. **The SFC DSL is therefore deferred to sub-project 2 or later.** The IR
carries a step/transition view from the start so nothing is precluded; only the
authoring syntax is deferred until it can be validated.

---

## 8. Simulator

### 8.1 Scan semantics

```
every scan_ms:
  1. LATCH INPUTS    physical DI/AI  ->  input image
  2. EXECUTE         programs in declared order, routines in declared order
  3. WRITE OUTPUTS   output image    ->  physical DO/AO
```

- **Input latching** — a tag read mid-scan sees the scan-start value. A naive
  simulator would hide double-read bugs that bite on real hardware.
- **Output latching** — writes land at scan end, as a real output image does.
- **Virtual clock** — time never comes from the wall clock; `scan_ms` advances a
  virtual timer. Runs are deterministic and reproducible.
- **FB state retention** — timer/counter instances persist across scans.
- **`RETAIN`** survives `power_cycle()`; everything else resets to initial.
- **First-scan flag** exposed as an expression (IEC `__INIT`, Rockwell `S:1/15`).
- **Forcing** — `plc.force(tag, value)` overrides program writes like a real
  forces table; `unforce` releases.

### 8.2 API

```python
with SoftPLC(project, scan_ms=10) as plc:
    plc.force("Conveyor.start_btn", True)
    plc.run_scans(50)
    assert plc.tag("Conveyor.run_motor") is True

    plc.set_input("Conveyor.stop_btn", False)
    plc.run_scan()
    assert plc.tag("Conveyor.run_motor") is False

    assert plc.trace().at_scan("Conveyor.jam.Q", 512) is True
```

`trace()` captures every tag per scan so tests assert on **sequences** — "the
jam lamp came on exactly 5 scans after motion was lost" — which is how PLC logic
actually fails, and which endpoint assertions cannot catch.

### 8.3 The simulator is the verification oracle

| Generated | Verification |
|---|---|
| ST | parse emitted ST back → IR → simulate → compare traces |
| LD / FBD | read generated net back → IR → simulate → compare traces |
| Python (reverse) | simulate directly, compare against source IR |
| L5X | writer + reader round-trip → `ir1 == ir2` |

An **ST parser is required regardless**, because L5X stores Structured Text
routines as literal text — L5X→Python cannot work without one. It is not extra
scope for verification; it is the same work serving both directions.

Later, **RSLogix Emulate 500 provides an independent oracle** for the
MicroLogix backend — a separate implementation of the same semantics, which is
the only way to catch a shared misunderstanding between our simulator and our
generators.

---

## 9. Capability negotiation

```python
@dataclass(frozen=True, slots=True)
class Capabilities:
    languages: frozenset[Language]     # which languages this target accepts
    types: frozenset[IecType]          # which data types exist
    time_base_ns: int                  # finest timer resolution
    io_model: IoModel                  # TAG_BASED | DATA_TABLE | FIXED_CHANNEL
    supports_retain: bool
    vendor_packs: frozenset[str]
```

| | L5X (Logix 5000) | CCW (Micro800) | MicroLogix |
|---|---|---|---|
| Languages | LD, ST, FBD, SFC | LD, ST, FBD | LD only |
| I/O model | tag-based `Local:1:I.Data.1` | fixed channel `_IO_EM_DI_01` | data table `I:0.0/1` |
| Timer base | 1 ms | IEC `TIME` | 10 ms or 1 s |
| Retain | yes | yes | data tables retentive by default |

Export computes the **intersection** of what the program needs and what the
target supports, and reports the difference *before writing anything*:

```
$ p2plc build conveyor.py --target micrologix
error[E-CAP-002]: target 'micrologix' does not support Structured Text
  --> conveyor.py:31  @routine(language=ST)
  help: rewrite as ladder, or export with --target l5x

warning[W-CAP-011]: timer preset TIME(s=5, ms=50) lost precision
  --> conveyor.py:37  jam: TON = TIMER(preset=TIME(s=5, ms=50))
  note: micrologix time base is 1.0 s; nearest representable preset is 6 s
  help: use TIME(s=5) or TIME(s=6), or select a 0.01 s time-base timer
```

The second diagnostic is the class of bug that ruins real migrations — the
SLC→Logix tooling has exactly this order-of-magnitude timer hazard. Catching it
at translation time is a concrete payoff of the vendor-pack design, and is only
possible because the IR carries IEC `TIME` while the target declares its real
resolution.

---

## 10. Error handling

**User errors are values, not exceptions.** A `Diagnostic` carries a code,
severity, message, source span and help text, collected into a `DiagnosticSet`.
Exceptions are reserved for *our* bugs (invariant violations). The compiler's
contract: **no input produces a traceback.**

| Prefix | Domain |
|---|---|
| `E-SYN` / `W-SYN` | syntax and rejected constructs |
| `E-TYP` | type errors, illegal narrowing |
| `E-CAP` / `W-CAP` | target cannot express this; precision loss |
| `E-IR` | internal IR invariant violations — these are bugs |

**Files are written atomically:** generate fully in memory → validate → write to
a temp file → rename. A half-written `.L5X` or `.RSS` is a corrupt controller
project, which is not a failure mode worth risking.

---

## 11. Testing strategy

Six layers, ordered by leverage:

1. **Unit** — type inference rules; instruction semantics (each timer mode's
   edge behaviour).
2. **Golden** — generator output text, reviewed once then locked, with an
   explicit `--update-golden` path so drift is a conscious act.
3. **Property (hypothesis)** — `ir → ST → parse → ir'` equals `ir`;
   `ir → l5x → read → ir'` equals `ir`; `l5x → l5x'` idempotent; and the
   frontend never raises on arbitrary input. Immutability makes these `==`.
4. **Semantic equivalence** — simulate IR and regenerated IR, compare traces.
   This catches a generator that emits *valid but wrong* code, which golden
   tests never will.
5. **Conformance corpus** — realistic programs that must build for every capable
   target and simulate correctly: motor start/stop with seal-in, traffic-light
   sequencer, tank fill with hysteresis, PID loop, multi-step state machine,
   timer cascade. This is the acceptance suite, and also the demo material.
6. **External oracle** (later) — RSLogix Emulate 500 and CCW simulation, as
   independent implementations of the semantics.

Development is TDD throughout.

---

## 12. CLI

The CLI is the stable API surface, and is what fixes the core interface *before*
the GUI is written against it.

```
p2plc build   conveyor.py --target l5x -o out/
p2plc build   conveyor.py --target l5x --emit-as LD -o out/   # retarget the language
p2plc sim     conveyor.py --scan-ms 10 --force start_btn=1 --scans 50 --trace run_motor
p2plc inspect conveyor.py            # IR dump, tag table, capabilities, diagnostics
p2plc convert controller.l5x --to python -o out/
p2plc targets                        # every target and what it supports
```

`typer` for argument parsing, `rich` for diagnostic rendering.

**Language selection is two distinct things**, and conflating them would have
been a design bug:

- `@routine(language=ST)` declares the **authoring language** of a routine —
  which generator is used by default.
- `--emit-as LD` **retargets** routines into a different language. This is the
  original request's "translate Python to Ladder Diagram" made concrete, and it
  is subject to capability checks: `--emit-as ST --target micrologix` fails with
  `E-CAP`, because MicroLogix has no Structured Text.

---

## 13. Dependencies

**Runtime:** `lxml` (L5X parsing and XSD validation — the stdlib cannot validate
against a schema), `typer`, `rich`, `platformdirs` (preferences and recent-files
location), `tomli-w` (writing project/settings TOML; `tomllib` reads it, built
in).

**GUI:** `flet`.

**Dev:** `pytest`, `pytest-cov`, `hypothesis`, `syrupy`, `ruff`, `mypy`,
`pre-commit`, `pyinstaller`.

`pydantic` is deliberately **not** used for the IR — frozen dataclasses are
faster, immutable, and give structural equality for free, which the round-trip
tests depend on. Validation happens in the frontend, where the source spans are
and where good error messages can actually be produced.

---

## 14. GUI (cycle 6, sketch)

- **Top menu:** File (New, Open, Save, Save As, Recent, Exit) · Edit · View ·
  Tools · Options/Preferences · Help/About
- **Left nav panel**, collapsible: Project explorer (Programs, Routines, Tags,
  I/O map) and target list.
- **Centre:** tabbed code editor and PLC preview. The preview renders LD rungs,
  FBD blocks and SFC charts on Flet's `Canvas` — the ladder renderer reads the
  **same derived net view the LD generator uses**, so the picture and the export
  cannot disagree.
- **Right slide-out panels:** Diagnostics · Tag browser · Target capability
  inspector · Simulation controls (force table, scan trace, virtual clock).
- **Status bar:** active target, diagnostic count, simulated scan time.
- **Theming:** light/dark, Windows-fluent spacing and typography (per the
  Microsoft Windows design guidance), Windows file dialogs, recent files, DPI
  awareness.

---

## 15. Packaging

PyInstaller targeting Windows 11, one-folder (faster startup, easier
diagnosis), `--windowed`, with a version resource and icon.

**Known friction:** Flet requires its Flutter client binary bundled alongside
the Python code, which is why Flet ships its own `flet pack` wrapper around
PyInstaller and, in 1.0, a `flet build` path. PyInstaller will be driven through
Flet's supported route rather than by hand.

---

## 16. Risks

| # | Risk | Mitigation |
|---|---|---|
| R1 | `.L5X` importability cannot be verified locally — no Studio 5000 | Schema validation + round-trip locally; Logix Designer SDK 2.02 (already installed) automates verification the moment Studio 5000 is present; user is importer-of-record |
| R2 | `.RSS` and `.7z`/`.ccwsln` are undocumented binary formats | Empirical format study against vendor-produced sample files, as a budgeted spike |
| R3 | Flet has no first-party syntax-highlighting code editor | Cycle-1 spike; fallbacks: TextField + highlighted read-only preview, or webview-embedded editor |
| R4 | PyInstaller + Flet bundling | Cycle-1 hello-world packaging spike |
| R5 | MicroLogix is free Starter Lite — parts of ASCII and `.SLC` interchange are licence-gated | Verify exact capabilities of the free edition empirically before designing the MicroLogix backend |
| R6 | `uv` 0.7.19 cannot resolve 3.14.7 | `uv self update` as step 0 |

---

## 17. Sub-project roadmap

| # | Sub-project | Verifiable today? |
|---|---|---|
| 1 | **Core IR + DSL frontend + ST generator + soft-PLC simulator + CLI** (+ packaging and editor spikes) | yes — pure text, no proprietary formats |
| 2 | **L5X export + import**, and the **Python backend** (reverse) — closes the round-trip | schema-validated locally; importability needs Studio 5000 |
| 3 | **LD + FBD generators** (from the derived net view), **IL** (text only) | by simulation equivalence |
| 4 | **CCW / Micro800 backend** (`.7z` exchange) | once CCW is installed |
| 5 | **MicroLogix backend** (`.RSS` / ASCII symbol DB) | with RSLogix Emulate 500 as an independent oracle |
| 6 | **Flet GUI** | — |
| 7 | **PyInstaller packaging** (fleshed out from the cycle-1 spike) | — |

Running in parallel with sub-project 1: the **format-study spike** — install CCW
23, create a Micro800 project with one LD routine and one ST routine, export via
Export Device, and study the result alongside a few `.RSS` samples. This retires
the proprietary-format unknowns without blocking progress.

**The implementation plan covers sub-project 1 only.** Sub-projects 2–7 are
scoped here so the architecture is settled and nothing is precluded, but each
gets its own spec → plan → implementation cycle when it is reached, informed by
what the earlier cycles and the format study actually teach us.

---

## 18. Out of scope

- SFC **authoring DSL** (deferred to sub-project 2 or later; SFC is reachable
  only on the untestable L5X target).
- IL as a **controller artifact** (unavailable on every current Rockwell
  platform — IL is an IR output only).
- Code signing and installer packaging beyond a PyInstaller build.
- Controller communication, download, or online monitoring — this is an offline
  translation and simulation tool.
- Vendor targets beyond Rockwell (Siemens, Beckhoff, CODESYS) — the IR is
  vendor-neutral so these are *possible*, but none is planned.

---

## 19. Open items

| # | Item | Needed by |
|---|---|---|
| O1 | Exact MicroLogix backend target: `.RSS` binary write, or ASCII symbol DB only | sub-project 5 |
| O2 | Whether CCW's L5X support can carry any Micro800 routine content, or is tag-only | sub-project 4 |
| O3 | L5X schema revision to target (CCW rejects v31.01+; Logix 5000 would prefer current) | sub-project 2 |
| O4 | Whether Studio 5000 will be acquired — determines whether L5X is ever fully verifiable | sub-project 2 |
| O5 | Free Starter Lite's exact interchange limits | sub-project 5 |
