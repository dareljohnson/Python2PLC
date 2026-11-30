# Python2PLC — Cycle 2 design: the `.L5X` generator and the first vendor target

2026-09-23. The design for sub-project 2's export half: one `.L5X` written for a
Studio 5000 controller, the capability negotiation that arrives with the first target, and the
two gaps cycle 1 left for the cycle that has a caller for them. Approved in conversation on
2026-09-23; this document is the record of that approval, and the implementation plan follows it.

## 1. Purpose

`p2plc build conveyor.py --target l5x -o out/` writes one `.L5X` that a Studio 5000 controller
project can carry, and refuses — *before writing anything* — whatever the requested target cannot
express. Capability negotiation stops being a sketch in the design spec's §9 and becomes code; the
Studio 5000 pack becomes the first vendor pack rather than a hypothetical one.

The reverse direction (`.L5X` → Python), the reader that makes a round trip possible, and the
CCW/Micro800 and MicroLogix targets are cycle 3 and beyond. The cycle's edges are listed in §16.

## 2. What is new since the design spec was written

Five measurements in this repository, which this design depends on and does not repeat in full:

1. **`docs/rockwell-tooling-survey.md`** — no Rockwell product on this machine can validate a
   generated `.L5X`. RSLogix Micro opens `.RSS`/`.ACH`/`.SLC` and never `.L5X`; CCW reads `.L5X`
   only to import HMI tags for a PanelView 800 from a CompactLogix 5370 project; Studio 5000 is
   not installed and no FactoryTalk activation product exists. The Logix Designer SDK's own error
   taxonomy names `L5XContentNotSupportedNoVersion` among its failures.
2. **`docs/l5x-format-notes.md`** — the root element, the component order, the ST routine's
   structure, `true`/`false` booleans, and the absence of any published schema, each labelled
   E1 (vendor manual), E2 (a real exported file) or E3 (open).
3. **Found while designing this cycle, from the same manual (E1).** A timer instance is a tag of
   the **predefined structure** `TIMER` — the manual's data examples use
   `<Structure DataType="TIMER">` — so no Add-On Instruction is needed. Logix spells a timer's
   members with dots: `Watch_Tag[3].PRE` appears as an `IndicatorTag` operand (Chapter 6/11), and
   Chapter 9's "Neutral Text for Ladder Instructions" spells the instructions positionally with
   the tag first: `CTU(counter,preset,accum);`.
4. **Measured in the code.** No pass in `src/` emits a warning at all — there are zero call sites of `warning(...)`
   call sites — so the frontend's missing warning carrier (§11) has no producer today and this
   cycle gives it its first. And `p2plc/__init__.py` binds only `__version__`, so a program's own
   `from p2plc import BOOL, TON, plc_program` line is an `ImportError` under a real interpreter
   (§12).
5. **Read out of the real file while reviewing this design (E2), and it changed the design.** Three
   things the format notes had not recorded, because nothing had needed them yet:
   `<Program Name="…" MainRoutineName="MainRoutine" …>` — a program's task runs its *main routine*;
   `<Task Name="MainTask" Type="CONTINUOUS" …>` — uppercase, where the manual's prose writes
   "Continuous"; and `<Controller Use="Target" Name="…" ProcessorType="1769-L33ER" …>` — so `Use`
   is real, capitalized, and carries `Target` for the component being exported rather than
   `Context`.

Two amendments to the five above, both measured against the landed code rather than reasoned, and
each superseding one sentence of this document:

6. **A program's own import line is neither an `ImportError` nor an import.** Item 4 above and
   §12's opening sentence record a measurement taken before §12's decision, and both read as if the
   gap were still open. It is not: `src/p2plc/__init__.py` binds every name `dsl.__all__` holds, so
   `from p2plc import BOOL, TON, plc_program` resolves — measured, 64 names plus `__version__`. The
   more useful fact is the second half: **that line is never evaluated at all.** `frontend/loader.py`
   reads a program with `ast.parse` and no module under `src/` imports, `exec`s or `eval`s one, so a
   program is a description read syntactically and the question of what its import would do under a
   real interpreter does not arise — which is the same statement as §12's own "never executes what
   it reads". The cycle-1 amendments plan carries the stale sentence too
   (`docs/superpowers/plans/2026-09-22-python2plc-core-amendments.md:166`); it is a plan, and is left
   as history rather than corrected.
