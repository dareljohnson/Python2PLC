# Cycle 2 — the `.L5X` generator and the Studio 5000 target pack: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `p2plc build conveyor.py --target l5x -o out/` writes one `.L5X` document in the Logix spelling, refusing — before any file exists — whatever the target cannot express.

**Architecture:** The Structured Text traversal in `generators/st.py` is parameterized by a `Dialect` (IEC today, Logix from the pack); `targets/l5x/` holds capability negotiation data, the Logix dialect and a total, deterministic XML writer; `build.py` is the composition root that knows both halves and merges their diagnostics. `generators/` and `targets/` never import each other.

**Tech Stack:** Python 3.14.7, `uv`, typer, rich; standard-library `xml.sax.saxutils` and `xml.etree.ElementTree` for escaping and the writer's self-check (no `lxml` — design §14); pytest, hypothesis, ruff, mypy strict.

**Spec:** `docs/superpowers/specs/2026-09-23-l5x-generator-design.md` (approved 2026-09-23). Read it with this plan; the plan argues from it and cites its sections as §N. Evidence for the format is `docs/l5x-format-notes.md`, cited as "the notes", with its labels E1 (vendor manual), E2 (a real exported file), E3 (open).

## Global Constraints

- Python `==3.14.*`, `uv run` for everything, `uv run pytest -q` / `uv run ruff check .` / `uv run mypy` clean at every commit.
- Package layout as cycle 1: `src/p2plc/{ir,frontend,generators,sim,targets,cli}/`. New files go where §4 of the spec names them.
- **Never execute DSL source.** The frontend uses `ast` only. No `exec`, `eval`, `importlib`, or `compile` of user source, anywhere.
- **User errors are values, not exceptions.** `CompileResult[T] = Ok[T] | Err`; `Err` carries a `DiagnosticSet`. Exceptions are for our bugs. No input may produce a traceback.
- **Atomic writes only.** Generate in memory, refuse, then write to a temp file beside the destination and rename.
- **Filesystem writes in tests** go to `tmp_path` (pytest's fixture). Never write into the repo outside `tests/`.
- Frozen dataclasses with `slots=True` for every IR and value type; no mutation of an IR object anywhere.
- Diagnostic codes are a family per stage and are fixed: this cycle adds `E-CAP-002`, `E-CAP-003`, `E-CAP-004`, `W-CAP-011`, `W-CAP-012`, `W-CAP-013`, `W-CAP-014` — exactly as the spec's §10 table spells them, no others, no renumbering.
- Third-party reference artifacts (`C:\tmp\l5x\test.L5X`, Rockwell PDFs) are read-only and **must not be vendored** into the repo. Fixtures are hand-authored from the manual.
- Commit after every task, on the branch `cycle-2-l5x` (created in Task 1), with the message the task gives.
- Out of scope for this plan, by spec §16: the `.L5X` reader and the reverse direction, round-trip and semantic-equivalence tests, the LD/FBD/SFC/IL generators, the CCW and MicroLogix packs, `ir/net.py`, `ir/step.py`, the Flet GUI, and — inside the document — `<Modules>`, `<DataTypes>`, `<AddOnInstructionDefinitions>`, `<Comments>`, `<EngineeringUnits>`, `Radix`, produced/consumed tags, trends and watch lists.

## Review Focus

The five input classes the spec implies but no task's tests naturally cover, most likely to bite first. Each is pinned by a test named in the owning task's steps.

1. **A name Logix will not accept, used in both places.** A 51-character Python tag name is truncated to the pack's limit, and it appears in `<Tags Name=…>` *and* in the CDATA routine text; both spellings must be the truncated one, or the file imports with a routine referring to a tag that does not exist. (Truncation, not punctuation: the frontend already refuses `sealed*` and `1st_scan`, neither of which is a legal Python identifier, so length is the reachable case.) → Task 10, `test_writer.py::test_a_long_name_is_spelled_the_same_on_both_sides`; Task 15, `test_structure.py::test_every_emitted_name_is_a_legal_logix_identifier`.
2. **Two names that sanitize to the same identifier.** Two 51-character tag names sharing a 40-character prefix both become the same identifier on a controller whose limit is 40; the document must refuse (`E-CAP-003`) rather than emit two tags with one name. → Task 7, `test_negotiate.py::test_e_cap_003_when_two_names_sanitize_to_one`.
3. **Hostile text inside CDATA.** A doc or a `STRING` initial containing `]]>`, `&`, `<`, a non-ASCII character or an XML-illegal control character; the document must stay well-formed, and a control character the format cannot carry must be refused (`E-CAP-003`) rather than mangled. → Task 10, `test_writer.py::test_cdata_and_illegal_characters`; Task 15's property test, `test_writer_properties.py::test_the_document_always_parses`.
4. **A degenerate but legal program.** A program with no controller tags, a tag with no initial value, a `Pou` with no routines, a program whose only routine is refused. Each must produce a refusal or a document — never a crash, never a `<Program>` whose `MainRoutineName` names nothing. → Task 6, `test_needs.py::test_headless_pou_is_reported`; Task 15, `test_structure.py::test_every_program_names_a_routine_it_contains`.
5. **`--processor` absent, or given as an empty string.** The `ProcessorType` attribute must be omitted in both cases: never invent a controller the user may not own (spec §6). → Task 10, `test_writer.py::test_processor_type_is_omitted_when_unknown`; Task 13, `test_main.py::test_processor_is_omitted_when_absent_or_empty`.

---

## Where this plan departs from the spec

Five deliberate departures, each argued here so a reviewer can reject one without rejecting the plan. Nothing else in the plan contradicts the spec.

1. **`Dialect` has seven members, not the four the spec's §4 sketches.** It gains `name(raw)`, `literal(value)` and `function(iec_name, args)`, keeping `time_literal`, `invoke`, `member`, `comment`. Reasons, in order of weight:
   - `name` — a Logix-hostile identifier has to be spelled the same way in the XML and in the routine's text, and the text is produced by the *dialect-parameterized traversal*, which is the only thing that knows where a name is rendered. Sanitizing by rewriting the IR before emission instead would need a node-rewriting pass over `ir/` and would touch every `Ref`; a render-time method is smaller and keeps `ir/` target-free. `Target.identifier(raw)` and `Dialect.name(raw)` are the *same function*, read from two places, which is the shape §10 already asks for in `W-CAP-014`.
   - `function` — the spec's §4 calls the dialect's job "how one target spells the parts of Structured Text that differ"; conversions are the largest such part (`TO_INT` vs a target's own conversion names) and are exactly what PM007 documents. Without it, `Capabilities.functions` could refuse a function but nothing could spell the ones that survive.
   - `literal` — the notes record (E1, p.41) that booleans are `true`/`false` in L5X where L5K writes `1`/`0`, so a literal's spelling is target-sensitive; PM007 settles the ST spelling.
   §4's own growth sentence sanctions this ("`Dialect` grows one method and `IecDialect` implements it as today's behaviour"), and the `.st` goldens pin every one of the seven: `IecDialect` reproduces today's bytes exactly.
2. **`Capabilities` gains five fields beside §9's six.** §9's `languages`, `types`, `time_base_ns`, `io_model`, `supports_retain`, `vendor_packs` are copied verbatim; added are `blocks`, `functions`, `refusals` (name → why), `unspellable_literals` and `time_limit_ns`. The first three are what make §10's `E-CAP-003` and §13.5's completeness test expressible: a table the test can fail on by name. `unspellable_literals` exists because a divergence with no *name* to refuse against — a `BOOL` literal spelling the manual leaves open — needs a construct-level home, and a literal kind is the honest key. `time_limit_ns` is the largest duration the target can represent; without it, `E-CAP-003`'s range refusal would have to know that Logix's presets are DINT milliseconds and MicroLogix's are 16-bit, which is vendor knowledge the negotiation must not hold. `identifier_limit` is deliberately **not** added: it lives in the pack module, and `Target.identifier` is the only policy anything reads.
3. **`Requirement.literals` is new (spec §5 lists languages, types, granularity, I/O).** It is the carrier for `unspellable_literals`. Without it, departure 2's last field could never fire.
4. **`compile_file` gains the `project_name` parameter §11 implies but the signature lacks.** `compile_source` has it; `compile_file` does not, so a build's target name falls back to the file stem. The CLI passes nothing (`--target l5x` must not rename the controller), but `build_target` and the golden harness need the seam.
5. **The writer builds XML text by hand and checks it with `ElementTree`**, matching §14's rejection of `lxml` for this cycle. §13 of the *cycle-1* design spec anticipated `lxml`; §14 of this cycle's spec rejects it with a reason.

**One correction to the spec's evidence:** §8 and §15 item 1 say the Structured Text programming manual is **1756-PM003**. It is **1756-PM007L-EN-P (September 2024, 37 pages)**, confirmed by that manual's own cover this session. Measured coverage of the copy on disk (`C:\tmp\l5x\pm007.txt`): it settles the ST *language* surface (literals, comments, conversions, operators) and contains **no** `TON(`, `CTU(`, counter, preset, `.ACC` or `.DN` content. So the instruction-level evidence comes from `1756-RM014D` (already extracted at `C:\tmp\l5x\rm014.txt`) plus, where necessary, `1756-RM003` — which WebFetch refuses at over 10 MB and which Task 1 requests through the user if needed. Task 1 records this correction in the notes.

## File Structure

| Path | Status | Responsibility |
|---|---|---|
| `docs/l5x-format-notes.md` | modify | the evidence record: the ST dialect table, the `<Tags>` data forms, the correction |
| `src/p2plc/frontend/compiler.py` | modify | `Compiled(project, diagnostics)`; warnings survive success |
| `src/p2plc/generators/dialect.py` | create | `Dialect` protocol, `IecDialect`, the primitive helpers moved out of `st.py` |
| `src/p2plc/generators/st.py` | modify | traversal parameterized by a dialect; `emit_routine` |
| `src/p2plc/ir/nodes.py` | modify | `walk(statements)`; `referenced_paths` reimplemented on it |
| `src/p2plc/ir/needs.py` | create | `Requirement` and its derivation — a derived view, target-free |
| `src/p2plc/targets/base.py` | create | `Capabilities`, `IoModel`, `ControllerFacts`, `Target` |
| `src/p2plc/targets/negotiate.py` | create | `negotiate(requirement, target) -> DiagnosticSet`; pure |
| `src/p2plc/targets/__init__.py` | create | `TARGETS`, `register`, `target_for`, `available_targets` |
| `src/p2plc/targets/l5x/capabilities.py` | create | the pack's `Capabilities` and its identifier policy |
| `src/p2plc/targets/l5x/dialect.py` | create | `LogixDialect` |
| `src/p2plc/targets/l5x/writer.py` | create | the document builder; total, pure, deterministic |
| `src/p2plc/targets/l5x/__init__.py` | create | `L5xTarget`; the registry imports it, and `register`s it |
| `src/p2plc/build.py` | create | the composition root: `BuildResult`, `build_target`, `routine_texts` |
| `src/p2plc/cli/main.py` | modify | `build --target`/`--processor`; the `targets` command |
| `src/p2plc/dsl/vocabulary.py` | create | every `FB_PARAMS`/`STD_FUNCTIONS` name bound |
| `src/p2plc/dsl/__init__.py`, `src/p2plc/__init__.py` | modify | export the vocabulary; correct the docstring |
| `tests/golden/harness.py`, `approve.py`, `test_corpus.py` | modify | `.L5X` artifacts, a target argument, the widened glob, and the two corpus-wide structural tests |
| `tests/targets/*.py` | create | negotiation, dialect, writer, structure, completeness, property |
| `.gitattributes` | modify | `*.L5X text eol=lf` |

---

### Task 1: The research — the dialect and the data forms, from the manuals into the notes

Cycle 2's first task is research, not code (spec §8). Nothing after this task may spell a Logix construct the notes do not evidence.

**Files:**
- Modify: `docs/l5x-format-notes.md`
- Read (never copy into the repo): `C:\tmp\l5x\pm007.txt`, `C:\tmp\l5x\rm014.txt`, `C:\tmp\l5x\test.L5X`

**Interfaces:**
- Consumes: nothing.
- Produces: the evidence Tasks 3, 8, 9, 10 and 11 read. Each row is *settled* (with a publication and a page) or *open* (with the refusal it forces).

- [ ] **Step 1: Create the branch, and check the working tree is green before anything moves**

```bash
cd /c/development/python_apps/Python2PLC
git checkout -b cycle-2-l5x
uv run pytest -q && uv run ruff check . && uv run mypy
```

Expected: `520 passed`, `All checks passed!`, `Success: no issues found in 63 source files`. If any is red, stop — the baseline is the thing this cycle must not move.

- [ ] **Step 2: Measure 1756-PM007 for the ST language surface, despaced**

The PDF's text layer splits words on kerning, so a plain `grep` returns false zeros. Use the despacing technique the notes already warn about for E1:

```bash
cd /c/tmp/l5x
uv run --no-project --with pypdf python - <<'PY'
import re, pathlib
text = pathlib.Path("pm007.txt").read_text(encoding="utf-8", errors="replace")
for term in ("TO_INT", "INT(", "REAL(", "TRUE", "FALSE", "//", "(*", "TIME", "T#", "comment", "literal"):
    despaced = re.sub(r"(?<=\S) (?=\S)", "", text)
    print(f"{term:10} raw={text.count(term):4}  despaced={despaced.count(term):4}")
PY
```

(`--with pypdf python` is the invocation that works: a bare `--with python` fails, because `python` is not a package name.)

Record the counts. For every hit that matters, open the page it came from (`grep -n` for the surrounding context) and write down its printed page number.

- [ ] **Step 3: Measure 1756-RM014D for the data forms and the instruction spellings**

Four regions of `rm014.txt` are already known to hold the answers, and they are the first places to look. Read them, confirm the printed page numbers, and quote what they say:

| Where | What it establishes |
|---|---|
| `rm014.txt` lines ~1330–1520 (E1, **pp. 42–46**) | the three `<Data>` forms — raw (default, no `Format` attribute), `Format="L5K"`, `Format="Decorated"` — with a worked example of each for an atomic, an array, a `TIMER` structure and an array of structures. The decorated `TIMER` lists its members in the order `PRE`, `ACC`, `EN`, `TT`, `DN`, each with its `DataType`, and `Radix="Decimal"` on the `DINT` members only. |
| `rm014.txt` line ~7877 (E1, **pp. 220–221**) | the per-instruction neutral-text table: `TOF(timer,preset,accum)`, `TON(timer,preset,accum)`, `CTU(counter,preset,accum)` and the rest, alphabetically, with each operand's kind. |
| `rm014.txt` lines ~285–286 region of the extracted text (E1, **p. 285–286**) | the L5X structure of a structured text routine, already quoted in the notes. |
| `C:\tmp\l5x\test.L5X` (E2) | the `<Controller>`/`<Program>`/`<Task>` attribute shapes, already in the notes. |

Then sweep the rest of the manual for anything else the mapping needs:

```bash
cd /c/tmp/l5x
uv run --no-project --with pypdf python - <<'PY'
import re, pathlib
text = pathlib.Path("rm014.txt").read_text(encoding="utf-8", errors="replace")
despaced = re.sub(r"(?<=\S) (?=\S)", "", text)
for term in ("DataValue", "DataValueMember", "<Structure", "ArrayMember", "Dimensions",
             "AliasFor", "TagType", "ExternalAccess", "Constant=", "Retentive",
             "TON(", "TOF(", "CTU(", "CTD(", "CTUD(", "RES(", "TONR(", ".PRE", ".ACC", ".DN",
             "ScheduledPrograms", "MainRoutineName", "CONTINUOUS"):
    print(f"{term:20} raw={text.count(term):4}  despaced={despaced.count(term):4}")
PY
```

- [ ] **Step 3b: Measure 1756-PM007 for the instruction *shape*, which is where it is richer than expected**

An earlier reading of PM007 concluded it covers the ST language only. That is wrong about the instructions, and the corrected finding is the one this task must record, because it settles what a call looks like. Its printed **p. 19** ("Structured Text/Components: Instructions") and **p. 20** give:

- the statement forms `instruction();`, `instruction(operand);`, `instruction(operand1, operand2, …)` — so a Logix call is **positional**, and IEC's `name := value` argument syntax does not appear;
- that instructions **cannot be used in expressions**, where functions can — which is why a timer's operands are written as tag references and its members are read separately;
- a worked pair: `osri_1.InputBit := tag_xic;` then `OSRI(osri_1);` — so a structure's members are **assigned with `:=`** and named by the instruction's own operand names (`InputBit`, `OutputBit`), not by IEC's `IN`/`Q`;
- that ST instructions execute **every scan, "as if EnableIn is always set"**, unlike ladder's rung-condition or a function block's `EnableIn` — which is the semantic question our `FbInvoke(IN=…)` poses;
- the constructs available (`IF…THEN`, `CASE…OF`, `FOR…DO`, `WHILE…DO`, `REPEAT…UNTIL`) and the two reserved ones that are **not** available: **`GOTO` and `REPEAT`** (printed p. 20, the list under "Some Key Words are Reserved"). Our IR has no `CASE` and no `WHILE`; it has `For` and `If`, which both exist.

Extract the pages rather than trusting this summary, and record the printed page number beside every claim:

```bash
cd /c/tmp/l5x
uv run --no-project --with pypdf python - <<'PY'
import re, pathlib
chunks = pathlib.Path("pm007.txt").read_text(encoding="utf-8", errors="replace").split("=== PDF PAGE ")
for page in range(9, 22):
    print(f"=== PDF PAGE {page} ===")
    print(re.sub(r"(?<=\S) (?=\S)", "", chunks[page])[:1500])
PY
```

- [ ] **Step 3c: Settle the enable question, which is the one divergence that can invalidate the whole target**

Steps 3 and 3b leave exactly one load-bearing question open, and the plan names it rather than leaving it to be noticed later: **our IR invokes a timer as `jam(IN=x, PT=t)`, and Logix's neutral-text form is `TON(timer, preset, accum)` — an operand list with no enable in it.** The candidates are that Logix's ST form carries the enable as its second operand, that the enable is the scan condition and must be emitted as a conditioned statement, or that the difference is not expressible at all. Only a citation decides it.

Look for it in this order, and stop at the first that answers:

1. PM007's instruction pages (Step 3b) and its `TON`/`Timer` mentions — measured: `TON` appears **zero** times despaced, so this will not answer it;
2. `rm014.txt`'s instruction table (pp. 220–221) and its operand descriptions;
3. **1756-RM003, the General Instructions reference**, which has a per-instruction "Structured Text" example section and is the manual that would show `TON(…)` written inside an ST routine. It is over 10 MB, so WebFetch refuses it; ask the user to fetch it in this session.

Write down one of exactly three outcomes:

- **settled** — with the publication, the printed page, and the quoted example;
- **expressible with a condition** — with the citation that shows how, and a note in the notes' dialect table that the pack emits `IF … THEN TON(…) END_IF;`-style conditioning;
- **open** — in which case `TON`, `TOF`, `TONR`, `CTU`, `CTD` and `CTUD` are refused **by name** in the pack's `refusals` table (Task 8), and every corpus case that uses one is a pinned refusal in Task 15. That is an acceptable outcome for this cycle and must not be papered over with a guess: a document whose XML is right and whose routine silently mis-times is worse than a refusal that says so.

- [ ] **Step 3d: Settle the member and literal spellings**

From the same pages, settle the rows the pack's dialect table needs, each against a printed page:

- **Timer members.** Our IR has `jam.Q` and `jam.ET`; the decorated `TIMER` structure (Step 3's p. 44–46) has `PRE`, `ACC`, `EN`, `TT`, `DN` and no `Q` or `ET`. Whether `Q` may be emitted as `.DN` is a *mapping decision*, not an inference — find the sentence that says the done bit is what `Q` means, or record the row **open** and refuse the member by name. Note especially that `.ACC` is milliseconds while our `ET` is a `TIME`: a row that maps them without saying so changes a value's unit silently.
- **Counter members.** `c.Q` and `c.CV` against the `COUNTER` structure's members.
- **The `TIME` literal**, against the neutral-text table's preset operand ("a structured text expression", pp. 220–221) and PM007's literal chapter.
- **BOOL literal, comment form, conversion functions** — PM007, whose conversion functions are *not* named `TO_INT` (measured: zero occurrences despaced). Find what they are called.
- **The identifier rules** — the maximum length, the characters allowed, the rule for the first character, and the words that are reserved. Look in RM014D (it documents `Name` attributes throughout) and record the printed page. If the manuals state no rule, say so in the row: the pack then applies a *conservative* rule and its docstring says which parts are documented and which are this project's own choice, so a reader can tell the two apart.

- [ ] **Step 4: Write the notes' new section — the Structured Text dialect (E1)**

Add to `docs/l5x-format-notes.md`, after "The Structured Text routine":

```markdown
## The Structured Text dialect (E1)

What Logix spells differently from IEC 61131-3 inside the routine body. One row per divergence;
each is **settled** with the publication and the printed page the spelling came from, or **open**,
with what the pack refuses because of it. Mapping by inference is not permitted (cycle-2 design §8):
a row that is not settled becomes a refusal, never a guess.

| Divergence | IEC 61131-3 | Logix | Source | State |
|---|---|---|---|---|
| FB invocation | `jam(IN:=x, PT:=t)` | positional, `TON(timer,preset,accum)` — PM007 p.19–20 for the shape, RM014D p.220–221 for the operand list | | |
| FB enable | the `IN` operand | <!-- the enable question: settled / conditioned / open --> | | |
| FB member assigned | `jam.IN := x` | `tag.Member := x`, member named by the instruction (PM007 p.20) | | |
| Timer members | `jam.Q`, `jam.ET` | `<!-- which of PRE/ACC/EN/TT/DN, and the unit change on ET -->` | | |
| Counter members | `c.Q`, `c.CV` | <!-- --> | | |
| TIME literal | `T#5s` | <!-- --> | | |
| BOOL literal | `TRUE` / `FALSE` | <!-- --> | | |
| Conversion function | `TO_INT(x)` | <!-- PM007's own names; `TO_INT` does not occur in it --> | | |
| Comment | `(* … *)` | <!-- --> | | |
| Construct absent on the target | — | `REPEAT`, `GOTO` are reserved on Logix (PM007 p.20) | | |

Then the two structural divergences PM007 p.19 records, which are not spellings but semantics, and
which the pack must either honour or refuse: **ST instructions execute every scan, as if `EnableIn`
is always set**, and **an instruction cannot appear in an expression** where a function can.

## The `<Tags>` data forms (E1)

The exact markup for one scalar tag with an initial value, one array tag, one `TIMER` instance with
its preset, and one `COUNTER` instance, quoted from the manual with page numbers. RM014D pp. 42–46
gives all four for `TIMER` (atomic, array, structure, array of structures) in all three data forms;
the `COUNTER` structure has the same shape with its own members, and the page it is on is part of
what this step records.
```

Every `<!-- -->` above is filled in this step from the measurements of Steps 2, 3, 3b, 3c and 3d — with a page number, or with the word *open* and the refusal it forces. A row left as `<!-- -->` is an unfinished task, not a placeholder.

- [ ] **Step 5: If any row is still open, ask the user for 1756-RM003**

`1756-RM003` (the General Instructions reference) is over 10 MB, so WebFetch refuses it. Ask the user to fetch it in this session — the `!` prefix runs in their shell, where the sandbox does not block the network:

```
! curl -L -o C:\tmp\l5x\rm003.pdf https://literature.rockwellautomation.com/idc/groups/literature/documents/rm/1756-rm003_-en-p.pdf
```

Then extract and measure it exactly as Steps 2 and 3 do:

```bash
cd /c/tmp/l5x && uv run --no-project --with pypdf python extract.py rm003.pdf rm003.txt
```

If the user declines or the fetch fails, do **not** guess: leave those rows *open*, and the pack refuses the affected constructs by name in Task 8. A corpus case that uses one is then a pinned refusal in Task 15, which is the honest outcome.


- [ ] **Step 6: Correct the spec's publication number, and add the reference**

In the same edit, add to the "## References" list:

```markdown
- 1756-PM007L-EN-P, September 2024 — *Logix 5000 Controllers Structured Text Programming Manual*
  (the ST language surface: literals, comments, operators, conversion functions). **The cycle-2
  design spec's §8 and §15 item 1 cite "1756-PM003", which is wrong**; this is the publication, and
  its own cover says so. It settles the ST language surface only — it contains no `TON(`, `CTU(`,
  counter, preset or `.ACC`/`.DN` content, so the instruction-level evidence comes from 1756-RM014D
  and, where needed, 1756-RM003.
```

- [ ] **Step 7: Confirm nothing third-party entered the repo**

```bash
cd /c/development/python_apps/Python2PLC
git status --porcelain -uall
git diff --stat
```

Expected: only `docs/l5x-format-notes.md` modified. If any `.pdf`, `.txt` or `.L5X` shows up, remove it — the notes quote the manual, they never carry it.

- [ ] **Step 8: Commit**

```bash
git add docs/l5x-format-notes.md
git commit -m "docs: settle the Logix ST dialect and the tag data forms from the manuals"
```

---

### Task 2: `Compiled` — the frontend keeps its warnings

Spec §11. Measured: no pass in `src/` emits a warning at all, so nothing is lost *today*; the contract is what is wrong, and this cycle's `W-CAP-011` is its first producer.

**Files:**
- Modify: `src/p2plc/frontend/compiler.py`
- Modify: `src/p2plc/cli/main.py` (two call sites, `compile_or_report`)
- Test: `tests/frontend/test_compiler.py`, `tests/generators/test_registry.py`, `tests/generators/test_st.py`, `tests/cli/test_main.py`, `tests/sim/test_trace.py`, `tests/sim/test_runtime.py`, `tests/property/test_pipeline_properties.py`, `tests/golden/harness.py`

**Interfaces:**
- Consumes: `DiagnosticSet`, `Ok`, `Err` from `diagnostics.py` (unchanged).
- Produces:
  - `p2plc.frontend.compiler.Compiled` — `@dataclass(frozen=True, slots=True)`, fields `project: Project`, `diagnostics: DiagnosticSet`.
  - `compile_source(text, path="<string>", project_name=None) -> CompileResult[Compiled]`
  - `compile_file(path, project_name=None) -> CompileResult[Compiled]`

- [ ] **Step 1: Write the failing test**

Add to `tests/frontend/test_compiler.py`:

```python
def test_a_successful_compile_carries_its_warnings() -> None:
    """A warning-only pass is a success that says something, not a silent one.

    No pass emits a warning yet, so this drives the contract with the one
    diagnostic `validate_subset` can produce today: a program that compiles
    cleanly must arrive with an empty set rather than with nothing to hang one
    on, and the shape must be `Compiled(project, diagnostics)`.
    """
    result = compile_source(SPEC_EXAMPLE, project_name="conveyor")
    assert isinstance(result, Ok)
    assert result.value.project.name == "conveyor"
    assert result.value.diagnostics == DiagnosticSet()


def test_compiled_project_is_what_the_simulator_compiles_from() -> None:
    """`.project` is the IR; nothing downstream reaches into the box."""
    result = compile_source(SPEC_EXAMPLE)
    assert isinstance(result, Ok)
    project = result.value.project
    assert [pou.name for pou in project.pous] == ["Conveyor"]
```

Add `DiagnosticSet` to this file's existing `from p2plc.diagnostics import …` line — it
currently imports `CompileResult, Err, Ok` only.

The fixture is `SPEC_EXAMPLE`, the module's existing one (line 10; the file's other fixture is
`FOR_LOOP`, line 250). There is no conveyor source in this file to reuse — **do not add one**. The
first test passes `project_name="conveyor"` explicitly, because `SPEC_EXAMPLE` without it compiles
to the project name `"<string>"`: the name is inferred from `Path(path).stem` and the default `path`
is `"<string>"`. Measured before dispatch: `compile_source(SPEC_EXAMPLE)` is `Ok` with
`name == "<string>"` and `pous == ["Conveyor"]`; with `project_name="conveyor"` the name is
`"conveyor"`. `DiagnosticSet()` is empty-constructible (`items=()`), compares equal, and has
`len == 0`.

- [ ] **Step 2: Run it and watch it fail**

```bash
uv run pytest tests/frontend/test_compiler.py -q -k carries_its_warnings
```

Expected: FAIL — `AttributeError: 'Project' object has no attribute 'project'`.

- [ ] **Step 3: Implement it**

In `src/p2plc/frontend/compiler.py`:

```python
@dataclass(frozen=True, slots=True)
class Compiled:
    """A project that compiled, and everything the frontend wants to say about it.

    Warnings are part of a *successful* result. Before this existed, a pass whose
    diagnostics were all warnings returned ``Ok(project)`` and the set was
    dropped, so the only way to see a warning was to make the compile fail.
    """

    project: Project
    diagnostics: DiagnosticSet


def compile_source(
    text: str,
    path: str = "<string>",
    project_name: str | None = None,
) -> CompileResult[Compiled]:
    """Compile DSL source text into a validated project and its diagnostics."""
    loaded = load_source_text(text, path)
    if isinstance(loaded, Err):
        return loaded
    source = loaded.value
    spans = SpanFactory(source.path)

    subset = validate_subset(source.tree, spans)
    if subset.has_errors():
        return Err(subset)

    decls = collect_declarations(source.tree, spans)
    if isinstance(decls, Err):
        return decls

    pous = _build_pous(decls.value, spans)
    if isinstance(pous, Err):
        return pous

    project = Project(
        name=project_name or Path(source.path).stem or "project",
        tags=decls.value.controller_tags,
        pous=pous.value,
    )
    validate_project(project)
    return Ok(Compiled(project=project, diagnostics=subset))


def compile_file(path: str | Path, project_name: str | None = None) -> CompileResult[Compiled]:
    """Read, parse and compile a file. Every failure is a diagnostic."""
    loaded = load_source(path)
    if isinstance(loaded, Err):
        return loaded
    return compile_source(loaded.value.text, loaded.value.path, project_name)
```

Add `dataclass` to the module's imports. `validate_project` still *raises* — its asymmetry is deliberate and this change does not touch it.

- [ ] **Step 4: Run the test, then fix every call site the type change breaks**

```bash
uv run pytest tests/frontend/test_compiler.py -q
uv run mypy
```

`mypy` names each broken site. The change is mechanical — `result.value` becomes `result.value.project` — at these seven files, which the run will list: `tests/frontend/test_compiler.py`, `tests/generators/test_registry.py`, `tests/generators/test_st.py`, `tests/cli/test_main.py`, `tests/sim/test_trace.py`, `tests/sim/test_runtime.py`, `tests/property/test_pipeline_properties.py`. In `src/`, `compile_or_report` becomes:

```python
def compile_or_report(source: Path) -> Compiled | None:
    """Compile a file, printing every diagnostic. ``None`` means it failed."""
    result = compile_file(source)
    if isinstance(result, Err):
        report(result.diagnostics)
        return None
    return result.value
```

and its **three** callers — `src/p2plc/cli/main.py:336`, `:360` and `:414`, all three with the identical shape `project = compile_or_report(source)` / `if project is None:` / `raise typer.Exit(EXIT_USER_ERROR)` — change to `compiled = compile_or_report(source)` / `if compiled is None:` / then `project = compiled.project`. `tests/golden/harness.py`'s `compile_case` returns `result.value.project`.

- [ ] **Step 5: Run the whole suite**

```bash
uv run pytest -q && uv run ruff check . && uv run mypy
```

Expected: `522 passed` (520 plus the two new), clean, clean. Nothing in `src/` behaves differently — this is a type change with a warning carrier added.

- [ ] **Step 6: Commit**

```bash
git add -A
git commit -m "feat(frontend): a successful compile carries its warnings"
```

---

### Task 3: `Dialect` and `IecDialect` — the traversal speaks through an abstraction

Spec §4 and departure 1. This task carries the whole regression risk of the cycle: the `.st` goldens must not move by one byte, and that is what makes the dialect safe.

**Files:**
- Create: `src/p2plc/generators/dialect.py`
- Modify: `src/p2plc/generators/st.py`
- Modify: `tests/generators/test_st.py` (the `format_time` import moves to `p2plc.generators.dialect`, and the dialect-coverage test appended in Step 1 needs `IEC`, `IecDialect` from that module and `Sequence` from `collections.abc`)
- Test: `tests/generators/test_dialect.py`

**Interfaces:**
- Consumes: nothing new.
- Produces:
  - `p2plc.generators.dialect.UNITS`, `format_time(ns: int) -> str`, `comment(text: str) -> str`, `string_literal(value: str) -> str`, `literal(value: bool | int | float | str) -> str` — moved verbatim from `st.py`.
  - `p2plc.generators.dialect.Dialect` — a `Protocol` with exactly `name`, `literal`, `time_literal`, `function`, `invoke`, `member`, `comment`.
  - `p2plc.generators.dialect.IecDialect` and the singleton `IEC`.
  - `StGenerator.emit_routine(project, pou, routine, dialect) -> str` — one routine's body, headed by its comment, with no file around it.

- [ ] **Step 1: Write the failing tests**

Create `tests/generators/test_dialect.py`:

```python
"""The IEC dialect reproduces this project's own spelling, and nothing else.

Every assertion here is a byte the corpus goldens already pin, restated as a
unit, so a change to the dialect that would move a golden fails here first and
with a name instead of a diff.
"""

from p2plc.generators.dialect import IEC, IecDialect


def test_iec_name_is_the_name() -> None:
    assert IEC.name("sealed") == "sealed"


def test_iec_literals() -> None:
    assert IEC.literal(True) == "TRUE"
    assert IEC.literal(False) == "FALSE"
    assert IEC.literal(7) == "7"
    assert IEC.literal(1.0) == "1.0"
    assert IEC.literal("a'b") == "'a$'b'"


def test_iec_time_literal_uses_the_largest_units_that_divide() -> None:
    assert IEC.time_literal(5_000_000_000) == "T#5s"
    assert IEC.time_literal(1_500_000_000) == "T#1s500ms"
    assert IEC.time_literal(0) == "T#0s"
    assert IEC.time_literal(-2_000_000) == "-T#2ms"


def test_iec_function_call() -> None:
    assert IEC.function("ABS", ("x",)) == "ABS(x)"
    assert IEC.function("LIMIT", ("lo", "x", "hi")) == "LIMIT(lo, x, hi)"
    assert IEC.function("INT_TO_DINT", ("x",)) == "INT_TO_DINT(x)"


def test_iec_invocation_is_named_with_named_arguments() -> None:
    assert IEC.invoke("TON", "jam", (("IN", "TRUE"), ("PT", "T#5s"))) == (
        "jam(IN := TRUE, PT := T#5s)"
    )
    assert IEC.invoke("CTU", "count", ()) == "count()"


def test_iec_member_is_a_dot() -> None:
    assert IEC.member("TON", "jam", "Q") == "jam.Q"


def test_iec_comment_cannot_nest() -> None:
    assert IEC.comment("run") == "(* run *)"
    assert IEC.comment("a (* b *) c") == "(* a ( * b * ) c *)"
```

Append to `tests/generators/test_st.py`:

This block does not import what it uses, and the file it lands in does not either: `test_st.py`'s own imports (:1-11) are `textwrap`, `replace`, `pytest`, `Ok`, `compile_source`, `available_languages`, `generator_for`, `StGenerator`, `format_time` and `Language`/`Project`. So this step also edits that import block — add `Sequence` from `collections.abc`, add `IEC` and `IecDialect` from `p2plc.generators.dialect`, and move `format_time` from the `p2plc.generators.st` line onto the `dialect` one, because that module is where Step 3 puts it. Leave the rest of the block alone: `compile_program`, `CONVEYOR` and `TIMER_SOURCE` are all in this file already.

```python
def test_emit_routine_is_the_routine_without_the_file_around_it() -> None:
    """The L5X document carries logic in CDATA and tags in XML.

    So there is no PROGRAM keyword, no VAR block and no terminator in what the
    document carries — and the routine's own heading comment is still there, so a
    reader of the CDATA knows which routine this is.
    """
    project = compile_program(CONVEYOR)
    pou = project.pous[0]
    routine = pou.routines[0]
    text = StGenerator().emit_routine(project, pou, routine, IEC)
    assert "PROGRAM" not in text
    assert "VAR" not in text
    assert "END_PROGRAM" not in text
    assert text.startswith(f"(* {routine.name} [ST] *)")


def test_the_traversal_speaks_every_dialect_member() -> None:
    """A dialect that rewrites all seven members changes all seven places.

    This is the test that makes "parameterized by a dialect" more than a claim:
    if any member stops being consulted, a marker below goes missing.
    """

    class Shouting(IecDialect):
        """Marks every spelling it is asked for, so the traversal is visible."""

        def name(self, raw: str) -> str:
            return f"<name:{raw}>"

        def literal(self, value: bool | int | float | str) -> str:
            return f"<lit:{value}>"

        def time_literal(self, ns: int) -> str:
            return f"<time:{ns}>"

        def function(self, iec_name: str, args: Sequence[str]) -> str:
            return f"<fn:{iec_name}>({', '.join(args)})"

        def invoke(self, fb_name: str, instance: str, args: Sequence[tuple[str, str]]) -> str:
            return f"<inv:{fb_name}:{instance}>"

        def member(self, fb_name: str, instance: str, member: str) -> str:
            return f"<mem:{fb_name}:{instance}.{member}>"

        def comment(self, text: str) -> str:
            return f"<comment:{text}>"

    compiled = compile_source(TIMER_SOURCE, project_name="Timers")
    assert isinstance(compiled, Ok)
    project = compiled.value.project
    pou = project.pous[0]
    text = StGenerator().emit_routine(project, pou, pou.routines[0], Shouting())
    for marker in ("<comment:", "<name:", "<inv:", "<mem:", "<time:", "<lit:", "<fn:"):
        assert marker in text, f"the traversal never asked the dialect for {marker}"
```

`TIMER_SOURCE` is a module-level string in this file — a program that declares a `TON` instance and reads its `Q` member, calls a standard function, and carries a `BOOL` literal, a `TIME` literal and several tag names, so that between them every one of the seven dialect members the test lists is consulted:

```python
TIMER_SOURCE = '''
from p2plc import (
    BOOL, INT, TIME, TON, TO_INT,
    INPUT, OUTPUT, INTERNAL, plc_program, routine, ST,
)


@plc_program
class Timers:
    start: BOOL = INPUT(di=0)
    done: BOOL = OUTPUT(do=0)
    ticks: INT = INTERNAL(initial=0)
    jam: TON = TIMER(preset=TIME(s=5))

    @routine(language=ST)
    def run(self) -> None:
        self.jam(IN=self.start, PT=TIME(s=5))
        self.ticks = TO_INT(self.start)
        if self.jam.Q:
            self.done = True
'''
```

This is the accepted DSL surface, and it was measured against the real compiler: `compile_source(TIMER_SOURCE, project_name="Timers")` is `Ok`, and the IR it yields holds an `FbInvoke` of `TON`, a `Call` to `TO_INT`, a `Member` for `.Q`, a `TimeLit` of 5 000 000 000 ns and a `Lit(True)`. The `TO_INT` call is load-bearing for the marker list above: the `function` member is the one member a timer program alone does not reach, and a unary `~` is an operator rather than a call, so a program without a standard-function call would leave `<fn:` unexercised and the test's "all seven" claim false.

The shapes here all come from `tests/golden/timers/program.py`, which is a program the compiler already accepts, and which is where to look first if any of this differs: tags need a constructor call, an input is `INPUT(di=0)`, an output is `OUTPUT(do=0)`, an internal tag is `INTERNAL(initial=…)`, a timer is `TIMER(preset=TIME(s=5))` (not `TON(preset=…)`), and a module-level tag needs both an annotation and an initializer. Note the corpus is one directory per case, with no `cases/` level between.

- [ ] **Step 2: Run them and watch them fail**

```bash
uv run pytest tests/generators/test_dialect.py tests/generators/test_st.py -q
```

Expected: FAIL — `ModuleNotFoundError: No module named 'p2plc.generators.dialect'`.

- [ ] **Step 3: Write `src/p2plc/generators/dialect.py`**

```python
"""How a target spells Structured Text.

The IR is one thing and the text is another, and the two targets this project
knows disagree about a handful of spellings: how an FB instance is invoked, what
its members are called, how a TIME is written, whether a name is legal as it
stands. Everything else — IF, assignment, arithmetic, comparisons — is shared,
and stays in the traversal.

This module holds the abstraction and its IEC implementation and no logic of its
own: the protocol has no bodies, and `IecDialect` delegates to the same functions
the generator used before the abstraction existed, which is what keeps the corpus
goldens pinned. `targets/l5x/dialect.py` is the other implementation, and is the
only reason this exists.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

# Time units, largest first, so an IEC TIME literal decomposes by division.
UNITS: tuple[tuple[str, int], ...] = (
    ("d", 86_400_000_000_000),
    ("h", 3_600_000_000_000),
    ("m", 60_000_000_000),
    ("s", 1_000_000_000),
    ("ms", 1_000_000),
    ("us", 1_000),
    ("ns", 1),
)


def format_time(ns: int) -> str:
    """An IEC TIME literal, in the largest units that divide evenly.

    ``T#5s`` and ``T#1s500ms`` rather than ``T#1.5s``: the decimal form is legal
    IEC but not universally parsed, and the compound form always is.
    """
    if ns == 0:
        return "T#0s"
    sign = "-" if ns < 0 else ""
    remaining = abs(ns)
    parts: list[str] = []
    for suffix, size in UNITS:
        if remaining >= size:
            count, remaining = divmod(remaining, size)
            parts.append(f"{count}{suffix}")
    return f"{sign}T#{''.join(parts)}"


def comment(text: str) -> str:
    """An IEC comment.

    IEC comments do not nest, so an embedded ``(*`` or ``*)`` would end the
    comment early and leave a broken file behind it. A space goes into each, so
    the text survives intact and the comment cannot be escaped out of.
    """
    safe = text.replace("(*", "( *").replace("*)", "* )")
    return f"(* {safe} *)"


def string_literal(value: str) -> str:
    """An IEC STRING literal.

    IEC escapes with ``$`` rather than a backslash, so a backslash in the source
    stays a backslash and a quote becomes ``$'``.
    """
    return "'" + value.replace("$", "$$").replace("'", "$'") + "'"


def literal(value: bool | int | float | str) -> str:
    """A literal in IEC spelling.

    ``repr`` for floats, so 1.0 stays ``1.0``: an IEC parser reads a bare ``1``
    as an integer literal and would narrow or reject it.
    """
    match value:
        case bool():
            return "TRUE" if value else "FALSE"
        case str():
            return string_literal(value)
        case float():
            return repr(value)
        case int():
            return str(value)
    raise AssertionError(f"unhandled literal {value!r}")


class Dialect(Protocol):
    """How one target spells the parts of Structured Text that differ.

    ``function`` takes the *IEC* name of the call — ``INT_TO_DINT``, ``ABS``,
    ``LIMIT`` — because that spelling already carries both of a conversion's
    types, which is the part the traversal had to work out and the part a target
    only has to re-spell.

    ``member`` takes the FB's name alongside the instance, because what a member
    is called depends on the instance's kind: Logix spells a timer's output
    differently from a counter's. A member of something that is not an FB
    instance — a nested structure, an array element — arrives with an empty
    ``fb_name``.
    """

    def name(self, raw: str) -> str:
        """A declared name, as this target spells it. Identity is a valid answer."""
        ...

    def literal(self, value: bool | int | float | str) -> str:
        """A literal value."""
        ...

    def time_literal(self, ns: int) -> str:
        """A duration, in nanoseconds."""
        ...

    def function(self, iec_name: str, args: Sequence[str]) -> str:
        """A standard function or conversion call, its arguments already rendered."""
        ...

    def invoke(self, fb_name: str, instance: str, args: Sequence[tuple[str, str]]) -> str:
        """A call of one FB instance: each argument's name, and its rendered value."""
        ...

    def member(self, fb_name: str, instance: str, member: str) -> str:
        """A read of one member of an FB instance."""
        ...

    def comment(self, text: str) -> str:
        """A comment."""
        ...


class IecDialect:
    """IEC 61131-3 as this project has always emitted it.

    Every method delegates to this module's own functions rather than
    reimplementing them, so the corpus's `.st` goldens cannot move: this is the
    behaviour the generator had before the protocol existed, and the goldens are
    the proof.

    (``literal`` in the method below is the module-level function of the same
    name: the names collide on purpose, because the method *is* that function's
    spelling.)
    """

    def name(self, raw: str) -> str:
        return raw

    def literal(self, value: bool | int | float | str) -> str:
        return literal(value)

    def time_literal(self, ns: int) -> str:
        return format_time(ns)

    def function(self, iec_name: str, args: Sequence[str]) -> str:
        return f"{iec_name}({', '.join(args)})"

    def invoke(self, fb_name: str, instance: str, args: Sequence[tuple[str, str]]) -> str:
        passed = ", ".join(f"{name} := {value}" for name, value in args)
        return f"{instance}({passed})"

    def member(self, fb_name: str, instance: str, member: str) -> str:
        return f"{instance}.{member}"

    def comment(self, text: str) -> str:
        return comment(text)


# One shared instance: the dialect is stateless, so a registry of them would be a
# registry of the same thing.
IEC = IecDialect()
```

- [ ] **Step 4: Parameterize `st.py`, and delete what moved**

In `src/p2plc/generators/st.py`:

1. Delete `UNITS`, `format_time`, `comment`, `string_literal` and `literal` — each now lives in `dialect.py` unchanged, with its docstring. Add the import:

```python
from .dialect import IEC, Dialect, comment, format_time, literal
```

(`comment`, `format_time` and `literal` are still imported because the *file* — the header comment, the VAR blocks, the end keyword — is always IEC. The L5X document carries no declarations in its text, and `emit()` keeps today's per-POU file behaviour byte-for-byte. Only the routine body goes through the dialect.)

2. `_Emitter` takes a dialect:

```python
    def __init__(self, project: Project, pou: Pou, dialect: Dialect) -> None:
        self.project = project
        self.pou = pou
        self.dialect = dialect
```

3. `StGenerator` gains `emit_routine`, and `emit` passes `IEC`:

```python
    def emit(self, project: Project, pou: Pou) -> CompileResult[Artifact]:
        return Ok(_Emitter(project, pou, IEC).artifact())

    def emit_routine(
        self, project: Project, pou: Pou, routine: Routine, dialect: Dialect
    ) -> str:
        """One routine's body in a target's spelling, as text.

        The L5X document carries a routine's *logic* in CDATA and its tags in its
        XML, so this is the routine without the file around it: no POU keyword, no
        VAR blocks, no terminator. The heading comment stays — whoever reads the
        CDATA should still see which routine it is — and the dialect spells it.
        """
        return "\n".join(_Emitter(project, pou, dialect).routine(routine)) + "\n"
```

4. `_routine` becomes `routine` (public, since it is now reached from outside `_Emitter`) and its two comment lines go through the dialect:

```python
    def routine(self, routine: Routine) -> list[str]:
        """One routine's body, headed by what a reader cannot recover from it.

        The authoring language is part of that. A ladder routine translated to ST
        is still a ladder routine to the person who maintains it, and the rungs
        it came from are gone from this file.
        """
        lines = [self.dialect.comment(f"{routine.name} [{routine.language.value}]")]
        if routine.doc:
            lines.append(self.dialect.comment(routine.doc))
        for statement in routine.body:
            lines.extend(self._statement(statement))
        return lines
```

and `artifact()` calls `self.routine(routine)` where it called `self._routine(routine)`.

5. The dialect call sites in the traversal. The `Member` case in `_expression` becomes:

```python
            case Member(base=base, name=name):
                return self._member(base, name)
```

with:

```python
    def _member(self, base: Expr, name: str) -> str:
        """A member read, through the dialect, with the FB it belongs to if any.

        The FB's name is what tells a target whether ``Q`` is a timer's output or
        something else's; a member of anything that is not an FB instance — a
        nested structure — arrives with an empty name and is spelled as it is.
        """
        fb_name = ""
        if isinstance(base, Ref) and isinstance(base.type, FbInstanceType):
            fb_name = base.type.fb_name
        return self.dialect.member(fb_name, self._expression(base), name)
```

The `FbInvoke` case in `_statement` becomes:

```python
            case FbInvoke(instance=instance, fb_name=fb_name, args=args):
                passed = tuple((name, self._expression(value)) for name, value in args)
                call = self.dialect.invoke(fb_name, self._local(instance.path), passed)
                return [f"{pad}{call};"]
```

The `Lit` case becomes `return self.dialect.literal(value)`, the `TimeLit` case `return self.dialect.time_literal(ns)`, and `_local` becomes:

```python
    def _local(self, path: str) -> str:
        """A qualified path as it is spelled inside this POU.

        The IR qualifies a program tag as ``P.sealed``, so that two programs can
        each own a ``sealed``. Inside ``P`` the tag is declared bare, and so it
        must be used bare: an IEC program does not prefix its own variables. The
        bare name then goes through the dialect, because a target may not accept
        it as it stands.
        """
        prefix = f"{self.pou.name}."
        bare = path[len(prefix) :] if path.startswith(prefix) else path
        return self.dialect.name(bare)
```

`_call` keeps its conversion logic and its same-type short-circuit, and hands the *rendered* arguments to the dialect:

```python
    def _call(self, func: str, args: tuple[Expr, ...]) -> str:
        """A standard function call.

        A conversion names its source type, because IEC has no ``INT_TO_INT``: the
        result type alone does not determine the spelling, so both ends must be
        written. ``STD_FUNCTION_RESULTS`` lists exactly the conversions — they are
        the standard functions whose result type is not a function of their
        argument — so it is the table to ask, rather than a second list of names
        that could drift away from it.

        The IEC name is worked out here, where the argument types are; the dialect
        only re-spells it.
        """
        if func in STD_FUNCTION_RESULTS and len(args) == 1:
            source = args[0].type.name
            target = STD_FUNCTION_RESULTS[func].name
            if source == target:
                return self._expression(args[0])
            return self.dialect.function(
                f"{source}_TO_{target}", (self._expression(args[0]),)
            )
        return self.dialect.function(
            func, tuple(self._expression(argument) for argument in args)
        )
```

Add `FbInstanceType` to the `..ir.types` import (beside `NumType`).

- [ ] **Step 5: Repoint the one import that moved, and run everything**

In `tests/generators/test_st.py` the import line becomes:

```python
from p2plc.generators.dialect import IEC
from p2plc.generators.st import StGenerator
```

and any use of `format_time` in that file imports it from `p2plc.generators.dialect`.

```bash
uv run pytest -q && uv run ruff check . && uv run mypy
git status --porcelain tests/golden
```

Expected: the suite green with the new tests, ruff and mypy clean, and **`git status` prints nothing for `tests/golden`** — no golden file moved. That empty output is this task's real acceptance: the refactor is invisible to IEC.

- [ ] **Step 6: Commit**

```bash
git add -A
git commit -m "refactor(generators): parameterize the ST traversal by a Dialect"
```

---

### Task 4: `targets/base.py` — what a target is

Spec §4's protocols, with departure 2's four added fields.

**Files:**
- Create: `src/p2plc/targets/base.py`
- Create: `src/p2plc/targets/__init__.py` (empty — the package marker; Task 5 fills it)
- Test: `tests/targets/test_base.py`

**Interfaces:**
- Consumes: `Artifact` from `generators/base.py`; `Dialect` from `generators/dialect.py`; `Language`, `Project` from `ir/program.py`; `IecType` from `ir/types.py`; `LiteralKind` from `ir/needs.py` (**Task 6 creates it; if you implement tasks in order, write `LiteralKind` when you reach this import and finish the rest of Task 6 at its own steps**). Not `DiagnosticSet`: `Target.write` is total and returns an `Artifact`, so nothing in this module produces a diagnostic.
- Produces:
  - `IoModel` — `StrEnum`: `TAG_BASED`, `DATA_TABLE`, `FIXED_CHANNEL`.
  - `Capabilities` — frozen, slots, fields in this order: `languages: frozenset[Language]`, `types: frozenset[IecType]`, `time_base_ns: int`, `io_model: IoModel`, `supports_retain: bool`, `vendor_packs: frozenset[str]`, `blocks: frozenset[str]`, `functions: frozenset[str]`, `refusals: Mapping[str, str]`, `unspellable_literals: frozenset[LiteralKind]`, `time_limit_ns: int | None`.
  - `ControllerFacts` — frozen, slots, `processor: str | None = None`.
  - `Target` — `Protocol`: `name: str`, `capabilities: Capabilities`, `dialect: Dialect`, `identifier(raw) -> str`, `write(project, texts, facts) -> Artifact`.

- [ ] **Step 1: Write the failing test**

`tests/targets/test_base.py`:

```python
"""The target value types, and the invariants they hold."""

from dataclasses import FrozenInstanceError, replace

import pytest

from p2plc.ir.program import Language
from p2plc.ir.types import IEC_BOOL, IEC_INT
from p2plc.targets.base import Capabilities, ControllerFacts, IoModel


def test_capabilities_is_frozen_and_compares_by_value() -> None:
    """Frozen by behaviour, equal by value — the two properties this type is for.

    Not hashable, and deliberately not claimed to be: `refusals` is a `Mapping`,
    so a derived `__hash__` hashes a dict and raises. Nothing in this cycle puts
    a `Capabilities` in a set or in a dict key, so the property is a test's
    assumption rather than a design requirement; the day something needs it, the
    honest place to decide that is the field's own type, not this test.
    """
    caps = Capabilities(
        languages=frozenset({Language.ST}),
        types=frozenset({IEC_BOOL, IEC_INT}),
        time_base_ns=1_000_000,
        io_model=IoModel.TAG_BASED,
        supports_retain=True,
        vendor_packs=frozenset(),
        blocks=frozenset({"TON"}),
        functions=frozenset({"ABS"}),
        refusals={},
        unspellable_literals=frozenset(),
        time_limit_ns=2_147_483_647 * 1_000_000,
    )
    assert caps.time_base_ns == 1_000_000
    with pytest.raises(FrozenInstanceError):
        caps.time_base_ns = 2_000_000  # type: ignore[misc]
    # A second instance carrying the same field values is equal — a *new* object,
    # so this is equality by value and not by identity — and one field changed is
    # not equal. `replace` is how both are built from one construction, which is
    # also what keeps this test in step with `Capabilities` gaining a field.
    assert replace(caps) == caps
    assert replace(caps, time_base_ns=2_000_000) != caps


def test_controller_facts_defaults_to_no_processor() -> None:
    """A fact we cannot derive and must not invent starts absent."""
    assert ControllerFacts().processor is None
    assert ControllerFacts(processor="1769-L33ER").processor == "1769-L33ER"
```

- [ ] **Step 2: Run it and watch it fail**

```bash
uv run pytest tests/targets/test_base.py -q
```

Expected: FAIL — `ModuleNotFoundError: No module named 'p2plc.targets'`.

- [ ] **Step 3: Write `src/p2plc/targets/base.py`**

Write `src/p2plc/targets/__init__.py` first, empty, with a one-line docstring: *"Targets. The registry arrives in Task 5."* This package needs its marker now rather than in Task 5 for the same reason `targets/l5x/` gets one in Task 8 — an explicit marker removes any dependence on namespace-package resolution under the editable install, and `tests/targets/test_base.py` imports `p2plc.targets.base` from this step onward.

```python
"""What a target is.

A target is one controller family: what it can express, how it spells what it can
express, and how it writes a file. `generators/` and `targets/` never import each
other — the one abstraction both sides name is `Dialect`, which lives beside the
traversal it parameterizes — so this module imports `generators/base.py` and
`generators/dialect.py` and nothing else from that package.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from ..generators.base import Artifact
from ..generators.dialect import Dialect
from ..ir.needs import LiteralKind
from ..ir.program import Language, Project
from ..ir.types import IecType


class IoModel(StrEnum):
    """How a target names its I/O, which is what decides whether a binding is derivable."""

    TAG_BASED = "TAG_BASED"
    DATA_TABLE = "DATA_TABLE"
    FIXED_CHANNEL = "FIXED_CHANNEL"


@dataclass(frozen=True, slots=True)
class Capabilities:
    """What one target can express.

    The first six fields are the design spec's §9 sketch verbatim. The rest were
    added by cycle 2 (§4): `blocks`, `functions` and `refusals` are what make a
    capability refusal a table a test can fail on *by name* rather than a
    sentence, `unspellable_literals` is the home for a divergence with no name to
    refuse against — a literal kind whose spelling the evidence leaves open — and
    `time_limit_ns` is the largest duration the target can represent (DINT
    milliseconds on Logix, a 16-bit preset on MicroLogix), which is what lets
    `E-CAP-003` refuse a preset past the range without the negotiation knowing
    any vendor's word width.

    `refusals` maps a name that appears in neither `blocks` nor `functions` to the
    reason it is absent, so `E-CAP-003`'s help line comes from the pack rather
    than from the negotiation, which knows nothing of a vendor's instruction set.
    """

    languages: frozenset[Language]
    types: frozenset[IecType]
    time_base_ns: int
    io_model: IoModel
    supports_retain: bool
    vendor_packs: frozenset[str]
    blocks: frozenset[str]
    functions: frozenset[str]
    refusals: Mapping[str, str]
    unspellable_literals: frozenset[LiteralKind]
    time_limit_ns: int | None


@dataclass(frozen=True, slots=True)
class ControllerFacts:
    """What only the user knows about the controller the file is for.

    Deliberately one optional field rather than an options bag: a target that
    needs nothing ignores it, and it exists because `ProcessorType` is a fact the
    IR cannot derive and this project must not invent (§6).
    """

    processor: str | None = None


class Target(Protocol):
    """One controller family: what it can do, how it spells things, how it writes."""

    name: str
    capabilities: Capabilities
    dialect: Dialect

    def identifier(self, raw: str) -> str:
        """A declared name as this target requires it to be spelled.

        The same function `dialect.name` applies to a name in the routine text,
        read from a second place so a diagnostic can compare it with the name the
        author actually wrote.

        This is a *policy*, not a report. `W-CAP-014` and the collision error are
        raised by `negotiate` (Task 7), which reads `requirement.names` and calls
        this — spec §10 says one pure function produces every target diagnostic,
        and a second producer is a second thing a caller can forget to run.
        """
        ...

    def write(
        self,
        project: Project,
        texts: Mapping[tuple[str, str], str],
        facts: ControllerFacts,
    ) -> Artifact:
        """The whole document.

        **Total**: it cannot fail for a user's reason. Every user-facing failure
        was decided by `negotiate` before this was called, so a failure in here is
        an `E-IR` bug rather than a diagnostic about the user's program.

        `texts` is keyed by `(program name, routine name)` because a routine is
        what the document contains, and two programs may each have a `run`.
        """
        ...


# `Artifact` is here because `Target.write` returns one and a target's own test
# imports it from this module: `no_implicit_reexport` is on, so a name another
# module imports from here has to be listed rather than merely bound.
__all__ = ["Artifact", "Capabilities", "ControllerFacts", "IoModel", "Target"]
```

- [ ] **Step 4: Run it and make it pass**

```bash
uv run pytest tests/targets/test_base.py -q && uv run mypy
```

Expected: PASS, clean.

- [ ] **Step 5: Commit**

```bash
git add -A
git commit -m "feat(targets): the Capabilities and Target protocols"
```

---

### Task 5: `targets/__init__.py` — the registry

Spec §4 and §5 step 3. `E-CAP-004` names the unknown target and lists what there is, exactly as `E-CAP-001` lists languages.

**Files:**
- Modify: `src/p2plc/targets/__init__.py` (the empty package marker Task 4 created)
- Test: `tests/targets/test_registry.py`

**Interfaces:**
- Consumes: `Capabilities`, `ControllerFacts`, `IoModel`, `Target` from `targets/base.py`; `CompileResult`, `DiagnosticSet`, `Err`, `Ok`, `error` from `diagnostics.py`.
- Produces:
  - `TARGETS: dict[str, Target]`
  - `register(target: Target) -> None`
  - `available_targets() -> tuple[str, ...]` — sorted
  - `target_for(name: str) -> CompileResult[Target]`

- [ ] **Step 1: Write the failing test**

`tests/targets/test_registry.py`:

```python
"""The target registry: a missing target is a diagnostic, not an exception."""

from collections.abc import Mapping

from p2plc.diagnostics import Err, Ok
from p2plc.generators.base import Artifact
from p2plc.generators.dialect import IEC, Dialect
from p2plc.ir.program import Language, Project
from p2plc.targets import TARGETS, available_targets, register, target_for
from p2plc.targets.base import Capabilities, ControllerFacts, IoModel


class Stub:
    """A target that writes nothing, for testing the registry and nothing else."""

    def __init__(self, name: str = "stub") -> None:
        self.name = name
        self.capabilities = Capabilities(
            languages=frozenset({Language.ST}),
            types=frozenset(),
            time_base_ns=1_000_000,
            io_model=IoModel.TAG_BASED,
            supports_retain=True,
            vendor_packs=frozenset(),
            blocks=frozenset(),
            functions=frozenset(),
            refusals={},
            unspellable_literals=frozenset(),
            time_limit_ns=None,
        )
        # Annotated, and not as a matter of style: `Target.dialect` is a Protocol
        # variable member, which is invariant, so an unannotated assignment infers
        # `IecDialect` — the concrete class `IEC` happens to be — and every call
        # that hands this stub to `register` or `negotiate` becomes an `arg-type`
        # error against `Target` (13 of them in Task 7's own file). The annotation
        # is what makes the member's type the protocol's.
        self.dialect: Dialect = IEC

    def identifier(self, raw: str) -> str:
        return raw

    def write(
        self,
        project: Project,
        texts: Mapping[tuple[str, str], str],
        facts: ControllerFacts,
    ) -> Artifact:
        """Writes nothing: the registry tests never build a document.

        The three annotations are `Target.write`'s, copied from the protocol
        rather than loosened: `register` takes a `Target`, so mypy checks this
        class against that protocol at every call below.
        """
        return Artifact(f"{project.name}.txt", Language.ST, "")


def test_an_unknown_target_lists_the_ones_there_are() -> None:
    result = target_for("no-such-controller")
    assert isinstance(result, Err)
    diagnostic = result.diagnostics.items[0]
    assert diagnostic.code == "E-CAP-004"
    assert "no-such-controller" in diagnostic.message
    assert diagnostic.help is not None
    for name in available_targets():
        assert name in diagnostic.help


def test_registration_replaces_rather_than_refuses() -> None:
    """A later cycle's better target wins without a migration step, as generators do."""
    first, second = Stub(), Stub()
    register(first)
    register(second)
    found = target_for("stub")
    assert isinstance(found, Ok)
    assert found.value is second
    del TARGETS["stub"]


def test_available_targets_is_sorted() -> None:
    assert available_targets() == tuple(sorted(available_targets()))
```

- [ ] **Step 2: Run it and watch it fail**

```bash
uv run pytest tests/targets/test_registry.py -q
```

Expected: FAIL — `ImportError: cannot import name 'TARGETS' from 'p2plc.targets'`.

- [ ] **Step 3: Fill `src/p2plc/targets/__init__.py`**

Task 4 left this file as an empty package marker. Keep its docstring line's promise and write the registry below it, replacing the placeholder sentence.

```python
"""The target registry.

A missing target is a capability diagnostic, not `None` and not an exception —
the same shape as the generator registry, for the same reason: asking this build
for MicroLogix is a user asking for something the tool cannot do, not a bug in
the tool.

`targets/l5x/` is imported at the bottom of this module and registered there, so
a pack is reachable as soon as one exists and nothing has to be added to a list
anywhere else. A pack imports `targets.base`, never this module, so the import
runs one way — the registry knows the pack, and the pack does not know the
registry.
"""

from __future__ import annotations

from ..diagnostics import CompileResult, DiagnosticSet, Err, Ok, error
from .base import Capabilities, ControllerFacts, IoModel, Target

TARGETS: dict[str, Target] = {}


def register(target: Target) -> None:
    """Add a target, replacing any earlier one under the same name."""
    TARGETS[target.name] = target


def available_targets() -> tuple[str, ...]:
    """The targets this build can write for, in a stable order."""
    return tuple(sorted(TARGETS))


def target_for(name: str) -> CompileResult[Target]:
    """The target of that name, or a capability diagnostic listing the others."""
    try:
        return Ok(TARGETS[name])
    except KeyError:
        available = ", ".join(available_targets())
        return Err(
            DiagnosticSet(
                (
                    error(
                        "E-CAP-004",
                        f"this build has no target named {name!r}",
                        None,
                        f"it writes: {available}" if available else "it writes nothing yet",
                    ),
                )
            )
        )


__all__ = [
    "TARGETS",
    "Capabilities",
    "ControllerFacts",
    "IoModel",
    "Target",
    "available_targets",
    "register",
    "target_for",
]
```

The `targets/l5x` import, the `register(L5X)` call and the `"L5X"` entry in `__all__` are **not** added here yet — Task 11 Step 4 adds all three, at the bottom, because until the pack exists this module has to import cleanly with an empty registry.

- [ ] **Step 4: Run it and make it pass**

```bash
uv run pytest tests/targets/test_registry.py -q && uv run mypy
```

Expected: PASS, clean.

- [ ] **Step 5: Commit**

```bash
git add -A
git commit -m "feat(targets): the target registry and E-CAP-004"
```

---

### Task 6: `ir/nodes.py::walk` and `ir/needs.py` — what a program needs of a target

Spec §4 and §5 step 2. `Requirement` is a derived view of the IR, like `net.py`/`step.py` — computed from a `Project` and from nothing else, so it is true of the program rather than of any controller. `walk` goes into `ir/nodes.py` first, because `needs.py` is its first caller and `referenced_paths` becomes its second.

**Files:**
- Modify: `src/p2plc/ir/nodes.py`
- Create: `src/p2plc/ir/needs.py` (already exists: Task 4 wrote `LiteralKind` into it to satisfy its import — extend that file, do not replace it)
- Test: `tests/ir/test_walk.py`, `tests/ir/test_needs.py`

**Interfaces:**
- Consumes: `ir/nodes.py`'s node types and `referenced_paths`; `ir/program.py`'s `Project`, `Tag`, `TagKind`, `Scope`, `Routine`, `Pou`, `TimerPreset`, `CounterPreset`; `ir/types.py`'s `IecType`, `ArrayType`, `BoolType`, `FbInstanceType`, `NumType`, `StringType`, `TimeType`.
- Produces:
  - `p2plc.ir.nodes.walk(statements: Sequence[Stmt]) -> tuple[Stmt | Expr, ...]`
  - `p2plc.ir.needs.TimeUseKind` — `StrEnum`: `TAG`, `PRESET`, `LITERAL`.
  - `p2plc.ir.needs.TimeUse` — frozen, slots: `ns: int`, `kind: TimeUseKind`, `where: str`, `span: SourceSpan | None`.
  - `p2plc.ir.needs.LiteralKind` — `StrEnum`: `BOOL`, `NUMBER`, `REAL`, `STRING`, `TIME`.
  - `p2plc.ir.needs.LiteralUse` — frozen, slots: `kind: LiteralKind`, `where: str`, `span: SourceSpan | None`.
  - `p2plc.ir.needs.NameKind` — `StrEnum`: `CONTROLLER`, `PROGRAM`, `ROUTINE`, `TAG`.
  - `p2plc.ir.needs.Name` — frozen, slots: `raw: str`, `kind: NameKind`, `scope: str`, `span: SourceSpan | None`.
  - `p2plc.ir.needs.Text` — frozen, slots: `value: str`, `where: str`, `span: SourceSpan | None`.
  - `p2plc.ir.needs.base_type(iec: IecType) -> IecType`
  - `p2plc.ir.needs.Requirement` — frozen, slots, fields in this order: `languages: frozenset[Language]`, `types: frozenset[IecType]`, `blocks: frozenset[str]`, `functions: frozenset[str]`, `time_uses: tuple[TimeUse, ...]`, `literals: tuple[LiteralUse, ...]`, `io_tags: tuple[Tag, ...]`, `retains: tuple[Tag, ...]`, `names: tuple[Name, ...]`, `texts: tuple[Text, ...]`, `headless_pous: tuple[Pou, ...]`.
  - `p2plc.ir.needs.requirement_of(project: Project) -> Requirement`

  `io_tags`, `retains` and `headless_pous` carry the IR objects rather than their names, so every diagnostic `negotiate` raises can point at the line the author wrote — which is the convention cycle 1 set and the design spec's §9 example shows (`--> conveyor.py:37`).

- [ ] **Step 1: Write the failing tests**

`tests/ir/test_walk.py`:

```python
"""`walk` sees every node, in a fixed order, and `referenced_paths` still agrees."""

from p2plc.ir.nodes import Assign, Call, FbInvoke, Lit, Ref, SourceSpan, Unary, UnaryOp, walk
from p2plc.ir.types import IEC_BOOL, IEC_INT, FbInstanceType


def span() -> SourceSpan:
    return SourceSpan("ex.py", 3, 5, 3, 12)


def a_ref(path: str) -> Ref:
    return Ref(path=path, type=IEC_BOOL, span=span())


def a_lit(value: int) -> Lit:
    return Lit(value=value, type=IEC_INT, span=span())


def test_walk_reaches_nested_expressions() -> None:
    statement = Assign(
        target=a_ref("P.a"),
        value=Call(func="ABS", args=(a_lit(1),), type=IEC_INT, span=span()),
        span=span(),
    )
    found = walk((statement,))
    assert statement in found
    assert any(isinstance(node, Call) for node in found)
    assert {node.path for node in found if isinstance(node, Ref)} == {"P.a"}
    assert {node.value for node in found if isinstance(node, Lit)} == {1}


def test_walk_reaches_every_operand_of_every_node() -> None:
    """An assignment's target and a unary's operand: two operands a shallow walk
    reaches past, and the assignment's is the one `referenced_paths` returns."""
    unary = Unary(
        op=UnaryOp.NOT, operand=a_ref("P.a"), type=IEC_BOOL, span=span()
    )
    statement = Assign(target=a_ref("P.b"), value=unary, span=span())
    found = walk((statement,))
    assert {node.path for node in found if isinstance(node, Ref)} == {"P.a", "P.b"}
    assert unary in found


def test_walk_reaches_an_invocations_instance() -> None:
    """The third operand a shallow walk drops, and the only one nothing else sees.

    `tests/ir/test_nodes.py`'s invocation case cannot catch a missing instance:
    measured, it gives the instance and the member's base the same `Ref`, so the
    path is found through the argument even when the walk never visits the
    instance. With `visit_expr(instance)` deleted, every other test here and in
    `test_nodes.py` still passes — which is why this case is written down.
    """
    r_trig = FbInstanceType("R_TRIG", ("CLK", "Q"))
    statement = FbInvoke(
        instance=Ref(path="P.edge", type=r_trig, span=span()),
        fb_name="R_TRIG",
        args=(("CLK", a_lit(1)),),
        span=span(),
    )
    found = walk((statement,))
    assert {node.path for node in found if isinstance(node, Ref)} == {"P.edge"}


def test_walk_is_depth_first_and_deterministic() -> None:
    first = Assign(target=a_ref("P.a"), value=a_lit(1), span=span())
    second = Assign(target=a_ref("P.b"), value=a_lit(2), span=span())
    assert walk((first, second)) == walk((first, second))
    assert walk((first, second)).index(first) < walk((first, second)).index(second)
```

`tests/ir/test_needs.py`:

```python
"""What a program needs of a target, derived from the IR alone."""

from p2plc.diagnostics import Ok
from p2plc.frontend.compiler import compile_source
from p2plc.ir.needs import LiteralKind, NameKind, Requirement, TimeUseKind, requirement_of
from p2plc.ir.nodes import SourceSpan
from p2plc.ir.program import Language, Pou, PouKind, Project
from p2plc.ir.types import IEC_DINT

# `Pou.span` is required, so a POU built from the IR rather than from source still
# needs a real one: `span=None` is a mypy error in a strict repo.
EMPTY_SPAN = SourceSpan("empty.py", 1, 1, 1, 6)

SOURCE = '''
from p2plc import (
    BOOL, DINT, INT, TIME, TON, TIMER, INPUT, INTERNAL, RETAIN,
    plc_program, routine, ST,
)


speed: DINT = INTERNAL(initial=0)
sealed: BOOL = RETAIN(initial=False)


@plc_program
class Conveyor:
    start: BOOL = INPUT(di=0)
    motor: BOOL = INTERNAL(initial=False)
    count: INT = INTERNAL(initial=0)
    delay: TIME = INTERNAL(initial=0)
    jam: TON = TIMER(preset=TIME(s=5))

    @routine(language=ST)
    def run(self) -> None:
        self.jam(IN=self.start, PT=TIME(ms=250))
        self.motor = self.jam.Q & ~self.start
        if self.motor & True:
            self.count = self.count + 1
'''

# Every shape above is the accepted DSL, measured against the real compiler:
# `compile_source(SOURCE, project_name="Conveyor")` is `Ok`. Every declaration in
# it is load-bearing for a test below — the TON instance (NEED.blocks, and the
# FbInstanceType in NEED.types, which is there because the instance *is* the
# structure the document declares, not because a target has to spell it:
# `negotiate`'s type loop skips an `FbInstanceType` on purpose, and the block —
# `NEED.blocks` — is the fact a target must be able to express), the TIME
# tag (the only route to a TAG-kind time use, because a tag's own type is what
# produces one), the INPUT tag (nonzero NEED.io_tags), the RETAIN tag, the DINT
# in NEED.types, two controller-scoped tags (a CONTROLLER name with an empty
# scope, and the project's name, which is the one name written nowhere in the
# source), and a BOOL literal plus a NUMBER literal in the *body* — a tag's
# initializer is not a LiteralUse.
#
# The accepted forms are the ones tests/golden/*/program.py uses: an annotation
# and an initializer on every tag, INPUT(di=…), INTERNAL(initial=…),
# RETAIN(initial=…), TIMER(preset=TIME(…)), and `&`/`|`/`~` rather than
# `and`/`or`/`not` (E-SYN-010/E-SYN-011). A controller-scoped tag is referenced
# bare; `Conveyor.` in front of one is E-TYP-052.


def need_of(source: str = SOURCE) -> Requirement:
    compiled = compile_source(source, project_name="Conveyor")
    assert isinstance(compiled, Ok)
    return requirement_of(compiled.value.project)


def test_languages_and_blocks() -> None:
    need = need_of()
    assert need.languages == frozenset({Language.ST})
    assert need.blocks == frozenset({"TON"})
    assert need.functions == frozenset()


def test_a_type_is_required_by_its_element() -> None:
    need = need_of()
    assert IEC_DINT in need.types


def test_time_uses_cover_the_preset_and_the_literal() -> None:
    need = need_of()
    found = {use.kind: use.ns for use in need.time_uses}
    assert found[TimeUseKind.PRESET] == 5_000_000_000
    assert found[TimeUseKind.LITERAL] == 250_000_000


def test_a_time_typed_tag_is_a_time_use_of_kind_tag() -> None:
    """The tag's own type produces the use, not its value: the ns is 0.

    It is the case W-CAP-012 exists for — a target that cannot declare a TIME at
    all — and it is tag-shaped rather than value-shaped, so a program whose only
    times are presets and literals never reaches it.
    """
    need = need_of()
    assert {use.kind for use in need.time_uses} == {
        TimeUseKind.PRESET,
        TimeUseKind.LITERAL,
        TimeUseKind.TAG,
    }
    assert [use.ns for use in need.time_uses if use.kind is TimeUseKind.TAG] == [0]


def test_every_diagnostic_can_point_at_the_source_line() -> None:
    """A capability warning without a span is one a user cannot act on."""
    need = need_of()
    assert all(use.span is not None for use in need.time_uses)
    assert all(
        name.span is not None for name in need.names if name.kind is not NameKind.CONTROLLER
    )
    # The project's own name is the one declaration no source line holds, so it is
    # the one name with nowhere to point.
    assert [name.span for name in need.names if name.kind is NameKind.CONTROLLER] == [None]


def test_literals_are_classified() -> None:
    """Three kinds, and the third one is worth naming here rather than discovering.

    `TIME` is in the set because the fixture's routine body carries a `TIME(...)`
    *value* in `self.jam(IN=self.start, PT=TIME(ms=250))`, and a `TimeLit` is a
    `LiteralUse` of kind `TIME`. The fixture's `delay: TIME = INTERNAL(initial=0)`
    contributes nothing: a tag's initializer is not a `LiteralUse` at all, so this
    is the only TIME literal the walk can see.
    """
    need = need_of()
    assert {use.kind for use in need.literals} == {
        LiteralKind.BOOL, LiteralKind.NUMBER, LiteralKind.TIME
    }


def test_names_carry_their_kind_and_scope() -> None:
    need = need_of()
    found = {(name.kind, name.scope, name.raw) for name in need.names}
    # A controller-scoped tag is a `TAG`: `CONTROLLER` is the project's own name,
    # which is the one `Name` with no scope and no span (see the test above).
    assert (NameKind.TAG, "", "speed") in found
    assert (NameKind.PROGRAM, "", "Conveyor") in found
    assert (NameKind.ROUTINE, "Conveyor", "run") in found
    assert (NameKind.TAG, "Conveyor", "jam") in found


def test_retains_and_io_bindings_are_carried_whole() -> None:
    need = need_of()
    assert [tag.name for tag in need.retains] == ["sealed"]
    # The `io is not None` guard is the writer's own (`writer._io_note`), and the
    # line under it is what keeps the guard from quietly skipping a tag: this
    # program has one I/O-bound tag, and it must carry its binding.
    assert [tag.io.channel for tag in need.io_tags if tag.io is not None] == [0]
    assert all(tag.io is not None for tag in need.io_tags)


def test_texts_carry_every_doc_and_string() -> None:
    """A doc, or a STRING tag's initializer, is text the document has to carry.

    A source comment is not: nothing in the IR keeps one, so it cannot reach a
    target. The `]]>` in each value is the case that matters here, because a
    routine's logic goes into CDATA and that sequence ends it.
    """
    need = need_of(
        SOURCE.replace(
            "speed: DINT = INTERNAL(initial=0)",
            'speed: DINT = INTERNAL(initial=0, doc="a]]>b")\n'
            'note: STRING = INTERNAL(initial="c]]>d")',
        )
    )
    assert {text.value for text in need.texts} >= {"a]]>b", "c]]>d"}


def test_headless_pou_is_reported() -> None:
    """A POU with no routine is not a program, and a target must be able to refuse it.

    Built from the IR rather than from source: the frontend refuses a POU with no
    routine long before this, and this covers the pack's side of the contract for
    a value the IR can still hold.
    """
    empty = Project(
        name="Empty",
        tags=(),
        pous=(
            Pou(
                name="Empty",
                kind=PouKind.PROGRAM,
                tags=(),
                routines=(),
                doc=None,
                span=EMPTY_SPAN,
            ),
        ),
    )
    need = requirement_of(empty)
    assert [pou.name for pou in need.headless_pous] == ["Empty"]
```

One note on that file's import block: until Step 3 has written `src/p2plc/ir/needs.py`, `uv run ruff check` reports `I001` on it and asks for a blank line after the `p2plc.ir.needs` import, because ruff sorts an import that resolves to no file outside the first-party section. Leave the order as written — the same import of an existing module in the same position (`p2plc.ir.nodes`) is clean, and so is this block once the module exists.

- [ ] **Step 2: Run them and watch them fail**

```bash
uv run pytest tests/ir/test_walk.py tests/ir/test_needs.py -q
```

Expected: FAIL — `ImportError: cannot import name 'walk'`.

- [ ] **Step 3: Add `walk` to `ir/nodes.py`, and rebuild `referenced_paths` on it**

```python
def walk(statements: Sequence[Stmt]) -> tuple[Stmt | Expr, ...]:
    """Every statement and expression in a body, in a fixed depth-first order.

    Every operand of every node is reached, an assignment's target and an
    invocation's instance included. Those two are the ones a shallow walk drops,
    and dropping them is silent: `referenced_paths` would return a set that is
    short by exactly the tag an assignment writes to and the instance a block is
    invoked on, and every caller would believe it.

    One traversal, so that the several questions asked of a routine body — which
    tags does it reference, what types does it touch, does it contain this
    construct — cannot answer differently from one another. The order is
    deterministic because a diagnostic's position in a report must not depend on
    dict iteration order.

    A node this walk does not know raises: a silently skipped node would make
    every question asked of the walk quietly wrong, which is worse than loud.
    """
    found: list[Stmt | Expr] = []

    def visit_expr(expr: Expr) -> None:
        found.append(expr)
        match expr:
            case Unary(operand=operand):
                visit_expr(operand)
            case Binary(left=left, right=right):
                visit_expr(left)
                visit_expr(right)
            case Member(base=base):
                visit_expr(base)
            case Call(args=args):
                for argument in args:
                    visit_expr(argument)
            case Ref() | Lit() | TimeLit():
                pass
            case _:
                raise AssertionError(f"unhandled expression {expr!r}")

    def visit_stmt(statement: Stmt) -> None:
        found.append(statement)
        match statement:
            case Assign(target=target, value=value):
                visit_expr(target)
                visit_expr(value)
            case FbInvoke(instance=instance, args=args):
                visit_expr(instance)
                for _, value in args:
                    visit_expr(value)
            case If(branches=branches, orelse=orelse):
                for branch in branches:
                    visit_expr(branch.condition)
                    for nested in branch.body:
                        visit_stmt(nested)
                for nested in orelse:
                    visit_stmt(nested)
            case For(var=var, start=start, stop=stop, step=step, body=body):
                visit_expr(var)
                visit_expr(start)
                visit_expr(stop)
                visit_expr(step)
                for nested in body:
                    visit_stmt(nested)
            case Return():
                pass
            case _:
                raise AssertionError(f"unhandled statement {statement!r}")

    for statement in statements:
        visit_stmt(statement)
    return tuple(found)
```

Then reimplement `referenced_paths` on it, keeping the existing signature exactly (read the current one and keep its return type — `st.py:219`'s `_externals` builds every golden's `VAR_EXTERNAL` block from this answer, so the refactor has to answer exactly as it did). It is `statements: Iterable[Stmt]` (`src/p2plc/ir/nodes.py:178`), so the parameter is not narrowed to `Sequence`:

```python
def referenced_paths(statements: Iterable[Stmt]) -> frozenset[str]:
    """Every ``Ref`` path a body mentions, and nothing else.

    Built on ``walk`` so the project has one traversal rather than two. The net
    for this refactor is ``tests/ir/test_nodes.py``'s five cases over this
    function: three of them name an assignment's target in their expected set
    (``…finds_every_tag_a_statement_mentions``, ``…descends_into_nested_bodies``,
    ``…finds_a_tag_passed_to_a_standard_function``), so a walk that stopped
    reaching ``Assign.target`` fails them by name. The corpus's ``.st`` goldens
    are **not** the net: measured, they pass with either traversal, because in
    the corpus every tag an assignment writes to is also reached from a position
    the walk does visit, so dropping the two fields changes no ``VAR_EXTERNAL``
    block.

    The signature is the one this function already had, and an iterable is not a
    sequence, so it is materialised for ``walk`` — its only caller
    (`st.py:219`) passes a tuple, so nothing pays for that today.
    """
    return frozenset(node.path for node in walk(tuple(statements)) if isinstance(node, Ref))
```

Two imports change in `ir/nodes.py`: the `collections.abc` line gains `Sequence` (that is `walk`'s parameter) and keeps `Iterable` (that is `referenced_paths`'s). The `Expr` in `walk`'s return type is the module's own union at `src/p2plc/ir/nodes.py:118`, beside `Stmt` at :175 — it is in this file already, not a name to invent.

- [ ] **Step 4: Run the walk test, then the whole suite, to prove the refactor moved nothing**

```bash
uv run pytest tests/ir/test_walk.py -q
uv run pytest -q && uv run ruff check . && uv run mypy
git status --porcelain tests/golden
```

Expected: green, clean, and nothing at all for `tests/golden`. The last line is a check that the refactor did not move the ST generator's output; it is not a check that the traversal reaches everything, which is what `tests/ir/test_nodes.py` and `tests/ir/test_walk.py` are for.

- [ ] **Step 5: Write `src/p2plc/ir/needs.py`**

```python
"""What a program needs of a target, derived from the IR.

A derived view, like ``net.py`` and ``step.py``: computed from a ``Project`` and
from nothing else, so it is true of the program rather than of any particular
controller. `targets/negotiate.py` compares it with a target's `Capabilities`,
which is the only place the two meet.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from .nodes import Call, FbInvoke, Lit, Ref, SourceSpan, TimeLit, walk
from .program import (
    CounterPreset,
    Language,
    Pou,
    Project,
    Scope,
    Tag,
    TagKind,
    TimerPreset,
)
from .types import ArrayType, FbInstanceType, IecType, TimeType


class TimeUseKind(StrEnum):
    """Where a duration came from, which is what decides who may refuse it."""

    TAG = "TAG"          # a time-typed tag
    PRESET = "PRESET"    # a timer instance's PT
    LITERAL = "LITERAL"  # a duration written in an expression


@dataclass(frozen=True, slots=True)
class TimeUse:
    ns: int
    kind: TimeUseKind
    where: str
    span: SourceSpan | None


class LiteralKind(StrEnum):
    """The literal families a target may or may not be able to spell."""

    BOOL = "BOOL"
    NUMBER = "NUMBER"
    REAL = "REAL"
    STRING = "STRING"
    TIME = "TIME"


@dataclass(frozen=True, slots=True)
class LiteralUse:
    kind: LiteralKind
    where: str
    span: SourceSpan | None


class NameKind(StrEnum):
    CONTROLLER = "CONTROLLER"
    PROGRAM = "PROGRAM"
    ROUTINE = "ROUTINE"
    TAG = "TAG"


@dataclass(frozen=True, slots=True)
class Name:
    """One declared name, with what it is and where it lives.

    ``scope`` is the empty string for anything controller-wide and the owning
    POU's name for anything program-scoped — the pair that makes two programs'
    ``run`` routines distinguishable.
    """

    raw: str
    kind: NameKind
    scope: str
    span: SourceSpan | None


@dataclass(frozen=True, slots=True)
class Text:
    """A string the document has to carry: a doc, or a ``STRING`` value."""

    value: str
    where: str
    span: SourceSpan | None


@dataclass(frozen=True, slots=True)
class Requirement:
    """Everything about a program that a target has to be able to express.

    Tag-shaped facts carry the ``Tag`` rather than its name, so every diagnostic
    derived from them can point at the line the author wrote.
    """

    languages: frozenset[Language]
    types: frozenset[IecType]
    blocks: frozenset[str]
    functions: frozenset[str]
    time_uses: tuple[TimeUse, ...]
    literals: tuple[LiteralUse, ...]
    io_tags: tuple[Tag, ...]
    retains: tuple[Tag, ...]
    names: tuple[Name, ...]
    texts: tuple[Text, ...]
    headless_pous: tuple[Pou, ...]


def base_type(iec: IecType) -> IecType:
    """The element type of an array; anything else is itself.

    A target's ``types`` speaks of elements, because ``ARRAY[0..3] OF INT`` needs
    only ``INT`` to exist.
    """
    return iec.element if isinstance(iec, ArrayType) else iec


def _literal_kind(value: bool | int | float | str) -> LiteralKind:
    match value:
        case bool():
            return LiteralKind.BOOL
        case float():
            return LiteralKind.REAL
        case str():
            return LiteralKind.STRING
        case int():
            return LiteralKind.NUMBER
    raise AssertionError(f"unhandled literal {value!r}")


def requirement_of(project: Project) -> Requirement:
    """Derive the requirement. Pure, and independent of any target."""
    languages: set[Language] = set()
    types: set[IecType] = set()
    blocks: set[str] = set()
    functions: set[str] = set()
    time_uses: list[TimeUse] = []
    literals: list[LiteralUse] = []
    io_tags: list[Tag] = []
    retains: list[Tag] = []
    names: list[Name] = []
    texts: list[Text] = []

    names.append(Name(project.name, NameKind.CONTROLLER, "", None))
    for tag in project.tags:
        _take_tag(tag, tag.name, "", types, time_uses, literals, io_tags, retains, names, texts)

    headless: list[Pou] = []
    for pou in project.pous:
        names.append(Name(pou.name, NameKind.PROGRAM, "", pou.span))
        if pou.doc:
            texts.append(Text(pou.doc, pou.name, pou.span))
        if not pou.routines:
            headless.append(pou)
        for tag in pou.tags:
            _take_tag(
                tag, f"{pou.name}.{tag.name}", pou.name, types, time_uses, literals,
                io_tags, retains, names, texts,
            )
        for routine in pou.routines:
            languages.add(routine.language)
            names.append(Name(routine.name, NameKind.ROUTINE, pou.name, routine.span))
            if routine.doc:
                texts.append(Text(routine.doc, f"{pou.name}.{routine.name}", routine.span))
            _take_body(
                routine.body, f"{pou.name}.{routine.name}", types, blocks, functions,
                time_uses, literals,
            )

    # A declared FB instance is a block the program needs even before it is called:
    # the document has to declare the instance, not only invoke it.
    for tag in project.all_tags():
        if isinstance(tag.type, FbInstanceType):
            blocks.add(tag.type.fb_name)

    return Requirement(
        languages=frozenset(languages),
        types=frozenset(types),
        blocks=frozenset(blocks),
        functions=frozenset(functions),
        time_uses=tuple(time_uses),
        literals=tuple(literals),
        io_tags=tuple(io_tags),
        retains=tuple(retains),
        names=tuple(names),
        texts=tuple(texts),
        headless_pous=tuple(headless),
    )


def _take_body(
    body: tuple[Stmt, ...],  # type: ignore[name-defined]  # imported below
    where: str,
    types: set[IecType],
    blocks: set[str],
    functions: set[str],
    time_uses: list[TimeUse],
    literals: list[LiteralUse],
) -> None:
    """Fold one routine's body into the accumulating requirement."""
    for node in walk(body):
        match node:
            case FbInvoke(fb_name=fb_name):
                blocks.add(fb_name)
            case Call(func=func):
                functions.add(func)
            case TimeLit(ns=ns, span=span):
                time_uses.append(TimeUse(ns, TimeUseKind.LITERAL, where, span))
                literals.append(LiteralUse(LiteralKind.TIME, where, span))
            case Lit(value=value, span=span):
                literals.append(LiteralUse(_literal_kind(value), where, span))
            case Ref(type=iec) if not isinstance(iec, FbInstanceType):
                types.add(base_type(iec))
            case _:
                pass


def _take_tag(
    tag: Tag,
    path: str,
    scope: str,
    types: set[IecType],
    time_uses: list[TimeUse],
    literals: list[LiteralUse],
    io_tags: list[Tag],
    retains: list[Tag],
    names: list[Name],
    texts: list[Text],
) -> None:
    """Fold one tag into the accumulating requirement."""
    names.append(Name(tag.name, NameKind.TAG, scope, tag.span))
    if tag.doc:
        texts.append(Text(tag.doc, path, tag.span))
    types.add(base_type(tag.type))
    if isinstance(base_type(tag.type), TimeType):
        # `base_type`, not `tag.type`: an `ARRAY[0..3] OF TIME` is a TIME tag too,
        # and `_value_element` converts its elements to whole milliseconds exactly
        # as it does a scalar's — a retype nothing would record without this.
        time_uses.append(TimeUse(0, TimeUseKind.TAG, path, tag.span))
    match tag.initial:
        case TimerPreset(ns=ns):
            time_uses.append(TimeUse(ns, TimeUseKind.PRESET, path, tag.span))
        case CounterPreset():
            pass
        case bool() | int() | float() as value:
            del value
        case str() as value:
            texts.append(Text(value, path, tag.span))
        case None:
            pass
    if tag.io is not None:
        io_tags.append(tag)
    if tag.kind is TagKind.RETAIN:
        retains.append(tag)
```

Two things to fix as the type checker names them, both one-liners: the `Stmt` name in `_take_body`'s annotation comes from `ir.nodes` (`from .nodes import Stmt`) — and delete the `# type: ignore[name-defined]` beside that parameter when you add the import, because that comment exists only to keep this fence readable before the import does; measured, mypy reports it as `unused-ignore` once `Stmt` resolves, and `warn_unused_ignores` is on. And the `Scope` import is only needed if the implementation chooses to branch on `tag.scope` rather than passing `scope` in — delete whichever import is unused. `types` deliberately includes an `FbInstanceType` for a declared instance, because the instance *is* a structure the document declares; the `Ref` case excludes one, because a reference to it is not a type requirement.

- [ ] **Step 6: Run the tests, fixing those details as the failures name them**

```bash
uv run pytest tests/ir -q && uv run ruff check . && uv run mypy
```

Expected: PASS, clean.

- [ ] **Step 7: Commit**

```bash
git add -A
git commit -m "feat(ir): derive what a program needs of a target"
```

---

### Task 7: `targets/negotiate.py` — every capability decision, before any output exists

Spec §10's table, one pure function, and the naming rows are part of it — §10's own first sentence says one function produces every target diagnostic, so nothing about a target's names is decided anywhere else. `negotiate` reads `requirement.names`, calls `target.identifier` per name, and raises `W-CAP-014` on a change and `E-CAP-003` on a collision.

**Files:**
- Create: `src/p2plc/targets/negotiate.py`
- Create: `tests/targets/__init__.py` (empty)
- Modify: `src/p2plc/targets/base.py` (add `quantize`; `Capabilities.time_limit_ns` is Task 4's and is already there — verify it and its docstring, do not add it)
- Test: `tests/targets/test_negotiate.py`

The package marker is this task's and not Task 4's or Task 5's, because this is the first test file under `tests/targets/` that imports a sibling: it takes `Stub` from `test_registry.py` with `from .test_registry import Stub`, and a relative import needs a parent package — without a marker pytest imports the module top-level and that line raises `ImportError: attempted relative import with no known parent package`. `tests/golden/` is the other way of solving it (absolute sibling imports, no marker) and it is written the way it is for exactly this reason; a marker is the smaller change here. Tasks 4 and 5 are unaffected: their files are then imported as `targets.test_base` and `targets.test_registry` instead of by bare basename, which nothing in them depends on.

**Interfaces:**
- Consumes: `Requirement` and friends from `ir/needs.py`; `Capabilities`, `Target` from `targets/base.py`; `DiagnosticSet`, `warning`, `error` from `diagnostics.py`.
- Produces:
  - `p2plc.targets.base.quantize(ns: int, base_ns: int) -> int` — the nearest multiple of `base_ns`, ties away from zero.
  - `p2plc.targets.base.Capabilities.time_limit_ns: int | None` — the largest duration the target can represent, or `None` for unbounded. (Departure 2's fifth added field, and **Task 4's** to declare: Step 3 of this task verifies it is present and that its docstring carries the sentence this task's `E-CAP-003` range check depends on. One field, one owner.)
  - `p2plc.targets.negotiate.negotiate(requirement: Requirement, target: Target) -> DiagnosticSet`

- [ ] **Step 1: Write the failing test**

Create `tests/targets/__init__.py` empty first, then write `tests/targets/test_negotiate.py`:

```python
"""One pure function decides everything a target cannot express.

Each test names one row of the design's §10 table. Three cases are built from the
IR rather than from a program, on purpose: a POU with no routine, which the
frontend refuses long before this; a requirement that names a standard function,
which is how the function row of the table is reached; and an `ARRAY[0..3] OF
TIME` tag, which no DSL construct produces.
"""

from collections.abc import Callable
from dataclasses import replace
from typing import Any

from p2plc.diagnostics import Ok
from p2plc.frontend.compiler import compile_source
from p2plc.ir.needs import LiteralKind, Requirement, Text, requirement_of
from p2plc.ir.nodes import SourceSpan
from p2plc.ir.program import Language, Pou, PouKind, Project, Routine, Scope, Tag, TagKind
from p2plc.ir.types import IEC_BOOL, ArrayType, TimeType
from p2plc.targets.base import Capabilities, IoModel, quantize
from p2plc.targets.negotiate import negotiate

from .test_registry import Stub

# `Pou.span` is required, so the headless POU below needs a real one.
EMPTY_SPAN = SourceSpan("empty.py", 1, 1, 1, 6)

# The timers corpus, plus the shapes only the other corpora have: controller-scoped
# tags (conveyor's retained tag), two I/O-bound tags (every corpus), a TIME-typed
# tag, and a 5-second preset against a 250 ms call (timers). Every one of those is
# load-bearing below — the TIME tag is the only route to W-CAP-012 this corpus can
# take, the BOOL literal in the body is the only route to the unspellable-literal
# row, and the two I/O tags are what W-CAP-013 counts. It compiles today; if a
# later change to the DSL stops it, fix the source here rather than the assertion
# below it.
COMPILED = compile_source(
    '''
from p2plc import (
    BOOL, TIME, TON, TIMER, INPUT, OUTPUT, INTERNAL, RETAIN,
    plc_program, routine, ST,
)


sealed: BOOL = RETAIN(initial=False)


@plc_program(name="Conveyor")
class Conveyor:
    start: BOOL = INPUT(di=0)
    motor: BOOL = OUTPUT(do=0)
    elapsed: TIME = INTERNAL(initial=0)
    jam: TON = TIMER(preset=TIME(s=5))

    @routine(language=ST)
    def run(self) -> None:
        self.jam(IN=self.start, PT=TIME(ms=250))
        if self.jam.Q:
            self.motor = True
''',
    project_name="Conveyor",
)
assert isinstance(COMPILED, Ok)
NEED = requirement_of(COMPILED.value.project)


def codes(target: Stub) -> list[str]:
    return [d.code for d in negotiate(NEED, target).items]


def capable_capabilities() -> Capabilities:
    """Everything this program needs, and nothing more, so nothing fires.

    The three sets are *derived from `NEED`* rather than hand-written, because a
    hand-written set silently stops covering the program the moment the program
    gains a type, a block or a function — and the failure then looks like a
    capability bug in `negotiate` rather than a stale test. `io_model` is a
    data-table model, because a tag-based one warns about every I/O-bound tag
    (W-CAP-013); `time_base_ns=1` is "no rounding", so W-CAP-011 cannot fire; the
    identifier rule is `Stub`'s own, which is the identity, so W-CAP-014 cannot.
    """
    return replace(
        Stub("l5x").capabilities,
        languages=NEED.languages,
        types=NEED.types,
        blocks=NEED.blocks,
        functions=NEED.functions,
        io_model=IoModel.DATA_TABLE,
        time_base_ns=1,
        time_limit_ns=None,
        supports_retain=True,
    )


def a_target(**overrides: Any) -> Stub:
    """A capable target with capabilities replaced, so each test names its row.

    One spelling for every edit: `dataclasses.replace` on the capable set, which
    cannot silently drop a field the way a hand-written constructor can when
    `Capabilities` gains one.

    `**overrides: Any` rather than `object`: mypy checks a `**kwargs` dict
    against every field of the dataclass `replace` is called on, so `object`
    produces one `arg-type` per `Capabilities` field at the `replace` call below
    — nine today, one more per field the design adds — and each is a false
    alarm about a test that passes. A narrower annotation cannot be written
    (each caller names a different field), and `Any` is what this repo already
    uses where a test helper is genuinely dynamic (`dsl/decorators.py`,
    `frontend/builder.py`), so no `# type: ignore` is needed.
    """
    target = Stub("l5x")
    target.capabilities = replace(capable_capabilities(), **overrides)
    return target


def capable_target() -> Stub:
    """The stub target, able to do everything this program needs."""
    return a_target()


def a_tag_based_target() -> Stub:
    """A capable target that binds its I/O to module tags instead of a data table.

    This program has no such modules, so every I/O-bound tag of it is warned
    about — the one row `capable_target()` must never reach, and the reason it is
    not tag-based.
    """
    return a_target(io_model=IoModel.TAG_BASED)


def test_a_capable_target_produces_nothing() -> None:
    assert codes(capable_target()) == []


def test_e_cap_002_when_the_language_is_unsupported() -> None:
    """A language is a property of the whole program, so this error is the one
    diagnostic in the table that has no single line to point at."""
    diagnostics = negotiate(NEED, a_target(languages=frozenset()))
    assert [d.code for d in diagnostics.errors] == ["E-CAP-002"]
    assert diagnostics.errors[0].span is None
    assert diagnostics.errors[0].help is not None


def test_e_cap_003_names_the_block_and_uses_the_packs_reason() -> None:
    target = a_target(blocks=frozenset(), refusals={"TON": "no TIMER structure in Micro800"})
    diagnostics = negotiate(NEED, target)
    assert [d.code for d in diagnostics.errors] == ["E-CAP-003"]
    assert "TON" in diagnostics.errors[0].message
    assert diagnostics.errors[0].help == "no TIMER structure in Micro800"


def test_e_cap_003_for_a_block_the_pack_refuses_without_a_reason() -> None:
    """A pack that forgets the reason still gets a diagnostic, not a KeyError."""
    diagnostics = negotiate(NEED, a_target(blocks=frozenset(), refusals={}))
    assert "E-CAP-003" in [d.code for d in diagnostics.items]
    assert diagnostics.errors[0].help is not None


def test_e_cap_003_for_a_type_with_no_counterpart() -> None:
    """One type removed from a target that covers every other one, so the row is
    the only thing that can fire — `NEED.types` holds three entries, and the two
    hand-written sets this used to carry could not have named them."""
    assert codes(a_target(types=NEED.types - {IEC_BOOL})) == ["E-CAP-003"]


def test_e_cap_003_for_a_function_the_target_lacks() -> None:
    """A function is a row of its own, reached through the same loop as a block.

    Built by replacing the requirement rather than by writing a program that calls
    one, because the fixture above needs no call for any other row.
    """
    need: Requirement = replace(NEED, functions=frozenset({"TO_INT"}))
    diagnostics = negotiate(need, capable_target())
    assert [d.code for d in diagnostics.errors] == ["E-CAP-003"]
    assert "TO_INT" in diagnostics.errors[0].message


def test_e_cap_003_for_a_headless_pou() -> None:
    empty = Project(
        name="Empty",
        tags=(),
        pous=(
            Pou(
                name="Empty",
                kind=PouKind.PROGRAM,
                tags=(),
                routines=(),
                doc=None,
                span=EMPTY_SPAN,
            ),
        ),
    )
    diagnostics = negotiate(requirement_of(empty), capable_target())
    assert [d.code for d in diagnostics.errors] == ["E-CAP-003"]


def test_e_cap_003_for_a_duration_past_the_targets_range() -> None:
    """§10's third row: the pack knows its own word width, and this function
    does not — it only compares against `time_limit_ns`."""
    target = a_target(
        time_base_ns=1_000_000,
        time_limit_ns=1_000_000_000,  # one second; the program asks for five
    )
    assert "E-CAP-003" in codes(target)


def test_e_cap_003_for_a_literal_the_target_cannot_spell() -> None:
    target = a_target(unspellable_literals=frozenset({LiteralKind.BOOL}))
    diagnostics = negotiate(NEED, target)
    assert [d.code for d in diagnostics.errors] == ["E-CAP-003"]
    assert "BOOL" in diagnostics.errors[0].message


def test_e_cap_003_for_a_retained_tag_when_the_target_has_no_retain() -> None:
    assert "E-CAP-003" in codes(a_target(supports_retain=False))


def test_e_cap_003_for_text_xml_cannot_carry() -> None:
    """A control character in a doc is not an escaping problem: XML 1.0 cannot
    represent it at all, so no document any writer could produce will hold it."""
    hostile = replace(NEED, texts=(*NEED.texts, Text("a\x07b", "Conveyor", None)))
    assert "E-CAP-003" in [d.code for d in negotiate(hostile, capable_target()).items]


def test_w_cap_011_when_a_duration_loses_precision() -> None:
    """A coarse time base rounds the smallest duration the program states.

    On this base the 5 s preset and the TIME tag are both exact — they are whole
    multiples of 100 ms — and the 250 ms literal is not, so the one warning comes
    from the literal. That is a fact about the program's numbers and the base, not
    about the declaration order, and the number on the controller is the one the
    author did not write.
    """
    target = a_target(time_base_ns=100_000_000, time_limit_ns=None)
    diagnostics = negotiate(NEED, target)
    assert not diagnostics.errors
    assert [d.code for d in diagnostics.warnings] == ["W-CAP-011"]
    assert diagnostics.warnings[0].span is not None


def test_w_cap_012_when_a_time_tag_is_retyped() -> None:
    """`TIME` is not in the target's types, which is the same fact as "a time tag
    becomes a DINT of milliseconds" seen from the type checker's side.

    The tag is the only use this fires for: a preset and a literal are values, and
    the row is about a declaration whose type the target cannot hold.
    """
    target = a_target(types=NEED.types - {TimeType()}, time_base_ns=1, time_limit_ns=None)
    diagnostics = negotiate(NEED, target)
    assert [d.code for d in diagnostics.warnings] == ["W-CAP-012"]
    assert diagnostics.warnings[0].span is not None


def test_w_cap_012_for_an_array_of_time() -> None:
    """A TIME tag is a TIME tag at its element type too, and only `base_type` says so.

    No DSL construct builds an `ArrayType` — measured, it appears in `ir/types.py`
    and in hand-built IRs, nowhere else — so this program is written out by hand,
    the way the cases above are. The tag's initial value is left off rather than
    given a sequence `InitialValue` does not admit: what is under test is the walk,
    and the walk reads the declaration.
    """
    arrays = Project(
        name="Arrays",
        tags=(),
        pous=(
            Pou(
                name="Arrays",
                kind=PouKind.PROGRAM,
                tags=(
                    Tag(
                        name="delays",
                        type=ArrayType(TimeType(), length=4),
                        kind=TagKind.INTERNAL,
                        scope=Scope.CONTROLLER,
                        io=None,
                        initial=None,
                        doc=None,
                        span=EMPTY_SPAN,
                    ),
                ),
                routines=(
                    Routine(
                        name="main",
                        language=Language.ST,
                        body=(),
                        doc=None,
                        span=EMPTY_SPAN,
                    ),
                ),
                doc=None,
                span=EMPTY_SPAN,
            ),
        ),
    )
    target = a_target(
        types=capable_capabilities().types - {TimeType()},
        time_base_ns=1,
        time_limit_ns=None,
    )
    diagnostics = negotiate(requirement_of(arrays), target)
    assert [d.code for d in diagnostics.warnings] == ["W-CAP-012"]


def test_w_cap_013_for_every_io_bound_tag() -> None:
    diagnostics = negotiate(NEED, a_tag_based_target())
    assert [d.code for d in diagnostics.warnings] == ["W-CAP-013"] * len(NEED.io_tags)
    assert diagnostics.warnings[0].span is not None
    assert len(NEED.io_tags) > 0


def test_w_cap_014_when_a_name_was_sanitized() -> None:
    """The naming row of §10, and the reason `identifier` lives in the pack: a rule
    that rewrites every name rewrites every name, so the count is the program's."""
    diagnostics = negotiate(NEED, Renaming(lambda raw: f"x_{raw}"))
    assert [d.code for d in diagnostics.warnings] == ["W-CAP-014"] * len(NEED.names)
    assert diagnostics.warnings[0].span is not None or NEED.names[0].span is None


def test_e_cap_003_when_two_names_sanitize_to_one() -> None:
    """Two tags sharing a sanitized spelling cannot both be written, so this is
    an error rather than a warning: no rename of one of them is derivable."""
    diagnostics = negotiate(NEED, Renaming(lambda raw: "same"))
    assert "E-CAP-003" in [d.code for d in diagnostics.errors]
```

Two helper classes the naming tests need, written here rather than left to invention. The first is a `Stub` subclass rather than a lambda assigned to an instance method: `tests/` is not exempt from `uv run mypy`, where that assignment needs a `# type: ignore[method-assign]`, and an ignore comment in a plan is how ignores spread. The second sets the capabilities the capable helper derives, so a name that is rewritten for a reason other than the rule cannot slip in.

```python
class Renaming(Stub):
    """A stub whose identifier rule rewrites every name, for the naming rows.

    Capable by construction, so the only diagnostics these tests see are the ones
    about names: the rule is the one thing under test.
    """

    def __init__(self, rule: Callable[[str], str], name: str = "l5x") -> None:
        super().__init__(name)
        self.capabilities = capable_capabilities()
        self._rule = rule

    def identifier(self, raw: str) -> str:
        return self._rule(raw)
```


And the `quantize` half of the same story, which belongs in this file because `W-CAP-011` and the dialect must round the same way:

```python
def test_quantize_rounds_to_the_nearest_and_ties_away_from_zero() -> None:
    assert quantize(1_400_000, 1_000_000) == 1
    assert quantize(1_500_000, 1_000_000) == 2
    assert quantize(2_500_000, 1_000_000) == 3
    assert quantize(-1_500_000, 1_000_000) == -2
    assert quantize(0, 1_000_000) == 0
    assert quantize(7, 1) == 7


def test_quantize_counts_the_multiple_not_the_remainder() -> None:
    """Its answer is a tick count, because that is what a preset is. Returning
    nanoseconds here and dividing in the dialect would be two chances to round."""
    assert quantize(5_000_000_000, 1_000_000) == 5000
```


- [ ] **Step 2: Run it and watch it fail**

```bash
uv run pytest tests/targets/test_negotiate.py -q
```

Expected: FAIL — `ModuleNotFoundError: No module named 'p2plc.targets.negotiate'`.

- [ ] **Step 3: Add `quantize` to `targets/base.py`**

```python
def quantize(ns: int, base_ns: int) -> int:
    """``ns`` rounded to the nearest multiple of ``base_ns``, ties away from zero.

    Ties away from zero rather than to even, because this number is a *preset*
    somebody chose: 2.5 ms on a 1 ms base becomes 3 ms, which is the value a PLC
    programmer expects and the value that keeps a timer's stated intent visible.

    A base of zero or one is the identity, and is how a target says "no rounding".
    """
    if base_ns <= 1:
        return ns
    magnitude = (abs(ns) + base_ns // 2) // base_ns
    return -magnitude if ns < 0 else magnitude
```

and in `Capabilities`, after `unspellable_literals`, the field this step does **not** add: `time_limit_ns` is Task 4's, and it is already there. Check it is, and that its docstring carries the sentence *`time_limit_ns` is the largest duration the target can represent — DINT milliseconds on Logix, a 16-bit preset on MicroLogix — and is what lets `E-CAP-003` refuse a preset past the range without the negotiation knowing any vendor's word width.* If Task 4's version lacks it, add it there rather than here: one field, one owner.

- [ ] **Step 4: Write `src/p2plc/targets/negotiate.py`**

```python
"""Everything a target cannot express, decided before anything is written.

One pure function, so every failure is known before a byte of output exists —
which is the design spec's §10 requirement stated as a function rather than a
convention. It reads the `Requirement` and the target's `Capabilities` and
nothing else, so it is testable without a writer, a pack or a filesystem.

Names are read here too, and only here: §10's first sentence says *one* pure
function produces every target diagnostic, and a second producer is a second
thing a caller has to remember to run. `Target.identifier` supplies the policy;
this supplies the report — `W-CAP-014` when a name would be written differently
from how it was typed, and `E-CAP-003` when two names would be written the same.
"""

from __future__ import annotations

from ..diagnostics import DiagnosticSet, error, warning
from ..ir.needs import Requirement
from .base import Target, quantize

# XML 1.0's legal characters: tab, LF, CR, then the ranges either side of the
# surrogates, minus the two non-characters at the end of the BMP. A doc or a
# STRING holding anything else cannot be carried by any XML document, so it is a
# capability refusal rather than an escaping problem.
_XML_LEGAL = frozenset("\t\n\r") | frozenset(
    chr(code) for code in (*range(0x20, 0xD800), *range(0xE000, 0xFFFE), *range(0x10000, 0x110000))
)


def negotiate(requirement: Requirement, target: Target) -> DiagnosticSet:
    """What this target cannot express about this program. Pure."""
    capabilities = target.capabilities
    problems: list[Diagnostic] = []

    for language in sorted(requirement.languages, key=lambda item: item.value):
        if language not in capabilities.languages:
            problems.append(
                error(
                    "E-CAP-002",
                    f"target {target.name!r} does not support {language.value}",
                    None,
                    f"rewrite as one of: "
                    f"{', '.join(sorted(spoken.value for spoken in capabilities.languages))}"
                    if capabilities.languages
                    else "this target accepts no language this build emits",
                )
            )

    for iec in sorted(requirement.types, key=lambda item: item.name):
        if isinstance(iec, FbInstanceType):
            # A declared FB instance appears in `types` only because the instance
            # *is* the structure the document declares. It is not a type a pack can
            # claim: `FbInstanceType`'s generated equality includes `params`, so a
            # matching one cannot be written into `Capabilities.types` without
            # knowing every tag's declared parameters. The fact is the *block*; the
            # blocks loop below owns it and is the only loop that can carry the
            # pack's reason. One fact, one diagnostic.
            continue
        if isinstance(iec, TimeType):
            # §7's mapping table retypes a TIME tag rather than refusing it:
            # `| TimeType tag | DataType="DINT", milliseconds, with W-CAP-012 |`.
            # §10's `E-CAP-003` row is "a type with no counterpart", and §7 gives
            # TIME one — so refusing it here would contradict the very warning the
            # `W-CAP-012` loop below raises about the same tag, and would make
            # `_data_type`'s "the spelling of a decision rather than the decision"
            # false. `Capabilities.types` keeps its meaning (the types the target
            # can *hold*), so that warning's condition is untouched. One fact, one
            # diagnostic — and this fact's diagnostic is the warning.
            continue
        if iec not in capabilities.types:
            problems.append(
                error(
                    "E-CAP-003",
                    f"target {target.name!r} has no {iec.name}",
                    None,
                    "use a type this controller has, or select another target",
                )
            )

    for name in sorted(requirement.blocks | requirement.functions):
        known = capabilities.blocks | capabilities.functions
        if name in known:
            continue
        problems.append(
            error(
                "E-CAP-003",
                f"target {target.name!r} cannot express {name}",
                None,
                capabilities.refusals.get(name, "this target has no such instruction"),
            )
        )

    for pou in requirement.headless_pous:
        problems.append(
            error(
                "E-CAP-003",
                f"program {pou.name!r} has no routine, so there is nothing to export",
                pou.span,
                "give it a @routine, or remove it",
            )
        )

    for tag in requirement.retains:
        if not capabilities.supports_retain:
            problems.append(
                error(
                    "E-CAP-003",
                    f"target {target.name!r} cannot mark {tag.name!r} as retained",
                    tag.span,
                    "drop the retain, or select a target that has retentive tags",
                )
            )

    quantized_time_tags = {
        use.span for use in requirement.time_uses if use.kind is TimeUseKind.TAG
    }
    if quantized_time_tags and TimeType() not in capabilities.types:
        for _ in quantized_time_tags:
            problems.append(
                warning(
                    "W-CAP-012",
                    f"TIME has no counterpart on target {target.name!r}; "
                    "it is written as whole milliseconds",
                    next(iter(quantized_time_tags)),
                    "the resolution is the target's, and the value is unchanged",
                )
            )

    for use in requirement.time_uses:
        # `quantize` answers in ticks, not nanoseconds — its own test pins
        # `quantize(5_000_000_000, 1_000_000) == 5000` — so the comparison is
        # made in nanoseconds, on the value the controller will hold. Comparing
        # the tick count with `use.ns` would fire on every exact duration, and
        # the message below would report a value that never changed.
        rounded = quantize(use.ns, capabilities.time_base_ns)
        if rounded * capabilities.time_base_ns != use.ns:
            problems.append(
                warning(
                    "W-CAP-011",
                    f"{use.ns} ns lost precision on a {capabilities.time_base_ns} ns base; "
                    f"the nearest representable value is {rounded * capabilities.time_base_ns} ns",
                    use.span,
                    "use a duration the target can represent exactly, or accept the rounding",
                )
            )
        if capabilities.time_limit_ns is not None:
            milliseconds = rounded * capabilities.time_base_ns
            if abs(milliseconds) > capabilities.time_limit_ns:
                problems.append(
                    error(
                        "E-CAP-003",
                        f"{use.where} is {milliseconds} ns, past what "
                        f"{target.name!r} can represent",
                        use.span,
                        f"the largest value this target holds is "
                        f"{capabilities.time_limit_ns} ns",
                    )
                )

    # Not `use`: that name is the `time_uses` loop variable above, and reusing it
    # makes `mypy` read this loop's uses as `TimeUse`s (assignment and
    # comparison-overlap), which is a true statement about the name and a false
    # one about the code.
    for literal in requirement.literals:
        if literal.kind in capabilities.unspellable_literals:
            problems.append(
                error(
                    "E-CAP-003",
                    f"target {target.name!r} cannot spell a {literal.kind.value} literal",
                    literal.span,
                    "the vendor manual this pack was written from does not document "
                    "this spelling, so the pack refuses rather than guesses",
                )
            )

    for text in requirement.texts:
        illegal = sorted({character for character in text.value if character not in _XML_LEGAL})
        if illegal:
            rendered = ", ".join(f"U+{ord(character):04X}" for character in illegal)
            problems.append(
                error(
                    "E-CAP-003",
                    f"the text at {text.where} holds characters no document can carry: {rendered}",
                    text.span,
                    "remove them, or split the text",
                )
            )

    if capabilities.io_model is IoModel.TAG_BASED:
        for tag in requirement.io_tags:
            if tag.io is None:
                # Not an I/O-bound tag. The writer's `_io_note` reads the same
                # fact behind the same guard; a warning here would name a channel
                # that does not exist.
                continue
            problems.append(
                warning(
                    "W-CAP-013",
                    f"{tag.name} is bound to channel "
                    f"{tag.io.kind.value} {tag.io.channel}, emitted as an unbound tag",
                    tag.span,
                    "alias it to a module tag in Logix Designer",
                )
            )

    problems.extend(_naming(requirement, target))

    return DiagnosticSet(tuple(problems))
```

and the naming rows, which are a separate function only because they need a namespace rule the rest of the loop does not:

```python
def _naming(requirement: Requirement, target: Target) -> tuple[Diagnostic, ...]:
    """§10's naming rows: what the target would write, against what was written.

    Two diagnostics, from one pass, because they are two answers to one question.
    ``W-CAP-014`` fires when `identifier` changes a name at all — the document
    will say something the author did not type, and they are entitled to know
    before they import it. ``E-CAP-003`` fires when two names *converge*, which
    no rename can fix: one of the two would have to be invented, and inventing a
    name is the one thing this cycle forbids.

    The order visited is ``requirement.names``'s own, which is declaration order
    out of the file and therefore the same on every machine. Nothing here sorts,
    and nothing needs to: a ``Name`` is frozen, so sorting these would mean
    inventing a key as well.
    """
    found: list[Diagnostic] = []
    seen: dict[tuple[str, str, str], str] = {}
    for name in requirement.names:
        spelled = target.identifier(name.raw)
        if spelled != name.raw:
            found.append(
                warning(
                    "W-CAP-014",
                    f"{name.raw!r} is written as {spelled!r} in a "
                    f"{target.name} document",
                    name.span,
                    "the controller will not show the name you typed",
                )
            )
        key = (*_namespace(name), spelled)
        previous = seen.get(key)
        if previous is not None and previous != name.raw:
            found.append(
                error(
                    "E-CAP-003",
                    f"{name.raw!r} and {previous!r} both become {spelled!r} on "
                    f"{target.name!r}, which cannot hold both",
                    name.span,
                    "rename one of them; the collision cannot be resolved for you",
                )
            )
        else:
            seen[key] = name.raw
    return tuple(found)


def _namespace(name: Name) -> tuple[str, str]:
    """Where a declared name lives, for deciding whether two of them collide.

    Two names collide when they would be written the same *and* something would
    have to tell them apart:

    * controller tags are written bare in some routine, so they are one
      namespace;
    * a program's own tags and its routines are both inside that program's
      element, so they are one namespace per program;
    * the controller's name and each program's name are each written once, on
      their own element, so a name of that kind shares a namespace only with
      other names of that same kind — all program names together, the controller
      name alone.

    This is the conservative reading, and the conservative direction is the one
    §8 asks for: Logix may well accept a controller tag and a program of the
    same name, but a document that does is at best confusing, and a false refusal
    costs the author a rename while a false acceptance costs them an import that
    will not load.
    """
    match name.kind:
        case NameKind.CONTROLLER:
            return ("controller", "")
        case NameKind.PROGRAM:
            return ("program", "")
        case NameKind.TAG | NameKind.ROUTINE:
            return ("members", name.scope)
    raise AssertionError(f"unhandled name kind {name.kind!r}")
```

with the imports `from ..diagnostics import Diagnostic, DiagnosticSet, error, warning`, `from ..ir.needs import Name, NameKind, Requirement, TimeUseKind`, `from ..ir.types import FbInstanceType, TimeType`, `from .base import IoModel, Target, quantize`.

One thing to fix as the test run names it: the `W-CAP-012` loop above is written awkwardly around a set of spans (a set can hold `None` and lose the duplicates the message needs). Rewrite it as a straight loop over the `TimeUseKind.TAG` uses, one warning each, which is what the docstring should then say — and correct its message and advice while you are in it, because both halves are now claims about live behaviour and the wording below is the one that is true of both. The tag is not refused: `TIME` is a type this target holds, as a `DINT` count of milliseconds, which is §7's own mapping row. And the *number* is not unchanged once it is a count of whole milliseconds — `INTERNAL(initial=250_000_000)` is written as `250`, because 250_000_000 nanoseconds *is* 250 milliseconds:

```python
    if TimeType() not in capabilities.types:
        for use in requirement.time_uses:
            if use.kind is TimeUseKind.TAG:
                problems.append(
                    warning(
                        "W-CAP-012",
                        f"{use.where} is a TIME tag retyped to DINT on target "
                        f"{target.name!r}: it is written as whole milliseconds",
                        use.span,
                        "the type is the target's now, and the value is a count in "
                        "the target's own time base: milliseconds, not nanoseconds",
                    )
                )
```

Delete that block from where it stands and place this one in the same position, before the `W-CAP-011` loop, so a tag's typecast warning is reported before its precision warning — the order the design spec's §10 note implies ("both can fire on one tag: one says the value changed, the other that the type did").

**`W-CAP-012` has no refusal beside it, and must not grow one.** TIME *is* a type the target can hold — it holds it as a `DINT` count of milliseconds, which is §7's own mapping row and §10's own row for this warning, and refusing the tag would cancel the write this warning announces. The declared *value* is not a second question either: a tag's declaration never reaches the routine text, `_routine` builds `<STContent>` from the emitted text alone, so the number in `<Data>` is the only spelling of it in the artifact — and `duration_ticks` answers that number in every world, spelling or no spelling. One fact, one diagnostic, and this fact's diagnostic is the warning.

Read that as a limit on *tag* refusals, not on refusals that mention TIME, because the pack does refuse a TIME and must keep doing it: `unspellable_literals` carries `LiteralKind.TIME`, so `negotiate`'s literal loop raises `E-CAP-003` for a `TIME(...)` *written in a routine body*, which has no spelling while Task 9's `DURATION` is `None`. That refusal is about a value the routine text has to spell; a tag's declaration is not a literal, and its value never becomes text — it is a count in `<Data>`. So neither half may be deleted for the other's sake: the literals loop stays exactly as it is, and no refusal may be added here.

- [ ] **Step 5: Run it and make it pass**

```bash
uv run pytest tests/targets/test_negotiate.py -q && uv run ruff check . && uv run mypy
```

Expected: PASS, clean. Every §10 row has a test: `E-CAP-002` (language), `E-CAP-003` (type, block, function, headless POU, range, literal, retain, text, name collision), `W-CAP-011`, `W-CAP-012`, `W-CAP-013`, `W-CAP-014`.

- [ ] **Step 6: Commit**

```bash
git add -A
git commit -m "feat(targets): negotiate a requirement against a target's capabilities"
```

---

### Task 8: `targets/l5x/capabilities.py` — what the pack promises, and what it refuses

Spec §7, §9 and §10. This is the first file that is *about a vendor*, so it is also the first file that may not contain a spelling nobody measured: every set here is transcribed from Task 1's notes, and every row the notes leave **open** is refused by name instead.

**Files:**
- Create: `src/p2plc/targets/l5x/__init__.py` (empty — the package marker; Task 11 fills it)
- Create: `src/p2plc/targets/l5x/capabilities.py`
- Test: `tests/targets/l5x/test_capabilities.py`, `tests/targets/l5x/test_identifier.py`

**Interfaces:**
- Consumes: `Capabilities`, `IoModel` from `targets/base.py`; `LiteralKind` from `ir/needs.py` (only if the tables need it); `IecType` instances from `ir/types.py`; `Language` from `ir/program.py`; `FB_PARAMS`, `STD_FUNCTIONS` (tests only).
- Produces:
  - `p2plc.targets.l5x.capabilities.IDENTIFIER_LIMIT: int`
  - `p2plc.targets.l5x.capabilities.identifier(raw: str) -> str`
  - `p2plc.targets.l5x.capabilities.REFUSALS: Mapping[str, str]`
  - `p2plc.targets.l5x.capabilities.CAPABILITIES: Capabilities`

Note what is **not** here: there is no `naming_diagnostics`. The naming diagnostics are `negotiate`'s (Task 7), because spec §10 says one pure function produces every target diagnostic, and a second producer is a second thing a caller can forget to run. This module supplies the *policy* — `identifier` — and `negotiate` reads it through `Target.identifier`. The two entry points then cannot diverge, which is what `W-CAP-014`'s "one policy, read from two places" asks for.

- [ ] **Step 1: Write the failing tests**

`tests/targets/l5x/test_identifier.py` — the policy on its own, with no project and no target:

```python
"""The identifier rule, which is the whole of the pack's naming policy.

Only two of these inputs can reach the pack through the DSL, but the rule is
written for a raw string rather than for a tag: `Dialect.name` applies it inside
the routine text, the document applies it to every `Name` attribute, and
`Target.identifier` is where `negotiate` reads it — so it is a function of a
string, and it is tested as one.
"""

from p2plc.targets.l5x.capabilities import IDENTIFIER_LIMIT, identifier

LONG_A = "a_very_long_tag_name_that_exceeds_forty_characters_one"
LONG_B = "a_very_long_tag_name_that_exceeds_forty_characters_two"


def test_a_legal_name_is_left_alone() -> None:
    assert identifier("run_motor") == "run_motor"
    assert identifier("Motor1") == "Motor1"
    assert identifier("E_Stop_Healthy") == "E_Stop_Healthy"


def test_identifier_is_idempotent() -> None:
    """Load-bearing, not tidy.

    The document spells one name twice — as an attribute and again inside the
    routine text — and both spellings come through this function. A rule that
    changed its mind on a second pass would let the two sides of one file
    disagree about a tag that both of them believe they agree on.
    """
    for raw in ("1st_scan", "sealed*", "flow-a", "a b", "", "x" * 60, "for", "FOR"):
        once = identifier(raw)
        assert identifier(once) == once, raw


def test_identifier_is_deterministic() -> None:
    """The same name, twice, in one process and out of order — `negotiate` sorts
    names before reporting them, so a rule that varied with call order would put
    a different message in the file on a different machine."""
    for raw in (LONG_A, LONG_B, "sealed*"):
        assert identifier(raw) == identifier(raw)


def test_characters_logix_does_not_accept_become_underscores() -> None:
    assert identifier("sealed*") == "sealed_"
    assert identifier("flow-a") == "flow_a"
    assert identifier("a b") == "a_b"


def test_a_leading_digit_gains_a_prefix_rather_than_losing_the_digit() -> None:
    """`1st_scan` must not become `st_scan`: the digit is the name's, not noise."""
    assert identifier("1st_scan") == "_1st_scan"


def test_a_long_name_is_truncated_to_the_limit() -> None:
    assert len(LONG_A) > IDENTIFIER_LIMIT
    assert identifier(LONG_A) == LONG_A[:IDENTIFIER_LIMIT]


def test_two_long_names_can_truncate_to_one_identifier() -> None:
    """This is the reachable collision, and it is why `E-CAP-003` has to exist.

    Measured: a 51-character tag name compiles today — the frontend refuses a
    name that is not a legal IEC identifier, and length is not part of that rule
    — so two tags sharing a 40-character prefix are a program a user can write,
    and a document that cannot hold both.
    """
    assert LONG_A[:IDENTIFIER_LIMIT] == LONG_B[:IDENTIFIER_LIMIT]
    assert identifier(LONG_A) == identifier(LONG_B)
    assert LONG_A != LONG_B


def test_two_spellings_of_a_reserved_word_stay_two_names() -> None:
    """`for` and `FOR` are different Python names and must stay different tags."""
    assert identifier("for") != identifier("FOR")


def test_an_empty_name_does_not_produce_an_empty_identifier() -> None:
    assert identifier("") == "_"
```

`tests/targets/l5x/test_capabilities.py` — the table, and the completeness rule that keeps it honest:

```python
"""The pack's capability table: what it promises, and what it refuses by name.

The completeness test here is local to the pack. Task 15 widens it to the whole
DSL vocabulary, which is the form §13.5 asks for; this one fails first and
closer to the table when a name is forgotten.
"""

from p2plc.dsl.stdlib import FB_PARAMS, STD_FUNCTIONS
from p2plc.ir.program import Language
from p2plc.ir.types import IEC_BOOL, IEC_DINT, IEC_TIME
from p2plc.targets.base import IoModel
from p2plc.targets.l5x.capabilities import CAPABILITIES, REFUSALS

EXPRESSED = CAPABILITIES.blocks | CAPABILITIES.functions


def test_a_name_is_either_expressed_or_refused() -> None:
    """No name may be silently absent: the negotiation would then say nothing at
    all about a block the program calls, and silence reads as permission."""
    missing = sorted((set(FB_PARAMS) | set(STD_FUNCTIONS)) - EXPRESSED - set(REFUSALS))
    assert not missing, f"neither expressible nor refused: {missing}"


def test_every_refusal_says_why() -> None:
    """A refusal without a reason is indistinguishable from an oversight."""
    for name, reason in REFUSALS.items():
        assert len(reason.strip()) > 20, f"{name}'s reason helps nobody: {reason!r}"


def test_a_refused_name_is_not_also_claimed() -> None:
    """The two tables are complements, not opinions that get to disagree."""
    assert not (set(REFUSALS) & EXPRESSED)


def test_the_pack_accepts_only_what_it_emits() -> None:
    """The artifact's text is ST, so any other language is refused at §10's
    `E-CAP-002` before a file exists."""
    assert CAPABILITIES.languages == frozenset({Language.ST})


def test_the_declared_types_include_the_ones_the_writer_writes() -> None:
    assert IEC_BOOL in CAPABILITIES.types
    assert IEC_DINT in CAPABILITIES.types


def test_time_is_not_a_declared_type() -> None:
    """Logix has no `TIME` tag; `W-CAP-012` is the warning that says so out loud
    when a program declares one."""
    assert IEC_TIME not in CAPABILITIES.types


def test_the_time_base_is_the_millisecond_a_preset_counts() -> None:
    """§7: a Logix preset is a DINT count of milliseconds."""
    assert CAPABILITIES.time_base_ns == 1_000_000


def test_a_duration_past_dint_milliseconds_is_out_of_range() -> None:
    """§10's third row: 2 147 483 647 ms, about 24.9 days."""
    assert CAPABILITIES.time_limit_ns == 2_147_483_647 * 1_000_000


def test_io_is_tag_based_so_an_unbound_tag_is_a_warning() -> None:
    """§9: the module path an alias would need is not derivable, so the pack
    emits the tag unbound and says so with `W-CAP-013`."""
    assert CAPABILITIES.io_model is IoModel.TAG_BASED


def test_the_pack_has_no_vendor_packs() -> None:
    """`vendor_packs` names packs layered on this target; there are none yet."""
    assert CAPABILITIES.vendor_packs == frozenset()
```

- [ ] **Step 2: Run them and watch them fail**

```bash
uv run pytest tests/targets/l5x -q
```

Expected: FAIL — `ModuleNotFoundError: No module named 'p2plc.targets.l5x'`.

- [ ] **Step 3: Write `src/p2plc/targets/l5x/capabilities.py`**

Read Task 1's notes first, and fill the sets from them by this procedure — every name is handled, and none is left to judgement:

> For each name in `FB_PARAMS` and `STD_FUNCTIONS`, in that order:
> 1. Find its row in the notes' Structured Text dialect table.
> 2. If the row is settled **and** every operand the manual's form lists can be fed from the IR's parameters for that block, the name goes in `blocks` (for an `FB_PARAMS` name) or in `functions` (for a `STD_FUNCTIONS` name). Task 9 writes the matching table entry.
> 3. Otherwise the name goes in `REFUSALS`, and the reason is the row's own words. This is §8's rule — "mapping by inference is not permitted" — with somewhere to put the answer.

The IR's parameters per block are in `dsl/stdlib.py`'s `FB_PARAMS`; the operands the manual lists are in the notes. The row where those two do not line up is the enable question (Task 1 Step 3c), and `TP`, `R_TRIG`, `F_TRIG`, `SR` and `RS` are refused by §10's own example whether or not they line up.

```python
"""What a Logix controller, as this project understands it, can express.

The pack's policy lives in two places and no more: the capability table the
negotiation reads, and the identifier rule the document applies to every name it
declares. Every entry comes from `docs/l5x-format-notes.md`, which records the
publication and the printed page each one was read from.

Where the notes say *open*, the row is absent from the capability sets and
present in `REFUSALS` with the reason — a construct this project cannot spell is
refused by name, never guessed at (cycle-2 design §8).
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from ...ir.needs import LiteralKind
from ...ir.program import Language
from ...ir.types import IEC_BOOL, IEC_DINT, IEC_INT, IEC_LINT, IEC_REAL, IEC_SINT, IEC_STRING
from ..base import Capabilities, IoModel

# ── Identifiers ──────────────────────────────────────────────────────────────
#
# The length limit and the legal characters are the manual's (the notes'
# identifier row, Task 1 Step 3d). Two things are worth knowing about how much
# work this rule actually does: the frontend already refuses a name that is not
# a legal IEC 61131-3 identifier — measured, `café` and `FOR` both come back as
# `E-TYP-020` — so the characters half of this rule is a backstop for a name
# that arrives from somewhere other than a Python `def`; the length half is the
# half that fires on real programs, because a 51-character tag name compiles.
#
# The reserved list is this project's own. The frontend's reserved words are
# Python's and IEC's, so `FOR`, `AND`, `TRUE`, `DO` and their neighbours are
# legal Python names today; they are not legal Logix identifiers, and they are
# the words this pack itself emits.

IDENTIFIER_LIMIT = 40

_RESERVED = frozenset(
    {
        "AND", "OR", "NOT", "XOR", "MOD", "IF", "THEN", "ELSE", "ELSIF", "END_IF",
        "FOR", "TO", "BY", "DO", "END_FOR", "WHILE", "END_WHILE", "CASE", "OF",
        "REPEAT", "UNTIL", "END_CASE", "TRUE", "FALSE", "RETURN", "EXIT", "CONTINUE",
    }
)

_UNSAFE = re.compile(r"[^A-Za-z0-9_]")


def identifier(raw: str) -> str:
    """A declared name, spelled the way a Logix document must spell it.

    The rule, in order: every character outside ``[A-Za-z0-9_]`` becomes an
    underscore; a leading digit gains a leading underscore (the digit is the
    name's — dropping it would rename ``1st_scan`` to ``st_scan``, a different
    name and a worse one); the result is truncated to ``IDENTIFIER_LIMIT``; and a
    reserved word gains a trailing underscore.

    It is **idempotent by construction**, and that is load-bearing rather than
    tidy: the document spells one name as an attribute and again inside the
    routine text, `Dialect.name` reaches this same function, and `negotiate`
    compares its answer with the raw name to raise `W-CAP-014`. A rule that
    changed its mind on a second pass could put one spelling in the `Name`
    attribute and another in the routine text — a document that imports, whose
    routine reads a tag that does not exist.

    The rule is case-sensitive, so ``for`` and ``FOR`` stay two names: the
    reserved comparison upper-cases only for the lookup, and the trailing
    underscore it adds is what makes the second pass a no-op.
    """
    text = _UNSAFE.sub("_", raw)
    if not text or text[0].isdigit():
        text = f"_{text}"
    text = text[:IDENTIFIER_LIMIT]
    if text.upper() in _RESERVED:
        text = text[: IDENTIFIER_LIMIT - 1] + "_"
    return text
```

Then the two tables. `REFUSALS` is the only place a construct the notes left open may appear, and each reason is the notes' own words:

```python
# ── What the pack refuses, by name ───────────────────────────────────────────
#
# A name in neither CAPABILITIES.blocks nor CAPABILITIES.functions has to appear
# here. Two tests hold that: the local one above fails on a name that is in
# neither table, and Task 15's fails on a name in neither table across the whole
# DSL vocabulary.
#
# Write each reason from the notes' row. The shape, worked for a name §10
# refuses itself, so the tone and the specificity are both visible:
#
#   "TP": "§10 refuses TP by name: what a pulse timer does depends on the scan
#          its call lands in, and the IR does not record that. The notes' row
#          for TP is open — no manual in E1 gives a form this project could
#          emit — so nothing is guessed at here."

REFUSALS: Mapping[str, str] = {
    # One entry per name the procedure in Step 3 sends here. If Task 1 settled
    # the enable row, the only names left are §10's own five; if it did not,
    # every block that takes an enable is here too, and the reason says why.
}

CAPABILITIES = Capabilities(
    languages=frozenset({Language.ST}),
    types=frozenset({IEC_BOOL, IEC_SINT, IEC_INT, IEC_DINT, IEC_LINT, IEC_REAL, IEC_STRING}),
    time_base_ns=1_000_000,
    io_model=IoModel.TAG_BASED,
    supports_retain=True,
    vendor_packs=frozenset(),
    blocks=frozenset(),                 # the FB_PARAMS names step 2 sent here
    functions=frozenset(),              # the STD_FUNCTIONS names step 2 sent here
    refusals=REFUSALS,
    # A TIME *value* has no spelling in this world: the notes' duration row is
    # open, so Task 9's `DURATION` is `None` and its `LITERALS` has no `TIME` row,
    # and `test_a_duration_and_a_preset_stand_or_fall_together` holds the two
    # together as an iff. A TIME *tag* is not what this entry refuses: §7 retypes
    # it to `DINT` milliseconds and `W-CAP-012` is that record, and the tag's
    # declared value is retyped with it. What this entry refuses is the literal
    # *family* — Task 9's `LITERALS` has no row for it — which is why `negotiate`
    # reads it for a routine's duration literal and why `LiteralKind` grows the
    # member rather than the field growing a second shape.
    unspellable_literals=frozenset({LiteralKind.TIME}),
    time_limit_ns=2_147_483_647 * 1_000_000,
)
```

Two of those fields are worth a word, because they look like decoration and are not:

- **`unspellable_literals`** is the `LiteralKind`s whose spelling Task 1's table leaves open — the ones Task 9's `LITERALS` therefore has no row for. `negotiate` turns each into an `E-CAP-003` naming the literal's source line. It is `frozenset()` only when every kind is settled.
- **`time_limit_ns`** is the largest duration the target can represent, and it exists so `E-CAP-003`'s range refusal needs no vendor knowledge: without it, `negotiate` would have to know that a Logix preset is a DINT of milliseconds while a MicroLogix preset is 16-bit, and that is the kind of fact that belongs in a pack and nowhere else.

- [ ] **Step 4: Run the tests, then the whole suite**

```bash
uv run pytest tests/targets/l5x -q && uv run ruff check . && uv run mypy
```

Every failure here is a disagreement between the tables and the notes, and the notes win. If `test_a_name_is_either_expressed_or_refused` names a block you meant to leave out, that is the test doing its job: give it a reason and put it in `REFUSALS`.

- [ ] **Step 5: Commit**

```bash
git add -A
git commit -m "feat(targets): the Studio 5000 capability table and its identifier rule"
```

---

### Task 9: `targets/l5x/dialect.py` — `LogixDialect`

Spec §4's dialect, implemented for Logix from Task 1's table and from nothing else. Every spelling carries the citation it was read from, and the tests hold the two files together: a row that is *open* cannot be spelled, and a name that is spelled cannot also be refused.

**Files:**
- Create: `src/p2plc/targets/l5x/dialect.py`
- Test: `tests/targets/l5x/test_dialect.py`

**Interfaces:**
- Consumes: `Dialect` from `generators/dialect.py`; `format_time` from `generators/dialect.py` (tests only); `LiteralKind` from `ir/needs.py`; `identifier` from `targets/l5x/capabilities.py`; `quantize` from `targets/base.py` (Task 4 — the same rule `negotiate` rounds with); `CAPABILITIES` from `targets/l5x/capabilities.py` (`duration_ticks` reads `time_base_ns` off it, and the tests read the rest); `FB_PARAMS` from `dsl/stdlib.py` (tests only).
- Produces:
  - `p2plc.targets.l5x.dialect.Spelling` — frozen, slots: `text: str`, `source: str`.
  - `p2plc.targets.l5x.dialect.Invocation` — frozen, slots: `operands: tuple[str, ...]`, `feeds: Mapping[str, str]`, `source: str`.
  - `p2plc.targets.l5x.dialect.Duration` — frozen, slots: `unit_ns: int`, `template: str`, `source: str`.
  - `p2plc.targets.l5x.dialect.INVOCATIONS: Mapping[str, Invocation]`, `MEMBERS: Mapping[str, Mapping[str, Spelling]]`, `CONVERSIONS: Mapping[str, Spelling]`, `LITERALS: Mapping[LiteralKind, Spelling]`, `COMMENT: Spelling`, `DURATION: Duration | None`, `PRESET_BLOCKS: frozenset[str]`
  - `p2plc.targets.l5x.dialect.duration_ticks(ns: int) -> int` — the target's count for a duration in nanoseconds: `quantize(ns, CAPABILITIES.time_base_ns)`, *literally the same call* `negotiate` makes to compute the value `W-CAP-011` announces, and the one place a duration is rounded. It consults no spelling and raises for nothing: the count is a known fact about the controller, so it answers in every world — including the one where `DURATION` is `None` and every block that takes a preset is refused. Only the *text* needs a spelling, and that is `time_literal`'s raise.
  - `p2plc.targets.l5x.dialect.LogixDialect` — implements `Dialect`, exactly the seven methods Task 3 declared.
  - `p2plc.targets.l5x.dialect.LOGIX = LogixDialect()`

**The seven signatures, copied from Task 3 so this file cannot drift from them** — the traversal calls these and nothing else:

```python
def name(self, raw: str) -> str: ...
def literal(self, value: bool | int | float | str) -> str: ...
def time_literal(self, ns: int) -> str: ...
def function(self, iec_name: str, args: Sequence[str]) -> str: ...
def invoke(self, fb_name: str, instance: str, args: Sequence[tuple[str, str]]) -> str: ...
def member(self, fb_name: str, instance: str, member: str) -> str: ...
def comment(self, text: str) -> str: ...
```

Four details of that contract are easy to get wrong and are load-bearing:

- **`invoke` does not end the line.** The traversal writes `f"{pad}{call};"`, so `invoke` returns the call and the semicolon is added once, in one place, for every statement.
- **`member` takes the block's name first**, and it is `""` for a member of anything that is not an FB instance — a nested structure, an array element. An empty `fb_name` means "spell it as it stands", not "look it up".
- **`args` in `invoke` is what was passed**, not what the block declares: each entry is our parameter's name and its already-rendered value, in the order the program wrote them. The target's own operand order comes from the manual, so `invoke` reorders rather than trusting the caller's order.
- **`function` receives the IEC name**, already carrying both of a conversion's types (`INT_TO_DINT`), because the traversal worked out the types where the argument types were. The dialect only re-spells it.

- [ ] **Step 1: Write the failing tests**

`tests/targets/l5x/test_dialect.py`:

```python
"""The Logix spellings, and the evidence rule that keeps them honest.

Three groups, in this order: the evidence rule, the bindings to the capability
table, and the behaviour. Reaching this module with a construct the negotiation
refused is *this project's* bug, not a user's, so the behaviour tests assert an
exception rather than a fallback — a silent fallback would put a wrong
identifier in a file that imports.
"""

import re

import pytest

from p2plc.generators.dialect import format_time
from p2plc.ir.needs import LiteralKind
from p2plc.ir.types import TimeType
from p2plc.targets.base import quantize
from p2plc.targets.l5x.capabilities import CAPABILITIES, REFUSALS, identifier
from p2plc.targets.l5x.dialect import (
    COMMENT,
    CONVERSIONS,
    DURATION,
    INVOCATIONS,
    LITERALS,
    LOGIX,
    MEMBERS,
    PRESET_BLOCKS,
    Spelling,
    duration_ticks,
)


def invocation_as_spelling(name: str) -> Spelling:
    """An invocation read as a `Spelling`, so the citation rule covers it too."""
    rule = INVOCATIONS[name]
    return Spelling(f"{name}({', '.join(rule.operands)})", rule.source)


def duration_as_spelling() -> Spelling:
    assert DURATION is not None
    return Spelling(DURATION.template, DURATION.source)


# A source has to be a citation: a publication and a page ("RM014D p.221"), a
# publication alone where the row came from the whole document, or the real
# exported file ("test.L5X" / E2). Everything this project has measured so far
# is one of those, so anything else is a row somebody meant to fill in later.
# The page range's dash is taken from `chr`, not written here: the notes cite
# ranges with an en dash, and `ruff`'s RUF001 refuses a non-ASCII dash in a
# string. The pattern is otherwise unchanged, so it matches the same citations.
EN_DASH = chr(0x2013)
_CITATION = re.compile(
    rf"\b(?:p\.\s?\d+|\d+\s?{EN_DASH}\s?\d+|E\d|RM\d+|PM\d+|test\.L5X)\b"
)


def every_spelling() -> list[tuple[str, Spelling]]:
    """Every table entry, each named so a failure says which row is wrong."""
    found = [("comment", COMMENT)]
    found += [(f"invocation {name}", invocation_as_spelling(name)) for name in INVOCATIONS]
    found += [(f"conversion {name}", rule) for name, rule in CONVERSIONS.items()]
    found += [(f"literal {kind.value}", rule) for kind, rule in LITERALS.items()]
    for fb_name, members in MEMBERS.items():
        found += [(f"{fb_name}.{name}", rule) for name, rule in members.items()]
    if DURATION is not None:
        found.append(("duration", duration_as_spelling()))
    return found


def test_every_spelling_cites_its_source() -> None:
    """A spelling nobody measured is a guess, and §8 forbids mapping by inference.

    The rule is *positive*: a source has to name a publication and a page, or the
    real file it came from. A test that only rejected the word "open" would pass a
    filler — `"TODO"`, `"unmeasured"`, `"see the notes"` — and a filler is the same
    guess with a citation-shaped hole in it. `COMMENT`'s source is `"unmeasured"`
    until Task 1's comment row is transcribed here, so this test is red until the
    research lands, which is the point: the suite says so rather than a reviewer
    having to notice.
    """
    for name, rule in every_spelling():
        assert not rule.source.lower().startswith("open"), (
            f"{name} is spelled {rule.text!r} from an open row: an open row is "
            f"refused by name, not guessed"
        )
        assert _CITATION.search(rule.source), (
            f"{name}'s source {rule.source!r} is not a citation: name the "
            f"publication and the page, or the real file, rather than saying where "
            f"to go and look"
        )


def test_every_block_the_dialect_spells_is_claimed() -> None:
    """One direction: a spelling the capability table does not claim would never
    be reached, because `negotiate` refuses the call first."""
    assert frozenset(INVOCATIONS) <= CAPABILITIES.blocks


def test_every_claimed_block_is_spelled() -> None:
    """The other direction. `blocks` and `INVOCATIONS` are two tables in two
    files, and this pair of tests is the only place they are compared."""
    assert CAPABILITIES.blocks <= frozenset(INVOCATIONS)


def test_no_claimed_block_is_also_refused() -> None:
    assert not (CAPABILITIES.blocks & frozenset(REFUSALS))


def test_every_conversion_the_dialect_has_is_claimed() -> None:
    assert frozenset(CONVERSIONS) <= CAPABILITIES.functions


def test_the_literal_kinds_are_partitioned() -> None:
    """`LITERALS` and `unspellable_literals` split the five kinds between them,
    with nothing in both and nothing in neither."""
    spelled = frozenset(LITERALS)
    assert spelled & CAPABILITIES.unspellable_literals == frozenset()
    assert spelled | CAPABILITIES.unspellable_literals == frozenset(LiteralKind)


def test_members_are_namespaced_by_their_block() -> None:
    """`Q` means one thing on a timer and another on a counter, so a member is
    only spellable in the context of the block it belongs to."""
    for fb_name, members in MEMBERS.items():
        assert fb_name in INVOCATIONS, f"{fb_name} has members but no invocation form"
        for name, rule in members.items():
            assert rule.text.strip(), (fb_name, name)


def test_every_operand_is_fed_by_exactly_one_parameter() -> None:
    """The manual's operand list is the call's shape; our parameters are what the
    IR can supply. This is where the two are joined, and a row that does not join
    is the enable question showing up as a test failure rather than a controller
    that will not run."""
    for fb_name, rule in INVOCATIONS.items():
        assert rule.operands, fb_name
        assert len(set(rule.operands)) == len(rule.operands), f"{fb_name} repeats an operand"
        for operand in rule.operands:
            feeders = [name for name, feed in rule.feeds.items() if feed == operand]
            assert len(feeders) == 1, f"{fb_name}'s {operand!r} is fed by {feeders}"
        for name, feed in rule.feeds.items():
            assert feed in rule.operands, f"{fb_name} feeds {name!r} to absent {feed!r}"


def test_a_duration_and_a_preset_stand_or_fall_together() -> None:
    """One question, not two: either a preset can be written, or every block that
    takes one is refused. There is no third state — the alternative is a routine
    body that reads `jam.PT := <something>` and means nothing.

    The first two implications are the state the pack is in. The next two are the
    *safety* direction, and they are why this test is total: a preset block the
    capabilities support — or a `TIME`-typed tag, the other way a duration reaches
    a dialect — needs a spelling, because `time_literal` raises when `DURATION` is
    `None` and that raise would leave `build_target` as a traceback rather than as
    an `Err`. Both are vacuous today. The last line is the same statement for a
    `TIME` *value*: while no duration can be spelled, the literal family is
    refused in the same breath, so `negotiate`'s refusal of a routine's duration
    literal is this entry seen from the literal side rather than a second
    decision. It refuses the *literal*, and only the literal: a TIME tag is
    retyped to a `DINT` count of milliseconds, which is a write rather than a
    refusal. The reverse implication is deliberately not asserted: spelling a
    duration while refusing every preset harms nothing, so this test must not
    forbid it."""
    if DURATION is None:
        assert frozenset(REFUSALS) >= PRESET_BLOCKS
    else:
        assert frozenset(CAPABILITIES.blocks) >= PRESET_BLOCKS
    if CAPABILITIES.blocks & PRESET_BLOCKS:
        assert DURATION is not None
    if TimeType() in CAPABILITIES.types:
        assert DURATION is not None
    assert (LiteralKind.TIME in CAPABILITIES.unspellable_literals) == (DURATION is None)


def test_the_duration_unit_is_the_capability_time_base() -> None:
    """One number read in two places: the count in the routine's text and the
    count in the `PRE` member. Both come from `duration_ticks` on
    `CAPABILITIES.time_base_ns`; `DURATION.unit_ns` is what the *spelling* claims
    about its own number — so this is where the spelling's claim and the
    controller's base are compared rather than assumed equal."""
    if DURATION is not None:
        assert DURATION.unit_ns == CAPABILITIES.time_base_ns


def test_duration_ticks_counts_on_the_time_base_in_every_world() -> None:
    """The one rounding rule, pinned to numbers a reader can check by hand.

    This runs in every world on purpose: `duration_ticks` reads the capability
    table and never `DURATION`, so a target that spells no duration — because it
    refuses every block that takes a preset — still answers with a count.
    `quantize` rounds half away from zero, which is why 1_500_000 ns on this
    pack's 1 ms base is 2 ticks and -1_500_000 ns is -2.
    """
    assert CAPABILITIES.time_base_ns == 1_000_000
    for ns, ticks in (
        (0, 0),
        (1_400_000, 1),
        (1_500_000, 2),
        (2_500_000, 3),
        (-1_500_000, -2),
        (5_000_000_000, 5000),
    ):
        assert duration_ticks(ns) == ticks, ns


def test_a_duration_is_a_count_in_the_targets_unit() -> None:
    if DURATION is None:
        pytest.skip("no duration spelling: every preset block is refused")
    assert LOGIX.time_literal(5_000_000_000) == DURATION.template.format(
        ticks=5_000_000_000 // DURATION.unit_ns
    )


def test_a_duration_rounds_once_and_the_warning_agrees() -> None:
    """`quantize` is the only rounding rule, and this is where the pack applies it.

    The alternative — flooring where the value is written — disagrees with
    `W-CAP-011` for every duration in the upper half of a tick: on a 1 ms base
    the warning announces 3_000_000 ns for a 2_500_000 ns preset, and a floor
    where the value is written would put 2 ms in the document while the warning
    had said 3 ms. The loop is the claim, and the explicit case under it is the
    same claim spelled as a number a reader can check.
    """
    if DURATION is None:
        pytest.skip("no duration spelling: every preset block is refused")
    for ns in (0, 1, 999_999, 1_000_000, 1_400_000, 1_500_000, 2_500_000, 5_000_000_000):
        assert LOGIX.time_literal(ns) == DURATION.template.format(
            ticks=quantize(ns, CAPABILITIES.time_base_ns)
        ), ns
    assert LOGIX.time_literal(2_500_000) == DURATION.template.format(ticks=3)


def test_the_dialect_names_a_tag_exactly_as_the_target_does() -> None:
    """One rule, two entry points. `W-CAP-014` compares them, so they are the
    same function, and this test is what says so out loud."""
    for raw in ("1st_scan", "sealed*", "flow-a", "E_Stop_Healthy"):
        assert LOGIX.name(raw) == identifier(raw)


def test_the_comment_form_places_the_text() -> None:
    assert LOGIX.comment("why") == COMMENT.text.format(text="why")


def test_a_member_of_a_non_block_is_spelled_as_it_stands() -> None:
    """An empty `fb_name` is the nested-structure case, and is not a lookup."""
    assert LOGIX.member("", "recipe.speed", "raw") == "recipe.speed.raw"


def test_a_member_of_a_block_that_has_none_raises() -> None:
    """`negotiate` refuses it first; reaching here is our bug. The tempting
    wrong answer is to fall through and spell `t.Q` because it looks plausible."""
    with pytest.raises(AssertionError):
        LOGIX.member("NOPE", "t1", "Q")


def test_an_unspelled_block_raises() -> None:
    with pytest.raises(AssertionError):
        LOGIX.invoke("NOPE", "n1", (("IN", "x"),))


def test_an_unspelled_function_raises_rather_than_passing_through() -> None:
    """The failure mode this catches is the quiet one: an IEC name passed
    through unchanged looks right in a diff and is wrong on a controller."""
    with pytest.raises(AssertionError):
        LOGIX.function("NOPE_TO_BOOL", ("x",))


def test_the_iec_dialect_is_untouched() -> None:
    """The IEC spelling of a duration is what makes the `.st` goldens byte-exact,
    and this task is not allowed to move them."""
    assert format_time(5_000_000_000) == "T#5s"
```

- [ ] **Step 2: Run it and watch it fail**

```bash
uv run pytest tests/targets/l5x/test_dialect.py -q
```

Expected: FAIL — `ModuleNotFoundError: No module named 'p2plc.targets.l5x.dialect'`.

- [ ] **Step 3: Write `src/p2plc/targets/l5x/dialect.py`**

```python
"""How Logix spells the parts of Structured Text that differ from IEC 61131-3.

Every entry in every table below carries the publication and the printed page it
was read from, and the pack's tests fail on an entry that does not — or on one
whose source says the row is *open*. Those tests are the design spec's §8 rule
("mapping by inference is not permitted") with teeth: a spelling nobody measured
cannot reach a document, and a construct nobody could settle is in the pack's
`REFUSALS` instead.

One rule decides a duration's value and one function applies it:
`duration_ticks` below, which is `quantize` on the target's base — the same call
`negotiate` makes to compute the value `W-CAP-011` announces. Everything that
writes a duration, body literal and timer preset alike, goes through it, so the
warning and the document cannot state two different numbers.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, TypeVar

from ...ir.needs import LiteralKind
from ..base import quantize
from .capabilities import CAPABILITIES, identifier

# The three tables `_lookup` reads are keyed alike but valued differently —
# `INVOCATIONS` holds `Invocation`, the rest hold `Spelling` — so the returned
# rule's type is the caller's to fix, not this module's to widen to `object`.
_Rule = TypeVar("_Rule")


@dataclass(frozen=True, slots=True)
class Spelling:
    """One construct's Logix spelling, and where it was read.

    ``source`` is a citation — a publication and a printed page — or the word
    ``open``, which no table may contain: an open row belongs in `REFUSALS`.
    """

    text: str
    source: str


@dataclass(frozen=True, slots=True)
class Invocation:
    """How one block is called, and which of our parameters feed which operand.

    ``operands`` is the manual's operand list in the manual's order — the one
    authority on the call's shape. ``feeds`` maps our parameter name to the
    operand it supplies: that is where the two vocabularies are joined, and where
    the enable question is either answered or refused.
    """

    operands: tuple[str, ...]
    feeds: Mapping[str, str]
    source: str


@dataclass(frozen=True, slots=True)
class Duration:
    """How a duration is *spelled*: the text, and where it was read.

    ``unit_ns`` is the unit of the number ``template`` prints — a fact about the
    spelling and nothing more. The number itself is not this dataclass's business:
    `duration_ticks` computes every count a document carries from
    `CAPABILITIES.time_base_ns`, the unit the controller stores and the unit
    `W-CAP-011` announces, so the two are one number by construction.
    `test_the_duration_unit_is_the_capability_time_base` holds the equality that
    construction implies: on every target today the spelled unit *is* the time
    base, and a target where it were not would fail that test loudly rather than
    write two numbers silently.

    `DURATION` being ``None`` means the target has no *spelling* for a duration —
    every block that takes a preset is refused in that world, and
    `test_a_duration_and_a_preset_stand_or_fall_together` holds the two together.
    It does not mean a count cannot be computed: `PRE` is a count in the time base,
    which is a known fact about the controller, so `duration_ticks` answers in
    every world. What that state cannot produce is the text, which is where
    `time_literal` raises.
    """

    unit_ns: int
    template: str
    source: str
```

Then the tables, each row a Task 1 fact:

```python
# ── The tables ───────────────────────────────────────────────────────────────
#
# `INVOCATIONS` and `MEMBERS` are keyed by our block name — the name in
# `dsl/stdlib.py`'s `FB_PARAMS` — and their texts are the manual's.
#
# Fill each table by walking `FB_PARAMS` and `STD_FUNCTIONS` and copying each
# name's row out of the notes. The shape, worked for the one row the notes
# already carry, so nothing is left to invention:
#
#   INVOCATIONS = {
#       "TON": Invocation(
#           operands=("preset", "accum"),   # RM014D p.221, minus `timer`
#           feeds={"PT": "preset", "ACC": "accum"},  # ← the enable question:
#           source="RM014D p.221",                   #   where does `IN` go?
#       ),
#   }
#
# `operands` lists what the *call* supplies, not the manual's listing entire: the
# listing puts the timer structure first, and `invoke` writes that itself (it
# builds `operands = [instance]` before it demands a feeder for each entry here),
# so a `"timer"` entry would be an operand no parameter can feed — exactly what
# `test_every_operand_is_fed_by_exactly_one_parameter` fails on, with
# `operand 'timer' is fed by []`.
#
# That commented `feeds` is the whole decision Task 1 Step 3c exists to make. If
# the notes settle it, the settle is written here and `IN` has a key. If they do
# not, `TON` is in `REFUSALS` and this table has no `TON` row at all — and
# `test_every_claimed_block_is_spelled` and `test_every_block_the_dialect_spells_
# is_claimed` fail in opposite directions until the two files agree.

INVOCATIONS: Mapping[str, Invocation] = {}

MEMBERS: Mapping[str, Mapping[str, Spelling]] = {}

CONVERSIONS: Mapping[str, Spelling] = {}

LITERALS: Mapping[LiteralKind, Spelling] = {}

# Task 1's comment row, transcribed. Both halves come from it: whether Logix's ST
# comment is `//` or `(* *)` is a measurement, and so is whether a comment may
# appear at all in the position the generator wants to emit one.
#
# `"unmeasured"` is deliberate and fails `test_every_spelling_cites_its_source`
# above, which is how the suite reports that this row is still owed. Replace the
# source *and* the text together from the notes; a row half-updated is worse than
# an unfilled one, because the citation would then vouch for a guess.
COMMENT = Spelling("// {text}", "unmeasured")

PRESET_BLOCKS = frozenset({"TON", "TOF", "TP"})

DURATION: Duration | None = None
```

Three of those need a word:

- **`PRESET_BLOCKS`** is the names in `FB_PARAMS` that take a time preset. It is written here rather than read from `dsl/stdlib.py` because that table records each block's parameters but not which of them is a duration. It exists only to bind a duration's spellability to the blocks that need one, and `test_a_duration_and_a_preset_stand_or_fall_together` is what would catch it being wrong.
- **`COMMENT`'s source and text both come from Task 1's comment row**, and neither is filled here. This is the one row the plan deliberately leaves owed rather than transcribed, because the notes have no comment evidence in them at all yet — Task 1's term list greps for both `//` and `(*`, and its table has a `<!-- -->` in the Comment cell, so the measurement is Task 1's to make. Until it is made, `COMMENT`'s source is `"unmeasured"` and `test_every_spelling_cites_its_source` fails on it by name. **Do not make that test pass by editing this row to something citation-shaped**: fill it from the notes, or leave it red and say so. A row that fails loudly is a task not yet done; a row that passes and is wrong is a routine the controller rejects at its first comment.
- **`DURATION` is `None` today, and `None` is a designed state rather than an owed row.** The pack refuses every block that takes a preset until Task 1 settles the enable row, and a target that refuses every preset needs no duration *text* — which is exactly what `None` records, and why `time_literal` raises rather than guessing and why the two tests that spell one skip. Nothing here is waiting for an implementer to fill in: the only thing that clears it is the notes settling `IN`, and Task 1 owns that. A *count* is a different matter and is not owed: `PRE` is a count in the target's own time base (§7, and the notes' preset row — milliseconds, DINT), which is known, so `duration_ticks` answers in every world, spelling or no spelling.

Then the dialect itself, whose body is dispatch and nothing else. The one rule that is not dispatch comes first, because two writers need it and neither may own it:

```python
def duration_ticks(ns: int) -> int:
    """A duration as a count in the target's time base — the one rounding rule.

    `quantize` *is* the rule, and this is *literally the same call* `negotiate`
    makes to compute the value `W-CAP-011` announces:
    `quantize(ns, capabilities.time_base_ns)`. The identity is the point, and it
    is an identity rather than a coincidence to keep in step: a second rounding
    here would be a second answer, and for every duration in the upper half of a
    tick the two answers differ — the warning would announce 2_000_000 ns about a
    document that holds 1_000_000 ns, which is a false statement in the one
    user-facing product of this cycle.

    Nothing here consults `DURATION`. `PRE` is a count in the target's time base
    (§7, and the notes' preset row: milliseconds, DINT) — a known fact about the
    controller rather than an owed measurement — so the count is available in
    every world, including the one where `DURATION` is ``None`` because every
    preset block is refused. What that state cannot produce is the *text*:
    `time_literal` raises, and the negotiation is what makes that safe.

    `writer._timer_structure` calls this rather than dividing by a millisecond of
    its own, because the preset, the body literal and the tag's own value must be
    one value.
    """
    return quantize(ns, CAPABILITIES.time_base_ns)


class LogixDialect:
    """`Dialect` for Logix 5000, read from 1756-RM014D and 1756-PM007 (E1)."""

    def name(self, raw: str) -> str:
        """A declared name, spelled per the pack's identifier rule.

        Deliberately the same function `Target.identifier` exposes: `W-CAP-014`
        is raised by comparing the two, so they must not be two rules.
        """
        return identifier(raw)

    def literal(self, value: bool | int | float | str) -> str:
        """A literal in a routine body, by the kind of value it is."""
        match value:
            case bool():
                return self._literal(LiteralKind.BOOL, "1" if value else "0")
            case float():
                return self._literal(LiteralKind.REAL, repr(value))
            case str():
                return self._literal(LiteralKind.STRING, value)
            case int():
                return self._literal(LiteralKind.NUMBER, str(value))
        raise AssertionError(f"unhandled literal {value!r}")

    def time_literal(self, ns: int) -> str:
        """A duration, as the target writes one.

        `duration_ticks` decides the count and this spells it, so the value here
        is the value `W-CAP-011` announced. Nothing in this method rounds.
        """
        if DURATION is None:
            raise AssertionError(
                "a duration reached the dialect with no spelling; the negotiation "
                "should have refused every block that takes a preset"
            )
        return DURATION.template.format(ticks=duration_ticks(ns))

    def function(self, iec_name: str, args: Sequence[str]) -> str:
        """A standard function or conversion, spelled the target's way.

        A name with no row is our bug: `negotiate` refuses a function the
        capabilities do not claim, so a fallback would quietly pass an IEC name
        through and the only thing that would notice is a controller.
        """
        return f"{self._spell(CONVERSIONS, iec_name)}({', '.join(args)})"

    def invoke(self, fb_name: str, instance: str, args: Sequence[tuple[str, str]]) -> str:
        """A call of one FB instance, in the manual's operand order.

        The semicolon is not written here: the traversal adds it once, for every
        statement, so a call and an assignment end their lines in one place.
        """
        rule = self._lookup(INVOCATIONS, fb_name)
        passed = dict(args)
        operands = [instance]
        for operand in rule.operands:
            name = self._feeder(rule, operand)
            if name not in passed:
                raise AssertionError(
                    f"{fb_name} needs {name!r} for its {operand!r} operand and the "
                    f"call did not pass it"
                )
            operands.append(passed[name])
        return f"{fb_name}({', '.join(operands)})"

    def member(self, fb_name: str, instance: str, member: str) -> str:
        """A member read.

        An empty `fb_name` is a member of something that is not a block — a
        nested structure, an array element — and is spelled as it stands. A
        block's member is looked up, because `Q` on a timer and `Q` on a counter
        are different bits and the block is the only thing that says which.
        """
        if not fb_name:
            return f"{instance}.{member}"
        return f"{instance}.{self._spell(self._lookup(MEMBERS, fb_name), member)}"

    def comment(self, text: str) -> str:
        """A comment."""
        return COMMENT.text.format(text=text)

    @staticmethod
    def _literal(kind: LiteralKind, rendered: str) -> str:
        return LogixDialect._spell(LITERALS, kind).format(value=rendered)

    @staticmethod
    def _feeder(rule: Invocation, operand: str) -> str:
        feeders = [name for name, feed in rule.feeds.items() if feed == operand]
        if len(feeders) != 1:
            raise AssertionError(
                f"operand {operand!r} is fed by {feeders}; each operand is fed by "
                f"exactly one parameter, or the block belongs in REFUSALS"
            )
        return feeders[0]

    @staticmethod
    def _spell(table: Mapping[Any, Spelling], key: object) -> str:
        return LogixDialect._lookup(table, key).text

    @staticmethod
    def _lookup(table: Mapping[Any, _Rule], key: object) -> _Rule:
        rule = table.get(key)
        if rule is None:
            raise AssertionError(
                f"{key!r} reached the dialect unspelled; the negotiation should "
                f"have refused it first"
            )
        return rule


LOGIX = LogixDialect()
```

Four things in that file are decisions worth naming rather than leaving to be read off:

- **`invoke` requires every operand to be fed by exactly one parameter.** That is stronger than a lookup, and it is the point: the manual's operand list is the shape, and a block whose shape our IR cannot fill is refused rather than half-filled. It is also what makes the enable question impossible to paper over — a `TON` row whose `IN` had no operand would leave the enable unused, and the timer would never run.
- **A member of a block is *only* spelled from `MEMBERS`.** `LOGIX.member("TON", "t", "PRE")` raises if the notes did not settle `.PRE`, rather than falling through to `t.PRE` because that happens to look plausible. Same rule as everywhere else in this cycle, applied where it is easiest to forget.
- **`literal` dispatches on the Python type, not on a caller-supplied kind.** The traversal has the value, not its kind, and the two cannot disagree if there is only one of them.
- **A duration is rounded once, by `duration_ticks`, and only there.** It rounds on `CAPABILITIES.time_base_ns` — *the same argument* `negotiate` hands `quantize` to compute the value `W-CAP-011` announces — so the warning and the document agree by construction rather than by two implementations being kept in step. Do not put a `DURATION` check back into it: the count is a known fact about the controller in every world, and only the *spelling* depends on the notes. A floor at either writer would make the two disagree for half of all inexact durations, silently, in the direction of the file being wrong rather than the warning.

If `LITERALS` needs a `STRING` row whose escaping differs from IEC's, write the pack's own escape here rather than calling `generators/dialect.py`'s `string_literal`: a shared escaping helper would be a second place the two dialects could diverge, and the manual's rule belongs in this table.

- [ ] **Step 4: Run the tests, then the whole suite**

```bash
uv run pytest tests/targets -q && uv run pytest -q && uv run ruff check . && uv run mypy
git status --porcelain tests/golden
```

Expected: green, clean, and **nothing at all** for `tests/golden`. The IEC dialect is not touched by this task, and an empty `git status` is how that is measured rather than assumed.

- [ ] **Step 5: Commit**

```bash
git add -A
git commit -m "feat(targets): the Logix Structured Text dialect, spelled from the manuals"
```

---

### Task 10: `targets/l5x/writer.py` — the document

Spec §6's skeleton and §7's mapping table, as one pure function. Hand-written XML, self-checked with `ElementTree` (departure 5). Nothing here can fail for a user's reason: every user-facing failure was `negotiate`'s, so a failure in here is an `E-IR` bug.

**Files:**
- Create: `src/p2plc/targets/l5x/writer.py`
- Test: `tests/targets/l5x/test_writer.py`

**Interfaces:**
- Consumes: `Artifact` from `generators/base.py`; `IDENTIFIER_LIMIT`, `identifier` from `targets/l5x/capabilities.py`; `duration_ticks` from `targets/l5x/dialect.py` (Task 9 — the one rounding rule for a duration); `Tag`, `Pou`, `Routine`, `Project`, `TagKind`, `Scope` from `ir/program.py`; `IecType` and its subclasses from `ir/types.py`; `TimerPreset`, `CounterPreset` from `ir/program.py`; `ControllerFacts` from `targets/base.py`.
- Produces:
  - `p2plc.targets.l5x.writer.SCHEMA_REVISION = "1.0"`, `SOFTWARE_REVISION = "30.00"`
  - `p2plc.targets.l5x.writer.STRUCT_TYPES: Mapping[str, str]`, `STRUCT_MEMBERS: Mapping[str, Mapping[str, tuple[str, str]]]`
  - `p2plc.targets.l5x.writer.document(project: Project, texts: Mapping[tuple[str, str], str], facts: ControllerFacts) -> str`
  - `p2plc.targets.l5x.writer.artifact_name(project: Project) -> str`
  - private, and named here only so a later reader can find them: `_escape`, `_cdata`, `_attribute`, `_data_type`, `_value_element`, `_value_text`, `_render`, `_timer_structure`, `_counter_structure`, `_tag`, `_described`, `_io_note`, `_description`, `_line`, `_routine`, `_program`, `_task`

- [ ] **Step 1: Write the failing tests**

`tests/targets/l5x/test_writer.py`:

```python
"""The document: shape, names, escaping, and the two omissions.

Every assertion here is a claim from the manual's own structure pages or from
the real exported file, and the file is named where the claim's *spelling*
matters rather than its existence. Nothing asserts a byte-for-byte whole
document: that is the corpus's job (`tests/golden`), where a diff is readable.
"""

import xml.etree.ElementTree as ET
from dataclasses import replace

from p2plc.diagnostics import Ok
from p2plc.frontend.compiler import compile_source
from p2plc.generators.st import StGenerator
from p2plc.ir.program import TimerPreset
from p2plc.targets.base import ControllerFacts
from p2plc.targets.l5x.capabilities import identifier
from p2plc.targets.l5x.dialect import LOGIX, duration_ticks
from p2plc.targets.l5x.writer import (
    SCHEMA_REVISION,
    SOFTWARE_REVISION,
    _timer_structure,
    artifact_name,
    document,
)

LONG_TAG = "a_very_long_tag_name_that_exceeds_forty_characters_one"

SOURCE = f'''
from p2plc import (
    BOOL, DINT, TIME, TON, TIMER,
    INPUT, OUTPUT, INTERNAL, RETAIN, plc_program, routine, ST,
)


E_Stop_Healthy: BOOL = INPUT(di=0, doc="Safety chain")
run_hours: DINT = RETAIN(initial=0)


@plc_program(name="Conveyor", doc="Conveyor start/stop")
class Conveyor:
    start_btn: BOOL = INPUT(di=1, doc="Start pushbutton")
    {LONG_TAG}: BOOL = INTERNAL(initial=False, doc="A name too long for Logix")
    run_motor: BOOL = OUTPUT(do=0)
    jam: TON = TIMER(preset=TIME(ms=250))

    @routine(language=ST, doc="Seal the button in")
    def latch(self) -> None:
        self.run_motor = self.start_btn
        self.{LONG_TAG} = self.start_btn
'''

# `jam` is declared here and deliberately never called. `TEXTS` below renders
# every routine through `LOGIX` at *module scope*, and a call is not renderable
# in either world this file runs in: `INVOCATIONS` is empty until Task 9 fills it
# from the notes, so `invoke`'s lookup raises `'TON' reached the dialect
# unspelled`; and once the row exists, `invoke` demands a feeder for every operand
# of it, which a call that passes only `IN` cannot supply. A raise at module scope
# is not one failing test but an uncollectable file. The declaration is what the
# timer-structure and tag tests need, and a rendered call inside the document is
# Task 9's dialect tests' and Task 15's corpus's to cover.

COMPILED = compile_source(SOURCE, project_name="Conveyor")
assert isinstance(COMPILED, Ok)
PROJECT = COMPILED.value.project

# The routine text the document carries, rendered through the *pack's* dialect —
# the same thing `build.py`'s `routine_texts` does at run time. `LOGIX.name` and
# `identifier` are one function (Task 11 asserts that identity), which is what
# makes the long-name test below a real question: the tag's `Name` attribute and
# the routine's reference go through the same rule or through two rules.
TEXTS = {
    (pou.name, routine.name): StGenerator().emit_routine(PROJECT, pou, routine, LOGIX)
    for pou in PROJECT.pous
    for routine in pou.routines
}


def rendered(facts: ControllerFacts | None = None) -> str:
    return document(PROJECT, TEXTS, facts or ControllerFacts())


def parsed(facts: ControllerFacts | None = None) -> ET.Element:
    """The document, parsed — which also proves it is well-formed."""
    return ET.fromstring(rendered(facts))


def test_the_root_declares_both_revisions() -> None:
    """`L5XContentNotSupportedNoVersion` is the SDK's name for content whose
    version cannot be determined, so a document without these is a named
    failure. E2 shows the spelling."""
    root = parsed()
    assert root.tag == "RSLogix5000Content"
    assert root.get("SchemaRevision") == SCHEMA_REVISION
    assert root.get("SoftwareRevision") == SOFTWARE_REVISION
    assert root.get("TargetType") == "Controller"
    assert root.get("ContainsContext") == "false"


def test_the_export_date_and_options_are_omitted() -> None:
    """§6: `ExportDate` would make every golden artifact nondeterministic, and
    nothing on this machine reads either attribute."""
    root = parsed()
    assert root.get("ExportDate") is None
    assert root.get("ExportOptions") is None


def test_the_controller_carries_use_target() -> None:
    root = parsed()
    controller = root.find("Controller")
    assert controller is not None
    assert controller.get("Use") == "Target"
    assert controller.get("Name") == "Conveyor"


def test_processor_type_is_omitted_when_unknown() -> None:
    """§6: never invent a controller the user may not own."""
    controller = parsed().find("Controller")
    assert controller is not None
    assert controller.get("ProcessorType") is None


def test_processor_type_is_written_when_given() -> None:
    controller = parsed(ControllerFacts(processor="1769-L33ER")).find("Controller")
    assert controller is not None
    assert controller.get("ProcessorType") == "1769-L33ER"


def test_the_component_order_is_the_manual_s_order() -> None:
    """E1 p.37-38 lists the components in order; `<Tags>` precedes `<Programs>`
    precedes `<Tasks>`. A reader of the diff sees it, and so does this."""
    controller = parsed().find("Controller")
    assert controller is not None
    assert [child.tag for child in controller] == ["Tags", "Programs", "Tasks"]


def test_a_controller_tag_is_in_the_controller_s_tags() -> None:
    controller = parsed().find("Controller")
    assert controller is not None
    names = [tag.get("Name") for tag in controller.findall("./Tags/Tag")]
    assert "E_Stop_Healthy" in names


def test_a_program_tag_is_in_the_program_s_tags() -> None:
    program = parsed().find("./Controller/Programs/Program")
    assert program is not None
    names = [tag.get("Name") for tag in program.findall("./Tags/Tag")]
    assert "start_btn" in names


def test_an_io_tag_records_its_channel_in_its_description() -> None:
    """§9: the channel cannot be derived into an `AliasFor`, so the intent goes
    where a person will find it — the tag's own description. `W-CAP-013` carries
    the same fact into the build log, and a log is not shipped with a controller.
    """
    tag = parsed().find("./Controller/Programs/Program/Tags/Tag[@Name='run_motor']")
    assert tag is not None
    assert "DO 0" in (tag.findtext("./Description") or "")


def test_the_doc_comes_before_the_io_note() -> None:
    """Both sentences, one line, the doc first: the description says what a tag
    is *for*, and the note about where it should have been bound comes after."""
    tag = parsed().find("./Controller/Programs/Program/Tags/Tag[@Name='start_btn']")
    assert tag is not None
    description = tag.findtext("./Description") or ""
    assert description.startswith("Start pushbutton")
    assert "DI 1" in description


def test_a_tag_with_no_io_and_no_doc_gets_no_description() -> None:
    """The note is not a substitute for a description, and a tag with neither
    gets no `<Description>` at all rather than an element that says nothing."""
    tag = parsed().find("./Controller/Programs/Program/Tags/Tag[@Name='jam']")
    assert tag is not None
    assert tag.find("./Description") is None


def test_a_controller_tag_with_io_is_noted_too() -> None:
    """The note is the *writer's* rule, not the program's: `E_Stop_Healthy` is a
    controller-scope tag and §9's reasoning does not care which scope a tag is
    in. A rule that only covered program tags would leave the tags most likely to
    be wired up unnoted."""
    tag = parsed().find("./Controller/Tags/Tag[@Name='E_Stop_Healthy']")
    assert tag is not None
    assert "DI 0" in (tag.findtext("./Description") or "")


def test_the_attributes_every_tag_carries() -> None:
    """§7's list, and nothing else: `Radix` is a display preference."""
    program = parsed().find("./Controller/Programs/Program")
    assert program is not None
    tag = program.find("./Tags/Tag[@Name='run_motor']")
    assert tag is not None
    assert tag.get("TagType") == "Base"
    assert tag.get("DataType") == "BOOL"
    assert tag.get("ExternalAccess") == "Read/Write"
    assert tag.get("Constant") == "false"
    assert tag.get("Radix") is None


def test_the_program_names_its_first_routine() -> None:
    """§6: a program whose task runs no main routine imports and does nothing."""
    program = parsed().find("./Controller/Programs/Program")
    assert program is not None
    assert program.get("MainRoutineName") == "latch"


def test_the_routine_is_st_and_its_lines_are_zero_based() -> None:
    routine = parsed().find("./Controller/Programs/Program/Routines/Routine")
    assert routine is not None
    assert routine.get("Name") == "latch"
    assert routine.get("Type") == "ST"
    lines = routine.findall("./STContent/Line")
    assert [line.get("Number") for line in lines] == [
        str(index) for index in range(len(lines))
    ]
    assert lines, "the routine emitted no lines at all"


def test_the_routine_doc_is_a_description_in_cdata() -> None:
    routine = parsed().find("./Controller/Programs/Program/Routines/Routine")
    assert routine is not None
    description = routine.find("./Description")
    assert description is not None
    assert "Seal the button in" in (description.text or "")


def test_one_task_schedules_every_program() -> None:
    """§6: a program no task schedules does not run. `CONTINUOUS` uppercase is
    the real file's spelling (E2) against the manual's prose (E1)."""
    tasks = parsed().find("./Controller/Tasks")
    assert tasks is not None
    task = tasks.find("./Task")
    assert task is not None
    assert task.get("Type") == "CONTINUOUS"
    names = [item.get("Name") for item in task.findall("./ScheduledPrograms/ScheduledProgram")]
    assert names == [pou.name for pou in PROJECT.pous]


def test_a_long_name_is_spelled_the_same_on_both_sides() -> None:
    """The one test this task exists for.

    A name appears as a `Name` attribute and again inside the CDATA routine
    text, and `identifier` is what both go through. If the two disagree the file
    imports and its routine reads a tag that does not exist — the failure that
    no structural check on either half alone would catch.
    """
    spelled = identifier(LONG_TAG)
    assert spelled != LONG_TAG
    text = rendered()
    assert f'Name="{spelled}"' in text
    assert f"self.{spelled} " in text or f"{spelled} :=" in text
    assert LONG_TAG not in text


def test_artifact_name_is_the_sanitized_controller_name() -> None:
    """§6: `<ControllerName>.L5X`, and the controller's name is sanitized like
    every other name — so the file on disk matches the `Name` inside it."""
    assert artifact_name(PROJECT) == "Conveyor.L5X"
    assert artifact_name(replace(PROJECT, name=LONG_TAG)) == f"{identifier(LONG_TAG)}.L5X"


def test_the_document_is_deterministic() -> None:
    """Two runs, byte for byte. The goldens depend on this and so does a
    reviewer reading a diff."""
    assert rendered() == rendered()
    assert rendered(ControllerFacts(processor="1769-L33ER")) == rendered(
        ControllerFacts(processor="1769-L33ER")
    )


def test_cdata_and_illegal_characters() -> None:
    """Hostile text in a *routine* must not break the document.

    A routine's text is the one kind of text the writer puts in a routine's
    `<Line>` CDATA, and all three hazards belong to the CDATA section rather than
    to an attribute: `&` and `<` are literal inside CDATA — which is why the
    ampersand is carried as `&` and not as `&amp;`; `_escape` is the attribute
    rule and does not reach here — and `]]>` would end the section early if
    `_cdata` did not split it. A non-ASCII character is carried as itself.
    `negotiate` has already refused the characters XML cannot carry at all, so
    what is left for this test is well-formedness and the round trip.
    """
    hostile = {
        ("Conveyor", "latch"): "A ]]> terminator & a <bracket> and a café",
    }
    text = document(PROJECT, hostile, ControllerFacts())
    root = ET.fromstring(text)  # and the whole document still parses
    joined = "".join(element.text or "" for element in root.iter("Line"))
    assert "terminator & a" in joined, "the ampersand was not carried literally"
    assert "<bracket>" in joined
    assert "café" in joined
    assert "café" in text
    # The mechanism, pinned rather than assumed: no attribute-style escaping was
    # applied to the routine's text, and the `]]>` the text ends on was split so
    # that it could not close the section it is inside.
    assert "&amp;" not in text
    assert "]]]]><![CDATA[>" in text


def test_a_routine_with_no_text_still_gets_a_routine_element() -> None:
    """`texts` is keyed by `(program, routine)` and a caller that omits a key is
    a caller bug, not a user's — but the document must still be well-formed and
    still name the routine, or `MainRoutineName` would point at nothing."""
    root = ET.fromstring(document(PROJECT, {}, ControllerFacts()))
    routine = root.find("./Controller/Programs/Program/Routines/Routine")
    assert routine is not None
    assert routine.get("Name") == "latch"


def test_every_emitted_name_is_a_legal_identifier() -> None:
    """The invariant behind the attribute test above: walk every `Name`, and
    every one of them must already be what `identifier` would make of it."""
    root = parsed()
    for element in root.iter():
        name = element.get("Name")
        if name is not None:
            assert identifier(name) == name, (element.tag, name)
    assert len(list(root.iter())) > 8, "the walk found almost nothing to check"


def test_a_timer_tag_is_a_timer_structure() -> None:
    """§7: `FbInstanceType("TON")` is the predefined `TIMER` structure, not an
    AOI — so its members are the manual's, not ours."""
    tag = parsed().find("./Controller/Programs/Program/Tags/Tag[@Name='jam']")
    assert tag is not None
    assert tag.get("DataType") == "TIMER"


def test_the_preset_is_written_where_the_warning_rounds() -> None:
    """The preset path holds the same number `W-CAP-011` announces.

    `_timer_structure` is the only writer of a `TIMER`'s `PRE`, and `PRE` is a
    count in the pack's base — so it counts with `duration_ticks`, the same call
    `negotiate` rounds with. A floor of this function's own would put `2` in the
    file for a 2_500_000 ns preset whose warning named 3 ms, and the fixture
    above could not catch that: its preset is an exact 250 ms.
    """
    for ns in (250_000_000, 1_500_000, 2_500_000):
        assert f'Value="{duration_ticks(ns)}"' in _timer_structure(TimerPreset(ns=ns)), ns


def test_the_document_parses_with_the_standard_parser() -> None:
    """The self-check the writer runs is this one, so a writer that emits
    something `ElementTree` rejects fails here rather than at import."""
    ET.fromstring(rendered())
```

- [ ] **Step 2: Run them and watch them fail**

```bash
uv run pytest tests/targets/l5x/test_writer.py -q
```

Expected: FAIL — `ModuleNotFoundError: No module named 'p2plc.targets.l5x.writer'`.

- [ ] **Step 3: Write `src/p2plc/targets/l5x/writer.py`**

```python
"""The `.L5X` document, built as text and checked with `ElementTree`.

Hand-written XML rather than a library, for this cycle's reason: the escaping
rules this format actually needs are three, they are here in three functions, and
a serializer's defaults would have to be configured away one at a time —
`ExportDate` would appear, attributes would be sorted differently between
versions, and CDATA would be escaped rather than carried.

**Total.** Nothing here can fail for a user's reason: every user-facing failure
was `negotiate`'s, so a failure in here is an `E-IR` bug. The one exception is
deliberate and loud — the document is parsed by `ElementTree` before it is
returned, so a writer bug that produces malformed XML raises here rather than
producing a file that will not import.

**Deterministic.** No dates, no addresses, no set iteration. Two runs on two
machines produce the same bytes, which is what the corpus's goldens compare.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections.abc import Mapping, Sequence

from ...ir.program import (
    CounterPreset,
    Pou,
    Project,
    Routine,
    Tag,
    TagKind,
    TimerPreset,
)
from ...ir.types import (
    ArrayType,
    BoolType,
    FbInstanceType,
    IecType,
    NumType,
    StringType,
    TimeType,
)
from ..base import ControllerFacts
from .capabilities import identifier
from .dialect import duration_ticks

SCHEMA_REVISION = "1.0"
SOFTWARE_REVISION = "30.00"

# ── The structures a block instance becomes ──────────────────────────────────
#
# §7: a TON is the predefined TIMER structure and a CTU is COUNTER — not an AOI,
# which would need an <AddOnInstructionDefinitions> section this cycle does not
# emit. `STRUCT_MEMBERS` maps our member name to the manual's member name and its
# Logix data type, from the worked examples the manual gives for a TIMER
# structure (E1, pp. 42-46). The *names* here and the names in the dialect's
# `MEMBERS` must agree, and Task 11's tests are where they are compared.

STRUCT_TYPES: Mapping[str, str] = {
    "TON": "TIMER",
    "TOF": "TIMER",
    "TP": "TIMER",
    "CTU": "COUNTER",
    "CTD": "COUNTER",
    "CTUD": "COUNTER",
}

STRUCT_MEMBERS: Mapping[str, Mapping[str, tuple[str, str]]] = {
    # our member -> (the manual's member, its DataType)
    "TIMER": {
        "EN": ("EN", "BOOL"),
        "TT": ("TT", "BOOL"),
        "DN": ("DN", "BOOL"),
        "PRE": ("PRE", "DINT"),
        "ACC": ("ACC", "DINT"),
    },
    "COUNTER": {
        "CU": ("CU", "BOOL"),
        "CD": ("CD", "BOOL"),
        "DN": ("DN", "BOOL"),
        "OV": ("OV", "BOOL"),
        "UN": ("UN", "BOOL"),
        "PRE": ("PRE", "DINT"),
        "ACC": ("ACC", "DINT"),
    },
}
```

Then the three escaping functions, each carrying the reason it exists:

```python
# ── Text ─────────────────────────────────────────────────────────────────────

_ATTRIBUTE_ESCAPES = {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}


def _escape(text: str) -> str:
    """A string as an XML attribute value.

    Single quotes are left alone: this writer only ever quotes with `"`, so
    escaping `'` would add noise to every diff for no reader's benefit.
    """
    return "".join(_ATTRIBUTE_ESCAPES.get(character, character) for character in text)


def _cdata(text: str) -> str:
    """Text as CDATA, split so a literal `]]>` cannot end the section early.

    The split inserts `]]]]><![CDATA[>`, which is the standard trick and the one
    the manual's own `$$` escape table (E1, p.40-41) is a different answer to.
    Both work; this one keeps the text byte-identical, which the goldens read.
    """
    return f"<![CDATA[{text.replace(']]>', ']]]]><![CDATA[>')}]]>"


def _attribute(name: str, value: object) -> str:
    """One `Name="value"`, or nothing at all for `None`.

    The omission is the point: §6 leaves `ProcessorType` out rather than filling
    it, and this is the function that decides that by never being called.
    """
    return "" if value is None else f' {name}="{_escape(str(value))}"'
```

Then the data forms, from the manual's worked examples:

```python
def _data_type(iec: IecType) -> tuple[str, int | None]:
    """A tag's `DataType`, and its `Dimensions` when it is an array.

    §7's table, in one place. `TimeType` becomes `DINT` because Logix has no
    TIME tag; `negotiate` has already warned with `W-CAP-012`, so this is the
    spelling of a decision rather than the decision.
    """
    if isinstance(iec, ArrayType):
        inner, _ = _data_type(iec.element)
        return inner, iec.length
    if isinstance(iec, BoolType):
        return "BOOL", None
    if isinstance(iec, TimeType):
        return "DINT", None
    if isinstance(iec, StringType):
        return "STRING", None
    if isinstance(iec, NumType):
        return iec.type_name, None
    if isinstance(iec, FbInstanceType):
        return STRUCT_TYPES[iec.fb_name], None
    raise AssertionError(f"no L5X data type for {iec!r}")


def _value_element(iec: IecType, value: object, tag_name: str) -> str:
    """One `<DataValue>`, `<DataValueMember>`, `<Array>` or `<Structure>`.

    `Radix` is deliberately absent: §7 calls it a display preference. The
    manual's own examples carry `Radix="Decimal"`, so if a controller is ever
    found to require it, this is the one function that changes.

    `value` arrives as `object` because the IR holds an initial value as one,
    and each branch narrows it to the shape its type needs. The array branch's
    `isinstance` is not decoration: without it `enumerate` is handed an `object`
    and the check that would have caught a malformed IR is a `# type: ignore`
    instead.

    The last branch renders one leaf, and a `TIME`'s value does not go into it
    raw: `_value_text` sends it — a scalar's or an array element's, which is why
    the element loop below calls the same function rather than `_escape` directly
    — through `duration_ticks` first. §7's row writes a TIME tag as
    `DataType="DINT"` in whole milliseconds while the IR holds nanoseconds, so the
    raw value would be the wrong number in the file, by a factor of the target's
    time base. The *count* was never owed a spelling: `duration_ticks` reads
    `CAPABILITIES.time_base_ns` and answers in every world — the same reasoning
    that makes a TIMER's `PRE` a known fact rather than a refusal.
    """
    data_type, _ = _data_type(iec)
    if isinstance(value, TimerPreset):
        return _timer_structure(value)
    if isinstance(value, CounterPreset):
        return _counter_structure(value)
    if isinstance(iec, ArrayType):
        if not isinstance(value, Sequence):
            raise AssertionError(
                f"{tag_name} is an array of {iec.length} and its value is "
                f"{value!r}; an array's initial value is a sequence"
            )
        elements = "".join(
            f'<Element Index="[{index}]" Value="{_value_text(iec.element, item)}"/>'
            for index, item in enumerate(value)
        )
        return f'<Array DataType="{data_type}" Dimensions="{iec.length}">{elements}</Array>'
    return f'<DataValue DataType="{data_type}" Value="{_value_text(iec, value)}"/>'


def _value_text(iec: IecType, value: object) -> str:
    """One leaf value, escaped, in the units the target writes it in.

    `_data_type` decides the *type* a value is written as and this decides the
    *number*; they disagree for exactly one type, and this is the function that
    settles it. §7 retypes a TIME tag to `DINT` **milliseconds** while the IR
    holds a TIME in nanoseconds (`sim/memory.py`), so a TIME's value goes through
    `duration_ticks` — the plan's one rounding rule, and literally the call
    `negotiate` makes to compute the count `W-CAP-011` announces. Scalar and array
    element alike: every element of an `ARRAY[0..3] OF TIME` is a `DINT` count of
    milliseconds too, and `_data_type` already recurses to `DINT` for them.

    The narrowing is deliberate. A program can only ever declare a TIME tag's
    value as an integer of nanoseconds — measured, `INTERNAL(initial=250_000_000)`
    is an `int` while `TIME(ms=250)`, `250`, `250.5`, `"x"` and `True` are all
    `E-TYP-033` or `E-TYP-039`, so no such tag exists — and a non-integer reaching
    here is a malformed IR. It is rendered as it stands rather than rounded into
    something plausible or raised over: a raise would be this project's bug
    escaping `build_target`, which is the one thing the writer must not do.
    """
    if isinstance(iec, TimeType) and isinstance(value, int) and not isinstance(value, bool):
        return _escape(_render(duration_ticks(value)))
    return _escape(_render(value))


def _render(value: object) -> str:
    """A leaf value as the manual writes it.

    Booleans are the reason this exists: p.41 records that L5X writes `true` and
    `false` where L5K writes `1` and `0`, and that difference would be silent if
    the two formats shared a serializer.
    """
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _timer_structure(preset: TimerPreset) -> str:
    """A TIMER's initial value: the preset in whole milliseconds, bits clear.

    `PRE` is milliseconds because the target's base is (§7), which is the same
    unit `duration_ticks` counts in — so the preset is converted by the pack's
    one rounding rule rather than by a division of this function's own. A floor
    here would put 1 in the file while `W-CAP-011` announced 2_000_000 ns for
    the same preset; `test_the_preset_is_written_where_the_warning_rounds` is
    what fails if this ever becomes a second decision.
    """
    members = STRUCT_MEMBERS["TIMER"]
    pre_name, pre_type = members["PRE"]
    return (
        '<Structure DataType="TIMER">'
        f'<DataValueMember Name="{pre_name}" DataType="{pre_type}" '
        f'Value="{duration_ticks(preset.ns)}"/>'
        "</Structure>"
    )


def _counter_structure(preset: CounterPreset) -> str:
    """A COUNTER's initial value: the preset, bits clear.

    `PRE` is a count rather than a duration: `CounterPreset.value` is already in
    the unit the controller counts in, and `negotiate` files a counter preset
    under no `TimeUse` at all, so this is the one preset `duration_ticks` must
    not round. The member name is read from the table rather than spelled here,
    so a counter and a timer take their names from one place.
    """
    members = STRUCT_MEMBERS["COUNTER"]
    pre_name, pre_type = members["PRE"]
    return (
        '<Structure DataType="COUNTER">'
        f'<DataValueMember Name="{pre_name}" DataType="{pre_type}" '
        f'Value="{preset.value}"/>'
        "</Structure>"
    )
```

The rest is structure, and each function's docstring is the manual claim it implements:

```python
def _tag(tag: Tag) -> str:
    """One `<Tag>` with its `<Description>` and its `<Data>`."""
    data_type, dimensions = _data_type(tag.type)
    attributes = (
        _attribute("Name", identifier(tag.name))
        + _attribute("TagType", "Base")
        + _attribute("DataType", data_type)
        + _attribute("Dimensions", dimensions)
        + _attribute("Radix", None)  # §7: a display preference, omitted
        + _attribute("Constant", "true" if tag.kind is TagKind.CONST else "false")
        + _attribute("ExternalAccess", "Read/Write")
    )
    body = _description(_described(tag))
    if tag.initial is not None:
        body += f'<Data Format="Decorated">{_value_element(tag.type, tag.initial, tag.name)}</Data>'
    else:
        body += '<Data Format="Decorated"/>'
    return f"<Tag{attributes}>{body}</Tag>"


def _described(tag: Tag) -> str | None:
    """A tag's description: its own doc, and the I/O note when it has one.

    Two sentences on one line, the doc first: a maintenance engineer reads the
    description to learn what the tag is *for*, so the note about where it should
    have been bound belongs after that and not before it.
    """
    note = _io_note(tag)
    if note is None:
        return tag.doc
    return f"{tag.doc}\n{note}" if tag.doc else note


def _io_note(tag: Tag) -> str | None:
    """The channel a tag is bound to, for its description.

    §9's other half. The module and slot cannot be derived from a logical
    channel, so the tag is a plain base tag and the *intent* is recorded here —
    `W-CAP-013` says the same thing at build time, and a build log is not
    shipped with a controller. Six months later, the file is what a person has.
    """
    if tag.io is None:
        return None
    return (
        f"Bound to channel {tag.io.kind.value} {tag.io.channel}; emitted unbound"
        " - alias it to a module tag in Logix Designer"
    )


def _description(doc: str | None) -> str:
    """A `<Description>` in CDATA, or nothing when there is no text.

    An element with an empty CDATA section would be a description that says
    nothing, which reads as a claim; leaving it out says the same thing honestly.
    """
    return "" if not doc else f"<Description>{_cdata(doc)}</Description>"


def _line(number: int, text: str) -> str:
    """One `<Line Number="N">`. §6: 0-based and contiguous, one per line."""
    return f'<Line Number="{number}">{_cdata(text)}</Line>'


def _routine(routine: Routine, text: str) -> str:
    """One `<Routine Type="ST">`, its description, and its lines.

    A blank line in the text becomes a `<Line>` holding the empty string rather
    than being skipped: the numbers are the file's record of which line is which,
    and dropping one renumbers every line after it.
    """
    lines = "".join(
        _line(number, line) for number, line in enumerate(text.split("\n"))
    )
    return (
        f'<Routine Name="{_escape(identifier(routine.name))}" Type="{routine.language.value}">'
        f"{_description(routine.doc)}"
        f"<STContent>{lines}</STContent>"
        "</Routine>"
    )


def _program(pou: Pou, texts: Mapping[tuple[str, str], str]) -> str:
    """One `<Program>`, its tags, its routines, and its main routine.

    `MainRoutineName` is the *first* routine in declaration order (§6): a
    program's task runs its main routine, and a program without the attribute
    imports and executes nothing. Declaration order is also the order the
    simulator runs routines in, so the two agree by construction.
    """
    attributes = (
        _attribute("Name", identifier(pou.name))
        + _attribute("MainRoutineName", identifier(pou.routines[0].name) if pou.routines else None)
    )
    tags = "".join(_tag(tag) for tag in pou.tags)
    routines = "".join(
        _routine(routine, texts.get((pou.name, routine.name), "")) for routine in pou.routines
    )
    return (
        f"<Program{attributes}>"
        f"<Tags>{tags}</Tags>"
        f"<Routines>{routines}</Routines>"
        "</Program>"
    )


def _task(project: Project) -> str:
    """The one continuous task, scheduling every program in declaration order.

    §6: a program no task schedules does not run. `CONTINUOUS` is uppercase
    because the real exported file spells it that way (E2) where the manual's
    prose writes "Continuous" (E1) — the file is the artifact a product wrote.
    The manual allows one continuous task, so there is one, and it needs no
    `Rate`: that would force microseconds nothing in the IR knows.
    """
    scheduled = "".join(
        f'<ScheduledProgram Name="{_escape(identifier(pou.name))}"/>' for pou in project.pous
    )
    return (
        '<Task Name="MainTask" Type="CONTINUOUS" Priority="10">'
        f"<ScheduledPrograms>{scheduled}</ScheduledPrograms>"
        "</Task>"
    )


def document(
    project: Project,
    texts: Mapping[tuple[str, str], str],
    facts: ControllerFacts,
) -> str:
    """The whole document, as text. Total, pure, deterministic.

    `texts` is keyed by `(program name, routine name)` because a routine is what
    the document contains and two programs may each have a `latch`.

    `ProcessorType` appears only when `facts.processor` is set. §6: when it is
    absent the attribute is left out rather than filled with a plausible-looking
    controller the user may not own.

    The result is handed to `ElementTree.fromstring` before it is returned. That
    is not validation — there is no schema to validate against, per the notes —
    it is a bug catcher: a writer that emits malformed XML has produced a file
    that will not import, and it should fail here, in the pack's own test run,
    rather than in a controller.

    `ElementTree` rather than `defusedxml`, and the reason is narrow enough to
    write down: the only string this ever parses is the one this function built
    three lines earlier, out of values that went through `_escape` and `_cdata`.
    There is no untrusted input on this path, so there is no entity-expansion
    surface to defend. **That stops being true the moment a reader exists** —
    cycle 3's `.L5X` reader parses a file the user supplies, and it must use
    `defusedxml.ElementTree` from its first line. The stdlib restriction here is
    a fact about this call site, not a decision about the project.
    """
    controller_attributes = (
        _attribute("Use", "Target")
        + _attribute("Name", identifier(project.name))
        + _attribute("ProcessorType", facts.processor or None)
    )
    tags = "".join(_tag(tag) for tag in project.tags)
    programs = "".join(_program(pou, texts) for pou in project.pous)
    text = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f"<RSLogix5000Content"
        f"{_attribute('SchemaRevision', SCHEMA_REVISION)}"
        f"{_attribute('SoftwareRevision', SOFTWARE_REVISION)}"
        f"{_attribute('TargetName', identifier(project.name))}"
        f"{_attribute('TargetType', 'Controller')}"
        f"{_attribute('ContainsContext', 'false')}>"
        f"<Controller{controller_attributes}>"
        f"<Tags>{tags}</Tags>"
        f"<Programs>{programs}</Programs>"
        f"<Tasks>{_task(project)}</Tasks>"
        "</Controller>"
        "</RSLogix5000Content>"
    )
    ET.fromstring(text)
    return text


def artifact_name(project: Project) -> str:
    """`<ControllerName>.L5X`, uppercase extension, as a Logix export is (§6).

    Sanitized, because the name inside the document is: a file whose name and
    whose `Name` attribute disagreed would be a file nobody can find by the name
    the controller calls it.
    """
    return f"{identifier(project.name)}.L5X"
```

`facts.processor or None` is deliberate and is the §6 rule in one expression: `--processor ""` and `--processor` absent are the same fact — the user did not say — and both leave the attribute out.

One thing the first run will *not* name, measured rather than assumed: `IecType`'s `element`/`length`/`type_name`/`fb_name` attribute names. All four already exist in `ir/types.py` (lines 65, 66, 35 and 77), and `mypy` over the assembled fences reports nothing at all for this task's two files — so the four names are confirmed before the run rather than discovered by it. The array branch above needs no ignore comment: `isinstance(value, Sequence)` is what gives `enumerate` its argument type, and it is also what raises on an array whose value is not a sequence — narrowing it away would trade a loud check for a quiet one.

- [ ] **Step 4: Run the tests, then the whole suite**

```bash
uv run pytest tests/targets/l5x -q && uv run pytest -q && uv run ruff check . && uv run mypy
```

- [ ] **Step 5: Commit**

```bash
git add -A
git commit -m "feat(targets): the L5X document writer"
```

---

### Task 11: `targets/l5x/__init__.py` — `L5xTarget`

Spec §4's `Target`, put together from the three files above, and reachable through the registry — which is this task's own last step, because a pack nothing imports is a pack a user cannot select.

**Files:**
- Modify: `src/p2plc/targets/l5x/__init__.py` (currently the empty package marker Task 8 created)
- Modify: `src/p2plc/targets/__init__.py` (the registration line Task 5 left for this task, at the bottom of the file)
- Test: `tests/targets/l5x/test_target.py`

**Interfaces:**
- Consumes: `Capabilities`, `ControllerFacts` from `targets/base.py`; `Artifact` from `generators/base.py`; `Dialect` from `generators/dialect.py`; `Language`, `Project` from `ir/program.py`; `CAPABILITIES`, `identifier` from `.capabilities`; `LOGIX` from `.dialect`; `artifact_name`, `document` from `.writer`. `Target` is deliberately *not* imported here: `L5xTarget` satisfies the protocol structurally, and the conformance check is the one that matters — `register(L5X)` in `targets/__init__.py` takes a `Target`, so that is where mypy checks it. An import here would be an import nothing uses (`ruff`'s `F401`), and the module is assembly.
- Produces:
  - `p2plc.targets.l5x.L5xTarget` — the class; `p2plc.targets.l5x.L5X` — the singleton.
  - `p2plc.targets.L5X` — the singleton, re-exported by the registry, which is what registers it.

- [ ] **Step 1: Write the failing tests**

`tests/targets/l5x/test_target.py`:

```python
"""The target, assembled — and the two cross-checks between its three files.

Each of the three files has its own tests. This one exists for the claims that
belong to none of them: that `L5X` is what the registry holds, that `write`
returns the artifact `negotiate` has already approved, and that the dialect's
member names and the writer's structure members are the same members.
"""

from p2plc.diagnostics import Ok
from p2plc.frontend.compiler import compile_source
from p2plc.generators.base import Artifact
from p2plc.ir.program import Language
from p2plc.ir.types import ArrayType, IEC_BOOL
from p2plc.targets import available_targets, target_for
from p2plc.targets.base import Artifact as ArtifactAlias  # sanity: one Artifact type
from p2plc.targets.base import ControllerFacts
from p2plc.targets.l5x import L5X, L5xTarget
from p2plc.targets.l5x.capabilities import CAPABILITIES
from p2plc.targets.l5x.dialect import LOGIX, MEMBERS
from p2plc.targets.l5x.writer import STRUCT_MEMBERS, STRUCT_TYPES

COMPILED = compile_source(
    '''
from p2plc import BOOL, TIME, TON, TIMER, INPUT, plc_program, routine, ST


@plc_program(name="Timers")
class Timers:
    start: BOOL = INPUT(di=0)
    on_delay: TON = TIMER(preset=TIME(ms=30))

    @routine(language=ST)
    def timers(self) -> None:
        self.on_delay(IN=self.start)
''',
    project_name="Timers",
)
assert isinstance(COMPILED, Ok)
PROJECT = COMPILED.value.project


def test_the_pack_is_registered_under_its_own_name() -> None:
    """`available_targets()` and `target_for` see the pack, and the one that is
    registered is this module's singleton — not a second, differently configured
    instance built by whoever asked.

    Registration itself is `targets/__init__.py`'s bottom line, not an import of
    this module (see Step 4): this test can see that the name resolves, but it
    cannot see whether a *production* import path can reach the pack, because
    this file imports the pack directly. `tests/cli/test_main.py` is where that
    is checked, and it is deliberately written without a pack import.
    """
    assert "l5x" in available_targets()
    found = target_for("l5x")
    assert isinstance(found, Ok)
    assert found.value is L5X


def test_the_target_is_a_target() -> None:
    """Structural, not nominal: `Target` is a `Protocol`, so this is the whole
    check that `L5X` conforms — `mypy` does the rest at each use site."""
    assert isinstance(L5X, L5xTarget)
    assert L5X.name == "l5x"
    assert L5X.capabilities is CAPABILITIES
    assert L5X.dialect is LOGIX


def test_write_returns_an_artifact_a_build_can_write() -> None:
    artifact = L5X.write(
        PROJECT, {("Timers", "timers"): "on_delay(IN := start);"}, ControllerFacts()
    )
    assert isinstance(artifact, Artifact)
    assert artifact.name == "Timers.L5X"
    assert artifact.language is Language.ST
    assert artifact.text.startswith("<?xml")


def test_write_is_total_for_a_project_negotiate_approved() -> None:
    """The protocol's word is "*total*": a project `negotiate` passed cannot make
    this raise. The only failure it can have is its own — malformed XML, which it
    catches itself."""
    for facts in (ControllerFacts(), ControllerFacts(processor="1769-L33ER")):
        assert L5X.write(PROJECT, {}, facts).text


def test_the_dialect_and_the_writer_name_the_same_members() -> None:
    """Two files spell a block's members: the dialect in routine text, the writer
    in XML. If they disagreed, a routine would read `t.DN` and the document would
    declare `TT`, and only a controller would notice."""
    for fb_name, logix_type in STRUCT_TYPES.items():
        if fb_name not in MEMBERS:
            continue
        dialect_members = {rule.text for rule in MEMBERS[fb_name].values()}
        writer_members = {name for name, _ in STRUCT_MEMBERS[logix_type].values()}
        assert dialect_members <= writer_members, (fb_name, dialect_members - writer_members)


def test_the_target_is_its_own_identifier_policy() -> None:
    """`L5X.identifier` and `LOGIX.name` are one function. `W-CAP-014` compares
    the two, and this is where that claim is checked rather than assumed."""
    assert L5X.identifier is LOGIX.name


def test_the_supported_languages_are_what_the_writer_emits() -> None:
    for language in CAPABILITIES.languages:
        assert language is Language.ST
```

`test_the_target_is_its_own_identifier_policy` asserts identity on *bound methods*, which is true only if `identifier` is assigned rather than wrapped. Two ways to be right: make `L5xTarget.identifier = staticmethod(identifier)` and `LogixDialect.name = staticmethod(identifier)` so both lookups produce the same function object, or weaken the test to compare results over a list of names. Take the second if the first reads badly — the property that matters is that the two agree, not that they are the same object.

Two lines in that file are wrong on purpose and should be deleted before the run: the `ArtifactAlias` import (there is one `Artifact`, in `generators/base.py`, and it is already imported from there two lines above; `targets/base.py` re-exports that same class — it is in its `__all__` — so the alias is legal but unused, which is `F401`) and the `ArrayType`/`IEC_BOOL` import (this file never uses them). They are here to be recognised as noise, not to be kept.

- [ ] **Step 2: Run it and watch it fail**

```bash
uv run pytest tests/targets/l5x/test_target.py -q
```

Expected: FAIL — `ImportError: cannot import name 'L5X' from 'p2plc.targets.l5x'`.

- [ ] **Step 3: Write `src/p2plc/targets/l5x/__init__.py`**

```python
"""The Studio 5000 pack: Logix 5000, as this project understands it.

Nothing in this module registers anything. `targets/__init__.py` imports `L5X`
and registers it at the bottom of *that* file, which is where the pack becomes
reachable and which keeps the dependency one-way: a pack imports `targets.base`,
and only the registry imports the pack. The shape is `generators/__init__.py`'s,
for the reason recorded there.

The consequence worth stating, because it is what the last step of this task
exists for: importing this module is not what puts the pack in the registry, and
a test that imports it cannot tell you whether the production entry points can
see it. A missing registration line is invisible to any test file that imports
this one, and what a user gets instead is `E-CAP-004` naming a target that
exists.

The three files beside this one are the pack's three jobs — what it can do
(`capabilities`), how it spells things (`dialect`), and how it writes them
(`writer`). Nothing here decides anything: this module is assembly, so that a
bug in the pack is always a bug in one of the three.
"""

from __future__ import annotations

from collections.abc import Mapping

from ...generators.base import Artifact
from ...generators.dialect import Dialect
from ...ir.program import Language, Project
from ..base import Capabilities, ControllerFacts
from .capabilities import CAPABILITIES, identifier
from .dialect import LOGIX
from .writer import artifact_name, document


class L5xTarget:
    """A Logix 5000 controller, exported as `.L5X`."""

    name = "l5x"

    capabilities: Capabilities = CAPABILITIES
    dialect: Dialect = LOGIX

    def identifier(self, raw: str) -> str:
        """The pack's identifier rule. The same function `LOGIX.name` is."""
        return identifier(raw)

    def write(
        self,
        project: Project,
        texts: Mapping[tuple[str, str], str],
        facts: ControllerFacts,
    ) -> Artifact:
        """The whole document, wrapped as an artifact.

        Total, and this is where that is worth restating: the caller is
        `build_target`, which has already run `negotiate`, so a project that
        reaches here has been checked. Anything that raises inside `document` is
        this project's bug and should be loud.
        """
        return Artifact(
            name=artifact_name(project),
            language=self._language(project),
            text=document(project, texts, facts),
        )

    @staticmethod
    def _language(project: Project) -> Language:
        """The language the artifact is *in*.

        §6: the container carries ST routines in cycle 2, so this is `ST` even
        though the project may hold a routine in another language — but a project
        whose routines are all in another language cannot get here, because
        `negotiate` refused the language first. Reading the first routine rather
        than hard-coding `ST` is what makes that statement checkable; when one
        document can carry several languages, cycle 3 changes this to a set
        rather than leaving a lie in place.
        """
        for pou in project.pous:
            for routine in pou.routines:
                return routine.language
        return Language.ST


L5X = L5xTarget()

__all__ = ["L5X", "L5xTarget"]
```

`Language` needs importing from `ir.program` beside `Project`; the fallback return is only reached for a project with no routines at all, which `negotiate` refuses as a headless POU.

- [ ] **Step 4: Register the pack in `src/p2plc/targets/__init__.py`**

Task 5 left this line for this task, and until it exists the pack is unreachable in production: `p2plc.targets` is what `build.py` and `cli/main.py` import, and neither of them imports `l5x`. Nothing in Task 11's own test file can catch the omission, because that file imports the pack.

Add `from .l5x import L5X` to the module's import block, after `from .base import ...` — `targets/base.py` has to be fully loaded before the pack imports it:

```python
from ..diagnostics import CompileResult, DiagnosticSet, Err, Ok, error
from .base import Capabilities, ControllerFacts, IoModel, Target
from .l5x import L5X
```

Add `"L5X",` to `__all__` so the re-export is declared rather than incidental — and add it **first**, above `"TARGETS",`:

```python
__all__ = [
    "L5X",
    "TARGETS",
    "Capabilities",
    "ControllerFacts",
    "IoModel",
    "Target",
    "available_targets",
    "register",
    "target_for",
]
```

Measured rather than reasoned: `ruff check` runs `RUF022`, which sorts `__all__` isort-style by kind, and an all-uppercase name is a *constant*, not a class — `"L5X"`, `"TARGETS", "Capabilities", …` passes and `"TARGETS", "L5X", "Capabilities", …` fails with `RUF022 __all__ is not sorted`. The same rule is why `"L5X"` stays first in `targets/l5x/__init__.py`'s two-name list.

Then register it at the bottom of the file, after `__all__`, exactly as `generators/__init__.py:87` does and with the same reason:

```python
# The registry is a mechanism until something is in it. Registering here, after
# `register` exists, keeps the dependency one-way: a pack imports `base`, and
# only the package imports the pack.
register(L5X)
```

Then prove it from the outside, with no import of the pack anywhere in the command:

```bash
uv run python -c "from p2plc.targets import available_targets; print(available_targets())"
```

Expected: `('l5x',)`. If it prints `()`, the line above is wrong or missing and this is the only place that says so.

- [ ] **Step 5: Run the tests, then the whole suite**

```bash
uv run pytest tests/targets -q && uv run pytest -q && uv run ruff check . && uv run mypy
```

- [ ] **Step 6: Commit**

```bash
git add -A
git commit -m "feat(targets): the Studio 5000 target, assembled and registered"
```

---

### Task 12: `build.py` — the composition root

Spec §4.3: `generators/` and `targets/` must not know about each other, so something has to know about both. This is the only file that does, and it is the file a caller uses.

**Files:**
- Create: `src/p2plc/build.py`
- Test: `tests/test_build.py`

**Interfaces:**
- Consumes: `CompileResult`, `DiagnosticSet`, `Ok`, `Err` from `diagnostics.py`; `Compiled`, `compile_file` from `frontend/compiler.py`; `StGenerator` from `generators/st.py`; `Artifact` from `generators/base.py`; `requirement_of` from `ir/needs.py`; `Project` from `ir/program.py`; `target_for` from `targets/__init__.py`; `ControllerFacts`, `Target` from `targets/base.py`; `negotiate` from `targets/negotiate.py`.
- Produces:
  - `p2plc.build.BuildResult` — frozen, slots: `artifact: Artifact`, `diagnostics: DiagnosticSet`.
  - `p2plc.build.routine_texts(project: Project, target: Target) -> dict[tuple[str, str], str]`
  - `p2plc.build.build_target(compiled: Compiled, target_name: str, *, facts: ControllerFacts | None = None, target: Target | None = None) -> CompileResult[BuildResult]`

- [ ] **Step 1: Write the failing tests**

`tests/test_build.py`:

```python
"""The composition root: one document, or every reason there is not one.

The order of the three steps is the whole of this module's design, and each test
here is one of the three claims: nothing is written before `negotiate` has
decided, the frontend's warnings survive to the caller, and a refusal is an `Err`
that carries every diagnostic rather than only the first.
"""

import xml.etree.ElementTree as ET
from collections.abc import Mapping
from dataclasses import replace

from p2plc.build import BuildResult, build_target, routine_texts
from p2plc.diagnostics import Err, Ok
from p2plc.frontend.compiler import Compiled, compile_source
from p2plc.generators.base import Artifact
from p2plc.ir.needs import requirement_of
from p2plc.ir.program import Project
from p2plc.targets.base import ControllerFacts
from p2plc.targets.l5x import L5X, L5xTarget
from p2plc.targets.negotiate import negotiate

SOURCE = '''
from p2plc import BOOL, INPUT, OUTPUT, plc_program, routine, ST


@plc_program(name="Conveyor")
class Conveyor:
    start: BOOL = INPUT(di=0)
    motor: BOOL = OUTPUT(do=0)

    @routine(language=ST, doc="Follow the button")
    def run(self) -> None:
        self.motor = self.start
'''


def compiled() -> Compiled:
    """`Compiled` is Task 2's type and is not generic — it holds a `Project` and
    a `DiagnosticSet` — so the annotation is `Compiled`, not `Compiled[Project]`.
    Without it every call below is a `no-untyped-call` under the strict config,
    which is how six lines of test code become six gate errors."""
    result = compile_source(SOURCE, project_name="Conveyor")
    assert isinstance(result, Ok), result.diagnostics.items
    return result.value


def test_a_clean_program_builds_one_document() -> None:
    result = build_target(compiled(), "l5x")
    assert isinstance(result, Ok), result.diagnostics.items
    assert isinstance(result.value, BuildResult)
    assert result.value.artifact.name == "Conveyor.L5X"
    assert "<RSLogix5000Content" in result.value.artifact.text


def test_the_frontends_warnings_are_carried_through() -> None:
    """Spec §11: a build's diagnostics are the frontend's *and* the target's. A
    warning that stops at the frontend's edge is a warning nobody sees.

    Asserted as the merge itself, in the order `build_target` performs it. A
    comparison with the frontend's set alone would hold only if the target had
    contributed nothing — and this program's two bound tags make it contribute
    two `W-CAP-013`, which the test below asserts. So the equality is written
    against both halves, and it fails if either one is dropped.
    """
    program = compiled()
    problems = negotiate(requirement_of(program.project), L5X)
    result = build_target(program, "l5x")
    assert isinstance(result, Ok)
    assert list(result.value.diagnostics.items) == [
        *program.diagnostics.items,
        *problems.items,
    ]


def test_the_targets_warnings_are_carried_too() -> None:
    """This program declares I/O, so `W-CAP-013` fires once per bound tag — and
    the document is still produced, because a warning is not a refusal."""
    result = build_target(compiled(), "l5x")
    assert isinstance(result, Ok)
    assert [d.code for d in result.value.diagnostics.warnings] == ["W-CAP-013", "W-CAP-013"]
    assert not result.value.diagnostics.has_errors()


def test_an_unknown_target_is_e_cap_004_and_nothing_is_written() -> None:
    result = build_target(compiled(), "no-such-controller")
    assert isinstance(result, Err)
    assert [d.code for d in result.diagnostics.items] == ["E-CAP-004"]


def test_a_refusal_carries_every_diagnostic_not_just_the_first() -> None:
    """Two I/O tags and a program that uses a conversion the target cannot
    spell: three things to say, and a caller that had to build twice to hear
    them all would build twice.

    Three, not one — which is why the refusal is asserted on `.errors` and not
    on `.items`: the same set also carries this program's two `W-CAP-013`, and
    `negotiate` reports those whether or not something else failed.
    """
    source = SOURCE.replace("self.motor = self.start", "self.motor = TO_INT(self.start) > 0")
    result = compile_source(source, project_name="Conveyor")
    assert isinstance(result, Ok), result.diagnostics.items

    class RefusesEveryFunction(L5xTarget):
        """The pack with `functions` emptied: everything else about it stands."""

        capabilities = replace(L5X.capabilities, functions=frozenset())

    failed = build_target(result.value, "l5x", target=RefusesEveryFunction())
    assert isinstance(failed, Err)
    assert [d.code for d in failed.diagnostics.errors] == ["E-CAP-003"]
    assert [d.code for d in failed.diagnostics.warnings] == ["W-CAP-013", "W-CAP-013"]


def test_nothing_is_written_before_negotiate_has_decided() -> None:
    """The order, as a test: a target whose `write` cannot run must never reach
    it when `negotiate` refused, so a caller that wrote first fails here rather
    than in a controller.

    `write` is overridden in a subclass rather than assigned over on an instance.
    A local class is the only shape that works: `write` is a method, and
    `target.write = never` is `method-assign` to `mypy` — the gate this task has
    to leave clean.
    """

    class NeverWrites(L5xTarget):
        """The pack, claiming no language it can write and unable to write one."""

        capabilities = replace(L5X.capabilities, languages=frozenset())

        def write(
            self,
            project: Project,
            texts: Mapping[tuple[str, str], str],
            facts: ControllerFacts,
        ) -> Artifact:
            raise AssertionError("write ran although negotiate refused")

    failed = build_target(compiled(), "l5x", target=NeverWrites())
    assert isinstance(failed, Err)
    assert [d.code for d in failed.diagnostics.errors] == ["E-CAP-002"]


def test_routine_texts_is_keyed_by_program_and_routine() -> None:
    """Two programs may each have a `run`, so a routine's name alone is not a
    key — and `Target.write` takes the mapping this returns."""
    texts = routine_texts(compiled().project, L5X)
    assert set(texts) == {("Conveyor", "run")}
    assert "motor := start;" in texts[("Conveyor", "run")]


def test_routine_texts_goes_through_the_targets_dialect() -> None:
    """The one thing this module must not do itself: rendering. It asks the
    generator, and the generator asks the dialect."""
    project = compiled().project
    iec = routine_texts(project, L5X)
    assert iec[("Conveyor", "run")].startswith("//")


# A TIME tag is the one type §7 does not refuse: its mapping row retypes the tag
# to `DINT` milliseconds and `W-CAP-012` is the record, so `negotiate`'s type loop
# must not refuse it — and the declared *value* is not a second question either.
# The IR holds a TIME in nanoseconds (`sim/memory.py`) and §7's row writes whole
# milliseconds, so the value is converted by `duration_ticks` — the one rounding
# rule, literally the call `negotiate` computes `W-CAP-011` with, so the warning
# and the file agree by construction rather than by two implementations being kept
# in step. The tests assert the converted *number*, not just the type: "not
# refused" is proved by the absent error, and "converted" only by the 250.
TIME_SOURCE = '''
from p2plc import BOOL, TIME, INTERNAL, plc_program, routine, ST


@plc_program(name="Timers")
class Timers:
    start: BOOL = INTERNAL(initial=False)
    {elapsed}

    @routine(language=ST, doc="Time nothing yet")
    def run(self) -> None:
        self.start = self.start
'''


def time_program(elapsed: str) -> Compiled:
    """The fixture above with the TIME tag's declaration supplied by the test.

    A hand-written source rather than a corpus case, because the point is the
    *declaration* and not the program: `INTERNAL()` is a tag with no initial
    value, which is a legal shape (`Review Focus` case 4), and
    `INTERNAL(initial=250_000_000)` is the same tag carrying one, in the unit the
    IR holds a TIME in — nanoseconds (`sim/memory.py`).
    """
    result = compile_source(TIME_SOURCE.format(elapsed=elapsed), project_name="Timers")
    assert isinstance(result, Ok), result.diagnostics.items
    return result.value


def test_a_time_tag_with_a_value_is_retyped_and_its_value_converted() -> None:
    """§7's mapping row, end to end: `| TimeType tag | DataType="DINT",
    milliseconds, with W-CAP-012 |`.

    Three claims in one build, and the third is the one that carries the weight:
    the tag is not refused (§7 retypes it, so there is no `E-CAP-003` beside the
    warning), the warning records that the type now belongs to the target, and
    `<Data>` carries **250** — the nanosecond value converted to whole
    milliseconds. An assertion on the type alone would pass for a writer that
    dropped 250000000 into a `DINT` field.
    """
    result = build_target(
        time_program("elapsed: TIME = INTERNAL(initial=250_000_000)"), "l5x"
    )
    assert isinstance(result, Ok), result.diagnostics.items
    assert not result.value.diagnostics.errors
    assert [d.code for d in result.value.diagnostics.warnings] == ["W-CAP-012"]
    root = ET.fromstring(result.value.artifact.text)
    tag = root.find("./Controller/Programs/Program/Tags/Tag[@Name='elapsed']")
    assert tag is not None
    assert tag.get("DataType") == "DINT"
    data_value = tag.find("./Data/DataValue")
    assert data_value is not None
    assert data_value.get("Value") == "250"


def test_a_time_tag_with_no_value_is_retyped_and_writes_no_value() -> None:
    """The same row with the declaration's value left out.

    Kept beside the test above because it is not a duplicate of it: `INTERNAL()`
    gives `Tag.initial is None`, and a declaration with no value must write an
    empty `<Data>` rather than a `DataValue` of some default — a writer that
    filled one in would satisfy every assertion above. The retype is the same
    one, and it is asserted here too so that the pair reads as one rule.
    """
    result = build_target(time_program("elapsed: TIME = INTERNAL()"), "l5x")
    assert isinstance(result, Ok), result.diagnostics.items
    assert not result.value.diagnostics.errors
    assert [d.code for d in result.value.diagnostics.warnings] == ["W-CAP-012"]
    root = ET.fromstring(result.value.artifact.text)
    tag = root.find("./Controller/Programs/Program/Tags/Tag[@Name='elapsed']")
    assert tag is not None
    assert tag.get("DataType") == "DINT"
    assert tag.find("./Data/DataValue") is None
```

Two things about those tests, both measured. A target that is not the singleton is a local subclass of `L5xTarget`, with `capabilities` overridden in the class body: a class attribute is assignable, a *method* is not — `target.write = never` is `method-assign` to `mypy`, so the ordering test overrides `write` in the subclass instead and writes out its signature. And `TO_INT` in the fourth test's source: measured, `dsl/stdlib.py` exports it and `self.motor = TO_INT(self.start) > 0` compiles to `Ok` with a `Call(func='TO_INT')` in the routine's body, so it stays.

The two TIME tests are where the spec's row is proved, and they are here rather than in Task 7 because half of the claim is the *document*: `DataType="DINT"` and the converted `<Data>` are the writer's, and Task 7's file has no writer and no pack. Both use a hand-written source rather than a corpus case, because the subject is one declaration: measured, `elapsed: TIME = INTERNAL()` gives `Tag.initial is None` and `elapsed: TIME = INTERNAL(initial=250_000_000)` gives an `int` in nanoseconds — and that integer is the *only* shape a source can produce, since `TIME(ms=250)`, `250`, `250.5`, `"x"` and `True` are each `E-TYP-033` or `E-TYP-039` — while a bare `elapsed: TIME` is `E-TYP-033`, so "a tag with no initial value" is the constructor call with the keyword left out. Both expect exactly `["W-CAP-012"]`: the program has no block, no function, no I/O, no retain and no literal in its body, so nothing else in `negotiate` can fire, and the second build's list is a warning *alone* rather than a warning beside an `E-CAP-003`. The no-value test stays because it is not a duplicate: `_tag` writes `<Data Format="Decorated"/>` with no `DataValue` at all when there is no value, which is a fact the first test cannot see.

`target` **is** in the Interfaces block above (`target: Target | None = None`), and Step 3's fence resolves it *before* it calls `target_for`: a bare `Target` has no `.value`, so a fence that read `chosen.value` unconditionally would raise `AttributeError: 'L5xTarget' object has no attribute 'value'` for the one caller this parameter exists for, and would be a `union-attr` error to `mypy` besides.

- [ ] **Step 2: Run it and watch it fail**

```bash
uv run pytest tests/test_build.py -q
```

Expected: FAIL — `ModuleNotFoundError: No module named 'p2plc.build'`.

- [ ] **Step 3: Write `src/p2plc/build.py`**

```python
"""The composition root: a compiled program and a target name, or every reason not.

Spec §4.3 splits the graph in two — `generators/` renders without knowing what a
target is, `targets/` writes documents without knowing how Structured Text is
produced — and this module is the only place the two halves meet. That is why it
exists rather than the work happening in the CLI: a caller that wanted a document
should not have to know the order of three steps, and a test should not have to
drive a command line to check one.

**The order is the point.** Everything the frontend had to say, then everything
the target cannot do, then — only if there is nothing fatal — the text. Nothing
is rendered before `negotiate` has decided, so a refusal never costs the work of
producing a document nobody will keep.
"""

from __future__ import annotations

from dataclasses import dataclass

from .diagnostics import CompileResult, DiagnosticSet, Err, Ok
from .frontend.compiler import Compiled
from .generators.base import Artifact
from .generators.st import StGenerator
from .ir.needs import requirement_of
from .ir.program import Project
from .targets import target_for
from .targets.base import ControllerFacts, Target
from .targets.negotiate import negotiate


@dataclass(frozen=True, slots=True)
class BuildResult:
    """A document, and everything either half wanted to say about it.

    The diagnostics are here rather than reported and forgotten because a build
    that only warned is a *success*, and its warnings are the user's only notice
    that the controller will show them something other than what they wrote.
    """

    artifact: Artifact
    diagnostics: DiagnosticSet


def routine_texts(project: Project, target: Target) -> dict[tuple[str, str], str]:
    """Every routine's body, rendered through the target's dialect.

    Keyed by `(program name, routine name)` because a routine is what the
    document holds and two programs may each have a `run`. Rendering is the
    generator's job and the dialect's spelling is the target's, so this function
    supplies neither: it hands the generator the dialect and collects the result.
    """
    generator = StGenerator()
    return {
        (pou.name, routine.name): generator.emit_routine(project, pou, routine, target.dialect)
        for pou in project.pous
        for routine in pou.routines
    }


def build_target(
    compiled: Compiled,
    target_name: str,
    *,
    facts: ControllerFacts | None = None,
    target: Target | None = None,
) -> CompileResult[BuildResult]:
    """One document for one program, or every reason there is not one.

    The three steps, in order:

    1. resolve the target by name (`E-CAP-004` if there is no such target);
    2. `negotiate` the program's requirement against its capabilities, and stop
       if there is anything fatal;
    3. render the routines and let the target write the document.

    A pass returns the frontend's diagnostics *and* the target's, in that order,
    because that is the order the user would meet them in: their own program's
    warnings, then what the controller will do differently.
    """
    if target is not None:
        # A caller who already holds a target passes it here, and it is a `Target`
        # rather than a `CompileResult`: there is nothing to resolve and nothing to
        # refuse. Reading `.value` off it — as the branch below does, where it is a
        # `CompileResult[Target]` — raises `AttributeError` for exactly the caller
        # this parameter exists for.
        selected = target
    else:
        chosen = target_for(target_name)
        if isinstance(chosen, Err):
            return chosen
        selected = chosen.value

    problems = negotiate(requirement_of(compiled.project), selected)
    if problems.has_errors():
        return Err(compiled.diagnostics + problems)

    artifact = selected.write(
        compiled.project,
        routine_texts(compiled.project, selected),
        facts if facts is not None else ControllerFacts(),
    )
    return Ok(
        BuildResult(
            artifact=artifact,
            diagnostics=compiled.diagnostics + problems,
        )
    )
```

`target_for` returns a `CompileResult[Target]`, so `isinstance(chosen, Err)` is how a missing target becomes an `Err` here rather than an exception — the same shape `cli/main.py` already uses.

The dialect is passed to `emit_routine` as its fourth argument and is set nowhere else: Task 3 declares `emit_routine(project, pou, routine, dialect) -> str`, and a generator that also held a dialect attribute would have two ways to say the same thing — one of which a caller would forget. `StGenerator` keeps `emit`'s IEC default and gains no state.

`target` is a keyword-only override, declared in the Interfaces block above and resolved by the branch in Step 3's fence: without it, the two ordering tests in Step 1 would have to reach through the registry to build a target that refuses, which would make them tests of the registry rather than of the order. A caller who already holds a target should not have to re-resolve it by name — and what they pass is a `Target`, not a `CompileResult`, so only the name branch has an `Err` to check or a `.value` to read.

- [ ] **Step 4: Run the tests, then the whole suite**

```bash
uv run pytest tests/test_build.py -q && uv run pytest -q && uv run ruff check . && uv run mypy
```

- [ ] **Step 5: Commit**

```bash
git add -A
git commit -m "feat: build a target's artifact from a compiled program"
```

---

### Task 13: The command line — `build --target`, `--processor`, and `targets`

Spec §11: a user must be able to reach the new target from the tool they already have, and must be able to *find* it — an `E-CAP-004` that lists what exists is a diagnostic, but a command that lists what exists is better.

The existing `build` keeps its behaviour when `--target` is absent. Cycle 1's output is not disturbed by cycle 2 arriving.

**Files:**
- Modify: `src/p2plc/cli/main.py`
- Modify: `tests/cli/test_main.py`
- Modify: `README.md`

**Interfaces:**
- Consumes: `build_target`, `BuildResult` from `build.py`; `available_targets` from `targets/__init__.py`; `TARGETS` from `targets/__init__.py`; `ControllerFacts` from `targets/base.py`; `Compiled` from `frontend/compiler.py`.
- Produces: nothing new to import. `build` gains `--target/-t` and `--processor`; a new `targets` command.

- [ ] **Step 1: Write the failing tests**

Append to `tests/cli/test_main.py`, using the file's existing `run`, `conveyor`, `written` helpers — and add two names to that file's import block, `from p2plc.targets import Target, target_for`.

**Do not import `p2plc.targets.l5x` anywhere in this file.** This file reaches `l5x` the way the command line does — through `p2plc.targets`, which is what `cli/main.py` imports — and that is the whole value of these tests. An import of the pack module would make every `--target l5x` test pass under *either* arrangement, the registry importing the pack or the pack registering itself, so the tests would be green while the arrangement the plan chose (Task 11 Step 4, one-way dependency) had been undone. The helper below is how this file gets the singleton instead, and it goes through `target_for` — the same call `build` makes — rather than reaching past the registry:

```python
# ── Targets, from cycle 2 ──
#
# The tests that pass `--target l5x` take `l5x_conveyor`, not the existing
# `conveyor` fixture: that program declares `edge: R_TRIG = INSTANCE()`, and
# `R_TRIG` is one of the five names §10 refuses by name (`E-CAP-003`), so a build
# of it for `l5x` is an error — a test asserting on the document would be
# asserting about a run that never wrote one. The program below is still named
# `Conveyor`, so the artifact is still `Conveyor.L5X`.


L5X_SOURCE = """
from p2plc import BOOL, INPUT, OUTPUT, plc_program, routine, ST


@plc_program(name="Conveyor", doc="Conveyor start/stop")
class Conveyor:
    start_btn: BOOL = INPUT(di=1, doc="Start PB")
    run_motor: BOOL = OUTPUT(do=0, doc="Motor contactor")

    @routine(language=ST, doc="Follow the button")
    def latch(self) -> None:
        self.run_motor = self.start_btn
"""


@pytest.fixture
def l5x_conveyor(tmp_path: Path) -> Path:
    return written(tmp_path, "conveyor.py", L5X_SOURCE)


def registered(name: str) -> Target:
    """The target the registry hands a user for this name.

    `target_for` is what `build` calls, so this is the same object the command
    resolves — obtained without an import of the pack, which is what keeps the
    tests below honest about the registry (see the note above this block).
    """
    found = target_for(name)
    assert isinstance(found, Ok)
    return found.value


def test_build_without_a_target_still_emits_iec(conveyor: Path, tmp_path: Path) -> None:
    """Cycle 1's behaviour, unchanged. A user who never heard of `--target`
    must not be able to tell that cycle 2 happened."""
    result = run("build", str(conveyor), "--out", str(tmp_path))
    assert result.exit_code == 0, result.output
    assert (tmp_path / "Conveyor.st").exists()
    assert not list(tmp_path.glob("*.L5X"))


def test_build_with_a_target_writes_the_controller_document(
    l5x_conveyor: Path, tmp_path: Path
) -> None:
    result = run("build", str(l5x_conveyor), "--target", "l5x", "--out", str(tmp_path))
    assert result.exit_code == 0, result.output
    document = (tmp_path / "Conveyor.L5X").read_text(encoding="utf-8")
    assert document.startswith("<?xml")
    assert "<RSLogix5000Content" in document
    assert '<Controller Use="Target" Name="Conveyor">' in document


def test_build_with_a_target_writes_no_iec_files(l5x_conveyor: Path, tmp_path: Path) -> None:
    """One target, one artifact: a run that left a stray `.st` beside the `.L5X`
    would have a user importing the wrong file."""
    run("build", str(l5x_conveyor), "--target", "l5x", "--out", str(tmp_path))
    assert sorted(path.name for path in tmp_path.iterdir()) == ["Conveyor.L5X"]


def test_the_written_document_names_the_processor_when_given(
    l5x_conveyor: Path, tmp_path: Path
) -> None:
    run(
        "build", str(l5x_conveyor),
        "--target", "l5x", "--processor", "1769-L33ER", "--out", str(tmp_path),
    )
    assert 'ProcessorType="1769-L33ER"' in (tmp_path / "Conveyor.L5X").read_text(encoding="utf-8")


def test_processor_is_omitted_when_absent_or_empty(l5x_conveyor: Path, tmp_path: Path) -> None:
    """§6's rule at the command line: absent and empty are the same fact — the
    user did not say — and both leave the attribute out. `--processor ""` is what
    a shell variable that was never set expands to, so it must not invent a
    controller."""
    for arguments, name in (
        (["--target", "l5x"], "absent"),
        (["--target", "l5x", "--processor", ""], "empty"),
    ):
        out = tmp_path / name
        result = run("build", str(l5x_conveyor), *arguments, "--out", str(out))
        assert result.exit_code == 0, result.output
        assert "ProcessorType" not in (out / "Conveyor.L5X").read_text(encoding="utf-8")


def test_a_processor_without_a_target_is_a_usage_error(conveyor: Path, tmp_path: Path) -> None:
    """A controller type means nothing without a controller vendor, and quietly
    ignoring it would let a user believe they had asked for something."""
    result = run("build", str(conveyor), "--processor", "1769-L33ER", "--out", str(tmp_path))
    assert result.exit_code == 2
    assert "--target" in result.output


def test_an_unknown_target_lists_the_known_ones(conveyor: Path, tmp_path: Path) -> None:
    result = run("build", str(conveyor), "--target", "siemens", "--out", str(tmp_path))
    assert result.exit_code == 1
    assert "E-CAP-004" in result.output
    assert "l5x" in result.output


def test_a_targets_warning_goes_to_stderr_and_the_build_succeeds(
    l5x_conveyor: Path, tmp_path: Path
) -> None:
    """A warning is not a refusal. `W-CAP-013` fires for this case's I/O tags,
    and the document must still be written and its path still printed."""
    result = run("build", str(l5x_conveyor), "--target", "l5x", "--out", str(tmp_path))
    assert result.exit_code == 0
    assert "W-CAP-013" in result.stderr
    assert "W-CAP-013" not in result.stdout
    assert (tmp_path / "Conveyor.L5X").exists()


def test_targets_lists_what_this_build_has() -> None:
    result = run("targets")
    assert result.exit_code == 0
    assert "l5x" in result.stdout


def test_targets_names_what_each_target_spells() -> None:
    """Discoverability is the whole point of the command: a user reading it must
    learn both that `l5x` exists and what it will refuse.

    Each expectation is read off the registered target rather than written out,
    so a refusal that leaves the pack leaves the output with it. The vendor's
    product name is not asserted, and must not be: the pack registers as `l5x`
    with `vendor_packs` empty, so the command prints a name, a `languages` line
    and a `refuses` line — "Studio 5000" appears in no line of it.
    """
    capabilities = registered("l5x").capabilities
    output = run("targets").stdout
    assert "l5x" in output
    languages = ", ".join(sorted(language.value for language in capabilities.languages))
    assert f"  languages  {languages}" in output
    refused = ", ".join(sorted(capabilities.refusals))
    assert (f"  refuses    {refused}" if refused else "  refuses    nothing") in output


def test_targets_says_so_when_there_is_nothing_to_list() -> None:
    """The command exists to answer a question, and an empty table answers it
    badly. This is the one test that reaches the empty branch."""
    from p2plc.targets import TARGETS

    kept = dict(TARGETS)
    TARGETS.clear()
    try:
        result = run("targets")
        assert result.exit_code == 0
        assert "no targets" in result.stdout.lower()
    finally:
        TARGETS.update(kept)
```

`test_targets_says_so_when_there_is_nothing_to_list` mutates a module-level registry and restores it in a `finally`. That is the same shape `tests/generators/test_registry.py` already uses for `GENERATORS` — check how that file does it and match, rather than inventing a second convention.

Every test in this block that sees `l5x` sees it through `p2plc.targets`, which is what `cli/main.py` imports, and the pack is in the registry because that module imports it at the bottom, after `register` exists — the same arrangement cycle 1 uses for the generators (`generators/__init__.py` imports `st` and calls `register(StGenerator())` at its bottom). Task 11 Step 4 is where that line is written, so this task's `Files` list does not include `targets/__init__.py`: the command line and this test file read one registry rather than two. If `run("targets")` prints "no targets are registered in this build", that line is what is missing, and the answer is to check it rather than to register the pack from this file.

`test_targets_says_so_when_there_is_nothing_to_list` imports `TARGETS` inside the test rather than at the top of the file, and that is deliberate: the rest of this block reads the registry through `target_for`, and a module-level `TARGETS` import in a file that also empties it is how a later edit turns one test's cleanup into every test's problem.

- [ ] **Step 2: Run them and watch them fail**

```bash
uv run pytest tests/cli/test_main.py -q -k "target or processor"
```

Expected: FAIL — `--target` and `targets` are not recognised; typer exits 2 with "No such option".

- [ ] **Step 3: Modify `src/p2plc/cli/main.py`**

Add the imports:

```python
from ..build import build_target
from ..frontend.compiler import Compiled, compile_file
from ..targets import TARGETS, available_targets
from ..targets.base import ControllerFacts
```

Replace `build`:

```python
@app.command()
def build(
    source: SourceArgument,
    language: Annotated[
        Language,
        typer.Option("--language", "-l", help="Target IEC 61131-3 language."),
    ] = Language.ST,
    target: Annotated[
        str | None,
        typer.Option(
            "--target", "-t",
            help="Write a controller project for this vendor target instead of an IEC file.",
        ),
    ] = None,
    processor: Annotated[
        str | None,
        typer.Option(
            "--processor",
            help="The controller's processor type, recorded in the project. Requires --target.",
        ),
    ] = None,
    out: Annotated[
        Path, typer.Option("--out", "-o", help="Directory to write the artifacts into.")
    ] = Path("."),
    force: Annotated[
        bool, typer.Option("--force", help="Overwrite artifacts that already exist.")
    ] = False,
) -> None:
    """Translate SOURCE and write one file per program organisation unit.

    With ``--target`` the file is a controller project for that vendor, and the
    language option does not apply: the target decides what it can spell, and
    ``negotiate`` refuses the program rather than this command.
    """
    if processor is not None and target is None:
        # Exit code 2, not 1: the command line itself is malformed, which is the
        # distinction this module's docstring draws. Ignoring the option would
        # let a user believe they had recorded a controller.
        raise typer.BadParameter("--processor needs --target: it names hardware for a vendor")

    compiled = compile_or_report(source)
    if compiled is None:
        raise typer.Exit(EXIT_USER_ERROR)
    project = compiled.project

    require_a_pou(project, source)

    if target is not None:
        _build_for_target(compiled, target, processor, out, force=force)
        return

    report(compiled.diagnostics)

    emitted = emit_project(project, language)
    if isinstance(emitted, Err):
        refuse(emitted.diagnostics)
    _write_all(out, emitted.value, force=force)


def _build_for_target(
    compiled: Compiled,
    target: str,
    processor: str | None,
    out: Path,
    *,
    force: bool,
) -> None:
    """Build a controller project, or say every reason there is not one.

    ``processor or None`` is §6's rule in one expression: an empty string and an
    unset option are the same fact — the user did not say — and both leave
    `ProcessorType` out rather than inventing a controller.

    The diagnostics are reported once, after the build has decided, and not
    before: `build_target`'s set already contains the frontend's, so reporting
    the frontend's first would print each warning twice.
    """
    result = build_target(
        compiled, target, facts=ControllerFacts(processor=processor or None)
    )
    if isinstance(result, Err):
        refuse(result.diagnostics)

    report(result.value.diagnostics)
    _write_all(out, (result.value.artifact,), force=force)


def _write_all(out: Path, artifacts: tuple[Artifact, ...], *, force: bool) -> None:
    """Resolve every destination, then write. Shared by both build paths so a
    clash is reported the same way whichever one ran."""
    places = destinations(out, artifacts, force=force)
    if isinstance(places, Err):
        refuse(places.diagnostics)
    for place, artifact in zip(places.value, artifacts, strict=True):
        written = write_artifact(place, artifact)
        if isinstance(written, Err):
            refuse(written.diagnostics)
        typer.echo(str(written.value))
```

Add the `targets` command after `inspect`:

```python
@app.command()
def targets() -> None:
    """List the controller targets this build can write."""
    if not TARGETS:
        typer.echo("no targets are registered in this build")
        return
    for name in available_targets():
        found = TARGETS[name]
        typer.echo(name)
        capabilities = found.capabilities
        languages = ", ".join(sorted(language.value for language in capabilities.languages))
        typer.echo(f"  languages  {languages}")
        if capabilities.blocks:
            typer.echo(f"  blocks     {', '.join(sorted(capabilities.blocks))}")
        if capabilities.vendor_packs:
            typer.echo(f"  packs      {', '.join(sorted(capabilities.vendor_packs))}")
        refused = ", ".join(sorted(capabilities.refusals))
        typer.echo(f"  refuses    {refused}" if refused else "  refuses    nothing")
```

Two things to check against the real module rather than assume: `Capabilities.vendor_packs` is a `frozenset[str]` — if it is empty for this target there is no pack line, which is correct and is what the test above tolerates. And `TARGETS[name].capabilities` needs `Target.capabilities` to be an attribute rather than a property; Task 4 declares it as one.

- [ ] **Step 4: Update `README.md`**

Add to the commands section, beside the existing examples:

```markdown
```bash
# Write a Rockwell Studio 5000 project instead of an IEC file
uv run p2plc build conveyor.py --target l5x --processor 1769-L33ER

# See which controller targets this build can write, and what they refuse
uv run p2plc targets
```
```

And one sentence in the prose: `--processor` is optional and omitting it is correct — the document then records no processor type, because guessing one would name hardware the user may not own.

- [ ] **Step 5: Run the tests, then the whole suite**

```bash
uv run pytest tests/cli -q && uv run pytest -q && uv run ruff check . && uv run mypy
```

- [ ] **Step 6: Commit**

```bash
git add -A
git commit -m "feat(cli): build for a controller target, and list the targets"
```

---

### Task 14: The vocabulary's Python names

Spec §11's second inherited gap. A user writes `from p2plc import BOOL, TON, TIMER` and their editor underlines `TON`; `mypy` says it is not exported. The names work — the frontend reads them syntactically and never imports the file — but nothing *binds* them, so a tool that reads the module without running the program cannot see them.

The fix is a binding and a stub. The binding exists so the import resolves; the stub exists so an editor and `mypy` check a program's parameters against `FB_PARAM_TYPES` without executing anything.

**Files:**
- Create: `src/p2plc/dsl/vocabulary.py`
- Create: `src/p2plc/dsl/vocabulary.pyi`
- Modify: `src/p2plc/dsl/__init__.py`
- Modify: `src/p2plc/__init__.py`
- Modify: `pyproject.toml` — the `.pyi` is the vocabulary, so it needs the per-file ignore Step 4 carries
- Test: `tests/dsl/test_vocabulary.py`

**Interfaces:**
- Consumes: `FB_MEMBERS`, `FB_PARAM_TYPES`, `FB_PARAMS`, `STD_FUNCTIONS` from `dsl/stdlib.py`; `IecType` from `ir/types.py`.
- Produces:
  - `p2plc.dsl.vocabulary.BLOCK_NAMES: tuple[str, ...]`, `FUNCTION_NAMES: tuple[str, ...]`
  - `p2plc.dsl.vocabulary.block(name: str) -> type`, `function(name: str) -> object`
  - one module attribute per name in `FB_PARAMS` and per name in `STD_FUNCTIONS` — ten and twelve, spelled exactly as the vocabulary spells them.
  - `p2plc` gains the DSL vocabulary in `__all__`, so `from p2plc import BOOL, TON` resolves.

- [ ] **Step 1: Write the failing tests**

`tests/dsl/test_vocabulary.py`:

```python
"""The vocabulary's Python names: every one bound, and the stub agreeing.

Two claims, and they are different claims. The runtime binding is what makes
`from p2plc import TON` resolve at all. The stub is what makes an editor check
`jam(IN=x)` and reject `jam(NOPE=x)` — and a stub that drifted from the tables
would be worse than none, because it would be confidently wrong.
"""

import ast
from pathlib import Path

import pytest

from p2plc.dsl import stdlib
from p2plc.dsl.vocabulary import BLOCK_NAMES, FUNCTION_NAMES, block, function

STUB = Path(__file__).resolve().parents[2] / "src" / "p2plc" / "dsl" / "vocabulary.pyi"


def test_every_block_name_is_bound() -> None:
    """The completeness rule, from the vocabulary's side: a name the frontend
    accepts and this module does not bind is a name the user's editor refuses."""
    assert set(BLOCK_NAMES) == set(stdlib.FB_PARAMS)


def test_every_function_name_is_bound() -> None:
    assert set(FUNCTION_NAMES) == set(stdlib.STD_FUNCTIONS)


def test_every_bound_name_is_a_real_attribute() -> None:
    import p2plc.dsl.vocabulary as vocabulary

    for name in (*BLOCK_NAMES, *FUNCTION_NAMES):
        assert getattr(vocabulary, name, None) is not None, name


def test_the_stub_declares_every_name() -> None:
    """Read with `ast`, not imported: a `.pyi` is for tools, and importing one
    is not what a tool does."""
    declared = {
        node.name
        for node in ast.parse(STUB.read_text(encoding="utf-8")).body
        if isinstance(node, (ast.ClassDef, ast.FunctionDef))
    }
    missing = (set(BLOCK_NAMES) | set(FUNCTION_NAMES)) - declared
    assert not missing, f"the stub does not declare: {sorted(missing)}"


def test_the_stub_declares_nothing_the_tables_do_not_know() -> None:
    """The other direction, and the more dangerous one: a stub that promises a
    parameter the frontend rejects would let a user write a program their editor
    approves and this compiler refuses."""
    declared = {
        node.name
        for node in ast.parse(STUB.read_text(encoding="utf-8")).body
        if isinstance(node, (ast.ClassDef, ast.FunctionDef))
    }
    # `_Block` is the helper base class the block classes inherit, so it is a
    # declaration for the checker rather than a vocabulary name — measured, it is
    # the one entry this reports without the exclusion.
    unknown = declared - (set(BLOCK_NAMES) | set(FUNCTION_NAMES)) - {"_Block"}
    assert not unknown, f"the stub declares names the vocabulary does not have: {sorted(unknown)}"


def test_a_block_s_class_carries_every_input_and_member() -> None:
    """`jam.IN`, `jam.Q`, `jam.ET` and `jam.PT` — the members a program reads —
    must exist with the types `FB_PARAM_TYPES` and `FB_MEMBERS` give them."""
    for name in BLOCK_NAMES:
        cls = block(name)
        declared = getattr(cls, "__annotations__", {})
        expected = set(stdlib.FB_PARAMS[name])
        assert expected <= set(declared), (name, expected - set(declared))


def test_a_block_s_class_refuses_to_be_constructed() -> None:
    """Every one of these exists for a reader, never for a running program. A
    block that could be instantiated would invite someone to run one and get a
    value that means nothing."""
    with pytest.raises(RuntimeError, match="never executed"):
        block("TON")(IN=True, PT=1)


def test_a_function_refuses_to_be_called() -> None:
    with pytest.raises(RuntimeError, match="never executed"):
        function("TO_INT")(True)


def test_the_bound_block_is_the_same_object_every_time() -> None:
    """Two `from p2plc import TON` sites must be the same class, or an editor
    would report a mismatch between two annotations that are the same."""
    assert block("TON") is block("TON")


def test_an_unknown_name_is_a_key_error_not_a_new_class() -> None:
    """Inventing a class for `TONN` would make a typo resolve and then fail in
    the compiler with a message about a different thing."""
    with pytest.raises(KeyError):
        block("TONN")
    with pytest.raises(KeyError):
        function("TO_BOOL")


def test_the_public_package_exports_the_vocabulary() -> None:
    """The gap, as one assertion: this is the line that used to raise."""
    import p2plc

    for name in (*BLOCK_NAMES, *FUNCTION_NAMES):
        assert hasattr(p2plc, name), f"from p2plc import {name} does not resolve"
    for name in ("BOOL", "TIME", "TIMER", "COUNTER", "INPUT", "OUTPUT", "routine", "plc_program"):
        assert hasattr(p2plc, name), name
```

- [ ] **Step 2: Run them and watch them fail**

```bash
uv run pytest tests/dsl/test_vocabulary.py -q
```

Expected: FAIL — `ModuleNotFoundError: No module named 'p2plc.dsl.vocabulary'`.

- [ ] **Step 3: Write `src/p2plc/dsl/vocabulary.py`**

```python
"""Python names for the vocabulary, so a reader can see what a program may use.

The frontend reads a program's ``from p2plc import TON`` line syntactically and
never imports it. That is a deliberate property of the compiler — see
``dsl/__init__.py`` — and it leaves one gap: an editor or ``mypy`` looking at a
program's source cannot resolve a name that only exists in a table.

So this module binds them. Every block name becomes a class carrying its
parameters and members as annotations, and every standard function becomes a
callable — the shapes the tables already describe, so there is one definition and
not two.

**None of it runs.** Every object here raises if it is called. A block instance
in a real program is a piece of controller state with a scan between writes,
which is not something a Python call can be; a value returned from here would be
a plausible number that means nothing, and a plausible wrong number is worse than
a refusal. ``vocabulary.pyi`` is the half an editor actually reads, and this
module exists so that the import resolves at all.
"""

from __future__ import annotations

from typing import Any

from .stdlib import FB_MEMBERS, FB_PARAM_TYPES, FB_PARAMS, STD_FUNCTIONS

_REFUSAL = (
    "{name} is vocabulary, not a runtime object: a PLC-Python program is translated, "
    "never executed, and this binding exists so that `from p2plc import {name}` "
    "resolves for an editor. It is never executed."
)


def _refuse(name: str) -> Any:
    def refuse(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError(_REFUSAL.format(name=name))

    refuse.__name__ = name
    return refuse


def _block_class(name: str) -> type:
    """One block as a class: its parameters and members as annotations.

    A class rather than a function because that is how a program uses it —
    ``on_delay: TON = TIMER(preset=...)`` is an annotation, so ``TON`` has to be
    something a type checker will accept in that position.
    """
    annotations = {
        parameter: FB_PARAM_TYPES.get(name, {}).get(parameter)
        for parameter in FB_PARAMS[name]
    }
    annotations.update(FB_MEMBERS.get(name, {}))
    namespace = {
        "__annotations__": annotations,
        "__doc__": f"The {name} block. Vocabulary; never executed.",
        "__call__": _refuse(name),
        "__init__": _refuse(name),
    }
    return type(name, (), namespace)


BLOCK_NAMES: tuple[str, ...] = tuple(FB_PARAMS)
FUNCTION_NAMES: tuple[str, ...] = tuple(STD_FUNCTIONS)

_BLOCKS: dict[str, type] = {name: _block_class(name) for name in BLOCK_NAMES}
_FUNCTIONS: dict[str, Any] = {
    name: _refuse(name) for name in FUNCTION_NAMES
}


def block(name: str) -> type:
    """The class bound to a block name. ``KeyError`` for a name not in the
    vocabulary: inventing one would let a typo resolve here and fail later with a
    message about a different thing."""
    return _BLOCKS[name]


def function(name: str) -> Any:
    """The callable bound to a standard function name."""
    return _FUNCTIONS[name]


# Bind each name as a real module attribute. Written as a loop rather than
# eighteen assignments so that the vocabulary's tables stay the single source of
# truth: a name added to FB_PARAMS appears here without an edit.
globals().update(_BLOCKS)
globals().update(_FUNCTIONS)

__all__ = [*BLOCK_NAMES, *FUNCTION_NAMES, "BLOCK_NAMES", "FUNCTION_NAMES", "block", "function"]
```

`globals().update(...)` is what `ruff` will object to and what `mypy` cannot follow — which is exactly why the stub exists and why `test_every_bound_name_is_a_real_attribute` checks the result rather than the mechanism. If `ruff`'s rule is not in this project's selected set, leave it; if it is, add a targeted `# noqa` naming the rule with a one-line reason, rather than switching the rule off for the file.

- [ ] **Step 4: Write `src/p2plc/dsl/vocabulary.pyi`**

Declarations only, so an editor checks a program's calls. Each block's annotation type comes from `FB_PARAM_TYPES` and `FB_MEMBERS` — `PT` and `ET` are `TIME`, `PV` and `CV` are `INT`, and everything else is `BOOL`:

```python
"""The vocabulary, for a type checker. See `vocabulary.py` for why.

These declarations are what an editor reads. They must agree with `FB_PARAMS`,
`FB_PARAM_TYPES` and `FB_MEMBERS` in `stdlib.py`, and `tests/dsl/test_vocabulary.py`
checks both directions: a name missing here is a name the user's editor refuses,
and a name here that the tables do not have is worse — an editor would approve a
program this compiler rejects.
"""

from collections.abc import Callable
from typing import Any

from .types import BOOL, TIME
from .types import INT as INT

# The names `dsl/__init__.py` and `tests/dsl/test_vocabulary.py` import from this
# module, and `__all__` itself: a `.pyi` shadows its `.py`, so what a type checker
# sees is only what is declared here.
__all__: list[str]
BLOCK_NAMES: tuple[str, ...]
FUNCTION_NAMES: tuple[str, ...]
block: Callable[[str], type]
function: Callable[[str], Any]

class _Block:
    def __init__(self, **kwargs: Any) -> None: ...
    def __call__(self, **kwargs: Any) -> None: ...

class TON(_Block):
    IN: BOOL
    PT: TIME
    Q: BOOL
    ET: TIME

class TOF(_Block):
    IN: BOOL
    PT: TIME
    Q: BOOL
    ET: TIME

class TP(_Block):
    IN: BOOL
    PT: TIME
    Q: BOOL
    ET: TIME

class CTU(_Block):
    CU: BOOL
    R: BOOL
    PV: INT
    Q: BOOL
    CV: INT

class CTD(_Block):
    CD: BOOL
    LD: BOOL
    PV: INT
    Q: BOOL
    CV: INT

class CTUD(_Block):
    CU: BOOL
    CD: BOOL
    R: BOOL
    LD: BOOL
    PV: INT
    QU: BOOL
    QD: BOOL
    CV: INT

class R_TRIG(_Block):
    CLK: BOOL
    Q: BOOL

class F_TRIG(_Block):
    CLK: BOOL
    Q: BOOL

class SR(_Block):
    S1: BOOL
    R: BOOL
    Q1: BOOL

class RS(_Block):
    S: BOOL
    R1: BOOL
    Q1: BOOL

def TO_INT(value: Any) -> INT: ...
def TO_DINT(value: Any) -> Any: ...
def TO_LINT(value: Any) -> Any: ...
def TO_SINT(value: Any) -> Any: ...
def TO_REAL(value: Any) -> Any: ...
def TO_LREAL(value: Any) -> Any: ...
def ABS(value: Any) -> Any: ...
def SQRT(value: Any) -> Any: ...
def MIN(*values: Any) -> Any: ...
def MAX(*values: Any) -> Any: ...
def LIMIT(low: Any, value: Any, high: Any) -> Any: ...
def SEL(selector: BOOL, when_false: Any, when_true: Any) -> Any: ...
```

`MIN` and `MAX` take `*values` because `STD_EXTENSIBLE` marks them extensible — the count in `STD_FUNCTIONS` is a floor, not an exact count. The `Any` returns are honest: `STD_FUNCTION_RESULTS` gives ABS, SQRT, MIN, MAX, SEL and LIMIT a result type that depends on their operands, which a stub cannot express without generics this vocabulary does not need. `TO_INT` is spelled out because it is the one conversion whose result is fixed and common enough to be worth the editor knowing.

The `from .types import INT as INT` line is redundant to `from .types import BOOL, TIME` — collapse them into one import; it is written separately here only because `INT` shadows nothing and reads better on its own line.

**Three things about this stub, all measured on the fence above.**

First, the five declarations the fence now carries — `__all__`, `BLOCK_NAMES`, `FUNCTION_NAMES`, `block` and `function`. They are not padding: a `.pyi` shadows its `.py`, so a type checker sees only what is declared here. Measured, without the four name declarations `tests/dsl/test_vocabulary.py:15`'s import is **4 `attr-defined` errors**, and without `__all__` Step 5's loop is **2 more** (`Module has no attribute "__all__"` at `dsl/__init__.py`, once for `for _name in _vocabulary.__all__` and once for the concatenation) — adding all five took a 29-error run to 23, and the two `__all__` errors were the last dsl-related ones.

Second, `_Block` is a helper base class rather than a vocabulary name, so the test that walks the stub's declarations excludes it by name — measured, it is the one entry that is otherwise "declared and not in the tables".

Third, the ignore **in `pyproject.toml`, not here**: this file cannot pass `uv run ruff check .` as it stands. Measured on the fence above, the project's `select` and the existing per-file-ignores give **14 errors — 12 × `N802` (`TO_INT`, `ABS`, `MIN`, `SEL`, …) and 2 × `N801` (`R_TRIG`, `F_TRIG`)** — and the existing glob (`"src/p2plc/dsl/*.py" = ["N802"]`) does not match a `.pyi`. Renaming is not available (these are the names a user writes) and 14 inline `# noqa`s are worse than one documented ignore, so add a **second entry directly after the DSL line at `pyproject.toml:49`**, above the `sim` one, in the same voice as its neighbours — and do **not** widen the existing glob to `*.py*`:

```toml
# The stub is the same vocabulary seen by a type checker, so the rule that does not
# apply to the module does not apply to its declarations either: N801/N802 would have
# it rename TON, CTU and R_TRIG, which are the names a user writes.
"src/p2plc/dsl/vocabulary.pyi" = ["N801", "N802"]
```

Measured: with that entry the fence reports `All checks passed!`; without it, the 14 errors above. This is why `pyproject.toml` is in this task's Files list.

- [ ] **Step 5: Wire the exports**

In `src/p2plc/dsl/__init__.py`, export the vocabulary alongside the tables — and export *every* name in it, not only the two tables' names: `p2plc/__init__.py` below copies `dsl.__all__`, so a name that is not in it is a name `from p2plc import TON` cannot resolve. `vocabulary.__all__` stays the single list:

```python
from . import vocabulary as _vocabulary

# The names themselves, bound here too, so that `dsl.__all__` is the whole list a
# reader can import from either module. The loop is what keeps the tables the one
# definition: a name added to `FB_PARAMS` appears in both without a second edit.
for _name in _vocabulary.__all__:
    globals()[_name] = getattr(_vocabulary, _name)
__all__ = [*__all__, *_vocabulary.__all__]
```

Measured, because the difference is the whole of this step: exporting only `BLOCK_NAMES`/`FUNCTION_NAMES` leaves `dsl.__all__` at 42 names and `from p2plc import TON` an `ImportError` for every one of the 22 vocabulary names — which is what `test_the_public_package_exports_the_vocabulary` exists to catch. With the loop above, `dsl.__all__` is 64 names and all 22 resolve.

Then **correct the module docstring**, which currently says the opposite:

> the block and function names are table entries here rather than Python names, so `from p2plc.dsl import TON` is an `ImportError` too, and they exist only inside a program's source, where the frontend reads them syntactically.

Replace that clause with the truth: the names are bound in `vocabulary.py` so that a reader — an editor, `mypy` — can resolve them, and none of them executes; the *tables* remain the single definition, and the frontend still reads a program's import line syntactically rather than importing it.

In `src/p2plc/__init__.py`, re-export the whole vocabulary so a user's own line works:

```python
"""Python2PLC — translate Python to IEC 61131-3 and controller project formats.

A program written in this project's dialect begins ``from p2plc import ...``. That
line is parsed by the frontend and never executed by Python, so that a PLC-Python
file is a *description* of a program rather than a Python program with controller
side effects. Re-exporting the vocabulary here is what lets an editor and ``mypy``
read the same line the compiler does.
"""

from . import dsl as _dsl

__version__ = "0.1.0"

# The whole vocabulary: the types, the constructors, the decorators, the block
# names and the standard functions. `dsl.__all__` is the list, so a name added
# there is reachable from here without a second edit.
for _name in _dsl.__all__:
    globals()[_name] = getattr(_dsl, _name)

__all__ = ["__version__", *_dsl.__all__]
```

`import p2plc` must not import `p2plc.targets` or any pack — a pack is registered when `p2plc.targets` is imported (Task 11 Step 4), so having `import p2plc` decide which controller vendors exist would make `available_targets()` depend on import order. Confirm with the task's run that `available_targets()` is still exactly `("l5x",)` after `import p2plc`.

- [ ] **Step 6: Run the tests, then the whole suite**

```bash
uv run pytest tests/dsl -q && uv run pytest -q && uv run ruff check . && uv run mypy
```

- [ ] **Step 7: Commit**

```bash
git add -A
git commit -m "feat(dsl): bind the vocabulary's names, and declare them for a reader"
```

---

### Task 15: The corpus — the `.L5X` goldens and the structural tests over every case

The corpus is where a whole program's output is compared against a file a person read and approved, and it is the only place a bug that no single unit test would notice gets caught: a routine that renumbers its lines, a tag that loses its description, a task that fails to schedule the third program.

Spec §16: the acceptance is manual plus structural tests plus the simulator. This task is the structural half of it.

**Files:**
- Modify: `tests/golden/harness.py`
- Modify: `tests/golden/approve.py`
- Create: `tests/golden/test_structure.py`
- Create: `tests/property/test_writer_properties.py`
- Modify: `tests/golden/test_corpus.py`
- Modify: `.gitattributes`
- Create: `tests/golden/<case>/expected/<Controller>.L5X` for every case (by running `approve.py`)

**Interfaces:**
- Consumes: everything above. `harness.py` gains `compiled_case(case) -> Compiled` and `l5x_of(case) -> Artifact | None` (`None` when the pack refuses the case, which several cases may be); `approve(case)` grows to cover both artifact kinds via `artifacts_of_every_kind(case)`; `test_corpus.py`'s golden comparison gains a sibling for the controller document.
- Produces: no new library interface — this task's output is the corpus.

- [ ] **Step 1: Extend the harness**

In `tests/golden/harness.py`:

```python
def compiled_case(case: Case) -> Compiled:
    """A case, compiled with its diagnostics.

    `compile_case` throws the diagnostics away, which is right for the eleven
    tests that only need a project. The structural tests need the other half, so
    this is the one place a case's diagnostics are reachable.
    """
    source = program_of(case)
    result = compile_file(source)
    assert isinstance(result, Ok), result.diagnostics.items
    return result.value


def l5x_of(case: Case) -> Artifact | None:
    """The case's controller document, or `None` when the pack refuses it.

    `None` rather than an assertion, because several of the seven cases may have
    no document at all: the pack refuses an edge block unconditionally (§10 names
    R_TRIG and F_TRIG), and whether a timer, a counter and a conversion function
    can be spelled is Task 1's measurement. Returning `None` makes every caller
    state what it does about that, which is the point — `approve` writes no golden
    for a case with no document, and the corpus test checks that no stale one was
    left behind.

    No processor: the goldens are compared byte for byte and a processor type is
    a fact about a machine, not about the program. A case that wants one asks for
    it in its own test.
    """
    built = build_target(compiled_case(case), "l5x")
    if isinstance(built, Err):
        return None
    return built.value.artifact


def artifacts_of_every_kind(case: Case) -> tuple[Artifact, ...]:
    """Every file this project writes for a case, in a stable order.

    `golden_for` derives its path from the artifact's own name, so a `.L5X` needs
    no new path logic — which is the reason this is a tuple of artifacts rather
    than a second pair of functions.

    A refused document contributes nothing, so `approve` writes no golden for it
    and `test_corpus.py` has nothing to compare. That is the right outcome for a
    case the pack cannot build; where it would be *wrong* is if the refusal were
    new, and `test_structure.py`'s pinned table is what fails then.
    """
    document = l5x_of(case)
    return (*artifacts_of(case), document) if document is not None else artifacts_of(case)
```

and change `approve` to iterate `artifacts_of_every_kind(case)` in place of `artifacts_of(case)`. Everything else in `approve` — the path derivation, `write_artifact`, the returned paths — is already artifact-shaped and needs no change.

`build_target` is imported from `p2plc.build`; add `Compiled` to the `p2plc.frontend.compiler` import and `Ok`/`Err` are already imported.

- [ ] **Step 2: Approve the new goldens**

```bash
uv run python tests/golden/approve.py
```

**Read every diff before committing it.** This is the step where a wrong baseline becomes a passing test, and the script cannot tell an intentional change from a regression — its own docstring says so. For each new `.L5X`, check three things by eye: the `<Controller Name=…>` is the case's controller, `MainRoutineName` names a `<Routine>` that is present, and each `<Routine>`'s `<Description>` is the text the case's source gave it.

- [ ] **Step 3: Write the structural tests**

`tests/golden/test_structure.py`:

```python
"""Claims that hold for every case at once, in the controller document.

A golden comparison answers "did this change". These answer "is this right" —
and they answer it for a case somebody adds next cycle, without that person
having to remember to write them. Every one of them walks the whole corpus.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections.abc import Mapping

import pytest
from cases import CASES, Case
from harness import compiled_case

from p2plc.build import build_target
from p2plc.diagnostics import Err, Ok
from p2plc.targets.l5x.capabilities import CAPABILITIES, IDENTIFIER_LIMIT, REFUSALS, identifier


@pytest.fixture(params=CASES, ids=lambda case: case.name)
def case(request: pytest.FixtureRequest) -> Case:
    return request.param


def document_or_skip(case: Case) -> str:
    """A case's controller document as text, or a skip if the pack refuses it.

    Two thirds of this file is structural claims about a document, and four of
    the seven cases may have no document at all. Skipping is the honest answer
    rather than an empty pass: the refusal is `PINNED`'s subject, and a claim
    about a document that does not exist is not a claim that can hold.

    The direction matters. A case that *stops* being refused starts running every
    test below, so a pack that quietly widens its abilities cannot also quietly
    skip the checks on them; and a case that starts being refused fails the
    pinned test, so a pack that narrows cannot do it silently either.
    """
    built = build_target(compiled_case(case), "l5x")
    if isinstance(built, Err):
        codes = ", ".join(sorted({d.code for d in built.diagnostics.errors}))
        pytest.skip(f"{case.name} is refused by the pack ({codes}); see PINNED")
    return built.value.artifact.text


@pytest.fixture
def document(case: Case) -> ET.Element:
    """The case's controller document, parsed.

    Parsed rather than string-matched, so a test here states a structural claim
    and not a spelling one — the spelling is the golden's job.
    """
    return ET.fromstring(document_or_skip(case))


# ── What each case's build refuses ───────────────────────────────────────────
#
# One row per case, listing the *error* codes that case's `l5x` build produces.
# Warnings are not here: `W-CAP-013` fires for every case with an I/O tag and is
# a fact about the corpus, not about a case.
#
# The point of pinning per case rather than asserting "some cases refuse" is that
# a case which starts refusing, or stops refusing, changes this table — and the
# change is a line in a diff that a reviewer reads. A refusal silently approved
# into a golden is the failure this table exists to make visible.
#
# The three cells marked "Task 1" are filled from the research, which Task 15
# runs after. The rule for filling one is not "whatever the build said": it is
# that every `E-CAP-003` here must name a construct the pack lists in `REFUSALS`
# or in `unspellable_literals`, which the second test below checks. A code with
# no entry behind it is the pack being unable to do something it claims it can,
# and that is a bug to fix rather than a baseline to approve.
PINNED: Mapping[str, frozenset[str]] = {
    # BOOL logic, arithmetic and control flow: the dialect spells all of it
    # directly, so a refusal here is a regression.
    "conveyor": frozenset(),
    "control_flow": frozenset(),
    "fault_divide": frozenset(),
    # R_TRIG and F_TRIG are refused by name in §10's table unconditionally: our
    # IR invokes them with a `CLK` operand and the manuals do not settle what
    # neutral text an edge block has. Derived from the spec, not measured.
    "edges": frozenset({"E-CAP-003"}),
    # Task 1's measurement. `timers` needs TON, `counters` needs CTU/CTD, and
    # `functions` needs the conversion functions — so each of these three is
    # exactly the enable question (Task 1 Step 3c) and the conversion-name row
    # (Step 3d). If both came back settled, all three are `frozenset()`; if the
    # enable question came back open, all three are `frozenset({"E-CAP-003"})`
    # and `CAPABILITIES.blocks` holds no timer at all.
    "timers": frozenset({"E-CAP-003"}),
    "counters": frozenset({"E-CAP-003"}),
    "functions": frozenset({"E-CAP-003"}),
}

# The codes `negotiate` may produce at all. §10's table, named here so a task
# that invents a code fails rather than pinning it.
DEFINED_CODES = frozenset({"E-CAP-001", "E-CAP-002", "E-CAP-003", "E-CAP-004"})


def test_every_case_refuses_exactly_what_it_is_pinned_to(case: Case) -> None:
    built = build_target(compiled_case(case), "l5x")
    if isinstance(built, Ok):
        produced = frozenset(d.code for d in built.value.diagnostics.errors)
    else:
        produced = frozenset(d.code for d in built.diagnostics.errors)
    assert produced == PINNED[case.name], (
        f"{case.name} produced {sorted(produced)}; if that is the change Task 1 "
        f"measured, update PINNED — and if it is not, this is a regression the "
        f"goldens would otherwise absorb"
    )


def test_every_refusal_names_a_construct_the_pack_itself_refuses(case: Case) -> None:
    """The check that makes the table above a *verified* record rather than a
    transcription of whatever the build happened to do.

    `E-CAP-003` says the target cannot express something. That is only true if
    the pack's own tables say so: the construct has to appear in `REFUSALS`, or
    the literal kind in `unspellable_literals`. A refusal whose message names
    neither is the pack failing at something `CAPABILITIES` claims it can do,
    which no pinned table should ever be allowed to bless.
    """
    built = build_target(compiled_case(case), "l5x")
    if isinstance(built, Ok):
        diagnostics = built.value.diagnostics.errors
    else:
        diagnostics = built.diagnostics.errors
    owed = {name.upper() for name in REFUSALS}
    owed |= {kind.name.upper() for kind in CAPABILITIES.unspellable_literals}
    for diagnostic in diagnostics:
        assert diagnostic.code in DEFINED_CODES, diagnostic.code
        if diagnostic.code != "E-CAP-003":
            continue
        assert any(name in diagnostic.message.upper() for name in owed), (
            f"{case.name}: {diagnostic.message!r} names no entry in the pack's "
            f"refusal tables, so the pack is refusing something it claims it can "
            f"do. Either the capability table is wrong or the check is."
        )


def test_a_case_that_is_not_pinned_cannot_be_built(case: Case) -> None:
    """The table is keyed by case name, so a case added without a row would
    raise `KeyError` in the two tests above — this one turns that into a message
    saying what to do about it."""
    assert case.name in PINNED, (
        f"{case.name} has no PINNED row: add one, with the codes its `l5x` build "
        f"produces, and check each against §10's table"
    )


def test_every_program_names_a_routine_it_contains(case: Case, document: ET.Element) -> None:
    """`MainRoutineName` pointing at a routine the program does not have is a
    program whose task runs nothing, and the file imports without complaint.
    The manual's reason for the attribute is exactly this."""
    for program in document.findall("./Controller/Programs/Program"):
        name = program.get("MainRoutineName")
        assert name is not None, program.get("Name")
        routines = {routine.get("Name") for routine in program.findall("./Routines/Routine")}
        assert name in routines, (program.get("Name"), name, routines)


def test_every_scheduled_program_exists(case: Case, document: ET.Element) -> None:
    """The other half: a task scheduling a program that is not there would leave
    the program unscheduled in fact and scheduled on paper."""
    declared = {
        program.get("Name") for program in document.findall("./Controller/Programs/Program")
    }
    scheduled = {
        program.get("Name")
        for program in document.findall(
            "./Controller/Tasks/Task/ScheduledPrograms/ScheduledProgram"
        )
    }
    assert scheduled
    assert scheduled <= declared, scheduled - declared


def test_every_declared_program_is_scheduled(case: Case, document: ET.Element) -> None:
    """And the third direction, which is the one that silently loses work: a
    program present and unreferenced is a program that never runs."""
    declared = {
        program.get("Name") for program in document.findall("./Controller/Programs/Program")
    }
    scheduled = {
        program.get("Name")
        for program in document.findall(
            "./Controller/Tasks/Task/ScheduledPrograms/ScheduledProgram"
        )
    }
    assert declared == scheduled, declared - scheduled


def test_every_emitted_name_is_a_legal_logix_identifier(case: Case, document: ET.Element) -> None:
    """`identifier` is idempotent, so anything this program wrote is already what
    `identifier` would make of it. A name that is not is a name that reached the
    document by some path other than the pack's one policy — which is the whole
    reason §10 says one policy read from two places."""
    checked = 0
    for element in document.iter():
        name = element.get("Name")
        if name is None:
            continue
        checked += 1
        assert identifier(name) == name, (element.tag, name)
        assert len(name) <= IDENTIFIER_LIMIT, (element.tag, name)
    assert checked, "the document declared no names at all"


def test_the_line_numbers_are_contiguous_from_zero(case: Case, document: ET.Element) -> None:
    """§6's assumption, stated as an assertion over the whole corpus: whichever
    way the product reads them, a gap or a repeated number is a claim about which
    line is which that neither reading can rescue."""
    for routine in document.iter("Routine"):
        numbers = [int(line.get("Number", "-1")) for line in routine.findall("./STContent/Line")]
        assert numbers == list(range(len(numbers))), routine.get("Name")


def test_no_routine_has_an_empty_line_number_list(case: Case, document: ET.Element) -> None:
    """A `<Routine>` with no `<Line>` imports as a routine that does nothing —
    which, for a case whose routine does something, is the failure this corpus
    exists to prevent."""
    for routine in document.iter("Routine"):
        assert routine.findall("./STContent/Line"), routine.get("Name")


def test_the_document_parses_for_every_case(case: Case) -> None:
    """Redundant with the `document` fixture on purpose: this one fails with the
    case named and nothing else in the way, so a parse failure is read as a parse
    failure rather than as a broken assertion in a structural test."""
    ET.fromstring(document_or_skip(case))


def test_the_same_case_renders_the_same_bytes_twice(case: Case) -> None:
    """Determinism, per case. The goldens depend on it and a diff review of a
    golden that changed for no reason depends on it more.

    Two separate builds rather than two calls to the fixture: a fixture is
    evaluated once per test, so comparing it to itself would assert nothing.
    """
    first = build_target(compiled_case(case), "l5x")
    if isinstance(first, Err):
        pytest.skip(f"{case.name} is refused by the pack; see PINNED")
    second = build_target(compiled_case(case), "l5x")
    assert isinstance(second, Ok)
    assert first.value.artifact.text == second.value.artifact.text
```

The `case` fixture shadows the `case` module-level import from `cases` in the same file — rename the fixture to `corpus_case` if `ruff` or the reader objects, and update the two fixtures that take it.

- [ ] **Step 4: Add the corpus-wide property test**

`tests/property/test_writer_properties.py`:

```python
"""The writer over generated programs, not hand-written ones.

The corpus is nine programs a person wrote to be read. This is the writer over
programs nobody wrote to be read — random shapes, random names, random types —
and it asks one question: is the document always well-formed? A writer that was
correct for the corpus and produced malformed XML for a shape the corpus happens
to lack is a bug that would reach a user as "this file will not import".
"""

from __future__ import annotations

import string
import xml.etree.ElementTree as ET

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from p2plc.build import build_target
from p2plc.diagnostics import Ok
from p2plc.frontend.compiler import compile_source
from p2plc.ir.program import Language
from p2plc.targets.base import ControllerFacts

NAME = st.text(alphabet=string.ascii_letters + string.digits + "_", min_size=1, max_size=60).filter(
    lambda text: not text[0].isdigit()
)
DOC = st.text(max_size=200)
CHANNEL = st.integers(min_value=0, max_value=15)


@settings(suppress_health_check=[HealthCheck.too_slow], max_examples=100, deadline=None)
@given(
    controller=NAME,
    program=NAME,
    routine=NAME,
    tag=NAME,
    doc=DOC,
    channel=CHANNEL,
    processor=st.none() | NAME,
)
def test_the_document_always_parses(
    controller: str,
    program: str,
    routine: str,
    tag: str,
    doc: str,
    channel: int,
    processor: str | None,
) -> None:
    """Every generated program either refuses with a diagnostic or produces XML
    that `ElementTree` accepts. There is no third outcome, and "the writer raised"
    is not one of them: a writer bug is a bug in this project, and a user's
    program must never reach it."""
    source = (
        "from p2plc import BOOL, INPUT, OUTPUT, plc_program, routine, ST\n\n\n"
        f"@plc_program(name={program!r}, doc={doc!r})\n"
        f"class {program}:\n"
        f"    {tag}: BOOL = INPUT(di={channel}, doc={doc!r})\n"
        "    motor: BOOL = OUTPUT(do=0)\n\n"
        "    @routine(language=ST)\n"
        "    def run(self) -> None:\n"
        "        self.motor = self." + tag + "\n"
    )
    compiled = compile_source(source, project_name=controller)
    if not isinstance(compiled, Ok):
        return
    built = build_target(compiled.value, "l5x", facts=ControllerFacts(processor=processor))
    if not isinstance(built, Ok):
        return
    assert built.value.artifact.language is Language.ST
    ET.fromstring(built.value.artifact.text)
```

Generate the tag name so it is a legal Python identifier — `NAME` already excludes a leading digit and the alphabet excludes everything else, so the `.filter` is belt and braces and can go if hypothesis reports it filtering nothing.

`hypothesis` is already a dependency — confirm, and if it is not, this test is a new dependency and the answer is to keep the test and add it, because the property this covers is the one a hand-written corpus provably cannot.

- [ ] **Step 5: Widen the corpus checks**

In `tests/golden/test_corpus.py`, add a sibling to the golden comparison:

```python
@pytest.mark.parametrize("case", CASES, ids=IDS)
def test_the_controller_document_matches_its_golden(case: Case) -> None:
    """The `.L5X` half of the comparison above, for the cases that have one.

    A refused case has no document, so it has nothing to compare — and this test
    asserts it also has no *golden*, which turns a `.L5X` left behind from before
    the refusal into a failure rather than a file nobody reads. The other
    direction, a case that newly refuses, is `test_structure.py`'s pinned table.
    """
    artifact = l5x_of(case)
    if artifact is None:
        stale = sorted((GOLDEN / case.name / "expected").glob("*.L5X"))
        assert not stale, (
            f"{case.name} is refused but still has {[relative(path) for path in stale]}: "
            f"delete it — a golden for a document nothing produces is compared by nothing"
        )
        return
    golden = golden_for(case, artifact)
    assert golden.exists(), f"no golden at {relative(golden)}; run tests/golden/approve.py"
    assert read_golden(golden) == artifact.text, difference(golden, artifact.text, artifact)
```

and add `l5x_of` and `read_golden` to that file's `from harness import (...)` list — those two
are the only names the test above needs and the file does not already import. `GOLDEN` is
already there (`tests/golden/test_corpus.py:14`), as are `relative`, `golden_for` and
`difference`; do not add them again. `read_golden` has existed in `harness.py` all along
(`tests/golden/harness.py:63`) and is the one helper the existing corpus tests never needed;
`l5x_of` is the one Step 1 adds. Following the list literally is not enough: a name the test
body uses and the import list omits is a `NameError` at run time, not at import.

and widen `test_every_expected_file_belongs_to_a_case` so a `.L5X` is expected rather than reported as an orphan — read the existing test's extension check and add the second suffix to it rather than writing a second test.

- [ ] **Step 6: Normalise the new goldens' line endings**

`.gitattributes` already normalises `*.L5X`; the goldens are compared byte for byte and need the checkout to be LF on every platform, which the existing golden rule gives `.st` files and not yet `.L5X`:

```gitattributes
tests/golden/**/*.st   text eol=lf
tests/golden/**/*.L5X  text eol=lf
```

- [ ] **Step 7: Run the whole suite**

```bash
uv run pytest -q && uv run ruff check . && uv run mypy
```

- [ ] **Step 8: Commit**

```bash
git add -A
git commit -m "test(golden): the controller document, its goldens, and the corpus-wide structure"
```

---

## Closing

Two things this plan does not do, written down so that nobody reads their absence as an oversight:

**The reader.** Cycle 2 is the write direction only. `docs/l5x-format-notes.md`'s four open items — whether a minimal file imports, which revision values a given Logix Designer accepts, whether `<Line>` numbers must be contiguous, and how the product reads what this writes — are all questions only an import can answer, and none of them is answerable from this repository. They are carried in the notes, not closed here. When the `.L5X` reader arrives in a later cycle it parses files a user supplies, so it must open with `defusedxml.ElementTree`; Task 10 records why the writer's own self-check is not that case.

**Studio 5000 validation.** Cycle 2's acceptance is manual plus structural tests plus the simulator. Nobody on this project has a Studio 5000 licence, and acquiring one is a business decision rather than a task. The goldens are compared against the manual's structure and against a real exported file's spelling; they are not compared against a product's acceptance. A `.L5X` this plan produces that a controller rejects would be a finding worth a task of its own, and the notes are where that finding belongs.
