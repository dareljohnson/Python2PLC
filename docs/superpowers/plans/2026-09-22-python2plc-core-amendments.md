# Cycle 1 — amendments to `2026-09-22-python2plc-core.md`

Companion errata, written after cycle 1 was executed and every gate re-verified against the landed
tree. The plan itself is unchanged: it is a single commit (`3ca5347`) and its predictions are the
evidence that cycle 1 was executed against, so rewriting them after the fact would destroy the only
record of what was predicted versus what was measured.

Everything below was **measured** — a command's real output, a file's real bytes, a gate's real count.
Nothing here is a design change. The cycle's design decisions (a restricted PLC-Python DSL; a
vendor-neutral IR with L5X/CCW/MicroLogix backends; a runnable soft-PLC simulator doubling as the test
oracle; an IEC core plus vendor packs; core-first with the format study in parallel) stand exactly as
the plan states them, and the plan's *rules* held throughout: no DSL source is executed anywhere, no
legal input produces a traceback, every artifact write is temp-file-plus-rename, and no test writes
outside `tmp_path`. It is the plan's **code blocks, counts and prose** that needed correction, and that
is what this file records.

The per-defect working record — every task brief, pre-flight measurement, ruling and closure note,
about 3200 lines — lives in `.superpowers/sdd/2026-09-22-python2plc-core/`, which is **untracked on
purpose** (`.superpowers/sdd/.gitignore` is `*`): it is process scaffolding, not a project artifact.
Every correction that needs more than one line is therefore stated here in full rather than pointed at.

---

## 1. Stale counts

The plan states `Expected: PASS (N tests)` for most steps, and several are wrong. The counts below were
taken by walking every fenced `python` block in the plan and counting the tests it actually defines,
then measuring the collected count in the tree — a def count and a collected count differ wherever a
test is parametrised.

| Plan step | Claims | Measured | Correction |
|---|---|---|---|
| Task 12 Step 6 | 20 tests | **24** | the block defines 24 |
| Task 17 | 15 | **14** | stale |
| Task 18 | 12 | **11** | stale |
| Task 19 | *(no claim at all)* | 38 defs + 2 parametrised | nothing to contradict; measure |
| Task 20 | 37 | **40** | stale |
| Task 21 Step 10 | 50 tests | **43** | 6 parametrised defs × 7 cases + 1 = 43; the plan appears to count 7 parametrised defs |
| Task 22 | 13 + 5 + 5 | **23 collected, exactly** | the only block-heavy task with no count defect |
| Task 23 Step 4 | 5 tests | **6 collected** | 5 defs; one is parametrised over README and reference |
| Task 23 Step 8 | "four commands listed" | **three** (`build`, `inspect`, `sim`) | the count contradicted its own list |

The general shape: **the plan counts `def`s, pytest counts collected tests**, and any parametrised test
makes the two differ. When a count in the plan disagrees with the run, the run is right — but never
adjust a test to reach a predicted count. Report the measured count and the delta.

## 2. Blocks that do not survive the project's own gates

The plan's code blocks are quoted into the tree verbatim, and a substantial number of them are not
clean under the project's own `ruff` and strict `mypy` configuration. **Every instance below was found
on arrival and corrected before the task landed** — the landed tree is `ruff`-clean and `mypy`-clean at
63 source files, and the one deliberate exception is named at the end of this section. The point is not
that the tree is dirty; it is that **the plan tells you its blocks are clean when they are not**, so
every block must be gated on arrival rather than trusted. The measured instances:

- **Unused imports** (`F401`): `field` in Task 4's implementation block; `IEC_TIME` in `nodes.py`;
  `IEC_INT` in `typecheck.py`; `IEC_LREAL` in the stdlib (a live `NameError`, not merely a lint
  finding); `Unary`/`UnaryOp` in a Task 5 test; `TYPE_CHECKING` used but never imported.
- **Import order** (`I001`, `E402`): a misplaced name in a Task 5 import list; inline imports in a Task 5
  step that `E402` rejects; reversed relative imports in Task 7's implementation.