7. **A `<Line>` is one element per line of the routine's text** — 0-based and contiguous, an
   interior blank line an empty element rather than an absent one, and a trailing newline no line at
   all — which is `writer.py`'s `_line` and `_routine`, and is what a routine's text round-trips
   through. §6's bullet says "one element per non-empty line"; that word was never measured, and the
   numbering rule for N > 1 it rests on is §15's open item 3. §6 and §15 are unchanged and stand as
   written: this is the record of where the implemented rule differs from them, and of the direction
   the difference goes — the corpus holds no interior blank line, so nothing in the goldens exercises
   the empty-element half.

8. **§4's opening sentence "Neither imports the other here" is false of the landed tree, and is
   contradicted by its own next sentence.** `targets/base.py` and `targets/l5x/__init__.py` import
   `generators/base.py` and `generators/dialect.py` — the two protocol modules §4 then names as the
   one shared abstraction — so the packages do have a directed edge. The operative rule is §4's
   second sentence ("`targets/` imports `generators/base.py` and `generators/dialect.py` only —
   protocols, never `generators/st.py`"), and `tests/test_boundaries.py` asserts exactly that edge
   set. §4 is left as written, per this section's practice of recording superseded sentences here
   rather than rewriting the section under review.

9. **The enable row is settled, not open, once 1756-RM003K is in hand.** The July 2008 *General
   Instructions* manual (supplied 2026-11-29) prints the structured-text form of each instruction:
   the enable is a member assignment before an unconditional call (`TONR_01.TimerEnable := …;
   TONR(TONR_01);`, p.119; the counter and one-shot forms on pp.139 and 98). The pack therefore maps
   `TON`→`TONR`, `TOF`→`TOFR`, `CTU`→`CTUD`, `R_TRIG`→`OSRI` and `F_TRIG`→`OSFI`, and the corpus's
   `conveyor` and `timers` cases now produce documents. §8's "open" outcome was the correct one
   without that manual; it is superseded here, and the refusals that remain (`ET`, `CTD`, `CTUD`,
   `SR`, `RS`, the conversions and `MIN`/`MAX`/`LIMIT`/`SEL`) are listed in `docs/l5x-format-notes.md`
   with the evidence that keeps them refused.

## 3. Acceptance: how we will know it is right

The decision, taken deliberately and recorded here: **the manual, structural tests and the
simulator.** Cycle 2 does not build a second implementation to compare against (that is a reader,
and a reader is cycle 3), and no product on this machine can check the file.

Concretely, "done" means:

- every claim about the emitted document is traceable to a labelled source in
  `docs/l5x-format-notes.md`, extended by this cycle;
- the structural test (§13.3) passes on every corpus case, asserting the document against the
  manual's own tables;
- golden `.L5X` artifacts are approved once and locked byte-for-byte;
- the corpus's existing `.st` goldens are unchanged, proving the refactor in §4 did not move IEC
  behaviour;
- `uv run pytest -q`, `uv run ruff check .` and `uv run mypy` are clean as they are at `4849625`.

What is **never** claimed, in code comments, documentation or the CLI's output: that a Rockwell
product accepts the file. `docs/l5x-format-notes.md` §"What is still open" stays open, and the
four items there are the ones this cycle cannot close. A test that asserts our reading of the
manual is not evidence that Logix Designer shares it, and the tests say so in their own docstrings.

## 4. Architecture

The design spec's §4.2 already names the packages; this cycle fills them in.

```
src/p2plc/
  ir/needs.py            NEW  Requirement: what a program needs of a target.
                              A derived view like net.py/step.py, and target-free.
  generators/base.py     ~    Artifact and Generator unchanged; + Dialect protocol.
  generators/dialect.py  NEW  IecDialect — today's spellings, the default.
  generators/st.py       ~    traversal parameterized by a Dialect; gains
                              emit_routine(project, pou, routine, dialect) -> str,
                              emit() keeping today's per-POU file behaviour.
  targets/base.py        NEW  Capabilities (spec §9 verbatim), IoModel, Target protocol.
  targets/negotiate.py   NEW  Requirement × Target -> DiagnosticSet. Pure; no I/O.
  targets/__init__.py    NEW  TARGETS registry: register, target_for, available_targets.
  targets/l5x/__init__.py NEW  the Studio 5000 pack, registered on import.
  targets/l5x/capabilities.py NEW  its Capabilities descriptor and identifier policy.
  targets/l5x/dialect.py NEW  LogixDialect.
  targets/l5x/writer.py  NEW  the document builder; total, pure, deterministic.
  build.py               NEW  the composition root.
  frontend/compiler.py   ~    the success value carries diagnostics.
  cli/main.py            ~    build --target, and the `targets` command.
docs/l5x-format-notes.md ~    extended from the manual's Tags, Programs, Controller and
                              Task chapters, and from 1756-PM003 for the ST dialect.
```

**Dependency direction.** The design spec's §4.3 says `generators/` and `targets/` depend on `ir/`
and on abstractions, not on each other. Neither imports the other here. `build.py` is the
composition root that knows both, exactly as `cli/` knows the public API. The one shared
abstraction is `Dialect`, which lives in `generators/` beside the traversal it parameterizes and
carries no logic; `targets/l5x/dialect.py` implements it. `targets/` imports `generators/base.py`
and `generators/dialect.py` only — protocols, never `generators/st.py`. This is a deliberate,
minimal reading of §4.3: an abstraction both sides may name is the extension point, and the
concrete traversal stays behind it.

**Protocols.**

```python
class Dialect(Protocol):
    """How one target spells the parts of Structured Text that differ between targets."""
    def invoke(self, fb_name: str, instance: str, args: Sequence[tuple[str, str]]) -> str: ...
    def member(self, fb_name: str, instance: str, member: str) -> str: ...
    def time_literal(self, ns: int) -> str: ...
    def comment(self, text: str) -> str: ...

@dataclass(frozen=True, slots=True)
class ControllerFacts:
    """What only the user knows about the controller the file is for."""
    processor: str | None = None          # becomes ProcessorType, when given

class Target(Protocol):
    """One controller family: what it can do, how it spells things, and how it writes a file."""
    name: str
    capabilities: Capabilities
    dialect: Dialect
    def identifier(self, raw: str) -> str: ...
    def naming_diagnostics(self, project: Project) -> DiagnosticSet: ...
    def write(
        self,
        project: Project,
        texts: Mapping[tuple[str, str], str],   # (program name, routine name) -> its ST
        facts: ControllerFacts,
    ) -> Artifact: ...
```

`texts` is keyed by the pair that names a routine, because a routine is what the L5X document
contains and two programs may each have a `run`. `ControllerFacts` is deliberately one optional
field and not a general options bag: a target that needs nothing ignores it, and it exists because
`ProcessorType` is a fact we cannot derive and must not invent (§6).

`Target.write` is **total**: it cannot fail for a user's reason. Every user-facing failure is
decided by `negotiate` before any generation happens, which is the design spec's §9 requirement
stated as a type rather than a convention. A failure inside `write` is an `E-IR` bug, not a
diagnostic about the user's program.

`Dialect` is deliberately narrow: FB invocation, FB member spelling, TIME spelling, comments. The
two dialects share everything else — IF/CASE, assignment, arithmetic, literals, comparisons — in
cycle 2. If `docs/l5x-format-notes.md`'s PM003 work (§8) shows a fifth divergence, `Dialect` grows
one method and `IecDialect` implements it as today's behaviour, so the IEC corpus goldens stay
pinned.

## 5. Data flow

For `p2plc build conveyor.py --target l5x -o out/`:

1. `compile_file` → `Compiled(project, frontend diagnostics)` (§11).
2. `ir/needs.py` derives the `Requirement` from the IR: the languages the routines use, the data
   types the tags and expressions use, the finest `TIME` granularity the program depends on, and
   whether any tag binds I/O.
3. `target_for("l5x")` → the Studio 5000 pack (`E-CAP-004` if there is no such target, listing
   what there is). `negotiate(requirement, target)` → a `DiagnosticSet`. **Errors stop here**,
   before a single line of output exists.
4. Per routine, `generator.emit_routine(project, pou, routine, target.dialect)` → that routine's
   Structured Text in the target's spelling.
5. `target.write(project, texts, ControllerFacts(processor=…))` → one
   `Artifact("Conveyor.L5X", Language.ST, xml)`. `--processor TYPE` is the one new command-line
   option — an addition to the design spec's §12 sketch, which does not anticipate a fact only the
   user knows. When given it becomes the controller's `ProcessorType`, and when it is absent the
   attribute is left out rather than guessed (§6).
6. The CLI writes it atomically through the code path cycle 1 already has, and prints the
   frontend's diagnostics and the negotiation's warnings to stderr **without failing** — the exit
   code stays 0 when the program was translated and 1 when the user's program was at fault.
   Warnings never change an exit code.

`--language ST` on its own keeps today's behaviour byte-for-byte: one `.st` file per POU, IEC
dialect, its goldens untouched.

## 6. The document

```xml
<?xml version="1.0" encoding="UTF-8"?>
<RSLogix5000Content SchemaRevision="1.0" SoftwareRevision="30.00"
                    TargetName="Conveyor" TargetType="Controller" ContainsContext="false">
 <Controller Use="Target" Name="Conveyor" [ProcessorType="1769-L33ER"]>
  <Tags> …controller-scope tags… </Tags>
  <Programs>
   <Program Name="Conveyor" MainRoutineName="run">
    <Tags> …program-scope tags… </Tags>
    <Routines>
     <Routine Name="run" Type="ST">
      <Description><![CDATA[ …routine doc… ]]></Description>
      <STContent>
       <Line Number="0"><![CDATA[ …one line of ST… ]]></Line>
      </STContent>
     </Routine>
    </Routines>
   </Program>
  </Programs>
  <Tasks>
   <Task Name="MainTask" Type="CONTINUOUS" Priority="10">
    <ScheduledPrograms><ScheduledProgram Name="Conveyor"/></ScheduledPrograms>
   </Task>
  </Tasks>
 </Controller>
</RSLogix5000Content>
```

Five decisions in the skeleton, and one omission:

- **`SchemaRevision="1.0"` and `SoftwareRevision="30.00"` are constants in the pack**, spelled
  from the real exported file (E2) rather than chosen by us. They are always emitted: the SDK's
  `L5XContentNotSupportedNoVersion` names version-less content as a failure, so declaring is not
  optional. *Which* value a given Logix Designer accepts stays format-notes open item 2.
- **`Use="Target"` on `<Controller>`**, and no `Use` on `<Program>` — both as the real file has it
  (E2). The manual's attribute table documents the attribute and its two values in prose ("context
  or target", E1); the file shows the spelling and which element carries it.
- **`MainRoutineName` names the first routine in declaration order.** A program's task runs its
  *main routine*; without the attribute a program imports and executes nothing, which is the same
  failure as the missing task below. Declaration order is the order the simulator runs routines in,
  so the two agree by construction. If that first routine is one the target refuses, the build has
  already failed in negotiation, so a `MainRoutineName` never points at a routine that is not there.
- **`<Tasks>` is emitted, with one continuous task, scheduling every program in declaration
  order.** A Logix program that no task schedules does not run, so a file without `<Tasks>` is a
  program that imports and does nothing. `Type` is **`CONTINUOUS`, uppercase** — the real file's
  spelling (E2) against the manual's prose, which writes it "Continuous" (E1). This is the one
  place in the cycle where the two evidence classes disagree on a literal, and the file wins:
  it is the artifact a product wrote. `Type="CONTINUOUS"` is also the choice that invents least,
  since a periodic task would force a `Rate` in microseconds that nothing in the IR knows. The
  manual allows only one continuous task.
- **`<Line Number="N">` is 0-based and contiguous, one element per non-empty line** of that
  routine's ST. Every concrete example in the manual shows `Number="0"` and none shows a second
  line, so the rule for N > 1 is assumption, not evidence; it is recorded as such in the notes.
- **`ExportDate` and `ExportOptions` are omitted.** Both appear in the real file; neither is
  required by anything this machine can test, and `ExportDate` would make golden artifacts
  nondeterministic. Recorded as omissions with their reason, not as oversights. The same goes for
  the real controller element's `ProcessorType`, `MajorRev`, `MinorRev`, `TimeSlice`,
  `ProjectCreationDate` and `LastModifiedDate`: hardware and firmware facts, of which only the
  processor is one a user can state. `--processor` supplies it, and when it is absent the attribute
  is left out rather than filled with a plausible-looking controller that the user may not own.
  Whether a controller element without `ProcessorType` imports is open (E3), and that open item is
  the price of not inventing hardware.

The artifact is named `<ControllerName>.L5X`, uppercase extension, as a Logix export is.
`Artifact.language` is `Language.ST`: the container carries ST routines in cycle 2. When one
document can carry routines in several languages — SFC and LD are cycle 3's — that field stops
being accurate, and cycle 3 changes it to a set rather than leaving a lie in place.

## 7. Mapping

| IR | L5X |
|---|---|
| `Project.tags` | `<Controller><Tags>` |
| `Pou.tags` | `<Program><Tags>` |
| `Pou` (kind `PROGRAM`) | `<Program>`, with `MainRoutineName` naming its first routine; every `Pou` scheduled by `MainTask` |
| `Routine.language == ST` | `<Routine Type="ST">` |
| `Routine.doc`, `Tag.doc` | `<Description><![CDATA[…]]></Description>` |
| `Tag(initial=…)`, atomic or array | `<Data Format="Decorated">` with `<DataValue DataType=… Radix=… Value=…/>` |
| `FbInstanceType("TON")`, `("TOF")` | `DataType="TIMER"` — a predefined structure, not an AOI |
| `FbInstanceType("CTU")`, `("CTD")`, `("CTUD")` | `DataType="COUNTER"` |
| `ArrayType` | `Dimensions="4"` on the `<Tag>` |
| `TimeType` tag | `DataType="DINT"`, milliseconds, with `W-CAP-012` |
| `IoBinding` | a plain `TagType="Base"` tag plus `W-CAP-013` (§9) |

Tag attributes emitted: `Name`, `TagType="Base"`, `DataType`, `ExternalAccess="Read/Write"`, and
`Constant="false"` for non-constants. `Radix` is a display preference and is omitted.

## 8. The dialect, and the research that must precede it

The XML is the easy half. Logix spells the contents of the CDATA differently from IEC, and a
document whose XML is right and whose Structured Text is IEC-flavoured is the worst artifact this
cycle could produce: it parses, and the routine behind it does not compile. We cannot test for
that here, so the dialect is written from the vendor's own manual and nothing else.

Established already, from 1756-RM014D (E1): an FB instance is a tag of a predefined structure, so
`TON`/`TOF` become `TIMER` and `CTU`/`CTD`/`CTUD` become `COUNTER`; timer members are spelled with
dots (`.PRE` seen in a documented operand); instruction invocation is positional with the tag
first (`CTU(counter,preset,accum);` in the neutral-text table).

**Cycle 2's first task is therefore research, not code**: extend `docs/l5x-format-notes.md` from
**1756-PM003** (the Logix 5000 Structured Text programming manual — the same free literature
library as 1756-RM014D) with the timer and counter instruction syntax in Structured Text, the
complete member set for `TIMER` and `COUNTER`, and how a preset is written (milliseconds, DINT).
Labelled E1, with page numbers. The `LogixDialect` is then written from that text,
`IecDialect` being the control that proves the mapping is a mapping and not a rewrite.

**Mapping by inference is not permitted.** Anything the manual does not settle is refused with
`E-CAP-003` and a help line naming the reason, rather than emitted on a guess.

## 9. I/O bindings

A tag-based target wants `TagType="Alias"` with `AliasFor="Local:1:I.Data.3"`, and the manual
documents `AliasFor` (E1). But the module and slot cannot be derived from `di=0`: the DSL names a
logical channel, not a chassis position, and there is no module catalogue here to consult.

So an I/O-bound tag is emitted as a plain `TagType="Base"` tag, the intent is recorded in its
`<Description>`, and `W-CAP-013` says exactly what happened: *bound to channel DI 0, emitted as an
unbound controller tag — alias it to a module tag in Logix Designer*. Synthesizing
`Local:0:I.Data.N` was the alternative and is rejected: a wrong alias is a wrong program that looks
right, which is the same class of error as the IEC-flavoured ST this design refuses. When a pack
can be told the chassis layout — a later cycle's option, not this one's — the alias becomes
derivable and the warning stops.

## 10. Diagnostics

One pure function, `negotiate(requirement, target) -> DiagnosticSet`, produces every
target diagnostic, so every failure is decided before output exists.

| Code | Severity | Raised when |
|---|---|---|
| `E-CAP-001` | error | this build has no generator for the language (cycle 1, unchanged) |
| `E-CAP-002` | error | the target does not support the routine's language (design spec §9's own example) |
| `E-CAP-003` | error | the target cannot express it: `TP`, `R_TRIG`, `F_TRIG`, `SR`, `RS`; a structure initial value; a type with no counterpart; a preset past DINT-millisecond range (≈24.9 days); a construct the dialect cannot yet spell |
| `E-CAP-004` | error | no such target; the help lists `available_targets()`, as `E-CAP-001` lists languages |
| `W-CAP-011` | warning | a `TIME` value lost precision on a 1 ms base |
| `W-CAP-012` | warning | a `TIME` tag retyped as `DINT` milliseconds |
| `W-CAP-013` | warning | an I/O-bound tag emitted unbound (§9) |
| `W-CAP-014` | warning | a name was sanitized for Logix's identifier rules |

`W-CAP-011` and `W-CAP-012` can both fire on one tag: one says the value changed, the other that
the type did. `W-CAP-014` is raised by comparing `target.identifier(raw)` with `raw` — one policy,
read from two places, so no state can diverge.

## 11. The frontend's warning carrier

Measured: no pass emits a warning today, so `compile_source`'s `Ok(project)` drops nothing that
exists yet — but the contract is wrong, and this cycle's `W-CAP-011` is its first real producer.

`compile_source` and `compile_file` return `CompileResult[Compiled]`, where
`Compiled(project: Project, diagnostics: DiagnosticSet)`. `build.py` merges those diagnostics with
`negotiate`'s, and the CLI prints warnings on a successful build. Warnings don't affect the exit
code. The GUI's editor preview — cycle 6, where the gap was first expected to bite — inherits a
contract that already works.

## 12. The vocabulary names

Measured: `p2plc/__init__.py` binds only `__version__`. Every program in cycle 1's corpus writes
`from p2plc import BOOL, INPUT, OUTPUT, plc_program, routine, ST`, and every one of those names is
an `ImportError` under a real interpreter — the block and function names the gap note mentions are
one part of it, not the whole.

**Decision: bind them, so the documented claim becomes true.** A new `dsl/vocabulary.py` binds
every block name in `FB_PARAMS` and every function name in `STD_FUNCTIONS` to an inert marker
object; `dsl/__init__.py` and `p2plc/__init__.py` export the vocabulary, tables and names together.
The completeness test in §13.5 asserts that every name in the vocabulary tables is bound in both
modules, so the binding cannot silently fall behind the tables.