- **Unused suppressions**: Task 7's `# type: ignore[arg-type]` and Task 5's `# type: ignore[override]`,
  both rejected by `warn_unused_ignores`. A suppression is a claim, and the project checks it.
- **Narrowing**: `loop.step.value` needs an `assert isinstance(...)` because `For.step` is `Expr`.
- **Line length**: two block lines exceed the 100-character limit — `plan:11406` at 101 and
  `plan:13342` at 105. Both are verbatim-copy hazards, not style opinions.
- **Test blocks as well as implementation blocks**: Task 19's test block is unsatisfiable in five
  independent ways; Task 22's needed four ruff fixes and five mypy fixes; Task 23's needed one of each.
- **A dead constant that stays**: `_PLACEHOLDER_CONSTANTS` is dead code in a shipped module. It is
  recorded, not deleted — the plan put it there deliberately and the final review owns that call.

Two structural notes for anyone re-running a block:

- **A plan's test block can be unsatisfiable against its own fixture** — a case where the block and the
  fixture disagree pairwise, which no amount of reading either one alone reveals.
- **A fix measured on one block is not transferable to another.** A line-length repair that worked in
  Task 12's block produced a different error in Task 14's. Re-measure per block.

## 3. Mutations and instruments that could not fail

The plan's proof-of-bite steps mutate code and assert the tests catch it. Several of those mutations
cannot fail, for four distinct reasons — all four are worth knowing because each one produced a
*passing* run that looked like evidence:

1. **The replacement contains its own search string.** `'LIMIT' in 'LIMITER'`, so renaming `` `LIMIT` ``
   to `` `LIMITER` `` leaves the token present and a substring-containment check passes.
2. **The target is invisible to the instrument.** A line-anchored regex (`^(?:uv run )?p2plc …`) cannot
   see a markdown table row, and the README's canonical command listing *is* a table. Measured
   `1 passed, 5 deselected` where the plan predicted a failure; a control mutation on a line-start
   command did fail, proving the instrument worked and the *target* was invisible.
3. **The mutation kills a property other than the one predicted.** Mutating division's quotient left
   both named properties alive, because `MOD` is defined in terms of the quotient helper — so the
   agreement between them holds by construction. The plan's own design note already said so, which is
   exactly why the contradiction went unnoticed. A fourth mutation was added, and it kills the two
   properties the plan thought the first one would.
4. **The target string has drifted, so the replace is a silent no-op** — reported as "this property is
   not load-bearing". Every mutation's search string must be confirmed to occur exactly once, and the
   file confirmed changed, before the run.

Related instrument failures, each measured:

- **`grep -c` exits 1 when the count is zero**, so a correct "no files matched" check reports itself as
  a failure. Do not chain it with `&&`.
- **An instrument is not verified until its own bytes are read back.** A regex written through a shell
  heredoc into a non-raw string turned `\b` into a literal backspace; the file contained `(?!import^H)`
  and the control failed. The repair was written escape-free. A regex that *looks* right in the diff is
  not evidence that it is right on disk.
- **`diff` is not the proof a mutation applied.** The working tree is **mixed-EOL** (measured:
  `src/p2plc/sim/values.py` and `trace.py` are LF with 0 CR bytes; `pyproject.toml` is CRLF), and a
  `read_text`/`write_text` one-liner rewrites *every* line ending when its input is LF — one-token
  changes measured as 166- and 270-line diffs. Prove the mutation with a **content count** and let the
  test failure be the evidence that it mattered.
- **`git status` is a stat-cache view, not a content view.** `git checkout -- <file>` rewrites LF to CRLF
  under `core.autocrlf=true`, and a byte-identical file can still show as modified until
  `git update-index --refresh` clears the cache.

## 4. Wrong expectations, in both directions

The plan's rule is that a failing case means the layer is wrong and must be fixed in the layer, and that
weakening an expectation turns a test corpus into decoration. That rule is sound but not universal, and
cycle 1 found both counterexamples:

- **The corpus case was the stale side.** `SEL(G, IN0, IN1)` returns `IN0` when `G` is FALSE; IEC, the
  landed simulator, and that simulator's own landed test all agreed against the case's value. The case
  was wrong. **Correcting a wrong expectation is not the weakening the plan forbids** — weakening is
  making an expectation vaguer or removing it to get green. Every expectation edit must name which side
  is stale and why, and if it cannot, stop and report instead of editing.
- **The plan's block was the stale side, against the DSL.** A corpus program read `.Q` from `SR`/`RS`
  bistables, whose IEC output is **`Q1`** (`R_TRIG`/`F_TRIG` outputs *are* `Q`, which is where the
  confusion comes from). The DSL was right and the block was wrong.
- **A downstream block encoded an upstream contract a ruling changed.** A later task's block pinned
  `Trace.last` as returning `Frame | None` after an earlier task's ruling had made it total (raising
  `IndexError`, matching `at`). Both the ruling's tests and the newer block pass in isolation; only
  pre-flighting them against each other surfaces it. **Corollary: a ruling that changes an upstream
  contract obliges whoever made it to re-base every later block that pins that contract.**
- **A wrong expected *count*** is a class of its own: the plan's 79-line `Expected:` audit caught the
  obvious ones and still missed count defects inside steps (see §1).

## 5. Stale references and self-contradictions

- **Broken commands.** A step's `git add src/p2plc/frontend tests/frontend` names a path that does not
  exist; several restore commands mutate a file that is not yet tracked at that step, so
  `git checkout -- <file>` fails with a pathspec error. Restore with the idempotent generator instead
  (measured byte-identical over consecutive runs), which does not depend on git state at all.
- **A deletion instruction that names code that does not exist.** Nothing happens, and nothing says so.
- **Predictions that contradict their own step.** The README step says "the command lines above carry no
  shell prompt, because the test reads command names from the start of a line. Keep it that way" — and
  then mutates exactly the line-anchored rule's blind spot. A design note states the invariant that
  makes a later mutation ineffective. **The plan contradicts itself in at least three places, and in each
  one the contradiction is the reason the defect survived review.**
- **A predicted exception with the wrong shape**, and a predicted `ModuleNotFoundError` that is not the
  error the command actually produces.
- **Bootstrap ordering.** The project's `pyproject.toml` declares `readme = "README.md"` in Task 1,
  while `README.md` is Task 23's artifact — a 22-task gap in which the declared readme does not exist.
- **Cosmetic drift**: a consumed API list that omits a method its own code defines; a tech-stack header
  naming a tool the dev group does not install; a Produces list that disagrees with its block; a step
  whose prose says "the other four" `VAR` blocks where the block has six others (five in `VAR`,
  `part_count` alone in `VAR RETAIN`). The `syrupy` case is worth naming precisely: the plan **documented
  the removal** in its retroactive-additions table (goldens are reviewable next to the program they come
  from, where a snapshot archive would hide the language's output contract behind `--snapshot-update`),
  so the header line is a stale leftover rather than an unresolved question — the plan is internally
  consistent about the decision and inconsistent about the header.
- **A declared deferral whose description is inaccurate, and a shipped docstring that claims a capability
  it does not have.** The plan's scope notes declare that `p2plc.dsl` does not export the block and
  function names, and record the reason no test can see it. Measured: `src/p2plc/__init__.py` re-exports
  nothing at all (`__all__ = ["__version__"]`) and `TON`/`ABS` appear nowhere in `dsl/__init__.py`, so
  `from p2plc import BOOL` raises `ImportError` — as does every `from p2plc import TON` in the corpus
  programs and in the README's quick start. `dsl/__init__.py`'s module docstring nevertheless promises
  that the names exist "so an editor, `mypy` or a plain `python my_program.py` can resolve it", and all
  three consumers fail on that line. The README is honest — it never claims a program file runs as
  Python — so the exposure is one docstring sentence. **Deferring a capability is legitimate; advertising
  it is not.**
- **A deferral larger than its own note says.** The scope note on warnings says the frontend "drops
  warnings" raised during a compile that succeeds. Measured, nothing in `src` constructs a `W-` code at
  all, so the deferral is total rather than a lost-on-success path. Same reading, sharper wording.
- **A dependency rationale that is factually wrong on this project's pin.** The plan says Typer's own
  requirement does not guarantee `click`, but typer 0.27.2 does not require click at all — measured:
  `importlib.metadata.requires('typer')` returns only `shellingham`, `rich`, `annotated-doc` and
  `colorama`, and `click` appears nowhere in the lockfile. The plan's *conclusion* (declare `click` in
  the dev group) is still right and is more clearly necessary than the plan thought: nothing else brings
  click in, and `click.testing.CliRunner` is an import-time failure without it.