What this does *not* promise: execution semantics. The names exist so that an editor or `mypy` can
resolve them and so a program's own import line resolves; the frontend still resolves them
syntactically and never executes what it reads. The docstring in `dsl/__init__.py` is corrected to
say precisely that, replacing the sentence that currently claims one thing while the package does
another.

The alternative — change the docstring and defer — was rejected because it leaves a documented
capability untrue for four more cycles to save a few lines.

## 13. Testing

The design spec's §11 layers, made concrete for this cycle. TDD throughout, as in cycle 1.

1. **Unit.** The dialect's member and invocation mapping for each FB; `TIME` → milliseconds
   including the sub-millisecond case and the DINT-range boundary; `identifier` (40-character
   limit, leading digit, reserved spellings); CDATA and XML escaping (`]]>`, `&`, `<`, non-ASCII);
   determinism — two runs of the same project are byte-identical.
2. **Negotiation, table-driven.** One case per code in §10, constructed from IR where the frontend
   cannot produce the construct (a `TP` instance, a structure initial value).
3. **Structure — the acceptance suite.** `tests/targets/test_l5x_structure.py` runs **every corpus
   case** through the L5X target and asserts the document against the manual's tables: the
   component order; the required attributes; one `<Routine Type="ST">` per routine; `<Line>`
   numbering contiguous from 0; every tag reachable in `<Tags>`; every program carrying a
   `MainRoutineName` that names a routine the document actually contains; `MainTask` scheduling
   every program, with `Type="CONTINUOUS"`. Its docstring states what it is — our reading of the
   manual and of one real file, not a vendor check.