## 6. Process lessons that generalise

Beyond defects, cycle 1 produced a set of rules about how to run a plan like this. They are the most
transferable output of the cycle, so they are recorded as rules:

1. **A brief's own arithmetic inherits the plan's defect class.** A brief predicted a failure count by
   copying the plan's counting habit, and was wrong the same way.
2. **A falsified claim survives in every document that copied it.** Once a wrong claim is written down
   and quoted forward, correcting it in one place leaves it in the others. Check the copies.
3. **An untested rule is a rule whose breadth has never been checked.** A banned-name set was carried
   for many tasks and had never been exercised; its coverage was an assumption, not a measurement.
4. **A fixture can be the defect.** A test that looked like it pinned latching behaviour was pinning the
   fixture's own error.
5. **The most dangerous defect shape is a stale assertion that looks like a bug in the code.** It points
   the reader at the layer that is correct, and the "fix" that follows is a regression.
6. **The correct repair can belong in a different layer than the defect.** A block's failure was
   repaired in a shipped module, because the module owned the contract the block was exercising.
7. **A wrong-typed default is worse than a traceback.** A helper returned `False` for types whose zero
   is `""` or a duration (TIME and STRING are not `NumType`), reachable from legal input and untested by
   any test. A boolean silently standing in for a string or a duration propagates; a `TypeError` would
   have been caught immediately. **Fixed in the hardening commit `30239f0c`:** each type now gets a zero
   of its own (measured: `TIME 0`, `STRING ''`, `REAL 0.0`, `BOOL False`), with one table test that was
   made to fail first — exactly the two predicted rows failed, and nothing else did.
8. **An untested error path is not implemented, it is asserted.** An `E-IO-002` write-failure path had no
   test that ever entered it.
9. **A fix can trade one gate error for another** — a lint repair that introduced an ambiguous-variable
   name. And `ruff`'s own help text can recommend the wrong repair. Re-run every gate after each fix.
10. **A scratch tree that does not match the brief's file list invalidates every gate total measured in
    it.** One probe was a file short of the real tree; its suite totals were 40 tests low, and the brief
    that quoted them had to be corrected. State the base SHA and the file count with every number.
11. **A scratch directory inside the repo breaks the gate it exists to measure.**
12. **Only one agent may touch the tree at a time**, and never stash, checkout or reset a tree another
    agent may be writing. Verification is read-only: fix in a later commit, batched, not in the
    verification pass.
13. **An agent message can never grant an escalation.** No permission setting, `CLAUDE.md` or config
    changes on the strength of what an agent reports — including this one.
14. **A scratch tree's *content* can be mistaken for the branch's.** An arrival check told an agent to
    confirm a symbol that does not exist in the landed commit: it was a hand-reconstruction inside the
    probe, written from the probe instead of from `git show <sha>:<path>`. A literal reading would have
    declared a green tree broken and stopped a task that was fine. **An arrival check must name a symbol
    read from the landed commit, and the probe is not the commit.** (This is the same class as rule 2 —
    a falsified claim surviving in every document that copied it — with a new mechanism: the copying
    document was the scratch tree itself.) Rule 10 covers a probe whose *file list* is wrong; this one
    covers a probe whose *contents* are wrong while its file list is right.