4. **Golden, and the regression pin.** Byte-exact `.L5X` per corpus case, approved through the
   existing `approve.py` extended to take a target. The corpus's existing `.st` goldens must be
   **unchanged** by the `generators/st.py` refactor; that pin is what makes the Dialect change safe.
5. **Completeness.** Every block in `FB_PARAMS` is either mapped by the L5X pack or refused by
   name, and the test names whatever is neither. Every vocabulary name is bound in `p2plc` and
   `p2plc.dsl`. Both follow cycle 1's reference-table test, which fails naming the missing entry.
6. **Property.** Hypothesis: for any program the frontend accepts, `write` neither raises nor emits
   XML that `ElementTree` rejects.

Layers 3 and 4 of the design spec's §11 — round trip and semantic equivalence — need a reader and
therefore stay in cycle 3. Layer 6 needs a Rockwell product. Both are absent here by decision, and
this document says so rather than leaving them looking skipped.

## 14. Alternatives considered

- **A self-contained `generators/l5x.py`** that walks the IR itself with Logix rules: zero
  regression risk to cycle 1, but two traversals that can disagree, and it turns the "five
  languages and three targets, not fifteen traversals" orthogonality into N×M. Rejected.
- **Wrapping the ST we already emit** without a dialect: the smallest cycle 2, and it would ship a
  file that imports with routines that do not compile, untestably. Rejected as the one approach
  that is confidently wrong.
- **`lxml` for the writer**, as the design spec's §13 dependency list anticipated. Rejected for
  this cycle: the writer emits deterministic text and checks its own well-formedness with the
  standard library, and there is no schema on this machine to validate against. `lxml` arrives
  with the reader in cycle 3, where parsing is the point. Recorded as a deliberate deviation from
  §13.
- **Synthesizing an I/O alias** (§9) and **changing the docstring instead of binding names** (§12):
  each rejected above, with the reason.

## 15. Open items and risks

1. **The ST dialect rests on one manual.** If 1756-PM003's syntax differs from what the neutral-text
   table implies, the dialect is wrong in a way no test here can see. Mitigation: write it only
   from the manual, refuse what the manual does not settle, and record the pages.
2. **The revision constants** (`1.0`, `30.00`) are borrowed from one exported file. Format-notes
   open item 2 stays open; a wrong value is a plausible cause of an import failure we cannot
   observe.
3. **`<Line>` numbering for N > 1** is assumption, not evidence (§6).
4. **`ProcessorType` is present only when `--processor` says so**, and whether a controller element
   without it imports is open. The alternative — writing a plausible controller the user may not
   own — would have made the file look more complete and be less honest (§6).
5. **Naming rules** for controller, program and tag names are implemented from Logix's documented
   identifier limits plus `W-CAP-014`; the reserved-word list is the part most likely to be
   incomplete, and it fails safe — a sanitized name is a warning, never silent.
6. **O3 and O4 of the design spec stay open**, and O4 is the user's decision, not this cycle's: the
   only routine-level proof is Studio 5000 with FactoryTalk activation.

## 16. Non-goals

The `.L5X` reader and the reverse direction, and therefore every round-trip or semantic-equivalence
test; the LD, FBD, SFC and IL generators and `--emit-as` retargeting; the CCW/Micro800 and
MicroLogix packs; `ir/net.py` and `ir/step.py`; the SFC authoring DSL; the Flet GUI; `lxml`;
Studio 5000 or CCW validation; and, within the document, `<Modules>`, `<DataTypes>`,
`<AddOnInstructionDefinitions>`, `<Comments>`, `<EngineeringUnits>`, `Radix`, produced and consumed
tags, trends and watch lists.