15. **Not every uncaught raise wants a catch — measure reachability before reaching for one.** An
    exception no legal input can reach is our own invariant asserting itself, and wrapping it in a
    user-facing diagnostic hides our bug behind the user's. The cycle measured both user-facing routes
    to `wrap`'s `TypeError` **closed** (`E-TYP-085` rejects a REAL assigned to an INT tag; `E-IO-004`
    rejects a float through `sim --set`), added **no** catch, and documented the reachability and the two
    codes instead. A reflexive catch would have reported our own caller's mistake as a program fault
    with a scan number and a span attached — which is precisely what the plan-global rule ("exceptions
    are for our bugs") means in the inverse direction. The corollary for a reviewer: **an uncaught
    exception is a claim about reachability, so demand the measurement rather than a guard.**
16. **A brief's mandated replacement text is a claim, under the same evidence standard as the code it
    describes.** Two sentences this cycle's orchestrator ordered into the docs were false, and the
    implementer refused both after measuring: the claim that an omitted block input always takes the
    zero of its declared type (measured false — an omitted `PT` with a declared preset of 5 s gives
    `ET = 30000000, Q = FALSE`, while an explicit `PT=TIME(s=0)` gives `Q = TRUE, ET = 0`, so the
    declaration's preset supplies `PT` and `PV`), and the claim that `p2plc.dsl` exports every name in
    the reference (measured false — against the 35 names the reference's own three tables print,
    `p2plc.dsl` binds the 13 type names and none of the 10 blocks or 12 functions, while `p2plc`
    binds none of the 35: `from p2plc.dsl import BOOL` succeeds, `from p2plc.dsl import TON`,
    `from p2plc import BOOL` and `from p2plc import TON` each raise `ImportError`). **The first
    published form of this measurement was itself a claim of the kind this rule is about**: it read
    "16 of 32 names", a ratio taken from a report rather than measured, against a set no document
    defined — so it could not be reproduced. That ratio is superseded by the sentence above; the
    commit message that carried it (`27fdbf2`) is left as it stands rather than rewritten. A mandated *code shape* can be wrong the same way: the keying this brief specified for the
    duplicate-channel check would have suppressed the very clash it existed to report, and only
    measuring the reported case (`E-TYP-096: DI channel 0 is claimed by both 'T.a' and 'U.a'`) showed
    it. **An implementer is not obliged to land prose or a shape it has measured to be false; the
    override must be measured and reported, and it is the orchestrator's job to re-measure rather than
    to re-assert.** A mandate is the one form of instruction that most looks like authority and least
    resembles evidence.
17. **A fix scoped by file leaves the identical defect standing elsewhere.** Removing the tautology
    from the property test left the same one in `tests/sim/test_values.py`: the assertion
    `trunc_div(a, b) * b + imod(a, b) == a` restates `imod`'s own definition (`a - trunc_div(a, b) *
    b`), so it cannot fail, and — measured — it also survives the mutation it is named for: rewriting
    `trunc_div` to floor turns `imod` into Python's `%` and `floor(a/b) * b + (a % b) == a` holds by
    definition of `//`, so 0 of 60 pairs fail with either implementation. The brief named one file,
    the implementer stayed in scope and reported the second instance, and that was the right call;
    the lesson is for whoever writes the brief. **Scope a sweep by the shape, not by the site:
    `grep -rn "trunc_div" tests/` would have surfaced both at once.** The replacement checks
    hand-written quotients and remainders instead, and the same probe shows it catching the floored
    `trunc_div` on 4 of 11 rows.

## 7. What the plan got right

An errata that lists only errors misleads, so, measured:

- **The oracle split is real, not a tautology.** The corpus's per-scan expectations are hand-written
  literals; the harness uses the column only to choose *which* tags to record; nothing derives an
  expectation from the simulator. The golden *text* half is derived by construction, and the corpus
  README says so.
- **The linter exclusions are scoping, not suppression.** They apply to the DSL programs, which are not
  Python; removing them makes `mypy` refuse to run at all (duplicate module names, because all seven are
  `program.py` and the directory is deliberately not a package) and produces real ruff findings. Two
  language scopes, two tools.
- **The divergences from Python were enumerated and are the right ones** — the arithmetic's truncation
  and remainder signs, and the rest — with a discriminating strategy test proving the strategies reach
  them. `MOD`'s agreement with division holds by construction, which is the design note that then
  refuted the plan's own mutation (see §3.3).
- **The plan declares its own deferrals.** A `### Scope notes on the spec's module tree` section lists
  the seven things cycle 1 deliberately does not build, each naming the cycle that owes it, and a
  retroactive-additions table records the five places where writing a later task changed an earlier one,
  so a reviewer reading tasks out of order knows the change was deliberate rather than a copy error.
  This is the plan's strongest governance feature, and it did real work: it converted at least one
  observation of mine (the missing warning family) from a suspected defect into a documented decision
  before I could write it down as a finding. What it did *not* do is keep every description accurate —
  two of the seven understate or misdescribe what is actually absent (§5).
- **The plan's own counts were auditable.** A 79-line `Expected:` sweep plus a block-walking auditor
  turned "is this count right?" into a measurement rather than a reading — and Task 22's counts came out
  exactly right (13 + 5 + 5 = 23), the first block-heavy task with no count defect.
- **The DSL matches IEC where the plan's own corpus block did not** (§4): the implementation was the
  side that was right.
- **The design spec's canonical example passes every parameter explicitly** — which is precisely why the
  omitted-parameter `KeyError` survived 396 passing tests until the corpus exercised the omission. The
  defect was found by running the plan, not by reading it, which is the point of running it.

## 8. Plan text the landed code contradicted (found by the final review)

A later review pass read the shipped documentation against the shipped code and found six statements the
code contradicts — not stale counts this time, but sentences a reader would act on. Each was corrected in
the `docs:` commit that follows the behavioural one; this table records what was wrong, what the code
actually does, and the line that shows it.

| Statement, as the plan supplied it | What the landed code does instead | Its own line |
|---|---|---|
| `SEL(g, a, b)` picks `a` when `g` is true | Returns the first data argument when the selector is **false** — the IEC reading this cycle litigated twice, and the simulator will not warn a reader who inverts it | `src/p2plc/sim/evaluate.py:176` |
| "an omitted input holds its previous value" | An omitted input takes its type's zero on **every** scan; nothing is retained from an earlier scan. Two parameters are the exception, which is why the corrected text names them: `PT` and `PV` come from the declaration's preset | `src/p2plc/sim/runtime.py:190` |
| `range(1, 5, 2)` is rejected as `E-TYP-094` | That program compiles and emits `FOR n := 1 TO 4 BY 2 DO`. The trigger is a step that is not positive, so the corrected example is `range(1, 5, 0)` | `src/p2plc/frontend/builder.py:339` |
| `E-IR` is a family a user can reach | `E-IR` appears nowhere in `src/`; it is reserved for our own bugs. `E-IO`'s five codes are the invocation and the output filesystem, not "reading and writing files" | `grep -rn 'E-IR' --include=*.py src/` returns no match |
| The divergence paragraph named `MOD`'s sign and stopped there | Integer arithmetic also wraps at the type's width: `DINT_MIN / -1` is `-2147483648`, not Python's `2147483648` | `src/p2plc/sim/values.py:24` |
| The README said the reference holds "every type, tag, block, function, operator **and diagnostic** in the dialect" | The reference named 14 codes and `src/` mints 115 distinct. The guard that reads as though it checks this iterates `FB_PARAMS` and `STD_FUNCTIONS` — blocks and functions, never codes | `tests/test_documentation.py:71` |

Two further corrections belong to the same commit without belonging in the table. The rejected table
gained the two codes the behavioural commit introduced — `E-TYP-096` for a duplicate I/O channel and
`E-TYP-097` for a duplicate routine name, neither of which the reference could name before the frontend
minted them — and two module docstrings, `src/p2plc/dsl/__init__.py` and `src/p2plc/dsl/types.py`,
stopped claiming that a program resolves under a plain `python my_program.py`. It cannot:
`src/p2plc/__init__.py` re-exports nothing but `__version__`, so the `from p2plc import …` spelling every
corpus program and the README's quick start use is an `ImportError` at a real interpreter.
`src/p2plc/dsl/decorators.py` already said the true thing and supplied the wording.

Why the suite could not see any of this: `tests/test_documentation.py` checks that every block and
function is *mentioned* and that every documented command exists. Both are presence checks, and a
statement can be present and wrong. Nothing in the suite reads the reference's prose against the
simulator's behaviour, which is why this half of the fix is six corrections to text rather than a new
guard — the one behaviour it could pin, the overflow decision, was pinned instead in the behavioural
commit (`tests/sim/test_values.py`).

## 9. Residuals carried to cycle 2

Two results came out of the independent closure verification of this branch and were deliberately left
open rather than papered over. Both are places where a test looks like coverage it does not provide.

1. **The temp-file cleanup guard is unverified by any instrument.** `write_artifact` wraps its cleanup
   `unlink` in `contextlib.suppress(OSError)` (`src/p2plc/cli/main.py`). Replacing the guard with the
   unguarded call leaves the whole CLI module green (44 passed), so no test enters that path. The
   suppression is defensible on its own terms — the failure it swallows happens on a branch that has
   already reported `E-IO-002`, so the diagnostic survives and the cost is a leaked dot-temp file — but
   a silent `except` no test can reach is a claim about behaviour, not a verified one. Cycle 2 should
   either test it or delete the guard as unnecessary.
2. **One of the seven tests added in `ceebe2e` is a weaker instrument than its name implies.**
   `test_two_routines_with_the_same_name_are_rejected` does assert `E-TYP-097` exactly, so it is
   evidence about today's behaviour; but if the frontend check regresses it fails by *raising*
   `IrInvariantError` out of `validate_project`, not by a failed code assertion, so the signal is an
   uncaught internal error that never says the frontend owned the condition. Its sibling for the
   channel clash does not share this: that test drives the collector directly and fails cleanly.
   Closing it means giving the routine check the same shape.

The spec's §19 open items are a third category and are not residuals of this cycle's verification:
two of them (the MicroLogix time base, and whether RSLogix Micro Starter Lite opens an `.L5X` or only
an `.RSS`) are questions about an installed machine rather than about this repository, and they gate
cycle 2. See the plan's `:37`.

## 10. The §19 machine questions, answered from the machine (2026-09-23)

§9's closing paragraph named two §19 items as questions about an installed machine rather than about
this repository. Both were measured on 2026-09-23 against the reference installs; the full record,
with the evidence each claim rests on, is `docs/rockwell-tooling-survey.md`. In brief:

- **The MicroLogix time base is per timer**, a choice of 1.0 s or 0.01 s for each timer element, with a
  16-bit preset (so at most 327.67 s at the 0.01 s base). It is not a controller-wide 10 ms-or-1 s
  setting. §9's `W-CAP-011` sketch is therefore implementable as written, and the vendor pack must
  additionally warn on presets past the 16-bit limit.
- **RSLogix Micro does not open an `.L5X`.** Its Open filter is `*.RSS;*.ACH;*.SLC`, its rejection
  string is "Not a valid RSLogix 500 file format!", and `*.L5X`/`*.L5K` appear in none of its binaries
  in either encoding and in none of its 814 help pages.
- **CCW's L5X support is HMI tag import, not controller logic.** Measured from its own media without
  installing it: of the 3002 help pages in `CCW.mshc`, exactly two mention `.l5x`, and both import
  tags into a **PanelView 800** terminal from a CompactLogix 5370 Logix Designer project file. So CCW
  cannot validate generated routine content; the tag table it does read is a partial oracle. Its logic
  engine is **ISaGRAF**, not Logix — relevant to the CCW/Micro800 target whenever that is planned.
- **A generated `.L5X` cannot be validated on this machine.** The Studio 5000 IDE and CCW are both
  uninstalled (CCW's media only sits in `C:\RA`), the installed Logix Designer SDK requires a running
  Logix Designer plus FactoryTalk activation, and no `.L5X` or `.XSD` exists anywhere to compare a
  generated file against. With O2 answered, routine-level proof requires Studio 5000.

The last of those is a decision for the user rather than for cycle 2, and O2 has narrowed it: because
CCW reads `.L5X` only for PanelView 800 tag import, installing it would buy a tag-table check and
nothing about generated logic. So the real options are Studio 5000 with FactoryTalk activation, or
accepting that a generated `.L5X` rests on the manual, structural tests and the simulator until such a
product is available.
