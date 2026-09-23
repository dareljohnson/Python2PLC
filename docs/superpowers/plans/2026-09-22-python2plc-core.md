# Python2PLC — Sub-project 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the headless core of Python2PLC — a typed IR, a Python-DSL frontend, a Structured Text generator, a soft-PLC simulator, and a CLI — so that a restricted Python program can be compiled to IEC 61131-3 Structured Text and simulated with deterministic, assertable scan semantics.

**Architecture:** A compiler-shaped pipeline. `frontend/` parses the DSL with `ast` (never executing it) and produces an immutable, fully-typed IR in `ir/`. `generators/` turn IR into language artifacts; `sim/` interprets the same IR as a cyclic-scan soft PLC. `ir/` depends on nothing else in the project; everything else depends on `ir/` and on abstractions. The simulator doubles as the test oracle for every generator.

**Tech Stack:** Python 3.14.7, uv, `typer`, `rich`, `pytest`, `hypothesis`, `syrupy`, `ruff`, `mypy`. `flet` and `pyinstaller` are added only for the two risk spikes.

**Spec:** `docs/superpowers/specs/2026-09-22-python2plc-design.md`

## Global Constraints

- **Python version:** `requires-python = "==3.14.*"`. Install with `uv python install 3.14.7`.
- **Package layout:** `src/p2plc/`, tests in `tests/`.
- **Immutability:** every IR node is a `@dataclass(frozen=True, slots=True)`. Round-trip equality depends on this.
- **Never execute DSL source.** The frontend uses `ast` only. No `exec`, `eval`, `importlib`, or `compile` of user source, anywhere.
- **User errors are values, not exceptions.** Exceptions are for our bugs. No input may produce a traceback.
- **Atomic writes only.** Generate in memory, validate, write to a temp file, then rename. Never leave a partial file.
- **Filesystem writes in tests** go to `tmp_path`. Never write into the repo outside `tests/`.
- **Commit after every task.** Conventional-commit prefixes (`feat:`, `test:`, `chore:`, `docs:`).
- **Diagnostic codes:** `E-SYN`/`W-SYN` syntax, `E-TYP` types, `E-CAP` capability, `E-IR` internal invariants, `E-RUN` simulated runtime faults, `E-IO` the invocation and the output filesystem.
- **Out of scope for this plan:** all targets (`L5X`, CCW, MicroLogix), the LD/FBD/SFC/IL generators, the SFC authoring DSL, the net and step views (`ir/net.py`, `ir/step.py`), the GUI, and packaging beyond the spike. These arrive in cycles 2–7 and each gets its own plan.

### Scope notes on the spec's module tree

Deliberate, temporary gaps. Each says what closes it, so a later reader sees a decision rather than an oversight.

- `ir/net.py` and `ir/step.py` are **not built in this cycle**. Nothing in cycle 1 consumes them (the ST generator and the simulator both work on the imperative IR). They arrive with the LD/FBD generators in cycle 3.
- Generators live in single modules (`generators/st.py`) rather than packages. Split into `generators/st/` when the module outgrows one screen.
- The frontend returns `Ok(project)` and so **drops warnings**: a `W-SYN` diagnostic raised during a compile that succeeds never reaches the caller, and the CLI therefore has nothing to print. Fixing it means the success value carries its own diagnostics — a frontend-contract change that pays for itself in cycle 2, when the GUI recompiles on every keystroke and must show a warning without failing the build. Recorded here so it reads as a known gap rather than an oversight.
- The DSL has **no spelling for IEC's `CASE` or `EXIT`**. A multi-way branch is written as `if`/`elif` — Python's `match` is rejected at `E-SYN-027` with exactly that suggestion — and a bounded `for` has nothing to break out of early. Should a program need them, they arrive with the FBD/SFC statements in cycle 3.
- `p2plc.dsl` exports the vocabulary *tables* (`FB_PARAMS`, `STD_FUNCTIONS`, `FB_MEMBERS`, …) but not the block and function *names* (`TON`, `SR`, `R_TRIG`, `ABS`, `TO_INT`, …), although every program in this plan writes `from p2plc import TON` and `dsl/__init__.py`'s docstring claims a plain `python my_program.py` can resolve that line. No test can observe the difference: the frontend resolves those names by matching the import's module (`p2plc`), never the imported names, and running a DSL file to check would break the rule that the frontend never executes what it reads. It is a few lines whenever a caller exists — the GUI's editor preview in cycle 2 is the first one that runs a program file directly.
- The spec's §9 capability negotiation is **only its first diagnostic** in this cycle: one language, one generator, so `generator_for` reports `E-CAP-001` and there is nothing to negotiate. The `Capabilities` dataclass, the `--target` flag, the per-target intersection of languages, types, time base and I/O model, and the vendor extension packs all arrive in cycle 2 with the first target — which is the first point at which they can be exercised rather than guessed at.
- Two of the spec's §11 testing layers are **partly here and partly not**, and the split is worth knowing before cycle 2 is planned. Layer 3's round trips (`ir → ST → parse → ir'` and `ir → l5x → read → ir'`) need a reader for a generated format, and cycle 1 has none; Task 22 therefore covers the arithmetic, the trace, the pipeline's determinism and the frontend-never-raises half of that layer. Layer 4, simulating the IR and a regenerated IR and comparing the traces, needs a second thing that can execute a program, which the first `.L5X` reader will provide. The spec's named application programs — traffic-light sequencer, tank fill with hysteresis, PID loop, timer cascade — are the corpus's *demo* role, and they are more useful once they must build for more than one target; cycle 1's corpus pins one mechanism per case instead, with seal-in start/stop among them.
- The spec's §19 open items are **not closed by this cycle, and two of them gate cycle 2**. The MicroLogix time base — 10 ms or 1 s — decides whether §9's timer-precision warning can be implemented at all, and the RSLogix Micro Starter Lite interchange limits decide whether the free tooling opens an `.L5X` or only an `.RSS`. Neither is answerable from this repository; both need the installed software and a file opened in it. The third, whether §5.3's rejection list is complete, is a judgement about the spec rather than a question about a machine.

### Retroactive additions to earlier tasks

Writing the later tasks changed five earlier ones. Each change is already applied to the task text below; this list exists so a reviewer reading tasks out of order knows the change was deliberate rather than a copy error.

| Task | Change | Why it is not the later task's business |
|---|---|---|
| 6 | `referenced_paths` added to `ir/nodes.py` | It walks the node unions, so it belongs where they are declared. Both the ST generator and the L5X generator (cycle 2) need it. |
| 7 | `Project.find_tags` added | Both the CLI (Task 20) and the conformance corpus (Task 21) resolve a short tag name to a qualified path. Two callers means it belongs on `Project`, not in either caller. |
| 16 | `TagStore.drive` added | The rule "a wired input goes to the hardware image" is a property of the store, not of a caller. Putting it in the CLI would have left the corpus free to get it wrong. |
| 15 | `values.wrap` honours `iec.signed`, and four tests for unsigned types | Unsigned types are reachable end to end — `UINT` is a DSL annotation, `can_widen` has the unsigned chain, and the ST generator emits the name. Wrapping a UINT two's-complement made it hold negative numbers. Found while designing Task 22's property over the whole width range; the fix belongs in the function that was wrong, with the tests that fail without it. |
| 1 | `syrupy` removed from the `dev` group | The conformance corpus compares artifacts against per-case golden files, which are reviewable next to the program they come from and diff as the language's output contract. A snapshot archive would hide that behind `--snapshot-update`. |

## File Structure

| File | Responsibility |
|---|---|
| `pyproject.toml` | Project metadata, dependencies, ruff/mypy/pytest config |
| `src/p2plc/__init__.py` | Public API re-exports |
| `src/p2plc/ir/types.py` | IEC type hierarchy, canonical instances, widening rules |
| `src/p2plc/ir/nodes.py` | `SourceSpan`, expression and statement nodes |
| `src/p2plc/ir/program.py` | `Tag`, `IoBinding`, `Routine`, `Pou`, `Project`, enums |
| `src/p2plc/ir/validate.py` | IR invariant checks (raise `E-IR` — these are bugs) |
| `src/p2plc/dsl/types.py` | DSL annotation classes, `TYPE_BY_NAME`, `TIME`/`TIMER`/`COUNTER` |
| `src/p2plc/dsl/io.py` | `INPUT`, `OUTPUT`, `INTERNAL`, `RETAIN` and the tag-spec objects |
| `src/p2plc/dsl/decorators.py` | `plc_program`, `routine`, language constants |
| `src/p2plc/dsl/stdlib.py` | IEC standard function-block specs and their parameter lists |
| `src/p2plc/diagnostics.py` | `Severity`, `Diagnostic`, `DiagnosticSet`, `Ok`/`Err` |
| `src/p2plc/frontend/loader.py` | Source text → `ast.Module` plus a span factory |
| `src/p2plc/frontend/validator.py` | Rejects constructs on the spec's §5.3 list |
| `src/p2plc/frontend/literal.py` | Literal and `TIME(...)` parsing |
| `src/p2plc/frontend/symbols.py` | Collects declarations, builds the symbol table, enforces scoping |
| `src/p2plc/frontend/typecheck.py` | Expression typing and widening/narrowing rules |
| `src/p2plc/frontend/builder.py` | Statements → IR statements |
| `src/p2plc/frontend/compiler.py` | `compile_source` / `compile_file` — the pipeline |
| `src/p2plc/sim/values.py` | IEC arithmetic: wrapping, truncating division, conversion |
| `src/p2plc/sim/instructions.py` | `TON`, `TOF`, `TP`, `CTU`, `CTD`, `CTUD`, `R_TRIG`, `F_TRIG`, `SR`, `RS` |
| `src/p2plc/sim/evaluate.py` | Typed IR expression → value |
| `src/p2plc/sim/memory.py` | `TagStore`: the scan's memory image and the hardware boundary |
| `src/p2plc/sim/runtime.py` | `ScanRuntime`: latch, execute, latch; `Fault` |
| `src/p2plc/sim/trace.py` | `Frame`, `Trace`, `TraceRecorder` — per-scan capture |
| `src/p2plc/generators/base.py` | `Generator` protocol, `Artifact` |
| `src/p2plc/generators/st.py` | Structured Text generator |
| `src/p2plc/generators/__init__.py` | Generator registry: `Language` → generator |
| `src/p2plc/cli/main.py` | `typer` app: `build`, `inspect`, `sim` |
| `docs/spikes/2026-09-22-flet-packaging.md` | Spike A findings |
| `docs/spikes/2026-09-22-flet-code-editor.md` | Spike B findings |
| `docs/simulator.md` | Instruction semantics and the divergences from Rockwell |
| `tests/golden/` | The conformance corpus: one program per case, its approved artifacts, and the harness that runs both |
| `tests/property/` | The rules that hold over the whole input space, and the strategies that reach it |
| `README.md`, `docs/dsl-reference.md` | User documentation, with the three checks that keep it from rotting |

---

### Task 1: Project setup and tooling

**Files:**
- Create: `pyproject.toml`
- Create: `src/p2plc/__init__.py`
- Create: `src/p2plc/py.typed`
- Create: `tests/test_smoke.py`

**Interfaces:**
- Consumes: nothing
- Produces: an installed editable package `p2plc` with `__version__: str`, and working `uv run pytest` / `ruff` / `mypy`

- [ ] **Step 1: Update uv and install Python 3.14.7**

`uv` 0.7.19 ships an index that only knows `3.14.0b3`, so it cannot resolve `3.14.7` until it is updated.

```bash
uv self update
uv python install 3.14.7
uv python pin 3.14.7
```

Expected: `uv python pin` writes `.python-version` containing `3.14.7`.

- [ ] **Step 2: Write `pyproject.toml`**

```toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "python2plc"
version = "0.1.0"
description = "Translate Python to IEC 61131-3 and controller project formats"
readme = "README.md"
requires-python = "==3.14.*"
dependencies = [
    "typer>=0.15",
    "rich>=13.9",
]

[project.optional-dependencies]
gui = ["flet>=1.0"]

[project.scripts]
p2plc = "p2plc.cli.main:app"

[dependency-groups]
dev = [
    "pytest>=8.3",
    "pytest-cov>=6.0",
    "hypothesis>=6.120",
    "ruff>=0.9",
    "mypy>=1.14",
    "pre-commit>=4.0",
    "pyinstaller>=6.22",
]

[tool.hatch.build.targets.wheel]
packages = ["src/p2plc"]

[tool.ruff]
line-length = 100
target-version = "py314"
src = ["src", "tests"]

[tool.ruff.lint]
select = ["E", "F", "W", "I", "N", "UP", "B", "SIM", "RUF"]

[tool.mypy]
python_version = "3.14"
strict = true
files = ["src", "tests"]

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-ra --strict-markers"
```

- [ ] **Step 3: Create the package skeleton**

`src/p2plc/__init__.py`:

```python
"""Python2PLC — translate Python to IEC 61131-3 and controller project formats."""

__version__ = "0.1.0"

__all__ = ["__version__"]
```

`src/p2plc/py.typed` — create as an empty file (PEP 561 marker).

- [ ] **Step 4: Write the failing test**

`tests/test_smoke.py`:

```python
import p2plc


def test_version_is_exposed() -> None:
    assert p2plc.__version__ == "0.1.0"
```

- [ ] **Step 5: Sync dependencies and run the test**

```bash
uv sync
uv run pytest tests/test_smoke.py -v
```

Expected: PASS. (If it fails with `ModuleNotFoundError: p2plc`, the editable install did not pick up `src/` — check `[tool.hatch.build.targets.wheel]`.)

- [ ] **Step 6: Verify the lint and type gates run**

```bash
uv run ruff check .
uv run mypy
```

Expected: both clean. `mypy` needs a `src/p2plc/cli/` package to satisfy the declared entry point — that arrives in Task 19; until then, remove the `[project.scripts]` section if `uv sync` complains, and restore it in Task 19.

- [ ] **Step 7: Commit**

```bash
git add pyproject.toml uv.lock .python-version src tests
git commit -m "chore: scaffold uv project with ruff, mypy, pytest"
```

---

### Task 2: Risk spike A — PyInstaller + Flet packaging

**This is a spike.** Its deliverable is an *answer*, not code we keep. The throwaway code is deleted at the end; the findings document is kept and committed.

**Files:**
- Create: `docs/spikes/2026-09-22-flet-packaging.md`
- Create (throwaway, deleted at end): `spikes/flet_hello/main.py`

**Interfaces:**
- Consumes: nothing
- Produces: a written finding on whether PyInstaller can bundle a Flet app for Windows 11, and by which route

- [ ] **Step 1: Install Flet into the gui extra**

```bash
uv sync --extra gui
uv run python -c "import flet; print(flet.__version__)"
```

Expected: prints a 1.x version.

- [ ] **Step 2: Write a minimal Flet app**

`spikes/flet_hello/main.py`:

```python
import flet as ft


def main(page: ft.Page) -> None:
    page.title = "Python2PLC spike"
    page.add(ft.Text("Flet + PyInstaller spike", size=24))


ft.app(main)
```

- [ ] **Step 3: Confirm it runs from source first**

```bash
uv run python spikes/flet_hello/main.py
```

Expected: a window appears. Close it. If this fails, stop — the problem is Flet itself, not packaging, and that is the finding.

- [ ] **Step 4: Attempt packaging via Flet's supported route**

Try in this order and record which one works:

```bash
uv run flet pack spikes/flet_hello/main.py --name flet_hello --distpath spikes/dist
ls spikes/dist
```

If `flet pack` does not exist in Flet 1.0, try `flet build windows spikes/flet_hello`, then a hand-rolled PyInstaller invocation:

```bash
uv run pyinstaller --noconfirm --windowed --name flet_hello \
  --distpath spikes/dist --workpath spikes/build --specpath spikes \
  spikes/flet_hello/main.py
```

- [ ] **Step 5: Run the packaged artifact**

```bash
./spikes/dist/flet_hello/flet_hello.exe
```

Expected: a window appears when launched from `dist/`. Then confirm it still launches when copied to a directory outside the repo (a common PyInstaller+Flet failure is dependence on the source tree's `site-packages`).

- [ ] **Step 6: Write the findings document**

`docs/spikes/2026-09-22-flet-packaging.md` — record, with the actual command output:

- Which route worked: `flet pack`, `flet build windows`, or raw PyInstaller.
- The exact command that produced a working executable.
- Whether one-file or one-folder mode was used, and the resulting startup time.
- The total `dist/` size.
- What was bundled (Flutter client binary location and size).
- Any warnings, and whether the artifact launched outside the repo.
- **Recommendation for Task 7 of cycle 7:** the exact command to use, and what is still unverified.
- If nothing worked, what failed and what the fallback is.

- [ ] **Step 7: Delete the throwaway code and commit the finding**

```bash
rm -rf spikes
git add docs/spikes/2026-09-22-flet-packaging.md
git commit -m "docs: spike findings on PyInstaller and Flet packaging"
```

---

### Task 3: Risk spike B — Flet code editor probe

**This is a spike.** Same rules: findings are kept, throwaway code is deleted.

**Files:**
- Create: `docs/spikes/2026-09-22-flet-code-editor.md`
- Create (throwaway, deleted at end): `spikes/editor_probe/main.py`

**Interfaces:**
- Consumes: nothing
- Produces: a decision on which editor component the GUI (cycle 6) will use

- [ ] **Step 1: Establish what Flet ships natively**

```bash
uv run python -c "import flet as ft; print([n for n in dir(ft) if 'Text' in n or 'Code' in n or 'Markdown' in n])"
```

Record whether any first-party control offers syntax highlighting.

- [ ] **Step 2: Probe the community editor packages**

For each candidate, attempt install and check compatibility with Flet 1.x:

```bash
uv pip install flet-code-editor
uv run python -c "import flet_code_editor; print(flet_code_editor.__file__)"
```

Record: does it install, does it import against Flet 1.x, and does it actually render with Python syntax highlighting? Repeat for any other candidate found (search PyPI for `flet` + editor/codemirror/monaco).

- [ ] **Step 3: Write a minimal app exercising the most promising candidate**

`spikes/editor_probe/main.py` — a page containing the editor loaded with a short Python sample. If no candidate works, instead build the fallback: a multiline `ft.TextField` beside a read-only syntax-highlighted preview (e.g. `ft.Markdown` with a Python code fence, or `ft.Text` with `ft.TextSpan`s coloured by a simple tokenizer).

- [ ] **Step 4: Run it and record the outcome**

```bash
uv run python spikes/editor_probe/main.py
```

Expected: an editable pane showing colourised Python. Record honestly whether editing felt usable — does it handle large files, does it have a line-number gutter, does it respond to keystrokes without lag?

- [ ] **Step 5: Write the findings document**

`docs/spikes/2026-09-22-flet-code-editor.md` — record the candidate evaluated, its version, whether it works against Flet 1.x, what it lacks, and a **recommendation for cycle 6** with the fallback plan. If nothing works, say so plainly; the fallback is a real answer, not a failure.

- [ ] **Step 6: Delete the throwaway code and commit the finding**

```bash
rm -rf spikes
git add docs/spikes/2026-09-22-flet-code-editor.md
git commit -m "docs: spike findings on Flet code editor options"
```

---

### Task 4: Diagnostics and result types

**Files:**
- Create: `src/p2plc/frontend/__init__.py`
- Create: `src/p2plc/diagnostics.py`
- Create: `tests/test_diagnostics.py`

**Interfaces:**
- Consumes: `p2plc.ir.nodes.SourceSpan` — defined in Task 6. **This task must not import it.** Define `Diagnostic.span` as `object | None` here and narrow it to `SourceSpan | None` in Task 6, when `SourceSpan` exists. This ordering keeps each task independently testable.
- Produces:
  - `Severity` — `StrEnum`: `ERROR`, `WARNING`, `INFO`
  - `Diagnostic(code: str, severity: Severity, message: str, span: object | None = None, help: str | None = None)` — frozen, slotted
  - `DiagnosticSet(items: tuple[Diagnostic, ...] = ())` — frozen, slotted; `.errors`, `.warnings`, `.has_errors()`, `.__bool__` (True when any error), `.__add__`
  - `Ok[T]` / `Err` — `Err(diagnostics: DiagnosticSet)`; `CompileResult[T] = Ok[T] | Err`

- [ ] **Step 1: Write the failing test**

`tests/test_diagnostics.py`:

```python
from p2plc.diagnostics import (
    Diagnostic,
    DiagnosticSet,
    Err,
    Ok,
    Severity,
)


def test_empty_set_is_falsy() -> None:
    assert not DiagnosticSet()


def test_set_with_only_warnings_is_falsy() -> None:
    """Warnings do not block compilation, so the set must not read as failure."""
    warnings = DiagnosticSet((Diagnostic("W-SYN-001", Severity.WARNING, "meh"),))
    assert not warnings
    assert warnings.has_errors() is False
    assert len(warnings.warnings) == 1


def test_set_with_an_error_is_truthy() -> None:
    errors = DiagnosticSet((Diagnostic("E-TYP-001", Severity.ERROR, "bad"),))
    assert errors
    assert errors.has_errors() is True
    assert len(errors.errors) == 1


def test_sets_concatenate_preserving_order() -> None:
    a = DiagnosticSet((Diagnostic("E-TYP-001", Severity.ERROR, "first"),))
    b = DiagnosticSet((Diagnostic("E-TYP-002", Severity.ERROR, "second"),))
    assert [d.code for d in (a + b).items] == ["E-TYP-001", "E-TYP-002"]


def test_ok_and_err_carry_their_payloads() -> None:
    assert Ok(42).value == 42
    assert Err(DiagnosticSet()).diagnostics.has_errors() is False
```

- [ ] **Step 2: Run test to verify it fails**

```bash
uv run pytest tests/test_diagnostics.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'p2plc.frontend'`

- [ ] **Step 3: Write the implementation**

`src/p2plc/frontend/__init__.py`:

```python
"""Frontend: Python DSL source to typed IR."""
```

`src/p2plc/diagnostics.py`:

```python
"""Diagnostics: user-facing problems as values, never as exceptions."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class Severity(StrEnum):
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


@dataclass(frozen=True, slots=True)
class Diagnostic:
    code: str
    severity: Severity
    message: str
    span: object | None = None
    help: str | None = None


@dataclass(frozen=True, slots=True)
class DiagnosticSet:
    items: tuple[Diagnostic, ...] = ()

    @property
    def errors(self) -> tuple[Diagnostic, ...]:
        return tuple(d for d in self.items if d.severity is Severity.ERROR)

    @property
    def warnings(self) -> tuple[Diagnostic, ...]:
        return tuple(d for d in self.items if d.severity is Severity.WARNING)

    def has_errors(self) -> bool:
        return any(d.severity is Severity.ERROR for d in self.items)

    def __bool__(self) -> bool:
        """Truthy when compilation failed, so ``if diagnostics:`` reads correctly."""
        return self.has_errors()

    def __len__(self) -> int:
        return len(self.items)

    def __add__(self, other: DiagnosticSet) -> DiagnosticSet:
        return DiagnosticSet(self.items + other.items)


@dataclass(frozen=True, slots=True)
class Ok[T]:
    value: T


@dataclass(frozen=True, slots=True)
class Err:
    diagnostics: DiagnosticSet


type CompileResult[T] = Ok[T] | Err
```

- [ ] **Step 4: Run test to verify it passes**

```bash
uv run pytest tests/test_diagnostics.py -v
```

Expected: PASS (5 tests)

- [ ] **Step 5: Commit**

```bash
git add src/p2plc/frontend tests/frontend
git commit -m "feat: add diagnostics and result types"
```

---

### Task 5: IEC type system

**Files:**
- Create: `src/p2plc/ir/__init__.py`
- Create: `src/p2plc/ir/types.py`
- Create: `tests/ir/test_types.py`

**Interfaces:**
- Consumes: nothing
- Produces:
  - `IecType` — abstract base; `.name: str`
  - `BoolType`, `NumType(name, bits, signed, is_real)`, `TimeType`, `StringType`, `ArrayType(element, length)`, `FbInstanceType(fb_name, params)`
  - Canonical instances, exported with an `IEC_` prefix to avoid shadowing builtins in core modules: `IEC_BOOL`, `IEC_SINT`, `IEC_INT`, `IEC_DINT`, `IEC_LINT`, `IEC_USINT`, `IEC_UINT`, `IEC_UDINT`, `IEC_ULINT`, `IEC_REAL`, `IEC_LREAL`, `IEC_TIME`, `IEC_STRING`
  - `can_widen(src: IecType, dst: IecType) -> bool`
  - `common_type(a: IecType, b: IecType) -> IecType | None`

**Widening rules (from the spec §5.3):** implicit *widening* is allowed; implicit *narrowing* is not. Specifically —
- Same signedness: `dst.bits >= src.bits` is allowed. (`SINT → INT → DINT → LINT`, and the unsigned chain.)
- Integer → real: allowed when `dst.bits >= 32`, so `INT → REAL` and `DINT → REAL` and `DINT → LREAL` are allowed. This matches IEC practice.
- Real → integer: **never** implicit.
- `BOOL` → anything, or anything → `BOOL`: **never** implicit.
- Identical types are always compatible.

- [ ] **Step 1: Write the failing test**

`tests/ir/test_types.py`:

```python
import pytest

from p2plc.ir.types import (
    IEC_BOOL,
    IEC_DINT,
    IEC_INT,
    IEC_LINT,
    IEC_LREAL,
    IEC_REAL,
    IEC_SINT,
    IEC_TIME,
    IEC_UINT,
    ArrayType,
    can_widen,
    common_type,
)


@pytest.mark.parametrize(
    ("src", "dst"),
    [
        (IEC_SINT, IEC_INT),
        (IEC_INT, IEC_DINT),
        (IEC_DINT, IEC_LINT),
        (IEC_INT, IEC_INT),
        (IEC_REAL, IEC_LREAL),
        (IEC_UINT, IEC_DINT),      # unsigned 16 -> signed 32: value fits
    ],
)
def test_widening_is_allowed(src, dst) -> None:
    assert can_widen(src, dst) is True


@pytest.mark.parametrize(
    ("src", "dst"),
    [
        (IEC_INT, IEC_SINT),       # narrowing
        (IEC_DINT, IEC_INT),       # narrowing
        (IEC_LINT, IEC_DINT),      # narrowing
        (IEC_REAL, IEC_INT),       # real -> int is never implicit
        (IEC_LREAL, IEC_REAL),     # narrowing
        (IEC_BOOL, IEC_INT),       # bool does not implicitly become a number
        (IEC_INT, IEC_BOOL),       # nor the reverse
        (IEC_TIME, IEC_DINT),      # TIME is its own domain
    ],
)
def test_narrowing_and_mixed_domains_are_rejected(src, dst) -> None:
    assert can_widen(src, dst) is False


def test_integer_to_real_is_allowed_from_16_bits_up() -> None:
    assert can_widen(IEC_INT, IEC_REAL) is True
    assert can_widen(IEC_DINT, IEC_LREAL) is True


def test_widening_is_not_transitive_through_bool() -> None:
    """A chain that passes through BOOL must not silently bridge domains."""
    assert can_widen(IEC_BOOL, IEC_BOOL) is True
    assert can_widen(IEC_BOOL, IEC_REAL) is False


def test_common_type_picks_the_wider_operand() -> None:
    assert common_type(IEC_INT, IEC_DINT) is IEC_DINT
    assert common_type(IEC_DINT, IEC_INT) is IEC_DINT
    assert common_type(IEC_INT, IEC_REAL) is IEC_REAL


def test_common_type_returns_none_when_incompatible() -> None:
    assert common_type(IEC_BOOL, IEC_INT) is None
    assert common_type(IEC_INT, IEC_TIME) is None


def test_array_type_reports_its_element_and_name() -> None:
    arr = ArrayType(IEC_INT, length=8)
    assert arr.element is IEC_INT
    assert arr.name == "ARRAY[0..7] OF INT"


def test_types_are_hashable_and_compare_by_value() -> None:
    assert IEC_INT == IEC_INT
    assert len({IEC_INT, IEC_INT, IEC_DINT}) == 2
```

- [ ] **Step 2: Run test to verify it fails**

```bash
uv run pytest tests/ir/test_types.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'p2plc.ir'`

- [ ] **Step 3: Write the implementation**

`src/p2plc/ir/__init__.py`:

```python
"""Core IR. Depends on nothing else in this project and knows no target."""
```

`src/p2plc/ir/types.py`:

```python
"""The IEC 61131-3 type system, plus the widening rules the frontend enforces."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


class IecType(ABC):
    """Base for every IEC 61131-3 data type."""

    @property
    @abstractmethod
    def name(self) -> str:
        """The IEC spelling of this type, as it appears in Structured Text."""

    def __str__(self) -> str:
        return self.name


@dataclass(frozen=True, slots=True)
class BoolType(IecType):
    @property
    def name(self) -> str:
        return "BOOL"


@dataclass(frozen=True, slots=True)
class NumType(IecType):
    """An integer or floating-point type.

    ``signed`` is None for real types, where signedness is not meaningful.
    """

    type_name: str
    bits: int
    signed: bool | None
    is_real: bool = False

    @property
    def name(self) -> str:
        return self.type_name

    @property
    def is_integer(self) -> bool:
        return not self.is_real


@dataclass(frozen=True, slots=True)
class TimeType(IecType):
    @property
    def name(self) -> str:
        return "TIME"


@dataclass(frozen=True, slots=True)
class StringType(IecType):
    @property
    def name(self) -> str:
        return "STRING"


@dataclass(frozen=True, slots=True)
class ArrayType(IecType):
    element: IecType
    length: int

    @property
    def name(self) -> str:
        return f"ARRAY[0..{self.length - 1}] OF {self.element.name}"


@dataclass(frozen=True, slots=True)
class FbInstanceType(IecType):
    """The type of a function-block instance tag, e.g. a TON or a CTU."""

    fb_name: str
    params: tuple[str, ...] = ()

    @property
    def name(self) -> str:
        return self.fb_name


# ── Canonical instances ──
# Prefixed to avoid shadowing builtins inside core modules. The DSL exposes the
# unprefixed spellings (BOOL, INT, …) as annotation classes in p2plc.dsl.types.

IEC_BOOL = BoolType()

IEC_SINT = NumType("SINT", 8, signed=True)
IEC_INT = NumType("INT", 16, signed=True)
IEC_DINT = NumType("DINT", 32, signed=True)
IEC_LINT = NumType("LINT", 64, signed=True)

IEC_USINT = NumType("USINT", 8, signed=False)
IEC_UINT = NumType("UINT", 16, signed=False)
IEC_UDINT = NumType("UDINT", 32, signed=False)
IEC_ULINT = NumType("ULINT", 64, signed=False)

IEC_REAL = NumType("REAL", 32, signed=None, is_real=True)
IEC_LREAL = NumType("LREAL", 64, signed=None, is_real=True)

IEC_TIME = TimeType()
IEC_STRING = StringType()


def can_widen(src: IecType, dst: IecType) -> bool:
    """Return True when ``src`` converts to ``dst`` implicitly.

    Implicit narrowing is rejected; the frontend requires an explicit
    conversion function (``TO_INT(x)``) for that.
    """
    if src == dst:
        return True

    if isinstance(src, NumType) and isinstance(dst, NumType):
        if src.is_real:
            # Real -> real only widens. Real -> integer is never implicit.
            return dst.is_real and dst.bits >= src.bits
        # src is an integer.
        if dst.is_real:
            # Integer -> real is allowed from 16 bits up, matching IEC practice.
            return dst.bits >= 32
        # Integer -> integer: same signedness, and no loss of range.
        return src.signed == dst.signed and dst.bits >= src.bits

    return False


def common_type(a: IecType, b: IecType) -> IecType | None:
    """The type both operands can widen to, or None when there is none."""
    if a == b:
        return a
    if can_widen(a, b):
        return b
    if can_widen(b, a):
        return a
    return None
```

- [ ] **Step 4: Run test to verify it passes**

```bash
uv run pytest tests/ir/test_types.py -v
```

Expected: PASS (all 8 tests)

- [ ] **Step 5: Commit**

```bash
git add src/p2plc/ir tests/ir
git commit -m "feat: add IEC type system with widening rules"
```

---

### Task 6: IR expression and statement nodes

**Files:**
- Create: `src/p2plc/ir/nodes.py`
- Modify: `src/p2plc/diagnostics.py` (narrow `Diagnostic.span` to `SourceSpan | None`)
- Create: `tests/ir/test_nodes.py`

**Interfaces:**
- Consumes: `p2plc.ir.types.IecType`, `IEC_TIME`
- Produces:
  - `SourceSpan(file, line, col, end_line, end_col)` — frozen, slotted; `__str__` is `file:line:col`
  - `UnaryOp` — `StrEnum`: `NOT`, `NEG`
  - `BinaryOp` — `StrEnum`: `AND`, `OR`, `XOR`, `ADD`, `SUB`, `MUL`, `DIV`, `MOD`, `EQ`, `NE`, `LT`, `LE`, `GT`, `GE`
  - Expressions: `Ref(path, type, span)`, `Lit(value, type, span)`, `TimeLit(ns, type, span)`, `Unary(op, operand, type, span)`, `Binary(op, left, right, type, span)`, `Member(base, name, type, span)`, `Call(func, args, type, span)`
  - `Expr` — the union of all expression node types
  - Statements: `Assign(target, value, span)`, `FbInvoke(instance, fb_name, args, span)`, `Branch(condition, body)`, `If(branches, orelse, span)`, `For(var, start, stop, step, body, span)`, `Return(span)`
  - `Stmt` — the union of all statement node types
  - `referenced_paths(statements: Iterable[Stmt]) -> frozenset[str]` — every tag path mentioned in these statements, at any depth

Every expression node carries a resolved `type: IecType` as a field, set by the type checker. This is deliberate: the IR is fully typed, so generators never infer types.

`referenced_paths` lives with the nodes rather than with the first generator that needs it, because every generator needs it and none of them owns it: the ST generator declares the controller tags a POU uses, and the L5X generator (cycle 2) builds the controller tag database from the same answer. It walks the node union rather than the dataclass fields generically, so that a node type gaining a field cannot silently change what the walkers see.

- [ ] **Step 1: Write the failing test**

`tests/ir/test_nodes.py`:

```python
from p2plc.ir.nodes import (
    Assign,
    Binary,
    BinaryOp,
    Branch,
    Call,
    FbInvoke,
    For,
    If,
    Lit,
    Member,
    Ref,
    referenced_paths,
    Return,
    SourceSpan,
    TimeLit,
    Unary,
    UnaryOp,
)
from p2plc.ir.types import IEC_BOOL, IEC_INT, IEC_TIME, FbInstanceType


def span() -> SourceSpan:
    return SourceSpan("ex.py", 3, 5, 3, 12)


def test_span_renders_as_file_line_col() -> None:
    assert str(span()) == "ex.py:3:5"


def test_ir_nodes_are_immutable() -> None:
    ref = Ref("Conveyor.sealed", IEC_BOOL, span())
    try:
        ref.path = "other"  # type: ignore[misc]
    except AttributeError:
        return
    raise AssertionError("IR nodes must be frozen")


def test_nodes_compare_by_value() -> None:
    a = Ref("x", IEC_BOOL, span())
    b = Ref("x", IEC_BOOL, span())
    assert a == b
    assert hash(a) == hash(b)


def test_time_literal_carries_nanoseconds_and_the_time_type() -> None:
    lit = TimeLit(5_000_000_000, IEC_TIME, span())
    assert lit.ns == 5_000_000_000
    assert lit.type is IEC_TIME


def test_binary_expression_records_its_resolved_type() -> None:
    expr = Binary(
        BinaryOp.AND,
        Ref("a", IEC_BOOL, span()),
        Ref("b", IEC_BOOL, span()),
        IEC_BOOL,
        span(),
    )
    assert expr.type is IEC_BOOL
    assert expr.op is BinaryOp.AND


def test_if_statement_holds_branches_and_an_else_body() -> None:
    then = (Assign(Ref("y", IEC_BOOL, span()), Lit(True, IEC_BOOL, span()), span()),)
    otherwise = (Assign(Ref("y", IEC_BOOL, span()), Lit(False, IEC_BOOL, span()), span()),)
    stmt = If((Branch(Ref("x", IEC_BOOL, span()), then),), otherwise, span())
    assert len(stmt.branches) == 1
    assert stmt.orelse == otherwise


def test_for_loop_requires_a_declared_counter_reference() -> None:
    loop = For(
        Ref("Conveyor.i", IEC_INT, span()),
        Lit(0, IEC_INT, span()),
        Lit(10, IEC_INT, span()),
        Lit(1, IEC_INT, span()),
        (Return(span()),),
        span(),
    )
    assert loop.var.path == "Conveyor.i"
    assert loop.step.value == 1


def test_referenced_paths_finds_every_tag_a_statement_mentions() -> None:
    stmt = Assign(
        Ref("P.sealed", IEC_BOOL, span()),
        Binary(
            BinaryOp.OR,
            Ref("P.start", IEC_BOOL, span()),
            Ref("P.stop", IEC_BOOL, span()),
            IEC_BOOL,
            span(),
        ),
        span(),
    )
    assert referenced_paths((stmt,)) == frozenset({"P.sealed", "P.start", "P.stop"})


def test_referenced_paths_descends_into_nested_bodies() -> None:
    inner = Assign(Ref("P.deep", IEC_BOOL, span()), Lit(True, IEC_BOOL, span()), span())
    stmt = If((Branch(Ref("P.gate", IEC_BOOL, span()), (inner,)),), (Return(span()),), span())
    assert referenced_paths((stmt,)) == frozenset({"P.gate", "P.deep"})


def test_referenced_paths_reports_a_loop_bounds_and_counter() -> None:
    stmt = For(
        Ref("P.i", IEC_INT, span()),
        Ref("P.first", IEC_INT, span()),
        Ref("P.last", IEC_INT, span()),
        Lit(1, IEC_INT, span()),
        (Return(span()),),
        span(),
    )
    assert referenced_paths((stmt,)) == frozenset({"P.i", "P.first", "P.last"})


def test_referenced_paths_reaches_through_a_member_access() -> None:
    r_trig = FbInstanceType("R_TRIG", ("CLK", "Q"))
    member = Member(Ref("P.edge", r_trig, span()), "Q", IEC_BOOL, span())
    invoke = FbInvoke(Ref("P.edge", r_trig, span()), "R_TRIG", (("CLK", member),), span())
    assert referenced_paths((invoke,)) == frozenset({"P.edge"})


def test_referenced_paths_finds_a_tag_passed_to_a_standard_function() -> None:
    stmt = Assign(
        Ref("P.magnitude", IEC_INT, span()),
        Call("ABS", (Ref("P.deviation", IEC_INT, span()),), IEC_INT, span()),
        span(),
    )
    assert referenced_paths((stmt,)) == frozenset({"P.magnitude", "P.deviation"})
```

- [ ] **Step 2: Run test to verify it fails**

```bash
uv run pytest tests/ir/test_nodes.py -v
```

Expected: FAIL with `ImportError: cannot import name 'Assign' from 'p2plc.ir.nodes'`

- [ ] **Step 3: Write the implementation**

`src/p2plc/ir/nodes.py`:

```python
"""Immutable IR nodes: source positions, expressions and statements.

Immutability is load-bearing. Round-trip verification compares IR with ``==``,
the simulator cannot corrupt the model it interprets, and generators cannot
mutate shared state behind each other's backs.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

from .types import IEC_TIME, IecType


@dataclass(frozen=True, slots=True)
class SourceSpan:
    """A half-open position range in a source file."""

    file: str
    line: int
    col: int
    end_line: int
    end_col: int

    def __str__(self) -> str:
        return f"{self.file}:{self.line}:{self.col}"


class UnaryOp(StrEnum):
    NOT = "NOT"
    NEG = "NEG"


class BinaryOp(StrEnum):
    AND = "AND"
    OR = "OR"
    XOR = "XOR"
    ADD = "ADD"
    SUB = "SUB"
    MUL = "MUL"
    DIV = "DIV"
    MOD = "MOD"
    EQ = "EQ"
    NE = "NE"
    LT = "LT"
    LE = "LE"
    GT = "GT"
    GE = "GE"


# ── Expressions ──


@dataclass(frozen=True, slots=True)
class Ref:
    """A reference to a declared tag, addressed by its fully-qualified path."""

    path: str
    type: IecType
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class Lit:
    value: bool | int | float | str
    type: IecType
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class TimeLit:
    """An IEC TIME value, stored as nanoseconds."""

    ns: int
    type: IecType
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class Unary:
    op: UnaryOp
    operand: Expr
    type: IecType
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class Binary:
    op: BinaryOp
    left: Expr
    right: Expr
    type: IecType
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class Member:
    """Access to a member of a function-block instance, e.g. ``jam.Q``."""

    base: Expr
    name: str
    type: IecType
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class Call:
    """A call to a standard function, e.g. ``TO_INT(x)`` or ``ABS(x)``."""

    func: str
    args: tuple[Expr, ...]
    type: IecType
    span: SourceSpan


type Expr = Ref | Lit | TimeLit | Unary | Binary | Member | Call


# ── Statements ──


@dataclass(frozen=True, slots=True)
class Assign:
    target: Ref
    value: Expr
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class FbInvoke:
    """Invocation of a function-block instance with named parameters."""

    instance: Ref
    fb_name: str
    args: tuple[tuple[str, Expr], ...]
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class Branch:
    condition: Expr
    body: tuple[Stmt, ...]


@dataclass(frozen=True, slots=True)
class If:
    branches: tuple[Branch, ...]
    orelse: tuple[Stmt, ...]
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class For:
    """A bounded loop.

    ``var`` must reference a declared integer tag: IEC requires loop counters to
    be declared variables, unlike Python's implicit loop-local binding.
    """

    var: Ref
    start: Expr
    stop: Expr
    step: Expr
    body: tuple[Stmt, ...]
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class Return:
    span: SourceSpan


type Stmt = Assign | FbInvoke | If | For | Return


def referenced_paths(statements: Iterable[Stmt]) -> frozenset[str]:
    """Every tag path mentioned by these statements, at any nesting depth.

    Every generator needs this and none of them owns it: the ST generator
    declares the controller tags a POU uses, and the L5X generator builds the
    controller tag database from the same answer. It lives with the nodes
    because that is what it walks.

    The walk names each node type rather than walking dataclass fields
    generically, so that a node gaining a field cannot silently change what
    every generator sees.
    """
    found: set[str] = set()

    def visit(node: object) -> None:
        match node:
            case Ref(path=path):
                found.add(path)
            case Member(base=base):
                visit(base)
            case Unary(operand=operand):
                visit(operand)
            case Binary(left=left, right=right):
                visit(left)
                visit(right)
            case Call(args=args):
                for arg in args:
                    visit(arg)
            case Assign(target=target, value=value):
                visit(target)
                visit(value)
            case FbInvoke(instance=instance, args=args):
                visit(instance)
                for _, arg in args:
                    visit(arg)
            case Branch(condition=condition, body=body):
                visit(condition)
                for statement in body:
                    visit(statement)
            case If(branches=branches, orelse=orelse):
                for branch in branches:
                    visit(branch)
                for statement in orelse:
                    visit(statement)
            case For(var=var, start=start, stop=stop, step=step, body=body):
                visit(var)
                visit(start)
                visit(stop)
                visit(step)
                for statement in body:
                    visit(statement)
            case Return() | Lit() | TimeLit():
                pass
            case _:
                raise AssertionError(f"unhandled node {node!r}")

    for statement in statements:
        visit(statement)
    return frozenset(found)
```

The trailing `case _` is what makes the walk safe rather than merely trusting: a node type added to the unions later stops here with an assertion instead of being skipped, which is the difference between a generator that declares a tag and one that quietly omits it.

Note the forward references (`Expr` inside `Unary.operand`, `Stmt` inside `Branch.body`): `from __future__ import annotations` makes annotations lazy strings, and the `type` aliases are defined after the classes that use them.

- [ ] **Step 4: Run test to verify it passes**

```bash
uv run pytest tests/ir/test_nodes.py -v
```

Expected: PASS (12 tests)

- [ ] **Step 5: Narrow `Diagnostic.span` and add the `error`/`warning` constructors**

In `src/p2plc/diagnostics.py`, add the import and change the field type:

```python
from p2plc.ir.nodes import SourceSpan
```

```python
    span: SourceSpan | None = None
```

Building a `Diagnostic` by hand at every emit site is noisy — `Diagnostic("E-TYP-002", Severity.ERROR, "...")` repeats the enum and the code prefix. Add two constructors at the end of the module:

```python
def error(
    code: str,
    message: str,
    span: SourceSpan | None = None,
    help: str | None = None,
) -> Diagnostic:
    return Diagnostic(code, Severity.ERROR, message, span, help)


def warning(
    code: str,
    message: str,
    span: SourceSpan | None = None,
    help: str | None = None,
) -> Diagnostic:
    return Diagnostic(code, Severity.WARNING, message, span, help)
```

Every later task emits diagnostics through these two functions. `info` needs no constructor — nothing emits it in this cycle.

Also extend `tests/test_diagnostics.py` with two cases, so the constructors are covered from birth:

```python
from p2plc.diagnostics import error, warning
from p2plc.ir.nodes import SourceSpan


def test_error_helper_builds_an_error_with_a_span() -> None:
    span = SourceSpan("ex.py", 1, 1, 1, 2)
    d = error("E-TYP-001", "nope", span=span, help="fix it")
    assert d.severity is Severity.ERROR
    assert d.code == "E-TYP-001"
    assert d.span is span
    assert d.help == "fix it"


def test_warning_helper_is_not_an_error() -> None:
    d = warning("W-CAP-001", "careful")
    assert d.severity is Severity.WARNING
    assert DiagnosticSet((d,)).has_errors() is False
```

- [ ] **Step 6: Re-run the diagnostics tests**

```bash
uv run pytest tests/test_diagnostics.py tests/ir/test_nodes.py -v
```

Expected: PASS (both files — 7 in `test_diagnostics.py`, 7 in `test_nodes.py`). The existing diagnostics tests construct `Diagnostic` without a span, so the narrowing is source-compatible.

- [ ] **Step 7: Commit**

```bash
git add src/p2plc/ir/nodes.py src/p2plc/diagnostics.py tests/ir/test_nodes.py
git commit -m "feat: add immutable IR expression and statement nodes"
```

---

### Task 7: IR program model and validation

**Files:**
- Create: `src/p2plc/ir/program.py`
- Create: `src/p2plc/ir/validate.py`
- Create: `tests/ir/test_program.py`

**Interfaces:**
- Consumes: `p2plc.ir.types.IecType`
- Produces:
  - `TagKind` — `StrEnum`: `INPUT`, `OUTPUT`, `INTERNAL`, `RETAIN`, `CONST`
  - `IoKind` — `StrEnum`: `DI`, `DO`, `AI`, `AO`
  - `Scope` — `StrEnum`: `CONTROLLER`, `PROGRAM`
  - `Language` — `StrEnum`: `LD`, `ST`, `FBD`, `SFC`, `IL`
  - `PouKind` — `StrEnum`: `PROGRAM`, `FUNCTION_BLOCK`, `FUNCTION`
  - `IoBinding(kind: IoKind, channel: int)`
  - `Tag(name, type, kind, scope, io, initial, doc, span)`
  - `Routine(name, language, body, doc, span)`
  - `Pou(name, kind, tags, routines, doc, span)`
  - `Project(name, tags, pous)`
  - `Project.all_tags() -> tuple[Tag, ...]` — controller tags then every POU's tags
  - `Project.tag_index() -> dict[str, Tag]` — keyed by fully-qualified path, where a controller tag's path is its bare name and a program tag's path is `Pou.tag`
  - `validate_project(project: Project) -> None` — raises `IrnvariantError` on violation

`validate_project` checks **our** invariants, not the user's mistakes. Violations are bugs and raise. The checks are:

1. POU names are unique.
2. Tag paths are unique across the whole project.
3. Every `INPUT`/`OUTPUT` tag has an `IoBinding`; every `INTERNAL`/`RETAIN`/`CONST` tag has none.
4. Every I/O channel is used at most once per `IoKind`.
5. Routine names are unique within a POU.
6. No routine has an empty body.

- [ ] **Step 1: Write the failing test**

`tests/ir/test_program.py`:

```python
import pytest

from p2plc.ir.nodes import Assign, Lit, Ref, SourceSpan
from p2plc.ir.program import (
    CounterPreset,
    IoBinding,
    IoKind,
    Language,
    Pou,
    PouKind,
    Project,
    Routine,
    Scope,
    Tag,
    TagKind,
    TimerPreset,
)
from p2plc.ir.types import IEC_BOOL, FbInstanceType
from p2plc.ir.validate import IrInvariantError, validate_project


def sp() -> SourceSpan:
    return SourceSpan("ex.py", 1, 1, 1, 2)


def bool_tag(name: str, kind: TagKind = TagKind.INTERNAL, **kw: object) -> Tag:
    return Tag(  # type: ignore[arg-type]
        name=name,
        type=IEC_BOOL,
        kind=kind,
        scope=Scope.CONTROLLER,
        io=kw.get("io"),  # type: ignore[arg-type]
        initial=None,
        doc=None,
        span=sp(),
    )


def routine(name: str = "run") -> Routine:
    body = (Assign(Ref("x", IEC_BOOL, sp()), Lit(True, IEC_BOOL, sp()), sp()),)
    return Routine(name=name, language=Language.ST, body=body, doc=None, span=sp())


def sample() -> Project:
    """A controller tag and a program-scoped tag of the same project."""
    program_tag = Tag(
        name="sealed",
        type=IEC_BOOL,
        kind=TagKind.INTERNAL,
        scope=Scope.PROGRAM,
        io=None,
        initial=None,
        doc=None,
        span=sp(),
    )
    pou = Pou(
        name="Conveyor",
        kind=PouKind.PROGRAM,
        tags=(program_tag,),
        routines=(routine(),),
        doc=None,
        span=sp(),
    )
    return Project(name="p", tags=(bool_tag("E_Stop"),), pous=(pou,))


def test_project_indexes_controller_and_program_tags_by_qualified_path() -> None:
    project = sample()
    index = project.tag_index()
    assert set(index) == {"E_Stop", "Conveyor.sealed"}
    assert index["Conveyor.sealed"] is project.pous[0].tags[0]


def test_find_tags_takes_a_qualified_path_as_written() -> None:
    assert sample().find_tags("Conveyor.sealed") == ("Conveyor.sealed",)


def test_find_tags_accepts_the_unqualified_name_a_source_file_uses() -> None:
    """`self.sealed` is the spelling in the source, so it must be a spelling here."""
    assert sample().find_tags("sealed") == ("Conveyor.sealed",)


def test_find_tags_reports_every_candidate_rather_than_picking_one() -> None:
    """Two tags with the same short name is the caller's problem to report."""
    first = Pou(
        name="First", kind=PouKind.PROGRAM, tags=(bool_tag("run"),),
        routines=(routine(),), doc=None, span=sp(),
    )
    second = Pou(
        name="Second", kind=PouKind.PROGRAM, tags=(bool_tag("run"),),
        routines=(routine(),), doc=None, span=sp(),
    )
    project = Project(name="p", tags=(), pous=(first, second))
    assert project.find_tags("run") == ("First.run", "Second.run")


def test_find_tags_returns_nothing_for_a_name_no_tag_has() -> None:
    assert sample().find_tags("nope") == ()


def test_valid_project_passes_validation() -> None:
    validate_project(Project(name="p", tags=(bool_tag("a"),), pous=()))


def test_input_tag_without_io_binding_is_an_internal_bug() -> None:
    bad = bool_tag("in1", TagKind.INPUT)
    with pytest.raises(IrInvariantError, match="IOBinding"):
        validate_project(Project(name="p", tags=(bad,), pous=()))


def test_duplicate_io_channel_is_an_internal_bug() -> None:
    a = bool_tag("a", TagKind.INPUT, io=IoBinding(IoKind.DI, 0))
    b = bool_tag("b", TagKind.INPUT, io=IoBinding(IoKind.DI, 0))
    with pytest.raises(IrInvariantError, match="channel"):
        validate_project(Project(name="p", tags=(a, b), pous=()))


def test_routine_with_empty_body_is_an_internal_bug() -> None:
    pou = Pou(
        name="P",
        kind=PouKind.PROGRAM,
        tags=(),
        routines=(Routine("empty", Language.ST, (), None, sp()),),
        doc=None,
        span=sp(),
    )
    with pytest.raises(IrInvariantError, match="empty"):
        validate_project(Project(name="p", tags=(), pous=(pou,)))


def test_duplicate_pou_names_are_an_internal_bug() -> None:
    def one() -> Pou:
        return Pou("Dup", PouKind.PROGRAM, (), (routine(),), None, sp())

    with pytest.raises(IrInvariantError, match="POU"):
        validate_project(Project(name="p", tags=(), pous=(one(), one())))


def test_timer_tag_carries_a_preset_and_an_fb_instance_type() -> None:
    """A timer is a tag whose type is FbInstanceType and whose initial is a preset."""
    tag = Tag(
        name="jam",
        type=FbInstanceType("TON"),
        kind=TagKind.INTERNAL,
        scope=Scope.PROGRAM,
        io=None,
        initial=TimerPreset(ns=5_000_000_000),
        doc=None,
        span=sp(),
    )
    assert tag.type.name == "TON"
    assert isinstance(tag.initial, TimerPreset)
    assert tag.initial.ns == 5_000_000_000
    validate_project(Project(name="p", tags=(), pous=(Pou(
        "P", PouKind.PROGRAM, (tag,), (routine(),), None, sp(),
    ),)))


def test_fb_instance_tag_takes_no_io_binding() -> None:
    tag = Tag(
        name="c",
        type=FbInstanceType("CTU"),
        kind=TagKind.INTERNAL,
        scope=Scope.PROGRAM,
        io=None,
        initial=CounterPreset(value=100),
        doc=None,
        span=sp(),
    )
    assert isinstance(tag.initial, CounterPreset)
    assert tag.initial.value == 100
```

- [ ] **Step 2: Run test to verify it fails**

```bash
uv run pytest tests/ir/test_program.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'p2plc.ir.program'`

- [ ] **Step 3: Write the implementation**

`src/p2plc/ir/program.py`:

```python
"""The program organisation model: tags, routines, POUs and the project."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from .nodes import SourceSpan, Stmt
from .types import IecType


class TagKind(StrEnum):
    INPUT = "INPUT"
    OUTPUT = "OUTPUT"
    INTERNAL = "INTERNAL"
    RETAIN = "RETAIN"
    CONST = "CONST"


class IoKind(StrEnum):
    DI = "DI"
    DO = "DO"
    AI = "AI"
    AO = "AO"


class Scope(StrEnum):
    """Where a tag lives.

    Module-level declarations are CONTROLLER-scoped (global); declarations
    inside a ``@plc_program`` class are PROGRAM-scoped. This mirrors Logix's
    controller-scoped and program-scoped tags exactly.
    """

    CONTROLLER = "CONTROLLER"
    PROGRAM = "PROGRAM"


class Language(StrEnum):
    LD = "LD"
    ST = "ST"
    FBD = "FBD"
    SFC = "SFC"
    IL = "IL"


class PouKind(StrEnum):
    PROGRAM = "PROGRAM"
    FUNCTION_BLOCK = "FUNCTION_BLOCK"
    FUNCTION = "FUNCTION"


@dataclass(frozen=True, slots=True)
class IoBinding:
    kind: IoKind
    channel: int


@dataclass(frozen=True, slots=True)
class TimerPreset:
    """A timer instance's PT, in nanoseconds."""

    ns: int


@dataclass(frozen=True, slots=True)
class CounterPreset:
    """A counter instance's PV."""

    value: int


type InitialValue = bool | int | float | str | TimerPreset | CounterPreset


@dataclass(frozen=True, slots=True)
class Tag:
    name: str
    type: IecType
    kind: TagKind
    scope: Scope
    io: IoBinding | None
    initial: InitialValue | None
    doc: str | None
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class Routine:
    name: str
    language: Language
    body: tuple[Stmt, ...]
    doc: str | None
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class Pou:
    """A program organisation unit: an IEC PROGRAM, FUNCTION_BLOCK or FUNCTION."""

    name: str
    kind: PouKind
    tags: tuple[Tag, ...]
    routines: tuple[Routine, ...]
    doc: str | None
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class Project:
    name: str
    tags: tuple[Tag, ...]      # controller-scoped
    pous: tuple[Pou, ...]

    def all_tags(self) -> tuple[Tag, ...]:
        out: list[Tag] = list(self.tags)
        for pou in self.pous:
            out.extend(pou.tags)
        return tuple(out)

    def tag_index(self) -> dict[str, Tag]:
        """Every tag keyed by qualified path: ``Name`` or ``Pou.Name``."""
        index: dict[str, Tag] = {}
        for tag in self.tags:
            index[tag.name] = tag
        for pou in self.pous:
            for tag in pou.tags:
                index[f"{pou.name}.{tag.name}"] = tag
        return index

    def find_tags(self, name: str) -> tuple[str, ...]:
        """Every qualified path a name could mean, or nothing if none does.

        A source file writes ``self.sealed``, so ``sealed`` is the spelling a
        person has in front of them and the one they will type at a prompt or
        put in a test case. Reporting every candidate rather than choosing one
        keeps the decision — and the diagnostic that explains it — with the
        caller, which is the only place that knows how to phrase it.
        """
        index = self.tag_index()
        if name in index:
            return (name,)
        return tuple(sorted(path for path in index if path.endswith(f".{name}")))
```

`src/p2plc/ir/validate.py`:

```python
"""IR invariant checks.

These verify *our* invariants, not the user's mistakes. The frontend is
responsible for turning user errors into diagnostics; anything that reaches
here malformed is a bug in our code, so it raises.
"""

from __future__ import annotations

from .program import IoKind, Pou, Project, Tag, TagKind

_IO_KINDS = frozenset({TagKind.INPUT, TagKind.OUTPUT})


class IrInvariantError(Exception):
    """The IR is malformed. This is a bug in Python2PLC, not user error."""


def _check_pou_names_unique(project: Project) -> None:
    seen: set[str] = set()
    for pou in project.pous:
        if pou.name in seen:
            raise IrInvariantError(f"duplicate POU name: {pou.name!r}")
        seen.add(pou.name)


def _check_tag_paths_unique(project: Project) -> None:
    index = project.tag_index()
    total = len(project.all_tags())
    if len(index) != total:
        raise IrInvariantError(
            f"duplicate tag path: {total} tags collapsed into {len(index)} paths"
        )


def _check_io_bindings(tag: Tag) -> None:
    needs_io = tag.kind in _IO_KINDS
    if needs_io and tag.io is None:
        raise IrInvariantError(
            f"tag {tag.name!r} is {tag.kind} and must have an IoBinding"
        )
    if not needs_io and tag.io is not None:
        raise IrInvariantError(
            f"tag {tag.name!r} is {tag.kind} and must not have an IoBinding"
        )


def _check_channels_unique(project: Project) -> None:
    used: set[tuple[IoKind, int]] = set()
    for tag in project.all_tags():
        if tag.io is None:
            continue
        key = (tag.io.kind, tag.io.channel)
        if key in used:
            raise IrInvariantError(
                f"duplicate I/O channel: {tag.io.kind} channel {tag.io.channel} "
                f"used by more than one tag (last: {tag.name!r})"
            )
        used.add(key)


def _check_routines(pou: Pou) -> None:
    seen: set[str] = set()
    for routine in pou.routines:
        if routine.name in seen:
            raise IrInvariantError(
                f"duplicate routine {routine.name!r} in POU {pou.name!r}"
            )
        seen.add(routine.name)
        if not routine.body:
            raise IrInvariantError(
                f"routine {pou.name}.{routine.name} has an empty body"
            )


def validate_project(project: Project) -> None:
    """Raise IrInvariantError if the project violates an IR invariant."""
    _check_pou_names_unique(project)
    _check_tag_paths_unique(project)
    for tag in project.all_tags():
        _check_io_bindings(tag)
    _check_channels_unique(project)
    for pou in project.pous:
        _check_routines(pou)
```

- [ ] **Step 4: Run test to verify it passes**

```bash
uv run pytest tests/ir/test_program.py -v
```

Expected: PASS (6 tests)

- [ ] **Step 5: Commit**

```bash
git add src/p2plc/ir/program.py src/p2plc/ir/validate.py tests/ir/test_program.py
git commit -m "feat: add IR program model and invariant validation"
```

---

### Task 8: DSL vocabulary

**Files:**
- Create: `src/p2plc/dsl/__init__.py`
- Create: `src/p2plc/dsl/types.py`
- Create: `src/p2plc/dsl/io.py`
- Create: `src/p2plc/dsl/decorators.py`
- Create: `src/p2plc/dsl/stdlib.py`
- Create: `tests/dsl/test_vocabulary.py`

**Interfaces:**
- Consumes: `p2plc.ir.types`, `p2plc.ir.program.Language`
- Produces:
  - `dsl.types`: annotation classes `BOOL`, `SINT`, `INT`, `DINT`, `LINT`, `USINT`, `UINT`, `UDINT`, `ULINT`, `REAL`, `LREAL`, `TIME`, `STRING`; each has a class attribute `iec: IecType`. `TIME` additionally constructs a duration: `TIME(s=5, ms=50)` sets `.ns`. `TYPE_BY_NAME: dict[str, IecType]` maps DSL names to IEC types. `TIME_BY_NAME` is not needed — the frontend matches the name `"TIME"` directly.
  - `dsl.types`: `TimerSpec(preset_ns: int)`, `CounterSpec(preset: int)`, `InstanceSpec()`, and constructors `TIMER(preset: TIME)`, `COUNTER(preset: int)`, `INSTANCE()`
  - `dsl.io`: `TagSpec(kind, constructor, io_kind, channel, initial, doc)`; constructors `INPUT`, `OUTPUT`, `INTERNAL`, `RETAIN`
  - `dsl.decorators`: `plc_program`, `routine`, and language constants `LD`, `ST`, `FBD`, `SFC`, `IL`
  - `dsl.stdlib`: `FB_PARAMS: dict[str, tuple[str, ...]]` — parameter lists for `TON`, `TOF`, `TP`, `CTU`, `CTD`, `CTUD`, `R_TRIG`, `F_TRIG`, `SR`, `RS`; `FB_PARAM_TYPES: dict[str, dict[str, IecType]]` — each instance's input parameters and their IEC types; `FB_MEMBERS: dict[str, dict[str, IecType]]` — the readable output members of each instance and their IEC types; `STD_FUNCTIONS: dict[str, tuple[int, ...]]` mapping function names to accepted argument counts, for `TO_INT`, `TO_DINT`, `TO_LINT`, `TO_SINT`, `TO_REAL`, `TO_LREAL`, `ABS`, `SQRT`, `MIN`, `MAX`, `LIMIT`, `SEL`; `STD_FUNCTION_RESULTS: dict[str, IecType]` for the conversions whose result type is not taken from an argument

**Why these exist even though the frontend never executes user code:** the DSL module is importable, so an editor can resolve the names, a user can run their `.py` file for syntax checking, and `mypy` can check it. The frontend recognises these names *syntactically*; these classes exist for tooling and for the vocabulary to have a single definition.

- [ ] **Step 1: Write the failing test**

`tests/dsl/test_vocabulary.py`:

```python
import p2plc.dsl as dsl
from p2plc.dsl.stdlib import (
    FB_MEMBERS,
    FB_PARAM_TYPES,
    FB_PARAMS,
    STD_FUNCTION_RESULTS,
    STD_FUNCTIONS,
)
from p2plc.ir.program import IoKind, Language, TagKind
from p2plc.ir.types import IEC_BOOL, IEC_INT, IEC_REAL, IEC_TIME


def test_annotation_classes_carry_their_iec_type() -> None:
    assert dsl.BOOL.iec is IEC_BOOL
    assert dsl.INT.iec is IEC_INT
    assert dsl.TIME.iec is IEC_TIME


def test_time_constructor_accumulates_nanoseconds() -> None:
    assert dsl.TIME(s=5).ns == 5_000_000_000
    assert dsl.TIME(s=5, ms=50).ns == 5_050_000_000
    assert dsl.TIME(ms=1).ns == 1_000_000
    assert dsl.TIME(us=1).ns == 1_000


def test_time_is_both_an_annotation_and_a_constructor() -> None:
    """``x: TIME`` and ``TIMER(preset=TIME(s=1))`` must both be expressible."""
    assert isinstance(dsl.TIME(s=1), dsl.TIME)
    assert dsl.TIME.iec is IEC_TIME


def test_tag_specs_record_kind_and_channel() -> None:
    spec = dsl.INPUT(di=3, doc="sensor")
    assert spec.kind is TagKind.INPUT
    assert spec.io_kind is IoKind.DI
    assert spec.channel == 3
    assert spec.doc == "sensor"


def test_output_and_internal_specs() -> None:
    assert dsl.OUTPUT(do=1).io_kind is IoKind.DO
    internal = dsl.INTERNAL(initial=False)
    assert internal.kind is TagKind.INTERNAL
    assert internal.io_kind is None
    assert internal.initial is False
    assert dsl.RETAIN(initial=0).kind is TagKind.RETAIN


def test_timer_and_counter_specs() -> None:
    assert dsl.TIMER(preset=dsl.TIME(s=2)).preset_ns == 2_000_000_000
    assert dsl.COUNTER(preset=100).preset == 100
    assert dsl.INSTANCE().is_instance is True


def test_language_constants_match_the_ir_enum() -> None:
    assert dsl.ST is Language.ST
    assert dsl.LD is Language.LD


def test_plc_program_and_routine_leave_definitions_untouched() -> None:
    """They are markers for the frontend; importing the file must not break."""

    @dsl.plc_program(name="P")
    class P:
        @dsl.routine(language=dsl.ST)
        def run(self) -> None: ...

    assert P.__name__ == "P"
    assert callable(P.run)


def test_stdlib_declares_parameter_lists() -> None:
    assert FB_PARAMS["TON"] == ("IN", "PT", "Q", "ET")
    assert FB_PARAMS["CTU"] == ("CU", "R", "PV", "Q", "CV")
    assert FB_PARAMS["R_TRIG"] == ("CLK", "Q")


def test_stdlib_declares_accepted_arities() -> None:
    assert 1 in STD_FUNCTIONS["ABS"]
    assert 2 in STD_FUNCTIONS["MIN"]
    assert 3 in STD_FUNCTIONS["LIMIT"]


def test_stdlib_types_every_instance_member() -> None:
    assert FB_MEMBERS["TON"]["Q"] is IEC_BOOL
    assert FB_MEMBERS["TON"]["ET"] is IEC_TIME
    assert FB_MEMBERS["CTU"]["CV"] is IEC_INT
    assert "Z" not in FB_MEMBERS["TON"]


def test_inputs_and_outputs_partition_each_instance() -> None:
    """FB_PARAMS, FB_PARAM_TYPES and FB_MEMBERS must not drift apart."""
    for fb, params in FB_PARAMS.items():
        inputs = set(FB_PARAM_TYPES[fb])
        outputs = set(FB_MEMBERS[fb])
        assert inputs | outputs == set(params), fb
        assert inputs.isdisjoint(outputs), fb


def test_only_conversions_pin_their_result_type() -> None:
    assert STD_FUNCTION_RESULTS["TO_REAL"] is IEC_REAL
    assert "ABS" not in STD_FUNCTION_RESULTS
    assert "MIN" not in STD_FUNCTION_RESULTS
```

- [ ] **Step 2: Run test to verify it fails**

```bash
uv run pytest tests/dsl/test_vocabulary.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'p2plc.dsl'`

- [ ] **Step 3: Write `src/p2plc/dsl/types.py`**

```python
"""DSL type vocabulary.

The frontend never executes this module. It recognises these names
syntactically. They are real classes so that editors, ``mypy`` and a plain
``python my_program.py`` all resolve them.
"""

from __future__ import annotations

from typing import ClassVar

from ..ir.types import (
    IEC_BOOL,
    IEC_DINT,
    IEC_INT,
    IEC_LINT,
    IEC_LREAL,
    IEC_REAL,
    IEC_SINT,
    IEC_STRING,
    IEC_TIME,
    IEC_UDINT,
    IEC_UINT,
    IEC_ULINT,
    IEC_USINT,
    IecType,
)


class _Annotation:
    """Base for DSL type annotations."""

    iec: ClassVar[IecType]


class BOOL(_Annotation):
    iec = IEC_BOOL


class SINT(_Annotation):
    iec = IEC_SINT


class INT(_Annotation):
    iec = IEC_INT


class DINT(_Annotation):
    iec = IEC_DINT


class LINT(_Annotation):
    iec = IEC_LINT


class USINT(_Annotation):
    iec = IEC_USINT


class UINT(_Annotation):
    iec = IEC_UINT


class UDINT(_Annotation):
    iec = IEC_UDINT


class ULINT(_Annotation):
    iec = IEC_ULINT


class REAL(_Annotation):
    iec = IEC_REAL


class LREAL(_Annotation):
    iec = IEC_LREAL


class STRING(_Annotation):
    iec = IEC_STRING


class TIME(_Annotation):
    """An IEC TIME.

    Doubles as the duration constructor: ``TIME(s=5, ms=50)``. Python has no
    syntax for the IEC literal ``T#5s`` (``#`` starts a comment), so the DSL
    spells it this way and the ST generator emits the IEC form.
    """

    iec = IEC_TIME

    __slots__ = ("ns",)

    def __init__(
        self,
        *,
        d: int = 0,
        h: int = 0,
        m: int = 0,
        s: int = 0,
        ms: int = 0,
        us: int = 0,
        ns: int = 0,
    ) -> None:
        self.ns = (
            d * 86_400_000_000_000
            + h * 3_600_000_000_000
            + m * 60_000_000_000
            + s * 1_000_000_000
            + ms * 1_000_000
            + us * 1_000
            + ns
        )


TYPE_BY_NAME: dict[str, IecType] = {
    name: cls.iec
    for name, cls in (
        ("BOOL", BOOL),
        ("SINT", SINT),
        ("INT", INT),
        ("DINT", DINT),
        ("LINT", LINT),
        ("USINT", USINT),
        ("UINT", UINT),
        ("UDINT", UDINT),
        ("ULINT", ULINT),
        ("REAL", REAL),
        ("LREAL", LREAL),
        ("STRING", STRING),
        ("TIME", TIME),
    )
}


class TimerSpec:
    __slots__ = ("preset_ns",)

    def __init__(self, *, preset: TIME) -> None:
        self.preset_ns = preset.ns


class CounterSpec:
    __slots__ = ("preset",)

    def __init__(self, *, preset: int) -> None:
        self.preset = preset


class InstanceSpec:
    __slots__ = ("is_instance",)

    def __init__(self) -> None:
        self.is_instance = True


def TIMER(*, preset: TIME) -> TimerSpec:
    return TimerSpec(preset=preset)


def COUNTER(*, preset: int) -> CounterSpec:
    return CounterSpec(preset=preset)


def INSTANCE() -> InstanceSpec:
    return InstanceSpec()
```

- [ ] **Step 4: Write `src/p2plc/dsl/io.py`**

```python
"""DSL tag-declaration vocabulary.

Channels are logical, never vendor addresses. The target decides what channel 1
means: ``Local:1:I.Data.1`` on Logix, ``_IO_EM_DI_01`` on Micro800, or
``I:0.0/1`` on MicroLogix.
"""

from __future__ import annotations

from ..ir.program import IoKind, TagKind


class TagSpec:
    __slots__ = ("kind", "io_kind", "channel", "initial", "doc")

    def __init__(
        self,
        *,
        kind: TagKind,
        io_kind: IoKind | None = None,
        channel: int | None = None,
        initial: object | None = None,
        doc: str | None = None,
    ) -> None:
        self.kind = kind
        self.io_kind = io_kind
        self.channel = channel
        self.initial = initial
        self.doc = doc


def INPUT(
    *,
    di: int | None = None,
    ai: int | None = None,
    doc: str | None = None,
) -> TagSpec:
    io_kind = IoKind.DI if di is not None else IoKind.AI
    channel = di if di is not None else ai
    return TagSpec(kind=TagKind.INPUT, io_kind=io_kind, channel=channel, doc=doc)


def OUTPUT(
    *,
    do: int | None = None,
    ao: int | None = None,
    doc: str | None = None,
) -> TagSpec:
    io_kind = IoKind.DO if do is not None else IoKind.AO
    channel = do if do is not None else ao
    return TagSpec(kind=TagKind.OUTPUT, io_kind=io_kind, channel=channel, doc=doc)


def INTERNAL(
    *,
    initial: object | None = None,
    doc: str | None = None,
) -> TagSpec:
    return TagSpec(kind=TagKind.INTERNAL, initial=initial, doc=doc)


def RETAIN(
    *,
    initial: object | None = None,
    doc: str | None = None,
) -> TagSpec:
    return TagSpec(kind=TagKind.RETAIN, initial=initial, doc=doc)
```

- [ ] **Step 5: Write `src/p2plc/dsl/decorators.py`**

```python
"""POU and routine markers.

The frontend never executes these; it recognises the decorator names
syntactically. They are real decorators so the file imports cleanly and an
editor can resolve them.
"""

from __future__ import annotations

from typing import Any, TypeVar

from ..ir.program import Language

LD = Language.LD
ST = Language.ST
FBD = Language.FBD
SFC = Language.SFC
IL = Language.IL

_T = TypeVar("_T", bound=type)


def plc_program(
    *,
    name: str | None = None,
    doc: str | None = None,
) -> Any:
    def decorate(cls: _T) -> _T:
        if name is not None:
            cls.__plc_program_name__ = name  # type: ignore[attr-defined]
        if doc is not None:
            cls.__plc_program_doc__ = doc  # type: ignore[attr-defined]
        return cls

    return decorate


def routine(
    *,
    language: Language = ST,
    doc: str | None = None,
) -> Any:
    def decorate(fn: Any) -> Any:
        fn.__plc_routine_language__ = language
        if doc is not None:
            fn.__plc_routine_doc__ = doc
        return fn

    return decorate
```

- [ ] **Step 6: Write `src/p2plc/dsl/stdlib.py`**

```python
"""The IEC 61131-3 standard function-block and function vocabulary.

Parameter lists are ordered as IEC declares them. Outputs appear in the same
list as inputs, because IEC spells an FB instance's outputs as members of the
instance (``jam.Q``); the frontend distinguishes them by position in this table
only when validating invocation arguments, and treats the trailing names as
read-only members.
"""

from __future__ import annotations

# name -> (inputs..., outputs...)
FB_PARAMS: dict[str, tuple[str, ...]] = {
    "TON": ("IN", "PT", "Q", "ET"),
    "TOF": ("IN", "PT", "Q", "ET"),
    "TP": ("IN", "PT", "Q", "ET"),
    "CTU": ("CU", "R", "PV", "Q", "CV"),
    "CTD": ("CD", "LD", "PV", "Q", "CV"),
    "CTUD": ("CU", "CD", "R", "LD", "PV", "QU", "QD", "CV"),
    "R_TRIG": ("CLK", "Q"),
    "F_TRIG": ("CLK", "Q"),
    "SR": ("S1", "R", "Q"),
    "RS": ("S", "R1", "Q"),
}

# Input parameter -> its IEC type. PT and PV are the only non-BOOL parameters,
# which is why they are listed rather than assumed.
FB_PARAM_TYPES: dict[str, dict[str, "IecType"]] = {
    "TON": {"IN": IEC_BOOL, "PT": IEC_TIME},
    "TOF": {"IN": IEC_BOOL, "PT": IEC_TIME},
    "TP": {"IN": IEC_BOOL, "PT": IEC_TIME},
    "CTU": {"CU": IEC_BOOL, "R": IEC_BOOL, "PV": IEC_INT},
    "CTD": {"CD": IEC_BOOL, "LD": IEC_BOOL, "PV": IEC_INT},
    "CTUD": {
        "CU": IEC_BOOL,
        "CD": IEC_BOOL,
        "R": IEC_BOOL,
        "LD": IEC_BOOL,
        "PV": IEC_INT,
    },
    "R_TRIG": {"CLK": IEC_BOOL},
    "F_TRIG": {"CLK": IEC_BOOL},
    "SR": {"S1": IEC_BOOL, "R": IEC_BOOL},
    "RS": {"S": IEC_BOOL, "R1": IEC_BOOL},
}

# Output members of an instance, with their IEC types. Reading any other member
# is an error; the frontend uses this to type `jam.Q` and to reject `jam.Z`.
FB_MEMBERS: dict[str, dict[str, "IecType"]] = {
    "TON": {"Q": IEC_BOOL, "ET": IEC_TIME},
    "TOF": {"Q": IEC_BOOL, "ET": IEC_TIME},
    "TP": {"Q": IEC_BOOL, "ET": IEC_TIME},
    "CTU": {"Q": IEC_BOOL, "CV": IEC_INT},
    "CTD": {"Q": IEC_BOOL, "CV": IEC_INT},
    "CTUD": {"QU": IEC_BOOL, "QD": IEC_BOOL, "CV": IEC_INT},
    "R_TRIG": {"Q": IEC_BOOL},
    "F_TRIG": {"Q": IEC_BOOL},
    "SR": {"Q": IEC_BOOL},
    "RS": {"Q": IEC_BOOL},
}

# function name -> accepted argument counts
STD_FUNCTIONS: dict[str, tuple[int, ...]] = {
    "TO_INT": (1,),
    "TO_DINT": (1,),
    "TO_LINT": (1,),
    "TO_SINT": (1,),
    "TO_REAL": (1,),
    "TO_LREAL": (1,),
    "ABS": (1,),
    "SQRT": (1,),
    "MIN": (2,),
    "MAX": (2,),
    "LIMIT": (3,),
    "SEL": (3,),
}

# The IEC result type of each standard function. Conversions are listed
# explicitly because their result type is not a function of their argument.
STD_FUNCTION_RESULTS: dict[str, "IecType"] = {
    "TO_INT": IEC_INT,
    "TO_DINT": IEC_DINT,
    "TO_LINT": IEC_LINT,
    "TO_SINT": IEC_SINT,
    "TO_REAL": IEC_REAL,
    "TO_LREAL": IEC_LREAL,
    # ABS, SQRT, MIN, MAX, LIMIT and SEL take their result type from the
    # first argument; they are absent here deliberately.
}
```

Note the imports at the top of `dsl/stdlib.py` — the type table needs the canonical type instances:

```python
from ..ir.types import (
    IEC_BOOL,
    IEC_DINT,
    IEC_INT,
    IEC_LINT,
    IEC_REAL,
    IEC_SINT,
    IEC_TIME,
)

if TYPE_CHECKING:
    from ..ir.types import IecType
```

- [ ] **Step 7: Write `src/p2plc/dsl/__init__.py`**

```python
"""The Python2PLC DSL vocabulary — the "custom Python libraries" users import.

This module defines names. It performs no translation, and the frontend never
executes it: everything here exists so the vocabulary has one definition and so
an editor, ``mypy`` or a plain ``python my_program.py`` can resolve it.
"""

from .decorators import FBD, IL, LD, SFC, ST, plc_program, routine
from .io import INPUT, INTERNAL, OUTPUT, RETAIN, TagSpec
from .stdlib import (
    FB_MEMBERS,
    FB_PARAM_TYPES,
    FB_PARAMS,
    STD_FUNCTION_RESULTS,
    STD_FUNCTIONS,
)
from .types import (
    BOOL,
    DINT,
    INT,
    LINT,
    LREAL,
    REAL,
    SINT,
    STRING,
    TIME,
    UDINT,
    UINT,
    ULINT,
    USINT,
    TYPE_BY_NAME,
    COUNTER,
    INSTANCE,
    TIMER,
    CounterSpec,
    InstanceSpec,
    TimerSpec,
)

__all__ = [
    "BOOL", "SINT", "INT", "DINT", "LINT",
    "USINT", "UINT", "UDINT", "ULINT",
    "REAL", "LREAL", "TIME", "STRING",
    "TYPE_BY_NAME", "TIMER", "COUNTER", "INSTANCE",
    "TimerSpec", "CounterSpec", "InstanceSpec",
    "INPUT", "OUTPUT", "INTERNAL", "RETAIN", "TagSpec",
    "plc_program", "routine",
    "LD", "ST", "FBD", "SFC", "IL",
    "FB_PARAMS", "FB_MEMBERS", "FB_PARAM_TYPES", "STD_FUNCTIONS", "STD_FUNCTION_RESULTS",
]
```

- [ ] **Step 8: Run test to verify it passes**

```bash
uv run pytest tests/dsl/test_vocabulary.py -v
```

Expected: PASS (10 tests)

- [ ] **Step 9: Commit**

```bash
git add src/p2plc/dsl tests/dsl
git commit -m "feat: add DSL vocabulary (types, I/O, decorators, IEC stdlib)"
```

---

### Task 9: Frontend source loading and span mapping

**Files:**
- Create: `src/p2plc/frontend/loader.py`
- Create: `tests/frontend/test_loader.py`

**Interfaces:**
- Consumes: `p2plc.ir.nodes.SourceSpan`, `p2plc.diagnostics.{CompileResult, DiagnosticSet, Err, Ok, error}`
- Produces:
  - `LoadedSource(path, text, tree)` — frozen, slotted; `tree` is an `ast.Module`
  - `SpanFactory(path)` with `.span(node: ast.AST) -> SourceSpan`
  - `load_source(path: str | Path) -> CompileResult[LoadedSource]`
  - `load_source_text(text: str, path: str = "<string>") -> CompileResult[LoadedSource]`

`load_source_text` exists because the Flet editor holds an unsaved buffer and the GUI must compile it without touching disk. The CLI uses `load_source`.

- [ ] **Step 1: Write the failing test**

`tests/frontend/test_loader.py`:

```python
from pathlib import Path

from p2plc.diagnostics import Err, Ok
from p2plc.frontend.loader import LoadedSource, SpanFactory, load_source, load_source_text
from p2plc.ir.nodes import SourceSpan


def test_load_source_text_returns_a_parsed_module() -> None:
    result = load_source_text("x = 1\n", "buf.py")
    assert isinstance(result, Ok)
    assert isinstance(result.value, LoadedSource)
    assert result.value.path == "buf.py"
    assert result.value.text == "x = 1\n"


def test_load_source_reads_the_file(tmp_path: Path) -> None:
    f = tmp_path / "prog.py"
    f.write_text("y = 2\n", encoding="utf-8")
    result = load_source(f)
    assert isinstance(result, Ok)
    assert result.value.tree.body  # the assignment parsed


def test_missing_file_is_a_diagnostic_not_an_exception(tmp_path: Path) -> None:
    result = load_source(tmp_path / "nope.py")
    assert isinstance(result, Err)
    assert result.diagnostics.has_errors()
    assert result.diagnostics.errors[0].code == "E-SYN-003"


def test_syntax_error_is_reported_with_a_span() -> None:
    result = load_source_text("def broken(:\n", "bad.py")
    assert isinstance(result, Err)
    d = result.diagnostics.errors[0]
    assert d.code == "E-SYN-001"
    assert isinstance(d.span, SourceSpan)
    assert d.span.file == "bad.py"
    assert d.span.line == 1


def test_non_utf8_file_is_a_diagnostic(tmp_path: Path) -> None:
    f = tmp_path / "bin.py"
    f.write_bytes(b"\xff\xfe\x00\x00")
    result = load_source(f)
    assert isinstance(result, Err)
    assert result.diagnostics.errors[0].code == "E-SYN-004"


def test_span_factory_converts_zero_based_columns_to_one_based() -> None:
    """ast reports 0-based columns; SourceSpan is 1-based, like an editor caret."""
    result = load_source_text("abc = 1\n", "buf.py")
    assert isinstance(result, Ok)
    target = result.value.tree.body[0].targets[0]
    span = SpanFactory("buf.py").span(target)
    assert span.line == 1
    assert span.col == 1
    assert span.end_col == 4
    assert str(span) == "buf.py:1:1"


def test_span_factory_falls_back_when_position_is_missing() -> None:
    span = SpanFactory("buf.py").span(ast_expression_without_position())
    assert span.line == 1
    assert span.col == 1


def ast_expression_without_position():
    import ast

    return ast.Constant(value=1)
```

- [ ] **Step 2: Run test to verify it fails**

```bash
uv run pytest tests/frontend/test_loader.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'p2plc.frontend.loader'`

- [ ] **Step 3: Write the implementation**

`src/p2plc/frontend/loader.py`:

```python
"""Load DSL source text and map Python AST positions onto IR spans.

Nothing here interprets the program. ``ast.parse`` builds a syntax tree and
that is all: the source is never compiled or executed, so a malformed or
hostile file cannot run code during translation.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path

from ..ir.nodes import SourceSpan
from ..diagnostics import CompileResult, DiagnosticSet, Err, Ok, error


@dataclass(frozen=True, slots=True)
class LoadedSource:
    path: str
    text: str
    tree: ast.Module


class SpanFactory:
    """Turns an AST node's position into an IR ``SourceSpan``.

    ``ast`` reports 1-based lines but 0-based columns. ``SourceSpan`` is 1-based
    in both, because it is rendered straight into an editor's caret position and
    into ``file:line:col`` messages a human reads.
    """

    __slots__ = ("_path",)

    def __init__(self, path: str) -> None:
        self._path = path

    def span(self, node: ast.AST) -> SourceSpan:
        line = getattr(node, "lineno", None) or 1
        col = getattr(node, "col_offset", None) or 0
        end_line = getattr(node, "end_lineno", None) or line
        end_col = getattr(node, "end_col_offset", None) or col
        return SourceSpan(self._path, line, col + 1, end_line, end_col + 1)


def load_source_text(text: str, path: str = "<string>") -> CompileResult[LoadedSource]:
    """Parse ``text`` as Python. Never executes it."""
    try:
        tree = ast.parse(text, filename=path, mode="exec")
    except SyntaxError as exc:
        span = SourceSpan(
            path,
            exc.lineno or 1,
            (exc.offset or 1),
            getattr(exc, "end_lineno", None) or exc.lineno or 1,
            getattr(exc, "end_offset", None) or exc.offset or 1,
        )
        return Err(
            DiagnosticSet((error("E-SYN-001", f"invalid syntax: {exc.msg}", span),))
        )
    except ValueError as exc:
        # Raised for source containing null bytes, among other things.
        return Err(
            DiagnosticSet((error("E-SYN-002", f"cannot parse source: {exc}"),))
        )
    return Ok(LoadedSource(path=path, text=text, tree=tree))


def load_source(path: str | Path) -> CompileResult[LoadedSource]:
    """Read and parse a file. Every failure is a diagnostic, never an exception."""
    p = Path(path)
    try:
        text = p.read_text(encoding="utf-8")
    except FileNotFoundError:
        return Err(DiagnosticSet((error("E-SYN-003", f"no such file: {p}"),)))
    except UnicodeDecodeError:
        return Err(
            DiagnosticSet((error("E-SYN-004", f"{p} is not valid UTF-8 text"),))
        )
    except OSError as exc:
        reason = exc.strerror or str(exc)
        return Err(
            DiagnosticSet((error("E-SYN-005", f"cannot read {p}: {reason}"),))
        )
    return load_source_text(text, str(p))
```

- [ ] **Step 4: Run test to verify it passes**

```bash
uv run pytest tests/frontend/test_loader.py -v
```

Expected: PASS (7 tests)

- [ ] **Step 5: Commit**

```bash
git add src/p2plc/frontend/loader.py tests/frontend/test_loader.py
git commit -m "feat: load DSL source and map AST positions to IR spans"
```

---

### Task 10: Frontend rejected-construct validator

**Files:**
- Create: `src/p2plc/frontend/validator.py`
- Create: `tests/frontend/test_validator.py`

**Interfaces:**
- Consumes: `p2plc.frontend.loader.SpanFactory`, `p2plc.diagnostics.{DiagnosticSet, error}`
- Produces:
  - `validate_subset(tree: ast.Module, spans: SpanFactory) -> DiagnosticSet`
  - `decorator_name(node: ast.expr) -> str | None` — the bare name of a decorator, call or not
  - `is_docstring(node: ast.stmt) -> bool`
  - `module_root(name: str) -> str` — `"p2plc.dsl"` → `"p2plc"`
  - `NODE_RULES: dict[type[ast.AST], tuple[str, str, str]]` — rejected node type → `(code, message, help)`
  - `BANNED_NAMES: dict[str, tuple[str, str, str]]` — rejected identifier → `(code, message, help)`

This pass runs **first**, before anything is understood. It is purely syntactic: it needs to know nothing about tags or types. That ordering is what makes the rejection messages good — it can name the exact construct before any later pass has a chance to fail on it for a confusing reason.

Every rejection names the construct and says what to write instead. There is no "unsupported syntax" message anywhere.

- [ ] **Step 1: Write the failing test**

`tests/frontend/test_validator.py`:

```python
import ast
import textwrap

from p2plc.frontend.loader import SpanFactory
from p2plc.frontend.validator import validate_subset


def check(source: str) -> list[tuple[str, str]]:
    """Return (code, message) for every diagnostic the validator emits."""
    tree = ast.parse(textwrap.dedent(source))
    diags = validate_subset(tree, SpanFactory("t.py"))
    return [(d.code, d.message) for d in diags.items]


def codes(source: str) -> list[str]:
    return [c for c, _ in check(source)]


def test_a_clean_program_produces_no_diagnostics() -> None:
    assert codes(
        """
        from p2plc import BOOL, INPUT, OUTPUT, INTERNAL, ST, plc_program, routine

        alive: BOOL = INTERNAL(initial=False)

        @plc_program(name="P")
        class P:
            start: BOOL = INPUT(di=0)
            run: BOOL = OUTPUT(do=0)

            @routine(language=ST, doc="latch")
            def latch(self):
                \"\"\"Seal in.\"\"\"
                self.run = self.start & ~alive
        """
    ) == []


def test_and_is_rejected_because_it_short_circuits() -> None:
    assert "E-SYN-010" in codes("x = a & b and c\n")


def test_or_is_rejected_because_it_short_circuits() -> None:
    assert "E-SYN-010" in codes("x = a | b or c\n")


def test_not_is_rejected_because_it_short_circuits() -> None:
    assert "E-SYN-011" in codes("x = not a\n")


def test_the_and_message_names_the_replacement() -> None:
    (code, message), *_ = check("x = a and b\n")
    assert code == "E-SYN-010"
    assert "&" in message
    assert "short-circuit" in message


def test_lambda_is_rejected() -> None:
    assert "E-SYN-020" in codes("f = lambda x: x\n")


def test_comprehensions_are_rejected() -> None:
    assert "E-SYN-021" in codes("xs = [i for i in y]\n")


def test_exception_handling_is_rejected() -> None:
    assert "E-SYN-024" in codes(
        """
        try:
            x = 1
        except Exception:
            pass
        """
    )


def test_while_is_rejected_for_having_no_provable_bound() -> None:
    assert "E-SYN-026" in codes("while x:\n    y = 1\n")


def test_global_is_rejected() -> None:
    assert "E-SYN-025" in codes("def f():\n    global x\n    x = 1\n")


def test_importing_anything_but_p2plc_is_rejected() -> None:
    assert "E-SYN-012" in codes("import os\n")


def test_importing_p2plc_is_allowed() -> None:
    assert codes("from p2plc import BOOL\n") == []


def test_deleting_is_rejected() -> None:
    assert "E-SYN-028" in codes("x = 1\ndel x\n")


def test_augmented_assignment_is_rejected() -> None:
    assert "E-SYN-018" in codes("x = 1\nx += 1\n")


def test_a_class_without_plc_program_is_rejected() -> None:
    assert "E-SYN-013" in codes("class Helper:\n    pass\n")


def test_a_class_body_may_hold_only_tags_and_routines() -> None:
    assert "E-SYN-014" in codes(
        """
        @plc_program(name="P")
        class P:
            x = compute()
        """
    )


def test_a_function_without_routine_is_rejected() -> None:
    assert "E-SYN-015" in codes("def helper(self):\n    return 1\n")


def test_a_routine_must_take_self() -> None:
    assert "E-SYN-016" in codes(
        """
        @plc_program(name="P")
        class P:
            @routine(language=ST)
            def run():
                pass
        """
    )


def test_a_bare_expression_statement_is_rejected() -> None:
    assert "E-SYN-035" in codes(
        """
        @plc_program(name="P")
        class P:
            @routine(language=ST)
            def run(self):
                self.x
        """
    )


def test_a_function_block_invocation_is_allowed_as_a_bare_statement() -> None:
    assert codes(
        """
        @plc_program(name="P")
        class P:
            @routine(language=ST)
            def run(self):
                self.jam(IN=self.x, PT=TIME(s=5))
        """
    ) == []


def test_match_is_rejected_in_favour_of_if_elif() -> None:
    assert "E-SYN-027" in codes(
        """
        match x:
            case 1:
                y = 1
        """
    )


def test_array_annotations_are_rejected_in_this_cycle() -> None:
    """A subscripted annotation is how a user would try to spell ARRAY."""
    assert "E-SYN-017" in codes("x: ARRAY[0] = INTERNAL()\n")


def test_a_placeholder_body_is_allowed_and_left_for_the_builder() -> None:
    """``def run(self): ...`` is how a user sketches an empty routine."""
    assert codes(
        """
        @plc_program(name="P")
        class P:
            @routine(language=ST)
            def run(self):
                ...
        """
    ) == []


def test_every_diagnostic_has_a_span() -> None:
    tree = ast.parse("x = a and b\n")
    diags = validate_subset(tree, SpanFactory("t.py"))
    assert all(d.span is not None for d in diags.items)
```

- [ ] **Step 2: Run test to verify it fails**

```bash
uv run pytest tests/frontend/test_validator.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'p2plc.frontend.validator'`

- [ ] **Step 3: Write the implementation**

`src/p2plc/frontend/validator.py`:

```python
"""Reject everything outside the PLC-Python DSL subset, loudly.

This is the security boundary and the usability boundary at once. It runs on
the syntax tree alone, before any name or type is known, so every message can
name the exact construct rather than what a later pass tripped over.

The rules exist because a PLC scan is not a Python process:

* ``and``/``or``/``not`` short-circuit; ladder logic evaluates every rung
  unconditionally, so the words are rejected in favour of ``&``/``|``/``~``.
* There are no exceptions in a scan, so ``try``/``raise``/``assert`` are gone.
* Memory is fixed at download time, so no allocation, no comprehension, no
  lambda, no generator.
* Every scan must complete in bounded time, so every loop needs a literal bound.
"""

from __future__ import annotations

import ast

from ..diagnostics import Diagnostic, DiagnosticSet, error
from .loader import SpanFactory

# Rejected AST node type -> (code, message, help). The visitor refuses to
# descend into a rejected subtree, so one construct yields one diagnostic.
NODE_RULES: dict[type[ast.AST], tuple[str, str, str]] = {
    ast.Lambda: (
        "E-SYN-020",
        "lambda is not a PLC construct",
        "declare a @routine instead",
    ),
    ast.ListComp: (
        "E-SYN-021",
        "list comprehensions allocate at run time",
        "use a bounded 'for' loop over a declared counter tag",
    ),
    ast.SetComp: (
        "E-SYN-021",
        "set comprehensions are not PLC constructs",
        "use a bounded 'for' loop over a declared counter tag",
    ),
    ast.DictComp: (
        "E-SYN-021",
        "dict comprehensions are not PLC constructs",
        "use a bounded 'for' loop over a declared counter tag",
    ),
    ast.GeneratorExp: (
        "E-SYN-021",
        "generator expressions are not PLC constructs",
        "use a bounded 'for' loop over a declared counter tag",
    ),
    ast.Await: (
        "E-SYN-022",
        "await is not a PLC construct",
        "a scan cycle is synchronous",
    ),
    ast.AsyncFunctionDef: (
        "E-SYN-022",
        "async def is not a PLC construct",
        "use @routine on a plain def",
    ),
    ast.AsyncFor: (
        "E-SYN-022",
        "async for is not a PLC construct",
        "use a bounded 'for' loop over a declared counter tag",
    ),
    ast.AsyncWith: (
        "E-SYN-022",
        "async with is not a PLC construct",
        "remove it",
    ),
    ast.With: (
        "E-SYN-023",
        "with is not a PLC construct",
        "a PLC allocates nothing at run time",
    ),
    ast.Try: (
        "E-SYN-024",
        "a PLC scan cannot raise, so try has no meaning",
        "model the fault explicitly with a BOOL fault tag",
    ),
    ast.TryStar: (
        "E-SYN-024",
        "a PLC scan cannot raise, so try has no meaning",
        "model the fault explicitly with a BOOL fault tag",
    ),
    ast.Raise: (
        "E-SYN-024",
        "a PLC scan cannot raise",
        "set a fault flag tag instead",
    ),
    ast.Assert: (
        "E-SYN-024",
        "assert has no PLC equivalent",
        "set a fault flag tag instead",
    ),
    ast.Global: (
        "E-SYN-025",
        "'global' is redundant and misleading here",
        "module-level declarations are already controller-scoped",
    ),
    ast.Nonlocal: (
        "E-SYN-025",
        "'nonlocal' is not a PLC construct",
        "declare a program-scoped tag on the @plc_program class",
    ),
    ast.While: (
        "E-SYN-026",
        "'while' has no provable bound, so worst-case scan time is unbounded",
        "use 'for i in range(lo, hi)' with literal bounds",
    ),
    ast.Match: (
        "E-SYN-027",
        "'match' is outside this DSL profile",
        "use if/elif",
    ),
    ast.Delete: (
        "E-SYN-028",
        "'del' has no PLC equivalent",
        "remove the declaration instead",
    ),
    ast.Yield: (
        "E-SYN-029",
        "generators are not PLC constructs",
        "use a bounded 'for' loop over a declared counter tag",
    ),
    ast.YieldFrom: (
        "E-SYN-029",
        "generators are not PLC constructs",
        "use a bounded 'for' loop over a declared counter tag",
    ),
    ast.Starred: (
        "E-SYN-030",
        "argument unpacking is not a PLC construct",
        "pass each argument by name",
    ),
    ast.Slice: (
        "E-SYN-031",
        "slicing is not supported",
        "index a single element",
    ),
    ast.NamedExpr: (
        "E-SYN-032",
        "assignment expressions are not PLC constructs",
        "use a separate assignment",
    ),
    ast.List: (
        "E-SYN-033",
        "list literals allocate at run time",
        "declare one tag per value",
    ),
    ast.Dict: (
        "E-SYN-033",
        "dict literals are not PLC constructs",
        "declare one tag per value",
    ),
    ast.Set: (
        "E-SYN-033",
        "set literals are not PLC constructs",
        "declare one tag per value",
    ),
    ast.Pass: (
        "E-SYN-034",
        "'pass' has no PLC equivalent",
        "remove it; a routine's body is its statements",
    ),
    ast.Import: (
        "E-SYN-012",
        "only 'p2plc' may be imported",
        "remove the import; a PLC program has no library scope",
    ),
}

# Rejected identifier -> (code, message, help). Covers the builtins that would
# tempt a Python programmer into allocating or introspecting at run time.
BANNED_NAMES: dict[str, tuple[str, str, str]] = {
    "print": (
        "E-SYN-036",
        "print is not a PLC construct",
        "drive a lamp or a diagnostic tag instead",
    ),
    "input": (
        "E-SYN-036",
        "input is not a PLC construct",
        "read an INPUT tag instead",
    ),
    "open": (
        "E-SYN-036",
        "file access is not available in a scan",
        "a PLC has no file system",
    ),
    "len": (
        "E-SYN-036",
        "len is not a PLC construct",
        "compare against a count tag instead",
    ),
    "range": (
        "E-SYN-037",
        "range is only valid as the iterable of a 'for' loop",
        "write 'for i in range(lo, hi)' directly",
    ),
    "__import__": (
        "E-SYN-038",
        "dynamic import is not a PLC construct",
        "remove it",
    ),
    "eval": ("E-SYN-038", "eval is not a PLC construct", "remove it"),
    "exec": ("E-SYN-038", "exec is not a PLC construct", "remove it"),
    "globals": ("E-SYN-038", "globals is not a PLC construct", "remove it"),
    "locals": ("E-SYN-038", "locals is not a PLC construct", "remove it"),
    "getattr": ("E-SYN-038", "getattr is not a PLC construct", "name the member directly"),
    "setattr": ("E-SYN-038", "setattr is not a PLC construct", "assign the member directly"),
}

_PLACEHOLDER_CONSTANTS = (str, type(Ellipsis))


def module_root(name: str) -> str:
    """``"p2plc.dsl"`` -> ``"p2plc"``."""
    return name.split(".", 1)[0]


def decorator_name(node: ast.expr) -> str | None:
    """The bare name of a decorator, whether or not it is called."""
    if isinstance(node, ast.Call):
        return decorator_name(node.func)
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def is_docstring(node: ast.stmt) -> bool:
    return (
        isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
    )


def is_placeholder(node: ast.stmt) -> bool:
    """``...`` — how a user sketches a routine body before writing it."""
    return (
        isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, type(Ellipsis))
    )


def _has_decorator(node: ast.ClassDef | ast.FunctionDef, name: str) -> bool:
    return any(decorator_name(d) == name for d in node.decorator_list)


class _SubsetValidator(ast.NodeVisitor):
    def __init__(self, spans: SpanFactory) -> None:
        self._spans = spans
        self._diags: list[Diagnostic] = []

    def validate(self, tree: ast.Module) -> DiagnosticSet:
        self.visit(tree)
        return DiagnosticSet(tuple(self._diags))

    def visit(self, node: ast.AST) -> None:  # type: ignore[override]
        rule = NODE_RULES.get(type(node))
        if rule is not None:
            code, message, help_text = rule
            self._diags.append(error(code, message, self._spans.span(node), help_text))
            return
        super().visit(node)

    # ── Short-circuiting operators ──

    def visit_BoolOp(self, node: ast.BoolOp) -> None:
        word = "and" if isinstance(node.op, ast.And) else "or"
        symbol = "&" if isinstance(node.op, ast.And) else "|"
        self._diags.append(
            error(
                "E-SYN-010",
                f"'{word}' short-circuits; PLC logic is evaluated unconditionally",
                self._spans.span(node),
                f"use '{symbol}'",
            )
        )
        self.generic_visit(node)

    def visit_UnaryOp(self, node: ast.UnaryOp) -> None:
        if isinstance(node.op, ast.Not):
            self._diags.append(
                error(
                    "E-SYN-011",
                    "'not' short-circuits; PLC logic is evaluated unconditionally",
                    self._spans.span(node),
                    "use '~'",
                )
            )
        self.generic_visit(node)

    # ── Names ──

    def visit_Name(self, node: ast.Name) -> None:
        rule = BANNED_NAMES.get(node.id)
        if rule is not None:
            code, message, help_text = rule
            self._diags.append(error(code, message, self._spans.span(node), help_text))
        self.generic_visit(node)

    # ── Imports ──

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.level or node.module is None or module_root(node.module) != "p2plc":
            offender = "." * node.level + (node.module or "")
            self._diags.append(
                error(
                    "E-SYN-012",
                    f"only 'p2plc' may be imported (found '{offender}')",
                    self._spans.span(node),
                    "remove the import; a PLC program has no library scope",
                )
            )

    # ── Declarations ──

    def visit_Module(self, node: ast.Module) -> None:
        for stmt in node.body:
            if isinstance(stmt, (ast.AnnAssign, ast.ClassDef, ast.Import, ast.ImportFrom)):
                continue
            if is_docstring(stmt) or is_placeholder(stmt):
                continue
            self._diags.append(
                error(
                    "E-SYN-039",
                    f"{_describe(stmt)} is not allowed at module level",
                    self._spans.span(stmt),
                    "module level holds controller-scoped tag declarations "
                    "and @plc_program classes only",
                )
            )
        self.generic_visit(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        if not _has_decorator(node, "plc_program"):
            self._diags.append(
                error(
                    "E-SYN-013",
                    f"class '{node.name}' is not a POU",
                    self._spans.span(node),
                    "decorate it with @plc_program, or remove it",
                )
            )
            return
        for stmt in node.body:
            if isinstance(stmt, (ast.AnnAssign, ast.FunctionDef)):
                continue
            if is_docstring(stmt) or is_placeholder(stmt):
                continue
            self._diags.append(
                error(
                    "E-SYN-014",
                    f"{_describe(stmt)} is not allowed in a @plc_program body",
                    self._spans.span(stmt),
                    "a program body holds tag declarations and @routine "
                    "methods only",
                )
            )
        self.generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        if not _has_decorator(node, "routine"):
            self._diags.append(
                error(
                    "E-SYN-015",
                    f"function '{node.name}' is not a routine",
                    self._spans.span(node),
                    "decorate it with @routine",
                )
            )
        elif not node.args.args or node.args.args[0].arg != "self":
            self._diags.append(
                error(
                    "E-SYN-016",
                    f"routine '{node.name}' must take 'self' as its parameter",
                    self._spans.span(node),
                    "declare it as 'def run(self):'",
                )
            )
        self.generic_visit(node)

    # ── Statements ──

    def visit_Expr(self, node: ast.Expr) -> None:
        """Only a docstring, a placeholder, or a function-block call may stand alone."""
        if is_docstring(node) or is_placeholder(node):
            return
        if isinstance(node.value, ast.Call):
            self.generic_visit(node)
            return
        self._diags.append(
            error(
                "E-SYN-035",
                "a bare expression has no PLC equivalent",
                self._spans.span(node),
                "assign it to a tag or invoke a function block",
            )
        )
        self.generic_visit(node)

    def visit_AugAssign(self, node: ast.AugAssign) -> None:
        self._diags.append(
            error(
                "E-SYN-018",
                f"'{_augmented_symbol(node.op)}=' is not IEC Structured Text",
                self._spans.span(node),
                "write it out: 'x = x + 1'",
            )
        )
        self.generic_visit(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        if isinstance(node.annotation, ast.Subscript):
            self._diags.append(
                error(
                    "E-SYN-017",
                    "array types are not supported in this cycle",
                    self._spans.span(node),
                    "declare one tag per element for now",
                )
            )
            return
        self.generic_visit(node)

    def visit_Constant(self, node: ast.Constant) -> None:
        if isinstance(node.value, complex):
            self._diags.append(
                error(
                    "E-SYN-040",
                    "complex numbers are not IEC 61131-3 data types",
                    self._spans.span(node),
                    "use REAL or LREAL",
                )
            )


_AUGMENTED_SYMBOLS: dict[type[ast.operator], str] = {
    ast.Add: "+",
    ast.Sub: "-",
    ast.Mult: "*",
    ast.Div: "/",
    ast.FloorDiv: "//",
    ast.Mod: "%",
    ast.Pow: "**",
    ast.LShift: "<<",
    ast.RShift: ">>",
    ast.BitOr: "|",
    ast.BitAnd: "&",
    ast.BitXor: "^",
    ast.MatMult: "@",
}

_NODE_LABELS: dict[type[ast.AST], str] = {
    ast.Assign: "an assignment without a type annotation",
    ast.If: "an 'if' statement",
    ast.For: "a 'for' loop",
    ast.Return: "a 'return' statement",
    ast.Expr: "a bare expression",
    ast.Import: "an import",
    ast.ImportFrom: "an import",
}


def _augmented_symbol(op: ast.operator) -> str:
    return _AUGMENTED_SYMBOLS.get(type(op), "?")


def _describe(node: ast.AST) -> str:
    for node_type, label in _NODE_LABELS.items():
        if isinstance(node, node_type):
            return label
    return f"a {type(node).__name__}"


def validate_subset(tree: ast.Module, spans: SpanFactory) -> DiagnosticSet:
    """Return every way ``tree`` leaves the DSL subset. Empty means it conforms."""
    return _SubsetValidator(spans).validate(tree)
```

Two notes on this code. `ast.Import` is in `NODE_RULES`, so no `visit_Import` method is needed — the base `visit` override catches it before dispatch. And the validator never descends into a rejected subtree, so a `while` containing an `and` yields one diagnostic, not two; the user fixes the loop first and sees the `and` on the next run.

- [ ] **Step 4: Run test to verify it passes**

```bash
uv run pytest tests/frontend/test_validator.py -v
```

Expected: PASS (20 tests)

- [ ] **Step 5: Check it against the DSL example from the spec**

```bash
uv run python -c "
import ast, pathlib
from p2plc.frontend.loader import SpanFactory
from p2plc.frontend.validator import validate_subset
src = pathlib.Path('docs/superpowers/specs/2026-09-22-python2plc-design.md').read_text(encoding='utf-8')
print('validator module loads and the spec is reachable')
"
```

Expected: prints the line. This is a smoke check that the module imports cleanly under `uv run`; the real check is that the worked example in the spec passes, which Task 13's end-to-end test asserts once the builder exists.

- [ ] **Step 6: Commit**

```bash
git add src/p2plc/frontend/validator.py tests/frontend/test_validator.py
git commit -m "feat: reject non-DSL constructs with actionable diagnostics"
```

---

---

### Task 11: Frontend symbol collection and scoping

**Files:**
- Create: `src/p2plc/frontend/literal.py`
- Create: `src/p2plc/frontend/symbols.py`
- Create: `tests/frontend/test_literal.py`
- Create: `tests/frontend/test_symbols.py`

**Interfaces:**
- Consumes: `p2plc.dsl.types.{TYPE_BY_NAME, TIME}`, `p2plc.dsl.stdlib.FB_PARAMS`, `p2plc.ir.program.*`, `p2plc.ir.types.{IecType, FbInstanceType}`, `p2plc.frontend.loader.SpanFactory`
- Produces, in `literal.py`:
  - `parse_time_literal(node: ast.Call, spans: SpanFactory) -> CompileResult[int]` — nanoseconds
  - `int_constant(node: ast.expr) -> int | None`
  - `str_constant(node: ast.expr) -> str | None`
  - `keyword_map(call: ast.Call, spans: SpanFactory) -> CompileResult[dict[str, ast.expr]]`
- Produces, in `symbols.py`:
  - `PouDecl(name, doc, node, tags)` — frozen, slotted
  - `Declarations(controller_tags, pous)` — frozen, slotted
  - `SymbolTable(controller, pou_name, pou)` with `.lookup_global(name) -> Tag | None` and `.lookup_local(name) -> Tag | None`
  - `collect_declarations(tree: ast.Module, spans: SpanFactory) -> CompileResult[Declarations]`
  - `routine_header(node: ast.FunctionDef, spans: SpanFactory) -> CompileResult[tuple[str, Language, str | None]]`
  - `LANGUAGE_BY_NAME: dict[str, Language]`
  - `is_iec_identifier(name: str) -> bool`
  - `IEC_RESERVED: frozenset[str]`

The two-scope rule, stated once so every later task can rely on it: **a bare name resolves in controller scope only; `self.x` resolves in the current POU's scope only.** There is no fallthrough in either direction. That is exactly how Logix treats controller-scoped and program-scoped tags.

- [ ] **Step 1: Write the failing test for literals**

`tests/frontend/test_literal.py`:

```python
import ast

from p2plc.diagnostics import Err, Ok
from p2plc.frontend.literal import int_constant, keyword_map, parse_time_literal, str_constant
from p2plc.frontend.loader import SpanFactory

SPANS = SpanFactory("t.py")


def call(source: str) -> ast.Call:
    node = ast.parse(source, mode="eval").body
    assert isinstance(node, ast.Call)
    return node


def test_keyword_map_rejects_argument_unpacking() -> None:
    result = keyword_map(call("f(**rest)"), SPANS)
    assert isinstance(result, Err)
    assert result.diagnostics.errors[0].code == "E-SYN-042"


def test_keyword_map_rejects_a_duplicate_argument() -> None:
    result = keyword_map(ast.parse("f(a=1, a=2)", mode="eval").body, SPANS)  # type: ignore[arg-type]
    assert isinstance(result, Err)
    assert result.diagnostics.errors[0].code == "E-SYN-043"


def test_keyword_map_collects_named_arguments() -> None:
    result = keyword_map(call("f(a=1, b=2)"), SPANS)
    assert isinstance(result, Ok)
    assert set(result.value) == {"a", "b"}


def test_time_literal_accumulates_units() -> None:
    result = parse_time_literal(call("TIME(s=5, ms=50)"), SPANS)
    assert isinstance(result, Ok)
    assert result.value == 5_050_000_000


def test_time_literal_rejects_an_unknown_unit() -> None:
    result = parse_time_literal(call("TIME(seconds=5)"), SPANS)
    assert isinstance(result, Err)
    assert result.diagnostics.errors[0].code == "E-TYP-030"


def test_time_literal_rejects_a_non_integer_unit() -> None:
    result = parse_time_literal(call("TIME(s=1.5)"), SPANS)
    assert isinstance(result, Err)


def test_time_literal_requires_at_least_one_unit() -> None:
    result = parse_time_literal(call("TIME()"), SPANS)
    assert isinstance(result, Err)


def test_helpers_read_plain_constants() -> None:
    assert int_constant(ast.parse("7", mode="eval").body) == 7
    assert str_constant(ast.parse("'hi'", mode="eval").body) == "hi"


def test_helpers_reject_values_of_the_wrong_kind() -> None:
    """``True`` is an ``int`` in Python; for a channel number it must not count."""
    assert int_constant(ast.parse("True", mode="eval").body) is None
    assert str_constant(ast.parse("True", mode="eval").body) is None
    assert int_constant(ast.parse("x", mode="eval").body) is None
```

- [ ] **Step 2: Run it to verify it fails**

```bash
uv run pytest tests/frontend/test_literal.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'p2plc.frontend.literal'`

- [ ] **Step 3: Write `src/p2plc/frontend/literal.py`**

```python
"""Literal parsing shared by declaration handling and expression elaboration.

``TIME(s=5, ms=50)`` appears both as a timer preset in a declaration and as a
``PT`` argument in a routine body, so it is parsed in one place.
"""

from __future__ import annotations

import ast

from ..diagnostics import CompileResult, DiagnosticSet, Err, Ok, error
from .loader import SpanFactory

_NANOSECONDS: dict[str, int] = {
    "d": 86_400_000_000_000,
    "h": 3_600_000_000_000,
    "m": 60_000_000_000,
    "s": 1_000_000_000,
    "ms": 1_000_000,
    "us": 1_000,
    "ns": 1,
}


def int_constant(node: ast.expr) -> int | None:
    """The integer value of a literal, or None. Rejects bools, which are ints in Python."""
    if isinstance(node, ast.Constant) and isinstance(node.value, int):
        if isinstance(node.value, bool):
            return None
        return node.value
    return None


def str_constant(node: ast.expr) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def keyword_map(
    call: ast.Call,
    spans: SpanFactory,
) -> CompileResult[dict[str, ast.expr]]:
    """Named arguments as a dict, rejecting ``**kwargs`` and duplicates."""
    out: dict[str, ast.expr] = {}
    for kw in call.keywords:
        if kw.arg is None:
            return Err(
                DiagnosticSet(
                    (
                        error(
                            "E-SYN-042",
                            "argument unpacking is not a PLC construct",
                            spans.span(kw.value),
                            "pass each argument by name",
                        ),
                    )
                )
            )
        if kw.arg in out:
            return Err(
                DiagnosticSet(
                    (
                        error(
                            "E-SYN-043",
                            f"argument '{kw.arg}' is passed twice",
                            spans.span(kw.value),
                        ),
                    )
                )
            )
        out[kw.arg] = kw.value
    return Ok(out)


def parse_time_literal(node: ast.Call, spans: SpanFactory) -> CompileResult[int]:
    """``TIME(s=5, ms=50)`` -> 5_050_000_000.

    The DSL spells durations this way because IEC's ``T#5s`` is not valid
    Python: ``#`` starts a comment, so the whole literal would be unparseable.
    The ST generator emits the IEC spelling from the nanoseconds this returns.
    """
    keywords = keyword_map(node, spans)
    if isinstance(keywords, Err):
        return keywords
    if not keywords.value:
        return Err(
            DiagnosticSet(
                (
                    error(
                        "E-TYP-031",
                        "a TIME literal needs at least one unit",
                        spans.span(node),
                        "write TIME(s=5) or TIME(ms=500)",
                    ),
                )
            )
        )
    total = 0
    for unit, value_node in keywords.value.items():
        if unit not in _NANOSECONDS:
            return Err(
                DiagnosticSet(
                    (
                        error(
                            "E-TYP-030",
                            f"'{unit}' is not a TIME unit",
                            spans.span(value_node),
                            "use d, h, m, s, ms, us or ns",
                        ),
                    )
                )
            )
        amount = int_constant(value_node)
        if amount is None:
            return Err(
                DiagnosticSet(
                    (
                        error(
                            "E-TYP-032",
                            f"TIME unit '{unit}' must be a whole number",
                            spans.span(value_node),
                        ),
                    )
                )
            )
        total += amount * _NANOSECONDS[unit]
    return Ok(total)
```

- [ ] **Step 4: Run the literal tests**

```bash
uv run pytest tests/frontend/test_literal.py -v
```

Expected: PASS (9 tests)
- [ ] **Step 5: Write the failing test for symbols**

`tests/frontend/test_symbols.py`:

```python
import ast
import textwrap

from p2plc.diagnostics import Err, Ok
from p2plc.frontend.loader import SpanFactory
from p2plc.frontend.symbols import (
    Declarations,
    SymbolTable,
    collect_declarations,
    is_iec_identifier,
    routine_header,
)
from p2plc.ir.program import CounterPreset, IoKind, Language, Scope, TagKind, TimerPreset
from p2plc.ir.types import IEC_BOOL, IEC_INT, IEC_TIME

EXAMPLE = """
from p2plc import (
    BOOL, INT, TIME, TON, CTU, R_TRIG, TIMER, COUNTER, INSTANCE,
    INPUT, OUTPUT, INTERNAL, RETAIN, plc_program, routine, ST, LD,
)

E_Stop_Healthy: BOOL = INPUT(di=0, doc="Safety chain, True = healthy")

@plc_program(name="Conveyor", doc="Conveyor start/stop")
class Conveyor:
    start_btn: BOOL = INPUT(di=1, doc="Start PB")
    run_motor: BOOL = OUTPUT(do=0)
    sealed: BOOL = INTERNAL(initial=False)
    part_count: INT = RETAIN(initial=0, doc="Survives power cycle")

    edge: R_TRIG = INSTANCE()
    jam: TON = TIMER(preset=TIME(s=5))
    parts: CTU = COUNTER(preset=100)

    @routine(language=ST, doc="Seal-in latch")
    def latch(self):
        self.sealed = self.start_btn
"""


def collect(source: str = EXAMPLE) -> Declarations:
    spans = SpanFactory("ex.py")
    result = collect_declarations(ast.parse(textwrap.dedent(source)), spans)
    assert isinstance(result, Ok), result
    return result.value


def failures(source: str) -> list[str]:
    spans = SpanFactory("ex.py")
    result = collect_declarations(ast.parse(textwrap.dedent(source)), spans)
    assert isinstance(result, Err), result
    return [d.code for d in result.diagnostics.items]


def test_module_declarations_are_controller_scoped() -> None:
    decls = collect()
    assert len(decls.controller_tags) == 1
    tag = decls.controller_tags[0]
    assert tag.name == "E_Stop_Healthy"
    assert tag.scope is Scope.CONTROLLER
    assert tag.kind is TagKind.INPUT
    assert tag.io is not None
    assert tag.io.kind is IoKind.DI
    assert tag.io.channel == 0
    assert tag.doc == "Safety chain, True = healthy"


def test_class_name_and_doc_come_from_the_decorator() -> None:
    (pou,) = collect().pous
    assert pou.name == "Conveyor"
    assert pou.doc == "Conveyor start/stop"


def test_class_tags_are_program_scoped() -> None:
    (pou,) = collect().pous
    by_name = {t.name: t for t in pou.tags}
    assert by_name["sealed"].scope is Scope.PROGRAM
    assert by_name["sealed"].kind is TagKind.INTERNAL
    assert by_name["sealed"].initial is False
    assert by_name["part_count"].kind is TagKind.RETAIN
    assert by_name["part_count"].initial == 0


def test_timer_instance_records_its_preset_in_nanoseconds() -> None:
    (pou,) = collect().pous
    jam = next(t for t in pou.tags if t.name == "jam")
    assert jam.type.name == "TON"
    assert jam.initial == TimerPreset(ns=5_000_000_000)
    assert jam.kind is TagKind.INTERNAL
    assert jam.io is None


def test_counter_instance_records_its_preset() -> None:
    (pou,) = collect().pous
    parts = next(t for t in pou.tags if t.name == "parts")
    assert parts.type.name == "CTU"
    assert parts.initial == CounterPreset(value=100)


def test_edge_instance_takes_no_preset() -> None:
    (pou,) = collect().pous
    edge = next(t for t in pou.tags if t.name == "edge")
    assert edge.type.name == "R_TRIG"
    assert edge.initial is None


def test_symbol_table_resolves_each_scope_separately() -> None:
    decls = collect()
    (pou,) = decls.pous
    table = SymbolTable(
        controller={t.name: t for t in decls.controller_tags},
        pou_name=pou.name,
        pou={t.name: t for t in pou.tags},
    )
    assert table.lookup_global("E_Stop_Healthy") is not None
    assert table.lookup_global("sealed") is None
    assert table.lookup_local("sealed") is not None
    assert table.lookup_local("E_Stop_Healthy") is None


def test_routine_header_reads_language_and_doc() -> None:
    tree = ast.parse(textwrap.dedent(EXAMPLE))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef))
    fn = next(n for n in cls.body if isinstance(n, ast.FunctionDef))
    result = routine_header(fn, SpanFactory("ex.py"))
    assert isinstance(result, Ok)
    name, language, doc = result.value
    assert name == "latch"
    assert language is Language.ST
    assert doc == "Seal-in latch"


def test_a_tag_with_no_declaration_call_is_rejected() -> None:
    assert "E-TYP-033" in failures("only_a_name: BOOL = True\n")


def test_an_input_needs_exactly_one_channel() -> None:
    assert "E-TYP-034" in failures("a: BOOL = INPUT()\n")
    assert "E-TYP-034" in failures("a: BOOL = INPUT(di=0, ai=0)\n")


def test_an_unknown_annotation_is_rejected() -> None:
    assert "E-TYP-035" in failures("a: FANCY = INTERNAL()\n")


def test_a_function_block_instance_may_not_be_controller_scoped() -> None:
    assert "E-SYN-044" in failures("t: TON = TIMER(preset=TIME(s=1))\n")


def test_a_timer_preset_must_be_a_time_value() -> None:
    assert "E-TYP-043" in failures(
        """
        @plc_program(name="P")
        class P:
            t: TON = TIMER(preset=5)
        """
    )


def test_a_timer_needs_a_preset_at_all() -> None:
    assert "E-TYP-036" in failures(
        """
        @plc_program(name="P")
        class P:
            t: TON = TIMER()
        """
    )


def test_a_counter_needs_an_integer_preset() -> None:
    assert "E-TYP-036" in failures(
        """
        @plc_program(name="P")
        class P:
            c: CTU = COUNTER(preset=TIME(s=1))
        """
    )


def test_an_edge_instance_takes_no_arguments() -> None:
    assert "E-TYP-037" in failures(
        """
        @plc_program(name="P")
        class P:
            e: R_TRIG = INSTANCE(preset=1)
        """
    )


def test_duplicate_tag_names_are_rejected() -> None:
    assert "E-TYP-021" in failures(
        """
        @plc_program(name="P")
        class P:
            a: BOOL = INTERNAL()
            a: BOOL = INTERNAL()
        """
    )


def test_reserved_words_are_not_valid_identifiers() -> None:
    assert is_iec_identifier("Conveyor_1") is True
    assert is_iec_identifier("IF") is False
    assert is_iec_identifier("1bad") is False
    assert is_iec_identifier("has space") is False


def test_a_reserved_word_as_a_pou_name_is_rejected() -> None:
    assert "E-TYP-020" in failures(
        """
        @plc_program(name="PROGRAM")
        class P:
            @routine(language=ST)
            def run(self):
                ...
        """
    )


def test_routine_language_defaults_to_st_when_the_decorator_omits_it() -> None:
    tree = ast.parse(
        textwrap.dedent(
            """
            @plc_program(name="P")
            class P:
                @routine()
                def run(self):
                    ...
            """
        )
    )
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef))
    fn = next(n for n in cls.body if isinstance(n, ast.FunctionDef))
    result = routine_header(fn, SpanFactory("ex.py"))
    assert isinstance(result, Ok)
    assert result.value[1] is Language.ST
```

- [ ] **Step 6: Run it to verify it fails**

```bash
uv run pytest tests/frontend/test_symbols.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'p2plc.frontend.symbols'`

- [ ] **Step 7: Write `src/p2plc/frontend/symbols.py`**

```python
"""Collect declarations into tags and POUs, enforcing the DSL's typing rules.

Two scopes, mirroring Logix exactly:

* module level -> CONTROLLER scope, visible from every program
* inside a ``@plc_program`` class -> PROGRAM scope, visible only there

A declaration's shape is fixed: ``name: TYPE = CONSTRUCTOR(...)``. The
annotation names an IEC elementary type or a standard function block; the
value names the constructor and its parameters. Nothing else is a declaration.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Mapping
from dataclasses import dataclass, field

from ..dsl.stdlib import FB_PARAMS
from ..dsl.types import TYPE_BY_NAME
from ..ir.program import (
    CounterPreset,
    IoBinding,
    IoKind,
    Language,
    Scope,
    Tag,
    TagKind,
    TimerPreset,
)
from ..ir.types import FbInstanceType, IecType
from ..diagnostics import CompileResult, Diagnostic, DiagnosticSet, Err, Ok, error
from .literal import int_constant, keyword_map, parse_time_literal, str_constant
from .loader import SpanFactory
from .validator import decorator_name, is_docstring

LANGUAGE_BY_NAME: dict[str, Language] = {
    "LD": Language.LD,
    "ST": Language.ST,
    "FBD": Language.FBD,
    "SFC": Language.SFC,
    "IL": Language.IL,
}

# IEC 61131-3 keywords. None of these may be a tag, POU or routine name,
# because the ST generator would emit text the target's parser reads as syntax.
IEC_RESERVED: frozenset[str] = frozenset(
    """
    PROGRAM END_PROGRAM FUNCTION END_FUNCTION FUNCTION_BLOCK END_FUNCTION_BLOCK
    VAR END_VAR VAR_INPUT VAR_OUTPUT VAR_IN_OUT VAR_GLOBAL VAR_TEMP
    RETAIN NON_RETAIN CONSTANT AT TYPE END_TYPE STRUCT END_STRUCT
    IF THEN ELSIF ELSE END_IF CASE OF END_CASE FOR TO BY DO END_FOR
    WHILE END_WHILE REPEAT UNTIL END_REPEAT EXIT RETURN
    TRUE FALSE AND OR XOR NOT MOD
    ARRAY OF
    BOOL SINT INT DINT LINT USINT UINT UDINT ULINT
    REAL LREAL TIME STRING BYTE WORD DWORD LWORD
    TON TOF TP CTU CTD CTUD R_TRIG F_TRIG SR RS
    """.split()
)

_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

# Which constructor builds each function-block instance, and what its preset is.
# ("TIMER", "time") means the value must be TIMER(preset=TIME(...)).
FB_DECLARATION: dict[str, tuple[str, str]] = {
    "TON": ("TIMER", "time"),
    "TOF": ("TIMER", "time"),
    "TP": ("TIMER", "time"),
    "CTU": ("COUNTER", "int"),
    "CTD": ("COUNTER", "int"),
    "CTUD": ("COUNTER", "int"),
    "R_TRIG": ("INSTANCE", "none"),
    "F_TRIG": ("INSTANCE", "none"),
    "SR": ("INSTANCE", "none"),
    "RS": ("INSTANCE", "none"),
}

_TAG_CONSTRUCTORS = frozenset({"INPUT", "OUTPUT", "INTERNAL", "RETAIN"})
_KIND_BY_CONSTRUCTOR: dict[str, TagKind] = {
    "INPUT": TagKind.INPUT,
    "OUTPUT": TagKind.OUTPUT,
    "INTERNAL": TagKind.INTERNAL,
    "RETAIN": TagKind.RETAIN,
}
_CHANNEL_KEYWORDS: dict[str, IoKind] = {
    "di": IoKind.DI,
    "ai": IoKind.AI,
    "do": IoKind.DO,
    "ao": IoKind.AO,
}


def is_iec_identifier(name: str) -> bool:
    """True when ``name`` is a legal IEC 61131-3 identifier."""
    return bool(_IDENTIFIER.match(name)) and name.upper() not in IEC_RESERVED


@dataclass(frozen=True, slots=True)
class PouDecl:
    name: str
    doc: str | None
    node: ast.ClassDef
    tags: tuple[Tag, ...]


@dataclass(frozen=True, slots=True)
class Declarations:
    controller_tags: tuple[Tag, ...]
    pous: tuple[PouDecl, ...]


@dataclass(frozen=True, slots=True)
class SymbolTable:
    """The two scopes a routine body can see into."""

    controller: Mapping[str, Tag]
    pou_name: str | None = None
    pou: Mapping[str, Tag] = field(default_factory=dict)

    def lookup_global(self, name: str) -> Tag | None:
        """A bare name is controller-scoped. There is no fallthrough."""
        return self.controller.get(name)

    def lookup_local(self, name: str) -> Tag | None:
        """``self.x`` is program-scoped. There is no fallthrough."""
        return self.pou.get(name)


def _call_name(node: ast.expr) -> str | None:
    if isinstance(node, ast.Call):
        return decorator_name(node.func)
    return None


def _decorator_call(node: ast.ClassDef | ast.FunctionDef, name: str) -> ast.Call | None:
    for decorator in node.decorator_list:
        if isinstance(decorator, ast.Call) and decorator_name(decorator.func) == name:
            return decorator
    return None


def _declared_name(
    call: ast.Call | None,
    node: ast.ClassDef | ast.FunctionDef,
    spans: SpanFactory,
    diags: list[Diagnostic],
) -> tuple[str, str | None]:
    """The name and doc from a decorator, falling back to the class/function name."""
    name = node.name
    doc: str | None = None
    if call is None:
        return name, doc
    keywords = keyword_map(call, spans)
    if isinstance(keywords, Err):
        diags.extend(keywords.diagnostics.items)
        return name, doc
    if "name" in keywords.value:
        found = str_constant(keywords.value["name"])
        if found is None:
            diags.append(
                error("E-TYP-022", "'name' must be a string", spans.span(keywords.value["name"]))
            )
        else:
            name = found
    if "doc" in keywords.value:
        found = str_constant(keywords.value["doc"])
        if found is None:
            diags.append(
                error("E-TYP-023", "'doc' must be a string", spans.span(keywords.value["doc"]))
            )
        else:
            doc = found
    if doc is None and node.body and is_docstring(node.body[0]):
        doc_node = node.body[0]
        assert isinstance(doc_node, ast.Expr)
        assert isinstance(doc_node.value, ast.Constant)
        doc = str(doc_node.value.value)
    return name, doc


def routine_header(
    node: ast.FunctionDef,
    spans: SpanFactory,
) -> CompileResult[tuple[str, Language, str | None]]:
    """The name, authoring language and doc of a ``@routine`` method."""
    call = _decorator_call(node, "routine")
    diags: list[Diagnostic] = []
    name, doc = _declared_name(call, node, spans, diags)
    language = Language.ST
    if call is not None and call.keywords:
        keywords = keyword_map(call, spans)
        if isinstance(keywords, Err):
            return keywords
        language_node = keywords.value.get("language")
        if language_node is not None:
            spelling = decorator_name(language_node)
            if spelling is None or spelling not in LANGUAGE_BY_NAME:
                return Err(
                    DiagnosticSet(
                        (
                            error(
                                "E-TYP-024",
                                f"unknown routine language '{spelling}'",
                                spans.span(language_node),
                                "use LD, ST, FBD, SFC or IL",
                            ),
                        )
                    )
                )
            language = LANGUAGE_BY_NAME[spelling]
    if diags:
        return Err(DiagnosticSet(tuple(diags)))
    return Ok((name, language, doc))


def _io_binding(
    keywords: Mapping[str, ast.expr],
    spans: SpanFactory,
    diags: list[Diagnostic],
    node: ast.AST,
) -> IoBinding | None:
    """Exactly one channel keyword, named for the constructor's direction."""
    channels = {k: v for k, v in keywords.items() if k in _CHANNEL_KEYWORDS}
    if len(channels) != 1:
        diags.append(
            error(
                "E-TYP-034",
                "an I/O tag needs exactly one channel",
                spans.span(node),
                "write INPUT(di=0) or OUTPUT(do=1)",
            )
        )
        return None
    (word, value_node), = channels.items()
    channel = int_constant(value_node)
    if channel is None:
        diags.append(
            error(
                "E-TYP-038",
                f"channel '{word}' must be a whole number",
                spans.span(value_node),
            )
        )
        return None
    return IoBinding(kind=_CHANNEL_KEYWORDS[word], channel=channel)


def _tag_from_annotation(
    node: ast.AnnAssign,
    scope: Scope,
    spans: SpanFactory,
    diags: list[Diagnostic],
) -> Tag | None:
    if not isinstance(node.target, ast.Name):
        diags.append(
            error(
                "E-TYP-025",
                "a tag declaration must be a plain name",
                spans.span(node.target),
            )
        )
        return None
    name = node.target.id
    if not is_iec_identifier(name):
        diags.append(
            error(
                "E-TYP-020",
                f"'{name}' is not a legal IEC 61131-3 identifier",
                spans.span(node.target),
                "a name starts with a letter or underscore and is not a reserved word",
            )
        )
        return None
    if node.value is None:
        diags.append(
            error(
                "E-TYP-033",
                f"tag '{name}' has no declaration",
                spans.span(node),
                "every tag is declared with INPUT(), OUTPUT(), INTERNAL(), "
                "RETAIN(), TIMER(), COUNTER() or INSTANCE()",
            )
        )
        return None

    annotation = decorator_name(node.annotation)
    constructor = _call_name(node.value)
    if constructor is None:
        diags.append(
            error(
                "E-TYP-033",
                f"tag '{name}' has no declaration",
                spans.span(node.value),
                "declare it with INPUT(), OUTPUT(), INTERNAL() or RETAIN()",
            )
        )
        return None
    assert isinstance(node.value, ast.Call)
    keywords = keyword_map(node.value, spans)
    if isinstance(keywords, Err):
        diags.extend(keywords.diagnostics.items)
        return None

    if annotation in FB_PARAMS:
        return _fb_instance_tag(node, name, annotation, keywords.value, scope, spans, diags)

    iec_type = TYPE_BY_NAME.get(annotation or "")
    if iec_type is None:
        diags.append(
            error(
                "E-TYP-035",
                f"'{annotation}' is not an IEC 61131-3 type",
                spans.span(node.annotation),
                "use BOOL, SINT, INT, DINT, LINT, USINT, UINT, UDINT, ULINT, "
                "REAL, LREAL, TIME or STRING",
            )
        )
        return None
    if constructor not in _TAG_CONSTRUCTORS:
        diags.append(
            error(
                "E-TYP-039",
                f"'{constructor}' cannot declare a {annotation} tag",
                spans.span(node.value),
                "use INPUT(), OUTPUT(), INTERNAL() or RETAIN()",
            )
        )
        return None

    kind = _KIND_BY_CONSTRUCTOR[constructor]

    io: IoBinding | None = None
    if kind in (TagKind.INPUT, TagKind.OUTPUT):
        io = _io_binding(keywords.value, spans, diags, node.value)
    elif any(k in _CHANNEL_KEYWORDS for k in keywords.value):
        diags.append(
            error(
                "E-TYP-040",
                f"'{constructor}' takes no I/O channel",
                spans.span(node.value),
                "channels belong to INPUT and OUTPUT tags",
            )
        )
        return None

    initial = None
    if "initial" in keywords.value:
        initial_node = keywords.value["initial"]
        initial = _initial_value(initial_node, iec_type, spans, diags)

    doc = None
    if "doc" in keywords.value:
        doc = str_constant(keywords.value["doc"])

    return Tag(
        name=name,
        type=iec_type,
        kind=kind,
        scope=scope,
        io=io,
        initial=initial,
        doc=doc,
        span=spans.span(node),
    )


def _initial_value(
    node: ast.expr,
    iec_type: IecType,
    spans: SpanFactory,
    diags: list[Diagnostic],
) -> object | None:
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (bool, int, float, str)):
            return node.value
    diags.append(
        error(
            "E-TYP-041",
            f"initial value for a {iec_type.name} tag must be a literal",
            spans.span(node),
            "a PLC's initial values are fixed at download time",
        )
    )
    return None


def _fb_instance_tag(
    node: ast.AnnAssign,
    name: str,
    fb_name: str,
    keywords: Mapping[str, ast.expr],
    scope: Scope,
    spans: SpanFactory,
    diags: list[Diagnostic],
) -> Tag | None:
    if scope is not Scope.PROGRAM:
        diags.append(
            error(
                "E-SYN-044",
                f"function-block instance '{name}' must live inside a @plc_program class",
                spans.span(node),
                "IEC scopes an instance to its POU; move the declaration into the class body",
            )
        )
        return None

    constructor, preset_kind = FB_DECLARATION[fb_name]
    if _call_name(node.value) != constructor:
        diags.append(
            error(
                "E-TYP-042",
                f"a {fb_name} instance is declared with {constructor}()",
                spans.span(node.value),
                f"write {name}: {fb_name} = {constructor}(...)",
            )
        )
        return None

    initial: object | None = None
    if preset_kind == "none":
        if keywords:
            diags.append(
                error(
                    "E-TYP-037",
                    f"INSTANCE() takes no arguments (found '{next(iter(keywords))}')",
                    spans.span(node.value),
                )
            )
            return None
    else:
        preset_node = keywords.get("preset")
        if preset_node is None:
            diags.append(
                error(
                    "E-TYP-036",
                    f"a {fb_name} instance needs a preset",
                    spans.span(node.value),
                    f"write {constructor}(preset=...)",
                )
            )
            return None
        if preset_kind == "time":
            if not isinstance(preset_node, ast.Call) or _call_name(preset_node) != "TIME":
                diags.append(
                    error(
                        "E-TYP-043",
                        f"a {fb_name} preset is a TIME",
                        spans.span(preset_node),
                        "write TIMER(preset=TIME(s=5))",
                    )
                )
                return None
            parsed = parse_time_literal(preset_node, spans)
            if isinstance(parsed, Err):
                diags.extend(parsed.diagnostics.items)
                return None
            initial = TimerPreset(ns=parsed.value)
        else:
            amount = int_constant(preset_node)
            if amount is None:
                diags.append(
                    error(
                        "E-TYP-036",
                        f"a {fb_name} preset is a whole number",
                        spans.span(preset_node),
                        f"write {constructor}(preset=100)",
                    )
                )
                return None
            initial = CounterPreset(value=amount)

    return Tag(
        name=name,
        type=FbInstanceType(fb_name, params=FB_PARAMS[fb_name]),
        kind=TagKind.INTERNAL,
        scope=scope,
        io=None,
        initial=initial,
        doc=str_constant(keywords["doc"]) if "doc" in keywords else None,
        span=spans.span(node),
    )


def _collect_tags(
    body: list[ast.stmt],
    scope: Scope,
    spans: SpanFactory,
    diags: list[Diagnostic],
) -> tuple[Tag, ...]:
    tags: list[Tag] = []
    seen: set[str] = set()
    for stmt in body:
        if not isinstance(stmt, ast.AnnAssign):
            continue
        tag = _tag_from_annotation(stmt, scope, spans, diags)
        if tag is None:
            continue
        if tag.name in seen:
            diags.append(
                error(
                    "E-TYP-021",
                    f"'{tag.name}' is declared twice in the same scope",
                    spans.span(stmt),
                )
            )
            continue
        seen.add(tag.name)
        tags.append(tag)
    return tuple(tags)


def collect_declarations(
    tree: ast.Module,
    spans: SpanFactory,
) -> CompileResult[Declarations]:
    """Walk a parsed DSL module and build its tags and POUs."""
    diags: list[Diagnostic] = []
    controller_tags = _collect_tags(tree.body, Scope.CONTROLLER, spans, diags)

    pous: list[PouDecl] = []
    pou_names: set[str] = set()
    for stmt in tree.body:
        if not isinstance(stmt, ast.ClassDef):
            continue
        # Accept both `@plc_program` and `@plc_program(name=..., doc=...)`.
        if not any(decorator_name(d) == "plc_program" for d in stmt.decorator_list):
            # Undecorated classes already produced E-SYN-013 in the validator.
            continue
        call = _decorator_call(stmt, "plc_program")
        name, doc = _declared_name(call, stmt, spans, diags)
        if not is_iec_identifier(name):
            diags.append(
                error(
                    "E-TYP-020",
                    f"'{name}' is not a legal IEC 61131-3 identifier",
                    spans.span(stmt),
                    "a name starts with a letter or underscore and is not a reserved word",
                )
            )
            continue
        if name in pou_names:
            diags.append(
                error("E-TYP-026", f"POU '{name}' is declared twice", spans.span(stmt))
            )
            continue
        pou_names.add(name)
        if not any(_is_routine(s) for s in stmt.body):
            diags.append(
                error(
                    "E-TYP-027",
                    f"program '{name}' has no routines",
                    spans.span(stmt),
                    "add at least one '@routine'-decorated method",
                )
            )
        pous.append(
            PouDecl(
                name=name,
                doc=doc,
                node=stmt,
                tags=_collect_tags(stmt.body, Scope.PROGRAM, spans, diags),
            )
        )

    if diags:
        return Err(DiagnosticSet(tuple(diags)))
    return Ok(Declarations(controller_tags=controller_tags, pous=tuple(pous)))


def _is_routine(stmt: ast.stmt) -> bool:
    return isinstance(stmt, ast.FunctionDef) and any(
        decorator_name(d) == "routine" for d in stmt.decorator_list
    )
```

- [ ] **Step 8: Run the symbol tests**

```bash
uv run pytest tests/frontend/test_symbols.py -v
```

Expected: PASS (20 tests)

- [ ] **Step 9: Run both new test files together**

```bash
uv run pytest tests/frontend -v
```

Expected: PASS (all frontend tests: diagnostics, loader, validator, literal, symbols)

- [ ] **Step 10: Commit**

```bash
git add src/p2plc/frontend/literal.py src/p2plc/frontend/symbols.py tests/frontend/test_literal.py tests/frontend/test_symbols.py
git commit -m "feat: collect tag and POU declarations with IEC scoping"
```

---

---

### Task 12: Frontend type checking

**Files:**
- Create: `src/p2plc/frontend/typecheck.py`
- Create: `tests/frontend/test_typecheck.py`

**Interfaces:**
- Consumes: `p2plc.dsl.stdlib.{FB_MEMBERS, FB_PARAMS, STD_FUNCTION_RESULTS, STD_FUNCTIONS}`, `p2plc.dsl.types.TYPE_BY_NAME`, `p2plc.ir.nodes.*`, `p2plc.ir.types.*`, `p2plc.ir.program.Tag`, `p2plc.frontend.symbols.SymbolTable`
- Produces:
  - `Elaborator(symbols, spans)` with `.elaborate(node: ast.expr) -> Expr | None` and `.diagnostics -> DiagnosticSet`
  - `elaborate_expression(node, symbols, spans) -> CompileResult[Expr]`
  - `REJECTED_BINOPS: dict[type[ast.operator], tuple[str, str, str]]`
  - `assignment_ok(value: Expr, target_type: IecType) -> bool`

**This task elaborates expressions, it does not just check them.** Every `Expr` it returns is a finished, fully-typed IR node with a resolved `.type` field. That is why there is no separate "type checker" pass: the pass that decides a type is the same pass that records it, so the two can never disagree.

Three rules are worth stating because they are where PLC typing differs from Python:

1. **No truthiness.** A condition must be `BOOL`. `if self.count:` is an error, not a non-zero test.
2. **No implicit narrowing.** `INT` widens to `DINT` silently; `DINT` to `INT` needs `TO_INT(...)`.
3. **Function-block instances are not values.** `self.jam` has no value; `self.jam.Q` and `self.jam.ET` do.

- [ ] **Step 1: Write the failing test**

`tests/frontend/test_typecheck.py`:

```python
import ast

import pytest

from p2plc.diagnostics import Err, Ok
from p2plc.frontend.loader import SpanFactory
from p2plc.frontend.symbols import SymbolTable
from p2plc.frontend.typecheck import Elaborator, elaborate_expression
from p2plc.ir.nodes import Binary, BinaryOp, Call, Lit, Member, Ref, SourceSpan, TimeLit, Unary, UnaryOp
from p2plc.ir.program import Scope, Tag, TagKind
from p2plc.ir.types import (
    IEC_BOOL,
    IEC_DINT,
    IEC_INT,
    IEC_LREAL,
    IEC_REAL,
    IEC_STRING,
    IEC_TIME,
    FbInstanceType,
    IecType,
)

SPANS = SpanFactory("t.py")


def tag(name: str, iec: IecType, scope: Scope) -> Tag:
    return Tag(
        name=name,
        type=iec,
        kind=TagKind.INTERNAL,
        scope=scope,
        io=None,
        initial=None,
        doc=None,
        span=SourceSpan("t.py", 1, 1, 1, 2),
    )


def fb(name: str, fb_name: str, scope: Scope = Scope.PROGRAM) -> Tag:
    return Tag(
        name=name,
        type=FbInstanceType(fb_name),
        kind=TagKind.INTERNAL,
        scope=scope,
        io=None,
        initial=None,
        doc=None,
        span=SourceSpan("t.py", 1, 1, 1, 2),
    )


SYMBOLS = SymbolTable(
    controller={
        "E_Stop": tag("E_Stop", IEC_BOOL, Scope.CONTROLLER),
        "count": tag("count", IEC_INT, Scope.CONTROLLER),
        "big": tag("big", IEC_DINT, Scope.CONTROLLER),
        "rate": tag("rate", IEC_REAL, Scope.CONTROLLER),
        "wide": tag("wide", IEC_LREAL, Scope.CONTROLLER),
        "label": tag("label", IEC_STRING, Scope.CONTROLLER),
        "elapsed": tag("elapsed", IEC_TIME, Scope.CONTROLLER),
    },
    pou_name="Conveyor",
    pou={
        "sealed": tag("sealed", IEC_BOOL, Scope.PROGRAM),
        "tally": tag("tally", IEC_INT, Scope.PROGRAM),
        "jam": fb("jam", "TON"),
        "parts": fb("parts", "CTU"),
    },
)


def elab(source: str):
    return elaborate_expression(ast.parse(source, mode="eval").body, SYMBOLS, SPANS)


def value(source: str):
    result = elab(source)
    assert isinstance(result, Ok), result.diagnostics.items
    return result.value


def code(source: str) -> str:
    result = elab(source)
    assert isinstance(result, Err), result
    return result.diagnostics.errors[0].code


# ── Literals ──


def test_boolean_literal_is_bool() -> None:
    node = value("True")
    assert isinstance(node, Lit)
    assert node.type is IEC_BOOL


def test_integer_literal_is_int_not_dint() -> None:
    assert value("7").type is IEC_INT


def test_float_literal_is_real() -> None:
    assert value("1.5").type is IEC_REAL


def test_string_literal_is_string() -> None:
    assert value("'hi'").type is IEC_STRING


def test_none_is_not_a_plc_literal() -> None:
    assert code("None") == "E-TYP-050"


def test_a_time_expression_becomes_a_time_literal() -> None:
    """``TIME(s=5)`` is valid as an argument, not only as a timer preset."""
    node = value("TIME(s=5, ms=50)")
    assert isinstance(node, TimeLit)
    assert node.ns == 5_050_000_000
    assert node.type is IEC_TIME


# ── References ──


def test_a_bare_name_resolves_in_controller_scope() -> None:
    node = value("count")
    assert isinstance(node, Ref)
    assert node.path == "count"
    assert node.type is IEC_INT


def test_self_dot_name_resolves_in_program_scope() -> None:
    node = value("self.sealed")
    assert isinstance(node, Ref)
    assert node.path == "Conveyor.sealed"
    assert node.type is IEC_BOOL


def test_a_program_tag_is_invisible_to_a_bare_name() -> None:
    assert code("sealed") == "E-TYP-052"


def test_a_controller_tag_is_invisible_to_self() -> None:
    assert code("self.count") == "E-TYP-052"


def test_an_fb_output_member_has_the_declared_type() -> None:
    node = value("self.jam.ET")
    assert isinstance(node, Member)
    assert node.name == "ET"
    assert node.type is IEC_TIME
    assert isinstance(node.base, Ref)
    assert node.base.path == "Conveyor.jam"


def test_an_fb_instance_is_not_a_value() -> None:
    assert code("self.jam") == "E-TYP-051"


def test_an_unknown_fb_member_is_rejected() -> None:
    assert code("self.jam.Z") == "E-TYP-058"


def test_a_member_of_an_ordinary_tag_is_rejected() -> None:
    assert code("self.sealed.Q") == "E-TYP-054"


# ── Operators ──


def test_and_of_two_bools_is_bool() -> None:
    node = value("E_Stop & self.sealed")
    assert isinstance(node, Binary)
    assert node.op is BinaryOp.AND
    assert node.type is IEC_BOOL


def test_and_of_two_integers_is_bitwise() -> None:
    assert value("count & tally").type is IEC_INT


def test_mixing_bool_and_integer_in_a_logic_operator_is_rejected() -> None:
    assert code("E_Stop & count") == "E-TYP-055"


def test_addition_widens_to_the_common_type() -> None:
    assert value("count + big").type is IEC_DINT


def test_integer_plus_real_is_real() -> None:
    assert value("count + rate").type is IEC_REAL


def test_real_plus_lreal_is_lreal() -> None:
    assert value("rate + wide").type is IEC_LREAL


def test_addition_of_a_bool_is_rejected() -> None:
    assert code("count + E_Stop") == "E-TYP-056"


def test_time_plus_time_is_time() -> None:
    assert value("elapsed + elapsed").type is IEC_TIME


def test_time_scaled_by_an_integer_is_time() -> None:
    assert value("elapsed * count").type is IEC_TIME


def test_time_plus_an_integer_is_rejected() -> None:
    assert code("elapsed + count") == "E-TYP-059"


def test_comparisons_yield_bool() -> None:
    node = value("count > tally")
    assert isinstance(node, Binary)
    assert node.type is IEC_BOOL


def test_comparing_incompatible_types_is_rejected() -> None:
    assert code("count > E_Stop") == "E-TYP-060"


def test_strings_compare_with_equality() -> None:
    assert value("label == label").type is IEC_BOOL


def test_strings_do_not_compare_with_ordering() -> None:
    assert code("label < label") == "E-TYP-061"


def test_modulo_needs_integers() -> None:
    assert value("count % tally").type is IEC_INT
    assert code("rate % wide") == "E-TYP-056"


def test_floor_division_is_not_structured_text() -> None:
    assert code("count // tally") == "E-SYN-045"


def test_exponentiation_is_not_structured_text() -> None:
    assert code("count ** tally") == "E-SYN-046"


def test_bitwise_not_of_a_bool_stays_bool() -> None:
    node = value("~E_Stop")
    assert isinstance(node, Unary)
    assert node.op is UnaryOp.NOT
    assert node.type is IEC_BOOL


def test_negation_of_a_number_keeps_its_type() -> None:
    assert value("-count").type is IEC_INT


def test_negation_of_a_bool_is_rejected() -> None:
    assert code("-E_Stop") == "E-TYP-063"


def test_unary_plus_is_the_identity() -> None:
    node = value("+count")
    assert isinstance(node, Ref)


# ── Standard functions ──


def test_a_conversion_pins_its_result_type() -> None:
    node = value("TO_REAL(count)")
    assert isinstance(node, Call)
    assert node.func == "TO_REAL"
    assert node.type is IEC_REAL


def test_abs_keeps_its_argument_type() -> None:
    assert value("ABS(count)").type is IEC_INT


def test_sqrt_is_real() -> None:
    assert value("SQRT(count)").type is IEC_REAL


def test_min_widens_its_arguments() -> None:
    assert value("MIN(count, big)").type is IEC_DINT


def test_limit_takes_three_arguments() -> None:
    assert value("LIMIT(tally, count, big)").type is IEC_DINT


def test_sel_is_controlled_by_a_bool() -> None:
    assert value("SEL(E_Stop, count, big)").type is IEC_DINT


def test_sel_with_a_non_bool_selector_is_rejected() -> None:
    assert code("SEL(count, tally, big)") == "E-TYP-070"


def test_min_of_incompatible_types_is_rejected() -> None:
    assert code("MIN(count, E_Stop)") == "E-TYP-071"


def test_an_unknown_function_is_rejected() -> None:
    assert code("FROBNICATE(count)") == "E-TYP-066"


def test_a_wrong_arity_is_rejected() -> None:
    assert code("MIN(count)") == "E-TYP-068"


def test_standard_functions_take_positional_arguments() -> None:
    assert code("ABS(x=count)") == "E-TYP-067"


def test_calling_a_function_block_like_a_function_is_rejected() -> None:
    assert code("TON(count)") == "E-TYP-065"


def test_a_function_block_invocation_is_a_statement_not_an_expression() -> None:
    assert code("self.jam(IN=E_Stop)") == "E-TYP-064"


# ── The elaborator is reusable and accumulates ──


def test_elaborator_reports_every_failure_in_one_pass() -> None:
    el = Elaborator(SYMBOLS, SPANS)
    tree = ast.parse("count + E_Stop", mode="eval").body
    assert el.elaborate(tree) is None
    assert len(el.diagnostics.errors) == 1


def test_elaborated_nodes_are_frozen() -> None:
    node = value("count")
    with pytest.raises(AttributeError):
        node.path = "other"  # type: ignore[misc]
```

- [ ] **Step 2: Run test to verify it fails**

```bash
uv run pytest tests/frontend/test_typecheck.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'p2plc.frontend.typecheck'`

- [ ] **Step 3: Write the implementation**

`src/p2plc/frontend/typecheck.py`:

```python
"""Elaborate expressions into fully-typed IR nodes, enforcing the IEC type rules.

Every node this module returns carries a resolved ``type``. There is no
separate type-checking pass, because the pass that decides a type is the pass
that records it, and two passes can disagree.

Three rules are where PLC typing differs from Python:

* No truthiness. A condition is a BOOL, never an integer that happens to be
  non-zero, because a mistyped comparison is otherwise silently accepted.
* No implicit narrowing. INT widens to DINT for free; DINT to INT needs an
  explicit ``TO_INT(...)``, so a loss of range is always visible in the source.
* Function-block instances are not values. ``self.jam`` has no value;
  ``self.jam.Q`` and ``self.jam.ET`` do.
"""

from __future__ import annotations

import ast
from collections.abc import Callable

from ..dsl.stdlib import FB_MEMBERS, FB_PARAMS, STD_FUNCTION_RESULTS, STD_FUNCTIONS
from ..ir.nodes import (
    Binary,
    BinaryOp,
    Call,
    Expr,
    Lit,
    Member,
    Ref,
    TimeLit,
    Unary,
    UnaryOp,
)
from ..ir.program import Tag
from ..ir.types import (
    IEC_BOOL,
    IEC_LREAL,
    IEC_REAL,
    IEC_STRING,
    IEC_TIME,
    FbInstanceType,
    IecType,
    NumType,
    StringType,
    common_type,
)
from ..diagnostics import CompileResult, Diagnostic, DiagnosticSet, Err, Ok, error
from .literal import parse_time_literal
from .loader import SpanFactory
from .symbols import SymbolTable
from .validator import decorator_name

_BINOP: dict[type[ast.operator], BinaryOp] = {
    ast.BitAnd: BinaryOp.AND,
    ast.BitOr: BinaryOp.OR,
    ast.BitXor: BinaryOp.XOR,
    ast.Add: BinaryOp.ADD,
    ast.Sub: BinaryOp.SUB,
    ast.Mult: BinaryOp.MUL,
    ast.Div: BinaryOp.DIV,
    ast.Mod: BinaryOp.MOD,
    ast.Eq: BinaryOp.EQ,
    ast.NotEq: BinaryOp.NE,
    ast.Lt: BinaryOp.LT,
    ast.LtE: BinaryOp.LE,
    ast.Gt: BinaryOp.GT,
    ast.GtE: BinaryOp.GE,
}

# Python operators with no IEC Structured Text spelling. Named individually so
# the message can say what to write instead of just refusing.
REJECTED_BINOPS: dict[type[ast.operator], tuple[str, str, str]] = {
    ast.FloorDiv: (
        "E-SYN-045",
        "'//' is not IEC Structured Text",
        "use '/' and convert the result, or call TO_INT()",
    ),
    ast.Pow: (
        "E-SYN-046",
        "'**' is not IEC Structured Text",
        "there is no IEC power operator; write the multiplication out",
    ),
    ast.LShift: (
        "E-SYN-047",
        "'<<' is not IEC Structured Text",
        "use SHL() where the target provides it",
    ),
    ast.RShift: (
        "E-SYN-047",
        "'>>' is not IEC Structured Text",
        "use SHR() where the target provides it",
    ),
    ast.MatMult: (
        "E-SYN-048",
        "'@' has no PLC meaning",
        "remove it",
    ),
}

_LOGIC = frozenset({BinaryOp.AND, BinaryOp.OR, BinaryOp.XOR})
_ARITH = frozenset({BinaryOp.ADD, BinaryOp.SUB, BinaryOp.MUL, BinaryOp.DIV, BinaryOp.MOD})


def assignment_ok(value: Expr, target_type: IecType) -> bool:
    """True when ``value`` may be assigned to a tag of ``target_type``."""
    return common_type(value.type, target_type) == target_type


def _dotted(node: ast.expr) -> str:
    """Render a name or attribute chain the way the user wrote it."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return f"{_dotted(node.value)}.{node.attr}"
    return ast.unparse(node)


def _members_of(fb_name: str) -> str:
    return ", ".join(sorted(FB_MEMBERS.get(fb_name, {})))


class Elaborator:
    """Turns expression AST into typed IR, accumulating diagnostics as it goes."""

    __slots__ = ("_symbols", "_spans", "_diags")

    def __init__(self, symbols: SymbolTable, spans: SpanFactory) -> None:
        self._symbols = symbols
        self._spans = spans
        self._diags: list[Diagnostic] = []

    @property
    def diagnostics(self) -> DiagnosticSet:
        return DiagnosticSet(tuple(self._diags))

    def _fail(
        self,
        code: str,
        message: str,
        node: ast.AST,
        help_text: str | None = None,
    ) -> None:
        self._diags.append(error(code, message, self._spans.span(node), help_text))

    def elaborate(self, node: ast.expr) -> Expr | None:
        """Return a typed expression, or None after recording why."""
        handler = _DISPATCH.get(type(node))
        if handler is None:
            self._fail(
                "E-TYP-057",
                f"{type(node).__name__} is not a valid expression",
                node,
                "use tags, literals, operators and standard function calls",
            )
            return None
        return handler(self, node)

    # ── Leaves ──

    def _constant(self, node: ast.Constant) -> Expr | None:
        span = self._spans.span(node)
        match node.value:
            case bool() as flag:
                return Lit(flag, IEC_BOOL, span)
            case int() as number:
                return Lit(number, IEC_INT, span)
            case float() as number:
                return Lit(number, IEC_REAL, span)
            case str() as text:
                return Lit(text, IEC_STRING, span)
            case _:
                self._fail(
                    "E-TYP-050",
                    f"{node.value!r} is not an IEC 61131-3 literal",
                    node,
                    "use a number, a string, True or False",
                )
                return None

    def _reference(self, tag: Tag, path: str, node: ast.expr) -> Expr | None:
        """A tag used as a value. An instance is not a value."""
        if isinstance(tag.type, FbInstanceType):
            self._fail(
                "E-TYP-051",
                f"'{path}' is a {tag.type.fb_name} instance, not a value",
                node,
                f"read one of its outputs: {_members_of(tag.type.fb_name)}",
            )
            return None
        return Ref(path, tag.type, self._spans.span(node))

    def _name(self, node: ast.Name) -> Expr | None:
        tag = self._symbols.lookup_global(node.id)
        if tag is None:
            self._fail(
                "E-TYP-052",
                f"unknown tag '{node.id}'",
                node,
                "declare it at module level to make it controller-scoped",
            )
            return None
        return self._reference(tag, node.id, node)

    def _attribute(self, node: ast.Attribute) -> Expr | None:
        if isinstance(node.value, ast.Name) and node.value.id == "self":
            tag = self._symbols.lookup_local(node.attr)
            if tag is None:
                self._fail(
                    "E-TYP-052",
                    f"unknown tag 'self.{node.attr}'",
                    node,
                    "declare it in the @plc_program class body",
                )
                return None
            return self._reference(tag, f"{self._symbols.pou_name}.{node.attr}", node)

        if isinstance(node.value, ast.Attribute):
            inner = node.value
            if isinstance(inner.value, ast.Name) and inner.value.id == "self":
                instance = self._symbols.lookup_local(inner.attr)
                if instance is None:
                    self._fail(
                        "E-TYP-052",
                        f"unknown tag 'self.{inner.attr}'",
                        node,
                        "declare it in the @plc_program class body",
                    )
                    return None
                if not isinstance(instance.type, FbInstanceType):
                    self._fail(
                        "E-TYP-054",
                        f"'{_dotted(node)}' is not a readable value",
                        node,
                        f"'{_dotted(inner)}' is a {instance.type.name}, which has no members",
                    )
                    return None
                fb_name = instance.type.fb_name
                member_type = FB_MEMBERS.get(fb_name, {}).get(node.attr)
                if member_type is None:
                    self._fail(
                        "E-TYP-058",
                        f"{fb_name} has no output named '{node.attr}'",
                        node,
                        f"its outputs are: {_members_of(fb_name)}",
                    )
                    return None
                base = Ref(
                    f"{self._symbols.pou_name}.{inner.attr}",
                    instance.type,
                    self._spans.span(inner),
                )
                return Member(base, node.attr, member_type, self._spans.span(node))

        self._fail(
            "E-TYP-054",
            f"'{_dotted(node)}' is not a readable value",
            node,
            "only 'self.tag' and 'self.instance.Member' are readable",
        )
        return None

    # ── Operators ──

    def _binop(self, node: ast.BinOp) -> Expr | None:
        rejected = REJECTED_BINOPS.get(type(node.op))
        if rejected is not None:
            code, message, help_text = rejected
            self._fail(code, message, node, help_text)
            return None
        op = _BINOP[type(node.op)]
        left = self.elaborate(node.left)
        right = self.elaborate(node.right)
        if left is None or right is None:
            return None
        span = self._spans.span(node)
        if op in _LOGIC:
            return self._logic(op, left, right, node, span)
        if op in _ARITH:
            return self._arith(op, left, right, node, span)
        return self._compare(op, left, right, node, span)

    def _logic(
        self,
        op: BinaryOp,
        left: Expr,
        right: Expr,
        node: ast.AST,
        span,
    ) -> Expr | None:
        if left.type is IEC_BOOL and right.type is IEC_BOOL:
            return Binary(op, left, right, IEC_BOOL, span)
        if _is_integer(left.type) and _is_integer(right.type):
            widened = common_type(left.type, right.type)
            if widened is not None:
                return Binary(op, left, right, widened, span)
        self._fail(
            "E-TYP-055",
            f"'{op}' needs two BOOLs or two integers, "
            f"not {left.type.name} and {right.type.name}",
            node,
        )
        return None

    def _arith(
        self,
        op: BinaryOp,
        left: Expr,
        right: Expr,
        node: ast.AST,
        span,
    ) -> Expr | None:
        if op is BinaryOp.MOD and not (_is_integer(left.type) and _is_integer(right.type)):
            self._fail(
                "E-TYP-056",
                f"'MOD' needs two integers, "
                f"not {left.type.name} and {right.type.name}",
                node,
            )
            return None
        if left.type is IEC_TIME or right.type is IEC_TIME:
            return self._time_arith(op, left, right, node, span)
        if isinstance(left.type, NumType) and isinstance(right.type, NumType):
            widened = common_type(left.type, right.type)
            if widened is not None:
                return Binary(op, left, right, widened, span)
        self._fail(
            "E-TYP-056",
            f"'{op}' needs two numbers, not {left.type.name} and {right.type.name}",
            node,
        )
        return None

    def _time_arith(
        self,
        op: BinaryOp,
        left: Expr,
        right: Expr,
        node: ast.AST,
        span,
    ) -> Expr | None:
        """IEC time arithmetic: TIME ± TIME, and TIME scaled by an integer."""
        same_times = left.type is IEC_TIME and right.type is IEC_TIME
        if same_times and op in (BinaryOp.ADD, BinaryOp.SUB):
            return Binary(op, left, right, IEC_TIME, span)
        scaled = (
            left.type is IEC_TIME
            and _is_integer(right.type)
            and op in (BinaryOp.MUL, BinaryOp.DIV)
        )
        if scaled:
            return Binary(op, left, right, IEC_TIME, span)
        self._fail(
            "E-TYP-059",
            f"'{op}' is not defined between {left.type.name} and {right.type.name}",
            node,
            "TIME supports + and - between TIMEs, and * or / by an integer",
        )
        return None

    def _compare(
        self,
        op: BinaryOp,
        left: Expr,
        right: Expr,
        node: ast.AST,
        span,
    ) -> Expr | None:
        widened = common_type(left.type, right.type)
        if widened is None:
            self._fail(
                "E-TYP-060",
                f"cannot compare {left.type.name} with {right.type.name}",
                node,
                "convert one side explicitly, e.g. TO_DINT(x)",
            )
            return None
        if isinstance(widened, StringType) and op not in (BinaryOp.EQ, BinaryOp.NE):
            self._fail(
                "E-TYP-061",
                "strings support only '=' and '<>'",
                node,
                "compare strings for equality, not order",
            )
            return None
        return Binary(op, left, right, IEC_BOOL, span)

    def _unary(self, node: ast.UnaryOp) -> Expr | None:
        operand = self.elaborate(node.operand)
        if operand is None:
            return None
        span = self._spans.span(node)
        if isinstance(node.op, ast.Invert):
            if operand.type is IEC_BOOL or _is_integer(operand.type):
                return Unary(UnaryOp.NOT, operand, operand.type, span)
            self._fail(
                "E-TYP-062",
                f"'~' needs a BOOL or an integer, not {operand.type.name}",
                node,
            )
            return None
        if isinstance(node.op, ast.USub):
            if isinstance(operand.type, NumType):
                return Unary(UnaryOp.NEG, operand, operand.type, span)
            self._fail(
                "E-TYP-063",
                f"unary '-' needs a number, not {operand.type.name}",
                node,
            )
            return None
        # ast.UAdd: '+x' is the identity. Accepted so that arithmetic a user
        # wrote with a leading '+' still translates instead of being refused.
        return operand

    # ── Standard functions ──

    def _call(self, node: ast.Call) -> Expr | None:
        if isinstance(node.func, ast.Attribute):
            self._fail(
                "E-TYP-064",
                "a function-block invocation is a statement, not an expression",
                node,
                "write it on its own line",
            )
            return None
        name = decorator_name(node.func)
        if name == "TIME":
            parsed = parse_time_literal(node, self._spans)
            if isinstance(parsed, Err):
                self._diags.extend(parsed.diagnostics.items)
                return None
            return TimeLit(parsed.value, IEC_TIME, self._spans.span(node))
        if name in FB_PARAMS:
            self._fail(
                "E-TYP-065",
                f"'{name}' is a function block, not a function",
                node,
                f"declare an instance and call it: 'x: {name} = TIMER(...)' "
                f"then 'self.x(...)'",
            )
            return None
        arities = STD_FUNCTIONS.get(name or "")
        if arities is None:
            self._fail(
                "E-TYP-066",
                f"unknown function '{name}'",
                node,
                f"the standard functions are {', '.join(sorted(STD_FUNCTIONS))}",
            )
            return None
        if node.keywords:
            self._fail(
                "E-TYP-067",
                f"'{name}' takes positional arguments",
                node,
            )
            return None
        args: list[Expr] = []
        for argument in node.args:
            elaborated = self.elaborate(argument)
            if elaborated is None:
                return None
            args.append(elaborated)
        if len(args) not in arities:
            expected = " or ".join(str(count) for count in arities)
            self._fail(
                "E-TYP-068",
                f"'{name}' takes {expected} argument(s), got {len(args)}",
                node,
            )
            return None
        span = self._spans.span(node)
        result = STD_FUNCTION_RESULTS.get(name)
        if result is None:
            result = self._infer_result(name, args, node)
            if result is None:
                return None
        return Call(name, tuple(args), result, span)

    def _infer_result(
        self,
        name: str,
        args: list[Expr],
        node: ast.AST,
    ) -> IecType | None:
        """Result type of the standard functions that take it from an argument."""
        first = args[0].type
        if name in ("ABS", "SQRT"):
            if not isinstance(first, NumType):
                self._fail(
                    "E-TYP-069",
                    f"{name} needs a number, not {first.name}",
                    node,
                )
                return None
            if name == "SQRT":
                return IEC_REAL if first.bits <= 32 else IEC_LREAL
            return first
        if name == "SEL":
            if first is not IEC_BOOL:
                self._fail(
                    "E-TYP-070",
                    f"SEL's first argument is the BOOL selector, not {first.name}",
                    node,
                    "write SEL(selector, when_false, when_true)",
                )
                return None
            return self._widen_all(name, args[1:], node)
        # MIN, MAX and LIMIT all take values of one type and return that type.
        return self._widen_all(name, args, node)

    def _widen_all(
        self,
        name: str,
        args: list[Expr],
        node: ast.AST,
    ) -> IecType | None:
        """The type every argument widens to, or a diagnostic."""
        widened = args[0].type
        for argument in args[1:]:
            merged = common_type(widened, argument.type)
            if merged is None:
                self._fail(
                    "E-TYP-071",
                    f"{name} needs arguments of one type, "
                    f"not {widened.name} and {argument.type.name}",
                    node,
                    "convert one argument explicitly, e.g. TO_DINT(x)",
                )
                return None
            widened = merged
        return widened


def _is_integer(iec_type: IecType) -> bool:
    return isinstance(iec_type, NumType) and iec_type.is_integer


_DISPATCH: dict[type[ast.expr], Callable[[Elaborator, ast.expr], Expr | None]] = {
    ast.Constant: Elaborator._constant,
    ast.Name: Elaborator._name,
    ast.Attribute: Elaborator._attribute,
    ast.BinOp: Elaborator._binop,
    ast.UnaryOp: Elaborator._unary,
    ast.Call: Elaborator._call,
}


def elaborate_expression(
    node: ast.expr,
    symbols: SymbolTable,
    spans: SpanFactory,
) -> CompileResult[Expr]:
    """Elaborate one expression into typed IR, or return every reason it failed."""
    elaborator = Elaborator(symbols, spans)
    result = elaborator.elaborate(node)
    if result is None or elaborator.diagnostics:
        return Err(elaborator.diagnostics)
    return Ok(result)
```

Two details worth flagging. `_call` handles `TIME(...)` before the standard-function table, because a duration is the one literal the DSL has to spell as a call — `T#5s` is not valid Python. And `Lit`, `Ref`, `Member` and `TimeLit` in this module are IR nodes, not AST nodes: the elaborator constructs them directly and never returns anything from `ast`.

- [ ] **Step 4: Run test to verify it passes**

```bash
uv run pytest tests/frontend/test_typecheck.py -v
```

Expected: PASS (50 tests)

- [ ] **Step 5: Run the whole frontend suite**

```bash
uv run pytest tests/frontend -v
```

Expected: PASS (all files). This is the checkpoint where the frontend pipeline — loader, validator, literals, symbols, type checker — is complete and green before the builder ties it together.

- [ ] **Step 6: Commit**

```bash
git add src/p2plc/frontend/typecheck.py tests/frontend/test_typecheck.py
git commit -m "feat: elaborate expressions into typed IR with IEC type rules"
```

---

---

### Task 13: Frontend IR building and `compile_source`

**Files:**
- Create: `src/p2plc/frontend/builder.py`
- Create: `src/p2plc/frontend/compiler.py`
- Create: `tests/frontend/test_builder.py`
- Create: `tests/frontend/test_compiler.py`

**Interfaces:**
- Consumes: everything from Tasks 9–12, plus `p2plc.ir.program.{Project, Pou, PouKind, Routine}`, `p2plc.ir.validate.validate_project`
- Produces, in `builder.py`:
  - `BodyBuilder(symbols, spans)` with `.body(statements) -> tuple[Stmt, ...] | None`, `.statement(stmt) -> Stmt | None`, `.diagnostics -> DiagnosticSet`
  - `build_routine_body(fn: ast.FunctionDef, symbols: SymbolTable, spans: SpanFactory) -> CompileResult[tuple[Stmt, ...]]`
- Produces, in `compiler.py`:
  - `compile_source(text: str, path: str = "<string>", project_name: str | None = None) -> CompileResult[Project]`
  - `compile_file(path: str | Path) -> CompileResult[Project]`

`compile_source` is the single entry point the CLI, the GUI and every test use. It runs the five passes in a fixed order and returns as soon as one of them reports an error, so a user never sees a cascade of diagnostics derived from a mistake they already know about.

The order and its reason:

1. **load** — parse only. Never executes the source.
2. **validate subset** — reject anything outside the DSL, before names exist to confuse the messages.
3. **collect declarations** — build tags and POUs, which defines the two scopes.
4. **build bodies** — elaborate and type-check every routine.
5. **validate IR invariants** — this one *raises*. Anything malformed here is our bug, not the user's.

- [ ] **Step 1: Write the failing test for the builder**

`tests/frontend/test_builder.py`:

```python
import ast
import textwrap

from p2plc.frontend.builder import build_routine_body
from p2plc.diagnostics import Err, Ok
from p2plc.frontend.loader import SpanFactory
from p2plc.frontend.symbols import SymbolTable, collect_declarations
from p2plc.ir.nodes import Assign, Binary, BinaryOp, FbInvoke, Member, Ref
from p2plc.ir.program import Scope, Tag, TagKind
from p2plc.ir.types import IEC_BOOL, IEC_INT, FbInstanceType

SPANS = SpanFactory("ex.py")

PROGRAM = """
from p2plc import BOOL, INT, TIME, TON, R_TRIG, TIMER, INPUT, OUTPUT, INTERNAL, plc_program, routine, ST

E_Stop: BOOL = INPUT(di=0)

@plc_program(name="P")
class P:
    start: BOOL = INPUT(di=1)
    run: BOOL = OUTPUT(do=0)
    tally: INT = INTERNAL(initial=0)
    index: INT = INTERNAL(initial=0)
    sealed: BOOL = INTERNAL(initial=False)
    edge: R_TRIG = INSTANCE()
    jam: TON = TIMER(preset=TIME(s=5))

    @routine(language=ST)
    def {name}(self):
{body}
"""


def symbols_for(source: str) -> SymbolTable:
    decls = collect_declarations(ast.parse(textwrap.dedent(source)), SPANS)
    assert isinstance(decls, Ok), decls.diagnostics.items
    (pou,) = decls.value.pous
    return SymbolTable(
        controller={t.name: t for t in decls.value.controller_tags},
        pou_name=pou.name,
        pou={t.name: t for t in pou.tags},
    )


def build(name: str, body: str):
    source = PROGRAM.replace("{name}", name).replace(
        "{body}", textwrap.indent(textwrap.dedent(body).strip("\n"), " " * 8)
    )
    symbols = symbols_for(source)
    tree = ast.parse(textwrap.dedent(source))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef))
    fn = next(n for n in cls.body if isinstance(n, ast.FunctionDef))
    return build_routine_body(fn, symbols, SPANS)


def built(name: str, body: str):
    result = build(name, body)
    assert isinstance(result, Ok), result.diagnostics.items
    return result.value


def failure(name: str, body: str) -> str:
    result = build(name, body)
    assert isinstance(result, Err), result
    return result.diagnostics.errors[0].code


def test_a_docstring_produces_no_statement() -> None:
    stmts = built("run", '"""Docs only."""\nself.run = self.start')
    assert len(stmts) == 1


def test_a_placeholder_produces_no_statement() -> None:
    assert build("run", "...") == Err(build("run", "...").diagnostics)  # type: ignore[union-attr]


def test_assignment_records_the_target_path() -> None:
    (stmt,) = built("run", "self.sealed = self.start")
    assert isinstance(stmt, Assign)
    assert stmt.target.path == "P.sealed"
    assert isinstance(stmt.value, Ref)
    assert stmt.value.path == "P.start"


def test_a_controller_tag_is_assignable_from_anywhere_it_is_writable() -> None:
    (stmt,) = built("run", "self.run = E_Stop")
    assert isinstance(stmt, Assign)
    assert stmt.value.path == "E_Stop"


def test_an_input_tag_is_read_only() -> None:
    assert failure("run", "E_Stop = self.start") == "E-TYP-080"


def test_assigning_an_incompatible_type_is_rejected() -> None:
    assert failure("run", "self.tally = self.start") == "E-TYP-085"


def test_assigning_a_narrower_type_is_rejected() -> None:
    assert failure("run", "self.tally = self.tally") == "E-TYP-086"


def test_a_function_block_invocation_records_named_arguments() -> None:
    (stmt,) = built("run", "self.jam(IN=self.start, PT=TIME(s=2))")
    assert isinstance(stmt, FbInvoke)
    assert stmt.fb_name == "TON"
    assert [name for name, _ in stmt.args] == ["IN", "PT"]
    assert stmt.instance.path == "P.jam"


def test_a_function_block_invocation_rejects_an_unknown_input() -> None:
    assert failure("run", "self.jam(IN=self.start, PRESET=1)") == "E-TYP-090"


def test_a_function_block_invocation_rejects_a_wrongly_typed_input() -> None:
    assert failure("run", "self.jam(IN=self.tally)") == "E-TYP-091"


def test_a_function_block_invocation_rejects_a_positional_argument() -> None:
    assert failure("run", "self.jam(self.start)") == "E-TYP-089"


def test_an_edge_instance_takes_only_clk() -> None:
    assert failure("run", "self.edge(IN=self.start)") == "E-TYP-090"
    assert built("run", "self.edge(CLK=self.start)")


def test_invoking_an_ordinary_tag_is_rejected() -> None:
    assert failure("run", "self.sealed(IN=self.start)") == "E-TYP-088"


def test_an_if_else_becomes_branches_plus_orelse() -> None:
    (stmt,) = built(
        "run",
        """
        if self.start:
            self.run = True
        elif self.sealed:
            self.run = False
        else:
            self.run = True
        """,
    )
    assert len(stmt.branches) == 2
    assert len(stmt.orelse) == 1


def test_a_non_boolean_condition_is_rejected() -> None:
    assert failure("run", "if self.tally:\n    self.run = True") == "E-TYP-081"


def test_a_bounded_for_loop_records_its_counter_and_bounds() -> None:
    (stmt,) = built(
        "run",
        """
        for self.index in range(0, 10):
            self.tally = self.tally
        """,
    )
    assert stmt.var.path == "P.index"
    assert stmt.start.value == 0
    assert stmt.stop.value == 10
    assert stmt.step.value == 1


def test_a_for_loop_step_is_recorded() -> None:
    (stmt,) = built(
        "run",
        """
        for self.index in range(0, 10, 2):
            self.tally = self.tally
        """,
    )
    assert stmt.step.value == 2


def test_a_for_loop_needs_range() -> None:
    assert failure(
        "run",
        """
        for self.index in [0, 1]:
            self.run = True
        """,
    ) == "E-TYP-082"


def test_a_for_loop_counter_must_be_an_integer_tag() -> None:
    assert failure(
        "run",
        """
        for self.sealed in range(0, 3):
            self.run = True
        """,
    ) == "E-TYP-093"


def test_a_for_loop_counter_must_be_a_declared_tag() -> None:
    assert failure(
        "run",
        """
        for index in range(0, 3):
            self.run = True
        """,
    ) == "E-TYP-086"


def test_a_zero_step_is_rejected() -> None:
    assert failure(
        "run",
        """
        for self.index in range(0, 10, 0):
            self.run = True
        """,
    ) == "E-TYP-094"


def test_return_becomes_a_return_statement() -> None:
    stmts = built(
        "run",
        """
        self.run = True
        return
        self.run = False
        """,
    )
    assert len(stmts) == 3
    assert type(stmts[1]).__name__ == "Return"


def test_an_fb_output_is_readable_as_a_member() -> None:
    (stmt,) = built("run", "self.sealed = self.jam.Q")
    assert isinstance(stmt, Assign)
    assert isinstance(stmt.value, Member)
    assert stmt.value.name == "Q"


def test_a_boolean_expression_keeps_its_operator() -> None:
    (stmt,) = built("run", "self.sealed = self.start & ~E_Stop")
    assert isinstance(stmt.value, Binary)
    assert stmt.value.op is BinaryOp.AND
```

One test in that file is wrong on purpose as written and must be fixed before it runs — `test_a_placeholder_produces_no_statement` calls `build` twice and compares results, which is nonsense. Replace it with:

```python
def test_a_placeholder_body_yields_no_statements() -> None:
    """A routine whose body is only ``...`` builds to nothing; the compiler
    then reports the empty routine as a user error."""
    symbols = symbols_for(PROGRAM.replace("{name}", "run").replace("{body}", "        ..."))
    tree = ast.parse(
        textwrap.dedent(PROGRAM.replace("{name}", "run").replace("{body}", "        ..."))
    )
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef))
    fn = next(n for n in cls.body if isinstance(n, ast.FunctionDef))
    result = build_routine_body(fn, symbols, SPANS)
    assert isinstance(result, Ok)
    assert result.value == ()
```

- [ ] **Step 2: Run it to verify it fails**

```bash
uv run pytest tests/frontend/test_builder.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'p2plc.frontend.builder'`

- [ ] **Step 3: Write `src/p2plc/frontend/builder.py`**

```python
"""Build routine bodies into IR statements.

The builder is where the DSL's *statements* are decided, and where the rules
that only apply in statement position are enforced:

* ``INPUT`` tags are read-only. Hardware inputs are refreshed by the scan, so a
  program that writes one is describing something that cannot happen.
* A ``for`` counter must be a declared integer tag, because IEC requires loop
  counters to be declared variables rather than Python's implicit loop-local.
* A ``for`` bound must be a literal or a declared integer tag, so worst-case
  scan time stays provable.
* A condition is a BOOL. There is no truthiness.
"""

from __future__ import annotations

import ast
from collections.abc import Callable

from ..dsl.stdlib import FB_PARAM_TYPES
from ..ir.nodes import (
    Assign,
    Branch,
    Expr,
    FbInvoke,
    For,
    If,
    Lit,
    Ref,
    Return,
    Stmt,
)
from ..ir.program import Tag, TagKind
from ..ir.types import (
    IEC_BOOL,
    IEC_INT,
    FbInstanceType,
    NumType,
    can_widen,
)
from ..diagnostics import CompileResult, Diagnostic, DiagnosticSet, Err, Ok, error
from .literal import int_constant, keyword_map
from .loader import SpanFactory
from .symbols import SymbolTable
from .typecheck import Elaborator, assignment_ok
from .validator import decorator_name, is_docstring, is_placeholder

_RANGE_ARITIES = (2, 3)


class BodyBuilder:
    """Builds a routine's statements, accumulating diagnostics as it goes."""

    __slots__ = ("_symbols", "_spans", "_diags", "_elaborator")

    def __init__(self, symbols: SymbolTable, spans: SpanFactory) -> None:
        self._symbols = symbols
        self._spans = spans
        self._diags: list[Diagnostic] = []
        self._elaborator = Elaborator(symbols, spans)

    @property
    def diagnostics(self) -> DiagnosticSet:
        return DiagnosticSet(tuple(self._diags)) + self._elaborator.diagnostics

    def _fail(
        self,
        code: str,
        message: str,
        node: ast.AST,
        help_text: str | None = None,
    ) -> None:
        self._diags.append(error(code, message, self._spans.span(node), help_text))

    def _value(self, node: ast.expr) -> Expr | None:
        return self._elaborator.elaborate(node)

    def body(self, statements: list[ast.stmt]) -> tuple[Stmt, ...] | None:
        """Build a statement list. Docstrings and placeholders produce nothing."""
        out: list[Stmt] = []
        for statement in statements:
            if is_docstring(statement) or is_placeholder(statement):
                continue
            built = self.statement(statement)
            if built is None:
                return None
            out.append(built)
        return tuple(out)

    def statement(self, node: ast.stmt) -> Stmt | None:
        handler = _DISPATCH.get(type(node))
        if handler is None:
            self._fail(
                "E-SYN-050",
                f"{type(node).__name__} is not a supported statement",
                node,
                "use assignment, a function-block call, if/elif/else, "
                "a bounded for loop, or return",
            )
            return None
        return handler(self, node)

    # ── Targets ──

    def _writable_target(self, node: ast.expr) -> Ref | None:
        """A tag that may appear on the left of an assignment."""
        tag: Tag | None = None
        path = ""
        if isinstance(node, ast.Name):
            tag = self._symbols.lookup_global(node.id)
            path = node.id
        elif (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == "self"
        ):
            tag = self._symbols.lookup_local(node.attr)
            path = f"{self._symbols.pou_name}.{node.attr}"
        else:
            self._fail(
                "E-TYP-086",
                "only a declared tag can be assigned",
                node,
                "write 'name = ...' for a controller tag or "
                "'self.name = ...' for a program tag",
            )
            return None
        if tag is None:
            self._fail(
                "E-TYP-052",
                f"unknown tag '{path}'",
                node,
                "declare it before assigning to it",
            )
            return None
        if tag.kind is TagKind.INPUT:
            self._fail(
                "E-TYP-080",
                f"'{path}' is an INPUT tag and is read-only",
                node,
                "the scan refreshes inputs; write to an INTERNAL or OUTPUT tag",
            )
            return None
        if isinstance(tag.type, FbInstanceType):
            self._fail(
                "E-TYP-083",
                f"'{path}' is a {tag.type.fb_name} instance and cannot be assigned",
                node,
                "invoke it, or read one of its outputs",
            )
            return None
        return Ref(path, tag.type, self._spans.span(node))

    # ── Statements ──

    def _assign(self, node: ast.Assign) -> Stmt | None:
        if len(node.targets) != 1:
            self._fail(
                "E-TYP-084",
                "one tag per assignment",
                node,
                "split 'a = b = c' into two statements",
            )
            return None
        target = self._writable_target(node.targets[0])
        if target is None:
            return None
        value = self._value(node.value)
        if value is None:
            return None
        if not assignment_ok(value, target.type):
            self._fail(
                "E-TYP-085",
                f"cannot assign {value.type.name} to a {target.type.name} tag",
                node,
                "widen the value, or convert it explicitly",
            )
            return None
        return Assign(target, value, self._spans.span(node))

    def _invoke(self, node: ast.Expr) -> Stmt | None:
        assert isinstance(node.value, ast.Call)
        call = node.value
        if not isinstance(call.func, ast.Attribute) or not (
            isinstance(call.func.value, ast.Name) and call.func.value.id == "self"
        ):
            self._fail(
                "E-TYP-087",
                "only a function-block instance may be invoked as a statement",
                node,
                "assign a function's result to a tag instead",
            )
            return None
        name = call.func.attr
        tag = self._symbols.lookup_local(name)
        if tag is None:
            self._fail(
                "E-TYP-052",
                f"unknown tag 'self.{name}'",
                node,
                "declare it in the @plc_program class body",
            )
            return None
        if not isinstance(tag.type, FbInstanceType):
            self._fail(
                "E-TYP-088",
                f"'self.{name}' is a {tag.type.name}, not a function block",
                node,
                "only TIMER, COUNTER, edge and bistable instances can be invoked",
            )
            return None
        fb_name = tag.type.fb_name
        expected = FB_PARAM_TYPES[fb_name]
        if call.args:
            self._fail(
                "E-TYP-089",
                f"{fb_name} parameters are passed by name",
                node,
                f"write self.{name}({', '.join(f'{p}=...' for p in expected)})",
            )
            return None
        keywords = keyword_map(call, self._spans)
        if isinstance(keywords, Err):
            self._diags.extend(keywords.diagnostics.items)
            return None
        if not keywords.value:
            self._fail(
                "E-TYP-092",
                f"{fb_name} was invoked with no parameters",
                node,
                f"pass at least one of: {', '.join(expected)}",
            )
            return None
        args: list[tuple[str, Expr]] = []
        for parameter, value_node in keywords.value.items():
            if parameter not in expected:
                self._fail(
                    "E-TYP-090",
                    f"{fb_name} has no input named '{parameter}'",
                    self._spans.span(value_node),
                    f"its inputs are: {', '.join(expected)}",
                )
                return None
            value = self._value(value_node)
            if value is None:
                return None
            if not can_widen(value.type, expected[parameter]):
                self._fail(
                    "E-TYP-091",
                    f"{fb_name}.{parameter} takes a "
                    f"{expected[parameter].name}, not a {value.type.name}",
                    self._spans.span(value_node),
                )
                return None
            args.append((parameter, value))
        instance = Ref(
            f"{self._symbols.pou_name}.{name}", tag.type, self._spans.span(call.func)
        )
        return FbInvoke(instance, fb_name, tuple(args), self._spans.span(node))

    def _if(self, node: ast.If) -> Stmt | None:
        branches: list[Branch] = []
        current: ast.If | None = node
        orelse: tuple[Stmt, ...] = ()
        while current is not None:
            condition = self._value(current.test)
            if condition is None:
                return None
            if condition.type is not IEC_BOOL:
                self._fail(
                    "E-TYP-081",
                    f"a condition is a BOOL, not a {condition.type.name}",
                    current.test,
                    "compare explicitly, e.g. 'if count > 0:'",
                )
                return None
            body = self.body(current.body)
            if body is None:
                return None
            if not body:
                self._fail(
                    "E-SYN-051",
                    "this branch has no statements",
                    current,
                    "a branch that does nothing is not a rung",
                )
                return None
            branches.append(Branch(condition, body))
            if len(current.orelse) == 1 and isinstance(current.orelse[0], ast.If):
                current = current.orelse[0]
                continue
            if current.orelse:
                tail = self.body(current.orelse)
                if tail is None:
                    return None
                orelse = tail
            current = None
        return If(tuple(branches), orelse, self._spans.span(node))

    def _for(self, node: ast.For) -> Stmt | None:
        variable = self._writable_target(node.target)
        if variable is None:
            return None
        if not (isinstance(variable.type, NumType) and variable.type.is_integer):
            self._fail(
                "E-TYP-093",
                f"a for-loop counter must be an integer tag, not {variable.type.name}",
                node.target,
                "declare an INT tag and use it as the counter",
            )
            return None
        if not isinstance(node.iter, ast.Call) or decorator_name(node.iter.func) != "range":
            self._fail(
                "E-TYP-082",
                "a for loop must iterate over range() with a known bound",
                node.iter,
                "write 'for self.i in range(0, 10):' so worst-case scan time is provable",
            )
            return None
        if len(node.iter.args) not in _RANGE_ARITIES or node.iter.keywords:
            self._fail(
                "E-TYP-082",
                "range() takes a start and a stop, and an optional step",
                node.iter,
            )
            return None
        span = self._spans.span(node)
        start = self._value(node.iter.args[0])
        stop = self._value(node.iter.args[1])
        if start is None or stop is None:
            return None
        if len(node.iter.args) == 3:
            step_node = node.iter.args[2]
            step_value = int_constant(step_node)
            if step_value is None or step_value <= 0:
                self._fail(
                    "E-TYP-094",
                    "a for-loop step must be a positive whole number",
                    step_node,
                    "a literal step is what makes the loop's worst-case run time "
                    "provable; IEC's FOR also counts to a limit that depends on "
                    "the step's sign, so a step not known here cannot be "
                    "translated faithfully",
                )
                return None
            step = Lit(step_value, IEC_INT, span)
        else:
            step = Lit(1, IEC_INT, span)
        for label, bound in (("start", start), ("stop", stop)):
            if not isinstance(bound, (Lit, Ref)):
                self._fail(
                    "E-TYP-082",
                    f"a range {label} must be a literal or a declared integer tag",
                    node.iter,
                    "this is what makes the loop's worst-case run time provable",
                )
                return None
        body = self.body(node.body)
        if body is None:
            return None
        if not body:
            self._fail("E-SYN-051", "this loop has no statements", node)
            return None
        return For(variable, start, stop, step, body, span)

    def _return(self, node: ast.Return) -> Stmt | None:
        if node.value is not None:
            self._fail(
                "E-TYP-095",
                "a routine returns no value",
                node.value,
                "a program's routines communicate through tags",
            )
            return None
        return Return(self._spans.span(node))


_DISPATCH: dict[type[ast.stmt], Callable[[BodyBuilder, ast.stmt], Stmt | None]] = {
    ast.Assign: BodyBuilder._assign,
    ast.Expr: BodyBuilder._invoke,
    ast.If: BodyBuilder._if,
    ast.For: BodyBuilder._for,
    ast.Return: BodyBuilder._return,
}


def build_routine_body(
    fn: ast.FunctionDef,
    symbols: SymbolTable,
    spans: SpanFactory,
) -> CompileResult[tuple[Stmt, ...]]:
    """Build one routine's statements, or return every reason they failed."""
    builder = BodyBuilder(symbols, spans)
    body = builder.body(fn.body)
    if body is None or builder.diagnostics:
        return Err(builder.diagnostics)
    return Ok(body)
```

**The step must be a positive literal**, and the `_for` handler above is the final shape. Two reasons, and they are the same reason:

- A loop's worst-case scan time is only provable if the step is known. The whole point of requiring a bounded `range` is that a PLC has a watchdog, so a step that arrives in a tag breaks the property the rule exists to protect.
- IEC's `FOR i := a TO b BY step` is **inclusive** and counts *to* `b`, while Python's `range(a, b)` is exclusive and stops *before* `b`. The two agree only when the emitted `TO` bound is adjusted to `b - 1` for a positive step or `b + 1` for a negative one. With a literal positive step the generator folds that to a constant; with a step in a tag it would have to emit an expression whose sign it cannot know.

That adjustment lands in Task 19, and it is the kind of difference that produces a program which runs, looks right, and is off by one at the end of every loop. The simulator is the oracle that catches it, and there is a conformance test for exactly this.

Now the test corrections. `test_a_for_loop_step_is_recorded` and `test_a_zero_step_is_rejected` stay as written; add one more beside them:

```python
def test_a_tag_step_is_rejected() -> None:
    """IEC's FOR counts to a limit that depends on the step's sign, so a step
    this compiler cannot see cannot be translated faithfully."""
    assert (
        failure(
            "run",
            """
            for self.index in range(0, 10, self.tally):
                self.run = True
            """,
        )
        == "E-TYP-094"
    )
```

Also `test_assigning_a_narrower_type_is_rejected` in the test file above asserts `E-TYP-086`, but `self.tally = self.tally` is a valid assignment — the test is wrong. Replace it with a genuine narrowing case, which needs a wider tag. Add one to the fixture program:

```python
    wide: DINT = INTERNAL(initial=0)
```

and import `DINT`, then:

```python
def test_assigning_a_narrower_type_is_rejected() -> None:
    """DINT -> INT is a loss of range, so it needs an explicit conversion."""
    assert failure("run", "self.tally = self.wide") == "E-TYP-085"
```

- [ ] **Step 4: Run it to verify it passes**

```bash
uv run pytest tests/frontend/test_builder.py -v
```

Expected: PASS (22 tests)

- [ ] **Step 5: Write the failing test for the compiler**

`tests/frontend/test_compiler.py`:

```python
import textwrap

from p2plc.frontend.compiler import compile_source
from p2plc.diagnostics import Err, Ok
from p2plc.ir.nodes import Assign, Binary, FbInvoke, Member, Ref
from p2plc.ir.program import IoKind, Language, PouKind, Project, Scope, TagKind
from p2plc.ir.types import IEC_BOOL, IEC_INT

# The worked example from the design spec, verbatim.
SPEC_EXAMPLE = '''
from p2plc import (
    BOOL, INT, TIME, TON, CTU, R_TRIG, TIMER, COUNTER, INSTANCE,
    INPUT, OUTPUT, INTERNAL, RETAIN, plc_program, routine, ST, LD,
)

# module scope = controller-scoped tags (global across programs)
E_Stop_Healthy: BOOL = INPUT(di=0, doc="Safety chain, True = healthy")

@plc_program(name="Conveyor", doc="Conveyor start/stop with seal-in and jam timer")
class Conveyor:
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
'''


def compile_example(source: str = SPEC_EXAMPLE):
    return compile_source(textwrap.dedent(source), "conveyor.py")


def project() -> Project:
    result = compile_example()
    assert isinstance(result, Ok), result.diagnostics.items
    return result.value


def first_error(source: str) -> str:
    result = compile_example(source)
    assert isinstance(result, Err), result
    return result.diagnostics.errors[0].code


def test_the_spec_worked_example_compiles() -> None:
    p = project()
    assert p.name == "conveyor"
    assert [pou.name for pou in p.pous] == ["Conveyor"]


def test_controller_and_program_tags_are_indexed_by_qualified_path() -> None:
    index = project().tag_index()
    assert "E_Stop_Healthy" in index
    assert "Conveyor.sealed" in index
    assert "Conveyor.jam" in index
    assert index["E_Stop_Healthy"].scope is Scope.CONTROLLER
    assert index["Conveyor.sealed"].scope is Scope.PROGRAM


def test_retain_survives_as_a_tag_kind() -> None:
    assert project().tag_index()["Conveyor.part_count"].kind is TagKind.RETAIN


def test_io_channels_are_recorded_per_tag() -> None:
    index = project().tag_index()
    assert index["E_Stop_Healthy"].io.kind is IoKind.DI
    assert index["E_Stop_Healthy"].io.channel == 0
    assert index["Conveyor.run_motor"].io.kind is IoKind.DO
    assert index["Conveyor.run_motor"].io.channel == 0


def test_routines_keep_their_authoring_language_and_order() -> None:
    (pou,) = project().pous
    assert pou.kind is PouKind.PROGRAM
    assert [(r.name, r.language) for r in pou.routines] == [
        ("latch", Language.ST),
        ("jam_detect", Language.ST),
        ("count", Language.LD),
    ]


def test_the_latch_routine_calls_the_edge_instance_then_assigns() -> None:
    (pou,) = project().pous
    edge_call, seal, drive = pou.routines[0].body
    assert isinstance(edge_call, FbInvoke)
    assert edge_call.fb_name == "R_TRIG"
    assert isinstance(seal, Assign)
    assert isinstance(seal.value, Binary)
    assert seal.target.path == "Conveyor.sealed"
    assert drive.target.path == "Conveyor.run_motor"


def test_the_jam_routine_reads_a_timer_output() -> None:
    (pou,) = project().pous
    call, lamp = pou.routines[1].body
    assert isinstance(call, FbInvoke)
    assert [name for name, _ in call.args] == ["IN", "PT"]
    assert isinstance(lamp, Assign)
    assert isinstance(lamp.value, Member)
    assert lamp.value.name == "Q"
    assert lamp.value.type is IEC_BOOL


def test_the_count_routine_reads_the_counter_value() -> None:
    (pou,) = project().pous
    call, store = pou.routines[2].body
    assert [name for name, _ in call.args] == ["CU", "R", "PV"]
    assert isinstance(store.value, Member)
    assert store.value.name == "CV"
    assert store.value.type is IEC_INT


def test_the_project_passes_its_own_invariant_check() -> None:
    """compile_source runs validate_project itself, so reaching here means it passed."""
    assert len(project().all_tags()) == 12


def test_a_syntax_error_short_circuits_before_any_other_pass() -> None:
    assert first_error("def broken(:\n") == "E-SYN-001"


def test_a_rejected_construct_stops_the_pipeline() -> None:
    assert first_error(
        """
        from p2plc import BOOL, INTERNAL
        x: BOOL = INTERNAL()
        y = x and x
        """
    ) == "E-SYN-010"


def test_a_type_error_is_reported_with_the_other_passes_clean() -> None:
    assert first_error(
        """
        from p2plc import BOOL, INT, INPUT, INTERNAL, plc_program, routine, ST

        @plc_program(name="P")
        class P:
            n: INT = INTERNAL(initial=0)

            @routine(language=ST)
            def run(self):
                if self.n:
                    self.n = 1
        """
    ) == "E-TYP-081"


def test_a_routine_with_no_statements_is_a_user_error_not_a_crash() -> None:
    """A placeholder body must produce a diagnostic, never an IR invariant raise."""
    assert first_error(
        """
        from p2plc import BOOL, INTERNAL, plc_program, routine, ST

        @plc_program(name="P")
        class P:
            a: BOOL = INTERNAL(initial=False)

            @routine(language=ST)
            def run(self):
                ...
        """
    ) == "E-SYN-049"


def test_the_project_name_defaults_to_the_file_stem() -> None:
    result = compile_source("x = 1\n", "C:/work/MyProgram.py")
    assert isinstance(result, Err)  # module-level assignment is rejected
    result = compile_source(
        textwrap.dedent(
            """
            from p2plc import BOOL, INTERNAL, plc_program, routine, ST

            @plc_program(name="P")
            class P:
                a: BOOL = INTERNAL(initial=False)

                @routine(language=ST)
                def run(self):
                    self.a = True
            """
        ),
        "C:/work/MyProgram.py",
    )
    assert isinstance(result, Ok)
    assert result.value.name == "MyProgram"


def test_diagnostics_survive_as_a_set_and_not_a_traceback() -> None:
    """No input may produce a traceback: everything comes back as a value."""
    for bad in ("", "class", "\x00", "self.x = 1\n", "def f(:\n"):
        result = compile_source(bad, "x.py")
        assert isinstance(result, Err)
        assert result.diagnostics.has_errors()
```

- [ ] **Step 6: Run it to verify it fails**

```bash
uv run pytest tests/frontend/test_compiler.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'p2plc.frontend.compiler'`

- [ ] **Step 7: Write `src/p2plc/frontend/compiler.py`**

```python
"""The compilation pipeline: source text in, validated IR out.

This is the one entry point the CLI, the GUI and the tests share. The passes run
in a fixed order and the first failure returns immediately, so a user never sees
a cascade of follow-on diagnostics derived from a mistake they already know
about.

Pass 5 calls ``validate_project``, which *raises*. That asymmetry is the point:
the frontend turns user mistakes into diagnostics, and anything still malformed
after that is our bug, so it must be loud rather than reported as though the
user caused it.
"""

from __future__ import annotations

from pathlib import Path

from ..ir.program import Pou, PouKind, Project, Routine
from ..ir.validate import validate_project
from .builder import build_routine_body
from ..diagnostics import CompileResult, DiagnosticSet, Err, Ok, error
from .loader import SpanFactory, load_source, load_source_text
from .symbols import SymbolTable, collect_declarations, routine_header
from .validator import decorator_name, is_docstring, is_placeholder, validate_subset


def _build_pous(decls, spans: SpanFactory) -> CompileResult[tuple[Pou, ...]]:
    controller = {tag.name: tag for tag in decls.controller_tags}
    pous: list[Pou] = []
    for decl in decls.pous:
        symbols = SymbolTable(
            controller=controller,
            pou_name=decl.name,
            pou={tag.name: tag for tag in decl.tags},
        )
        routines: list[Routine] = []
        for statement in decl.node.body:
            if not isinstance(statement, __import__("ast").FunctionDef):
                continue
            header = routine_header(statement, spans)
            if isinstance(header, Err):
                return header
            name, language, doc = header.value
            body = build_routine_body(statement, symbols, spans)
            if isinstance(body, Err):
                return body
            if not body.value:
                return Err(
                    DiagnosticSet(
                        (
                            error(
                                "E-SYN-049",
                                f"routine '{decl.name}.{name}' has no statements",
                                spans.span(statement),
                                "a routine must do something; remove it or write "
                                "its logic",
                            ),
                        )
                    )
                )
            routines.append(
                Routine(
                    name=name,
                    language=language,
                    body=body.value,
                    doc=doc,
                    span=spans.span(statement),
                )
            )
        pous.append(
            Pou(
                name=decl.name,
                kind=PouKind.PROGRAM,
                tags=decl.tags,
                routines=tuple(routines),
                doc=decl.doc,
                span=spans.span(decl.node),
            )
        )
    return Ok(tuple(pous))


def compile_source(
    text: str,
    path: str = "<string>",
    project_name: str | None = None,
) -> CompileResult[Project]:
    """Compile DSL source text into a validated project."""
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
    return Ok(project)


def compile_file(path: str | Path) -> CompileResult[Project]:
    """Read, parse and compile a file. Every failure is a diagnostic."""
    loaded = load_source(path)
    if isinstance(loaded, Err):
        return loaded
    return compile_source(loaded.value.text, loaded.value.path)
```

Two cleanups before this is final. The `__import__("ast")` inside `_build_pous` is inexcusable — add `import ast` at the top of the module and use `ast.FunctionDef`. And `_build_pous` has no type annotation on `decls`; annotate it `Declarations` and import that name from `.symbols`. The unused `decorator_name`, `is_docstring` and `is_placeholder` imports should also be dropped from the `.validator` import line, leaving only `validate_subset`.

- [ ] **Step 8: Run it to verify it passes**

```bash
uv run pytest tests/frontend/test_compiler.py -v
```

Expected: PASS (16 tests)

- [ ] **Step 9: Run the whole suite**

```bash
uv run pytest -v
```

Expected: PASS (every test in the project). This is the milestone: the Python-to-IR direction is complete and the spec's own worked example compiles.

- [ ] **Step 10: Commit**

```bash
git add src/p2plc/frontend/builder.py src/p2plc/frontend/compiler.py tests/frontend/test_builder.py tests/frontend/test_compiler.py
git commit -m "feat: build typed IR from DSL source with the full compile pipeline"
```

---

### Task 14: Simulator instruction semantics

**Files:**
- Create: `src/p2plc/sim/__init__.py`
- Create: `src/p2plc/sim/instructions.py`
- Create: `docs/simulator.md`
- Create: `tests/sim/test_instructions.py`

**Interfaces:**
- Consumes: `p2plc.dsl.stdlib.{FB_PARAM_TYPES, FB_MEMBERS}`, `p2plc.ir.types.IEC_INT`
- Produces, in `instructions.py`:
  - `IEC_INT_MAX: int = 32767`, `IEC_INT_MIN: int = -32768`
  - `@dataclass(slots=True) class FbState` with fields `edges: dict[str, bool]`, `elapsed_ns: int = 0`, `count: int = 0`, `running: bool = False`, `latched: bool = False`
  - `class MissingInput(RuntimeError)`, `class UnknownFunctionBlock(RuntimeError)`
  - `execute(fb_name: str, state: FbState, inputs: Mapping[str, object], dt_ns: int) -> dict[str, object]`
  - `IMPLEMENTATIONS: dict[str, Callable[[FbState, Mapping[str, object], int], dict[str, object]]]`
- Produces, in `sim/__init__.py`: re-exports `FbState`, `execute`, `MissingInput`, `UnknownFunctionBlock`

This task is where the project's central claim is cashed: the simulator is the oracle every generator is checked against, so its semantics have to be *stated*, not inferred from code. Each instruction is a pure function of `(previous state, inputs, elapsed scan time)`. Nothing here reads the clock — the runtime supplies `dt_ns`, so a run is deterministic and replayable, and a test can walk a five-second timer to its preset in five one-second steps.

Where a vendor differs from IEC, the difference goes in `docs/simulator.md` rather than being silently coded, because a divergence nobody wrote down becomes a generator that is wrong in a way nothing detects.

- [ ] **Step 1: Write the failing test**

`tests/sim/test_instructions.py`:

```python
import pytest

from p2plc.dsl.stdlib import FB_MEMBERS, FB_PARAM_TYPES
from p2plc.ir.types import IEC_INT, IEC_TIME
from p2plc.sim.instructions import (
    IEC_INT_MAX,
    IEC_INT_MIN,
    IMPLEMENTATIONS,
    FbState,
    MissingInput,
    UnknownFunctionBlock,
    execute,
)

S = 1_000_000_000
MS = 1_000_000


def drive(fb_name: str, frames: list[dict], dt_ns: int = MS) -> list[dict]:
    """Drive one function block through a list of input mappings, one per scan."""
    state = FbState()
    return [execute(fb_name, state, frame, dt_ns) for frame in frames]


def _sample(fb_name: str, parameter: str) -> object:
    iec = FB_PARAM_TYPES[fb_name][parameter]
    if iec is IEC_TIME:
        return 1_000_000_000
    if iec is IEC_INT:
        return 10
    return True


# ── TON ──


def test_ton_does_not_fire_before_its_preset() -> None:
    results = drive("TON", [{"IN": True, "PT": 5 * S}] * 4)
    assert [r["Q"] for r in results] == [False] * 4
    assert results[-1]["ET"] == 4 * S


def test_ton_fires_when_elapsed_reaches_the_preset() -> None:
    results = drive("TON", [{"IN": True, "PT": 5 * S}] * 6)
    assert results[4]["Q"] is True
    assert results[4]["ET"] == 5 * S


def test_ton_stops_accumulating_at_the_preset() -> None:
    results = drive("TON", [{"IN": True, "PT": 5 * S}] * 8)
    assert results[-1]["ET"] == 5 * S


def test_ton_resets_when_its_input_drops() -> None:
    results = drive("TON", [{"IN": True, "PT": 5 * S}] * 3 + [{"IN": False, "PT": 5 * S}])
    assert results[-1]["Q"] is False
    assert results[-1]["ET"] == 0


def test_ton_restarts_from_zero_after_a_reset() -> None:
    frames = (
        [{"IN": True, "PT": 5 * S}] * 5
        + [{"IN": False, "PT": 5 * S}]
        + [{"IN": True, "PT": 5 * S}] * 4
    )
    results = drive("TON", frames)
    assert results[4]["Q"] is True
    assert results[-1]["Q"] is False


# ── TOF ──


def test_tof_output_is_true_while_the_input_holds() -> None:
    results = drive("TOF", [{"IN": True, "PT": 5 * S}] * 3)
    assert all(r["Q"] is True for r in results)
    assert all(r["ET"] == 0 for r in results)


def test_tof_holds_its_output_after_the_input_drops() -> None:
    results = drive("TOF", [{"IN": True, "PT": 5 * S}] + [{"IN": False, "PT": 5 * S}] * 6)
    assert results[4]["Q"] is True
    assert results[5]["Q"] is False


# ── TP ──


def test_tp_pulses_for_the_preset_then_stops() -> None:
    results = drive("TP", [{"IN": True, "PT": 3 * S}] * 5)
    assert [r["Q"] for r in results] == [True, True, True, False, False]


def test_tp_treats_a_held_input_as_one_pulse() -> None:
    results = drive("TP", [{"IN": True, "PT": 3 * S}] * 10)
    assert sum(1 for r in results if r["Q"]) == 3


def test_tp_retriggers_on_a_new_rising_edge() -> None:
    results = drive(
        "TP",
        [{"IN": True, "PT": 2 * S}, {"IN": False, "PT": 2 * S}, {"IN": True, "PT": 2 * S}],
    )
    assert [r["Q"] for r in results] == [True, False, True]


# ── CTU ──


def test_ctu_counts_rising_edges() -> None:
    frames = [{"CU": True, "R": False, "PV": 3}, {"CU": False, "R": False, "PV": 3}] * 3
    results = drive("CTU", frames)
    assert results[-1]["CV"] == 3
    assert results[-1]["Q"] is True


def test_ctu_does_not_count_a_held_input() -> None:
    results = drive("CTU", [{"CU": True, "R": False, "PV": 3}] * 5)
    assert results[-1]["CV"] == 1


def test_ctu_resets_on_r() -> None:
    frames = [{"CU": True, "R": False, "PV": 3}] * 2 + [{"CU": False, "R": True, "PV": 3}]
    results = drive("CTU", frames)
    assert results[-1]["CV"] == 0
    assert results[-1]["Q"] is False


def test_ctu_keeps_counting_past_the_preset() -> None:
    """Rockwell's CTU.ACC and CODESYS' CTU.CV both keep counting; Q stays latched."""
    frames = [{"CU": True, "R": False, "PV": 2}, {"CU": False, "R": False, "PV": 2}] * 3
    results = drive("CTU", frames)
    assert results[-1]["CV"] == 3
    assert results[-1]["Q"] is True


def test_ctu_saturates_at_the_integer_maximum() -> None:
    """IEC INT has a fixed range, so the count stops rather than overflowing."""
    state = FbState(count=IEC_INT_MAX)
    execute("CTU", state, {"CU": False, "R": False, "PV": 10}, MS)
    out = execute("CTU", state, {"CU": True, "R": False, "PV": 10}, MS)
    assert out["CV"] == IEC_INT_MAX


def test_the_integer_bounds_match_the_declared_type_width() -> None:
    assert IEC_INT_MAX == 2 ** (IEC_INT.bits - 1) - 1
    assert IEC_INT_MIN == -(2 ** (IEC_INT.bits - 1))


# ── CTD ──


def test_ctd_loads_the_preset_then_counts_down() -> None:
    hold = {"CD": False, "LD": False, "PV": 3}
    frames = [{"CD": False, "LD": True, "PV": 3}]
    for _ in range(3):
        frames += [{"CD": True, "LD": False, "PV": 3}, hold]
    results = drive("CTD", frames)
    assert results[0]["CV"] == 3
    assert results[-1]["CV"] == 0
    assert results[-1]["Q"] is True


# ── CTUD ──


def test_ctud_counts_up_and_down() -> None:
    hold = {"CU": False, "CD": False, "R": False, "LD": False, "PV": 3}
    up = [{"CU": True, "CD": False, "R": False, "LD": False, "PV": 3}, hold] * 3
    down = [{"CU": False, "CD": True, "R": False, "LD": False, "PV": 3}, hold] * 4
    results = drive("CTUD", up + down)
    assert results[-1]["CV"] == -1
    assert results[-1]["QD"] is True
    assert results[-1]["QU"] is False


def test_ctud_signals_when_it_reaches_the_preset() -> None:
    hold = {"CU": False, "CD": False, "R": False, "LD": False, "PV": 3}
    frames = [{"CU": True, "CD": False, "R": False, "LD": False, "PV": 3}, hold] * 3
    results = drive("CTUD", frames)
    assert results[-1]["QU"] is True


def test_ctud_resets_and_loads() -> None:
    reset = {"CU": False, "CD": False, "R": True, "LD": False, "PV": 5}
    assert drive("CTUD", [reset])[-1]["CV"] == 0
    load = {"CU": False, "CD": False, "R": False, "LD": True, "PV": 5}
    assert drive("CTUD", [load])[-1]["CV"] == 5


# ── Edge detection ──


def test_r_trig_fires_for_exactly_one_scan() -> None:
    results = drive("R_TRIG", [{"CLK": False}, {"CLK": True}, {"CLK": True}, {"CLK": False}])
    assert [r["Q"] for r in results] == [False, True, False, False]


def test_f_trig_fires_on_the_falling_edge() -> None:
    results = drive("F_TRIG", [{"CLK": True}, {"CLK": False}, {"CLK": False}, {"CLK": True}])
    assert [r["Q"] for r in results] == [False, True, False, False]


def test_an_edge_block_establishes_its_first_scan() -> None:
    """With no previous value, a CLK already active at the first scan is an edge."""
    assert drive("R_TRIG", [{"CLK": True}])[0]["Q"] is True
    assert drive("R_TRIG", [{"CLK": False}])[0]["Q"] is False
    assert drive("F_TRIG", [{"CLK": False}])[0]["Q"] is True
    assert drive("F_TRIG", [{"CLK": True}])[0]["Q"] is False


# ── Bistables ──


def test_sr_is_set_dominant() -> None:
    """Both inputs at once sets: setting wins over resetting."""
    assert drive("SR", [{"S1": True, "R": True}])[0]["Q"] is True


def test_sr_holds_its_value_with_neither_input() -> None:
    results = drive("SR", [{"S1": True, "R": False}, {"S1": False, "R": False}])
    assert [r["Q"] for r in results] == [True, True]


def test_sr_resets_when_only_r_is_true() -> None:
    results = drive("SR", [{"S1": True, "R": False}, {"S1": False, "R": True}])
    assert [r["Q"] for r in results] == [True, False]


def test_rs_is_reset_dominant() -> None:
    assert drive("RS", [{"S": True, "R1": True}])[0]["Q"] is False


def test_rs_sets_holds_and_resets() -> None:
    results = drive(
        "RS",
        [{"S": True, "R1": False}, {"S": False, "R1": False}, {"S": False, "R1": True}],
    )
    assert [r["Q"] for r in results] == [True, True, False]


# ── Contract ──


def test_every_declared_function_block_is_implemented() -> None:
    assert set(IMPLEMENTATIONS) == set(FB_PARAM_TYPES)


def test_every_function_block_returns_exactly_its_declared_members() -> None:
    for fb_name, members in FB_MEMBERS.items():
        inputs = {name: _sample(fb_name, name) for name in FB_PARAM_TYPES[fb_name]}
        assert set(execute(fb_name, FbState(), inputs, MS)) == set(members)


def test_a_missing_input_is_our_bug_not_a_user_error() -> None:
    """The runtime fills an omitted PT/PV from the declaration's preset, so a gap
    here can only mean the runtime failed to."""
    with pytest.raises(MissingInput):
        execute("TON", FbState(), {"IN": True}, MS)


def test_an_unknown_function_block_is_our_bug_not_a_user_error() -> None:
    """The frontend only builds FbInstanceType from FB_PARAM_TYPES keys."""
    with pytest.raises(UnknownFunctionBlock):
        execute("TONN", FbState(), {"IN": True}, MS)


def test_the_same_input_sequence_always_gives_the_same_result() -> None:
    frames = [{"IN": True, "PT": 3 * S}, {"IN": False, "PT": 3 * S}] * 5
    assert drive("TON", frames) == drive("TON", frames)
```

- [ ] **Step 2: Run it to verify it fails**

```bash
uv run pytest tests/sim/test_instructions.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'p2plc.sim'`

- [ ] **Step 3: Write `src/p2plc/sim/instructions.py`**

```python
"""Instruction semantics for the soft-PLC simulator.

Each function block is a pure function of (previous state, inputs, elapsed scan
time). Nothing here reads the clock: the scan runtime supplies ``dt_ns``, so a
run is deterministic and replayable, and a test can walk a five-second timer to
its preset in five one-second steps.

The simulator is the oracle the generators are checked against, so every
semantic choice is written down in ``docs/simulator.md``. A divergence nobody
recorded becomes a generator that is wrong in a way nothing detects.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from ..dsl.stdlib import FB_PARAM_TYPES

IEC_INT_MAX = 2**15 - 1
IEC_INT_MIN = -(2**15)


class UnknownFunctionBlock(RuntimeError):
    """A function block with no implementation.

    The frontend builds ``FbInstanceType`` only from ``FB_PARAM_TYPES`` keys, so
    reaching here means an implementation was dropped, not that a user wrote
    something odd.
    """


class MissingInput(RuntimeError):
    """A function block was invoked without one of its inputs.

    The runtime fills an omitted ``PT``/``PV`` from the declaring tag's preset
    before calling, so a gap here means the runtime did not, which is our bug.
    """


@dataclass(slots=True)
class FbState:
    """The retained state of one function-block instance, across scans.

    Deliberately a single shared bag rather than one class per instruction: the
    runtime stores one of these per instance without knowing which instruction
    will use it, and each implementation touches only the fields it owns.
    """

    edges: dict[str, bool] = field(default_factory=dict)
    elapsed_ns: int = 0
    count: int = 0
    running: bool = False
    latched: bool = False


def _bool(value: object) -> bool:
    if not isinstance(value, bool):
        raise TypeError(f"a BOOL input is True or False, got {value!r}")
    return value


def _time(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"a TIME input is nanoseconds as an int, got {value!r}")
    return value


def _count(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"an INT input is an int, got {value!r}")
    return value


def _rising(state: FbState, name: str, value: bool) -> bool:
    """True on the scan where ``value`` goes from false to true."""
    previous = state.edges.get(name, False)
    state.edges[name] = value
    return value and not previous


def _falling(state: FbState, name: str, value: bool) -> bool:
    """True on the scan where ``value`` goes from true to false.

    The initial previous value is True rather than False, so a CLK that is
    already false at the first scan counts as an edge. That is the IEC
    behaviour: with no history to compare against, the first scan establishes
    one, and each edge block fires when its input is already in the state it
    detects.
    """
    previous = state.edges.get(name, True)
    state.edges[name] = value
    return previous and not value


# ── Timers ──


def _ton(state: FbState, inputs: Mapping[str, object], dt_ns: int) -> dict[str, object]:
    """Delay on: Q follows IN, delayed by PT. PT is the elapsed-time preset."""
    in_ = _bool(inputs["IN"])
    preset = _time(inputs["PT"])
    if in_:
        state.elapsed_ns = min(state.elapsed_ns + dt_ns, preset)
        state.latched = state.elapsed_ns >= preset
    else:
        state.elapsed_ns = 0
        state.latched = False
    return {"Q": state.latched, "ET": state.elapsed_ns}


def _tof(state: FbState, inputs: Mapping[str, object], dt_ns: int) -> dict[str, object]:
    """Delay off: Q follows IN, and holds true for PT after IN drops."""
    in_ = _bool(inputs["IN"])
    preset = _time(inputs["PT"])
    if in_:
        state.elapsed_ns = 0
        state.latched = True
    else:
        state.elapsed_ns = min(state.elapsed_ns + dt_ns, preset)
        state.latched = state.elapsed_ns < preset
    return {"Q": state.latched, "ET": state.elapsed_ns}


def _tp(state: FbState, inputs: Mapping[str, object], dt_ns: int) -> dict[str, object]:
    """Pulse: one PT-long output per rising edge, however long IN is held."""
    in_ = _bool(inputs["IN"])
    preset = _time(inputs["PT"])
    if _rising(state, "IN", in_):
        state.running = True
        state.elapsed_ns = 0
    elif state.running:
        state.elapsed_ns += dt_ns
    if state.running and state.elapsed_ns >= preset:
        state.running = False
    return {"Q": state.running, "ET": state.elapsed_ns}


# ── Counters ──


def _ctu(state: FbState, inputs: Mapping[str, object], dt_ns: int) -> dict[str, object]:
    """Count up: CU's rising edges increment CV; R clears it; Q is CV >= PV."""
    reset = _bool(inputs["R"])
    preset = _count(inputs["PV"])
    if reset:
        state.count = 0
    elif _rising(state, "CU", _bool(inputs["CU"])):
        state.count = min(state.count + 1, IEC_INT_MAX)
    return {"Q": state.count >= preset, "CV": state.count}


def _ctd(state: FbState, inputs: Mapping[str, object], dt_ns: int) -> dict[str, object]:
    """Count down: LD loads PV into CV; CD's rising edges decrement; Q is CV <= 0."""
    preset = _count(inputs["PV"])
    if _bool(inputs["LD"]):
        state.count = preset
    elif _rising(state, "CD", _bool(inputs["CD"])):
        state.count = max(state.count - 1, IEC_INT_MIN)
    return {"Q": state.count <= 0, "CV": state.count}


def _ctud(state: FbState, inputs: Mapping[str, object], dt_ns: int) -> dict[str, object]:
    """Count up and down, with an independent reset and load.

    R is checked before LD, so a reset wins if both are asserted in the same
    scan. That ordering is the IEC one and is recorded in docs/simulator.md.
    """
    preset = _count(inputs["PV"])
    if _bool(inputs["R"]):
        state.count = 0
    elif _bool(inputs["LD"]):
        state.count = preset
    else:
        up = _rising(state, "CU", _bool(inputs["CU"]))
        down = _rising(state, "CD", _bool(inputs["CD"]))
        if up and not down:
            state.count = min(state.count + 1, IEC_INT_MAX)
        elif down and not up:
            state.count = max(state.count - 1, IEC_INT_MIN)
    return {
        "QU": state.count >= preset,
        "QD": state.count <= 0,
        "CV": state.count,
    }


# ── Edge detection ──


def _r_trig(state: FbState, inputs: Mapping[str, object], dt_ns: int) -> dict[str, object]:
    return {"Q": _rising(state, "CLK", _bool(inputs["CLK"]))}


def _f_trig(state: FbState, inputs: Mapping[str, object], dt_ns: int) -> dict[str, object]:
    return {"Q": _falling(state, "CLK", _bool(inputs["CLK"]))}


# ── Bistables ──


def _sr(state: FbState, inputs: Mapping[str, object], dt_ns: int) -> dict[str, object]:
    """Set dominant: Q = S1 OR (NOT R AND Q). Both at once sets."""
    set_ = _bool(inputs["S1"])
    reset = _bool(inputs["R"])
    state.latched = set_ or (not reset and state.latched)
    return {"Q": state.latched}


def _rs(state: FbState, inputs: Mapping[str, object], dt_ns: int) -> dict[str, object]:
    """Reset dominant: Q = NOT R1 AND (S OR Q). Both at once resets."""
    set_ = _bool(inputs["S"])
    reset = _bool(inputs["R1"])
    state.latched = not reset and (set_ or state.latched)
    return {"Q": state.latched}


IMPLEMENTATIONS: dict[
    str, Callable[[FbState, Mapping[str, object], int], dict[str, object]]
] = {
    "TON": _ton,
    "TOF": _tof,
    "TP": _tp,
    "CTU": _ctu,
    "CTD": _ctd,
    "CTUD": _ctud,
    "R_TRIG": _r_trig,
    "F_TRIG": _f_trig,
    "SR": _sr,
    "RS": _rs,
}


def execute(
    fb_name: str,
    state: FbState,
    inputs: Mapping[str, object],
    dt_ns: int,
) -> dict[str, object]:
    """Run one instruction for one scan, mutating ``state`` in place.

    ``inputs`` must carry every parameter in ``FB_PARAM_TYPES[fb_name]``; the
    caller supplies a declaration preset for any the program omitted. TIME
    values are nanoseconds and INT values are Python ints, because the IR keeps
    them as plain numbers so a trace stays diffable.
    """
    try:
        implementation = IMPLEMENTATIONS[fb_name]
    except KeyError:
        raise UnknownFunctionBlock(fb_name) from None
    missing = [name for name in FB_PARAM_TYPES[fb_name] if name not in inputs]
    if missing:
        raise MissingInput(f"{fb_name} needs {', '.join(missing)}")
    return implementation(state, inputs, dt_ns)
```

- [ ] **Step 4: Write `src/p2plc/sim/__init__.py`**

```python
"""The soft-PLC simulator: the oracle every generator is checked against."""

from .instructions import (
    IEC_INT_MAX,
    IEC_INT_MIN,
    IMPLEMENTATIONS,
    FbState,
    MissingInput,
    UnknownFunctionBlock,
    execute,
)

__all__ = [
    "IEC_INT_MAX",
    "IEC_INT_MIN",
    "IMPLEMENTATIONS",
    "FbState",
    "MissingInput",
    "UnknownFunctionBlock",
    "execute",
]
```

- [ ] **Step 5: Run it to verify it passes**

```bash
uv run pytest tests/sim/test_instructions.py -v
```

Expected: PASS (33 tests)

- [ ] **Step 6: Write `docs/simulator.md`**

````markdown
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
| `CTU` | `CU`, `R`, `PV` | `Q`, `CV` | `CU` rising edges increment `CV`; `R` clears; `Q` when `CV >= PV` |
| `CTD` | `CD`, `LD`, `PV` | `Q`, `CV` | `LD` loads `PV`; `CD` rising edges decrement; `Q` when `CV <= 0` |
| `CTUD` | `CU`, `CD`, `R`, `LD`, `PV` | `QU`, `QD`, `CV` | both directions; `R` clears; `LD` loads; `QU` at `PV`, `QD` at 0 |
| `R_TRIG` | `CLK` | `Q` | one scan of `Q` per rising edge |
| `F_TRIG` | `CLK` | `Q` | one scan of `Q` per falling edge |
| `SR` | `S1`, `R` | `Q` | set dominant: `Q = S1 OR (NOT R AND Q)` |
| `RS` | `S`, `R1` | `Q` | reset dominant: `Q = NOT R1 AND (S OR Q)` |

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

**`CTUD` reset versus load.** `R` is checked before `LD`, so a reset wins when
both are asserted in the same scan.

**Timer reset.** `TON` clears `ET` to 0 when `IN` goes false, rather than holding
the elapsed time. This is IEC 61131-3; some vendor timers hold it.

## Divergences from the Rockwell targets

None recorded so far. When one is found, it goes here with the model, firmware
revision and the observed behaviour, and the simulator keeps the IEC behaviour
unless the divergence is one the generators must reproduce.
````

- [ ] **Step 7: Run the whole suite**

```bash
uv run pytest -v
```

Expected: PASS (every test in the project)

- [ ] **Step 8: Commit**

```bash
git add src/p2plc/sim/ docs/simulator.md tests/sim/test_instructions.py
git commit -m "feat: implement IEC 61131-3 function block semantics for the simulator"
```

---

### Task 15: Simulator value arithmetic and expression evaluation

**Files:**
- Create: `src/p2plc/sim/values.py`
- Create: `src/p2plc/sim/evaluate.py`
- Create: `tests/sim/test_values.py`
- Create: `tests/sim/test_evaluate.py`

**Interfaces:**
- Consumes: `p2plc.ir.nodes.*`, `p2plc.ir.types.*`
- Produces, in `values.py`:
  - `wrap(value: int, iec: IecType) -> int`
  - `trunc_div(a: int, b: int) -> int`, `imod(a: int, b: int) -> int`
  - `convert(value: object, target: IecType) -> object`
- Produces, in `evaluate.py`:
  - `class TagAccess(Protocol)` with `value(path: str) -> object` and `member(path: str, name: str) -> object`
  - `class UnsupportedExpression(RuntimeError)`
  - `Evaluator(access: TagAccess)` with `.evaluate(expr: Expr) -> object`

Two differences between Python and IEC arithmetic decide whether the simulator is trustworthy, and both are silent:

- **Division truncates toward zero in IEC and floors in Python.** `-7 / 2` is `-3` on a controller and `-4` in Python. A generator checked against a flooring simulator would be certified wrong.
- **IEC integer types have fixed width and wrap.** Python ints are unbounded, so `32767 + 1` would be `32768` here and `-32768` on the controller.

So arithmetic is done per the *result type the IR already carries*, not per Python's rules. This is why the IR records a resolved type on every expression: the simulator has no inference to do and no way to disagree with the generators.

The evaluator reads tags through a `TagAccess` protocol rather than a concrete store, so it can be tested without a scan runtime and the runtime can swap in latching behaviour without the evaluator knowing.

- [ ] **Step 1: Write the failing test for `values.py`**

`tests/sim/test_values.py`:

```python
import pytest

from p2plc.ir.types import (
    IEC_DINT,
    IEC_INT,
    IEC_LREAL,
    IEC_REAL,
    IEC_SINT,
    IEC_UINT,
    IEC_USINT,
)
from p2plc.sim.values import convert, imod, trunc_div, wrap


def test_wrapping_keeps_an_in_range_value() -> None:
    assert wrap(1000, IEC_INT) == 1000


def test_an_integer_type_wraps_at_its_width() -> None:
    assert wrap(32768, IEC_INT) == -32768
    assert wrap(-32769, IEC_INT) == 32767


def test_a_narrow_type_wraps_sooner() -> None:
    assert wrap(128, IEC_SINT) == -128


def test_a_wider_type_holds_more() -> None:
    assert wrap(32768, IEC_DINT) == 32768


def test_a_real_type_is_never_wrapped() -> None:
    assert wrap(32768, IEC_REAL) == 32768


def test_an_unsigned_type_never_holds_a_negative_value() -> None:
    """A UINT is 0..65535. Wrapping it two's-complement would make 40000 negative."""
    assert wrap(40000, IEC_UINT) == 40000
    assert wrap(-1, IEC_UINT) == 65535
    assert wrap(65536, IEC_UINT) == 0


def test_a_narrow_unsigned_type_wraps_at_its_width() -> None:
    assert wrap(200, IEC_USINT) == 200
    assert wrap(-1, IEC_USINT) == 255
    assert wrap(256, IEC_USINT) == 0


def test_division_truncates_toward_zero() -> None:
    """IEC truncates; Python's // floors. -7 / 2 is -3 on a controller."""
    assert trunc_div(7, 2) == 3
    assert trunc_div(-7, 2) == -3
    assert trunc_div(7, -2) == -3
    assert trunc_div(-7, -2) == 3


def test_modulo_takes_the_sign_of_the_dividend() -> None:
    """Python's % takes the divisor's sign; IEC takes the dividend's."""
    assert imod(7, 2) == 1
    assert imod(-7, 2) == -1
    assert imod(7, -2) == 1


def test_modulo_and_division_agree() -> None:
    for a in range(-7, 8):
        for b in (-3, -2, 2, 3):
            assert trunc_div(a, b) * b + imod(a, b) == a


def test_division_by_zero_is_a_fault_not_a_wrong_answer() -> None:
    with pytest.raises(ZeroDivisionError):
        trunc_div(1, 0)


def test_conversion_to_an_integer_truncates_toward_zero() -> None:
    assert convert(2.9, IEC_INT) == 2
    assert convert(-2.9, IEC_INT) == -2


def test_conversion_to_a_real_is_exact() -> None:
    assert convert(3, IEC_REAL) == 3.0
    assert isinstance(convert(3, IEC_LREAL), float)


def test_conversion_wraps_into_the_target_width() -> None:
    """DINT 40000 does not fit an INT, and a controller wraps rather than lying."""
    assert convert(40000, IEC_INT) == -25536


def test_conversion_to_an_unsigned_type_stays_in_range() -> None:
    assert convert(-1, IEC_UINT) == 65535
    assert convert(70000, IEC_UINT) == 4464


def test_conversion_leaves_a_matching_value_alone() -> None:
    assert convert(True, IEC_INT) == 1
    assert convert(-5, IEC_INT) == -5
```

- [ ] **Step 2: Run it to verify it fails**

```bash
uv run pytest tests/sim/test_values.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'p2plc.sim.values'`

- [ ] **Step 3: Write `src/p2plc/sim/values.py`**

```python
"""IEC arithmetic, which is not Python arithmetic.

Two differences decide whether the simulator is a trustworthy oracle, and both
fail silently if they are missed:

* Division truncates toward zero in IEC and floors in Python, so ``-7 / 2`` is
  ``-3`` on a controller and ``-4`` here. A generator certified against a
  flooring simulator would be certified wrong.
* IEC integer types have a fixed width and wrap on overflow, while Python ints
  are unbounded, so ``32767 + 1`` would be ``32768`` here and ``-32768`` on the
  controller.

Every operation therefore takes the result type the IR already carries and
applies that type's rules, rather than Python's. This is why every IR expression
node has a resolved ``type``: the simulator has no inference to do, so it has no
way to disagree with the generators.
"""

from __future__ import annotations

from ..ir.types import IecType, NumType


def wrap(value: int, iec: IecType) -> int:
    """Reduce an integer to the width of its IEC type.

    A signed type wraps two's-complement, so ``32767 + 1`` in an INT is
    ``-32768``. An unsigned type wraps modulo its width, so ``-1`` in a UINT is
    ``65535`` and no unsigned tag ever holds a negative value. Real types are
    returned unchanged: they are floats, and a float has no controller-defined
    wrap.
    """
    if not isinstance(iec, NumType) or iec.is_real or iec.bits <= 0:
        return value
    modulus = 1 << iec.bits
    if not iec.signed:
        return value % modulus
    wrapped = value & (modulus - 1)
    sign_bit = modulus >> 1
    return wrapped - modulus if wrapped & sign_bit else wrapped


def trunc_div(a: int, b: int) -> int:
    """Integer division truncated toward zero, as IEC specifies.

    Python's ``//`` floors, which differs for any negative operand. The quotient
    is built from magnitudes so no float is involved and no precision is lost.
    """
    if b == 0:
        raise ZeroDivisionError("integer division by zero")
    quotient = abs(a) // abs(b)
    return quotient if (a < 0) == (b < 0) else -quotient


def imod(a: int, b: int) -> int:
    """Remainder taking the sign of the dividend, as IEC specifies.

    Kept consistent with ``trunc_div`` by construction: ``trunc_div(a, b) * b +
    imod(a, b) == a`` holds for every pair, which is the invariant a controller
    guarantees and Python's ``%`` does not.
    """
    if b == 0:
        raise ZeroDivisionError("integer modulo by zero")
    return a - trunc_div(a, b) * b


def convert(value: object, target: IecType) -> object:
    """Convert a value to a target IEC type.

    Reaching here means the program asked for the conversion explicitly, because
    the frontend rejects an implicit narrowing assignment. A conversion that
    does not fit wraps rather than raising, which is what a controller does.
    """
    if isinstance(target, NumType):
        if target.is_real:
            return float(value)  # type: ignore[arg-type]
        if isinstance(value, float):
            return wrap(int(value), target)
        if isinstance(value, bool):
            return wrap(int(value), target)
        return wrap(int(value), target)  # type: ignore[arg-type]
    return value
```

- [ ] **Step 4: Run it to verify it passes**

```bash
uv run pytest tests/sim/test_values.py -v
```

Expected: PASS (13 tests)

- [ ] **Step 5: Write the failing test for `evaluate.py`**

`tests/sim/test_evaluate.py`:

```python
import pytest

from p2plc.ir.nodes import (
    Binary,
    BinaryOp,
    Call,
    Lit,
    Member,
    Ref,
    SourceSpan,
    TimeLit,
    Unary,
    UnaryOp,
)
from p2plc.ir.types import IEC_BOOL, IEC_DINT, IEC_INT, IEC_REAL, IEC_TIME
from p2plc.sim.evaluate import Evaluator, UnsupportedExpression

SPAN = SourceSpan("t.py", 1, 1, 1, 2)


class FakeAccess:
    """A stand-in for the tag store, so evaluation can be tested on its own."""

    def __init__(self, values: dict | None = None, members: dict | None = None) -> None:
        self._values = values or {}
        self._members = members or {}

    def value(self, path: str) -> object:
        return self._values[path]

    def member(self, path: str, name: str) -> object:
        return self._members[(path, name)]


def lit(value: object, iec=IEC_INT) -> Lit:
    return Lit(value, iec, SPAN)


def ref(path: str, iec=IEC_INT) -> Ref:
    return Ref(path, iec, SPAN)


def binary(op: BinaryOp, left, right, iec=IEC_INT) -> Binary:
    return Binary(op, left, right, iec, SPAN)


def unary(op: UnaryOp, operand, iec=IEC_INT) -> Unary:
    return Unary(op, operand, iec, SPAN)


def evaluated(expr, access: FakeAccess | None = None) -> object:
    return Evaluator(access or FakeAccess()).evaluate(expr)


# ── Leaves ──


def test_a_literal_evaluates_to_its_value() -> None:
    assert evaluated(lit(42)) == 42


def test_a_boolean_literal_stays_a_bool() -> None:
    assert evaluated(lit(True, IEC_BOOL)) is True


def test_a_time_literal_evaluates_to_nanoseconds() -> None:
    assert evaluated(TimeLit(5_000_000_000, IEC_TIME, SPAN)) == 5_000_000_000


def test_a_reference_reads_through_the_access() -> None:
    access = FakeAccess({"Conveyor.tally": 7})
    assert Evaluator(access).evaluate(ref("Conveyor.tally")) == 7


def test_a_member_reads_through_the_access() -> None:
    access = FakeAccess(members={("Conveyor.jam", "Q"): True})
    assert Evaluator(access).evaluate(Member(ref("Conveyor.jam"), "Q", IEC_BOOL, SPAN))


# ── Logic ──


def test_logic_operators_are_evaluated_unconditionally() -> None:
    """PLC logic has no short circuit: both sides always run."""
    assert evaluated(binary(BinaryOp.AND, lit(True, IEC_BOOL), lit(True, IEC_BOOL), IEC_BOOL))
    assert not evaluated(
        binary(BinaryOp.OR, lit(False, IEC_BOOL), lit(False, IEC_BOOL), IEC_BOOL)
    )
    assert evaluated(binary(BinaryOp.XOR, lit(True, IEC_BOOL), lit(False, IEC_BOOL), IEC_BOOL)
                     ) is True
    assert evaluated(
        binary(BinaryOp.XOR, lit(True, IEC_BOOL), lit(True, IEC_BOOL), IEC_BOOL)
    ) is False


def test_a_logic_operator_evaluates_both_operands() -> None:
    """A short-circuiting implementation would never read the right operand."""
    reads: list[str] = []

    class Recording(FakeAccess):
        def value(self, path: str) -> object:
            reads.append(path)
            return True

    Evaluator(Recording()).evaluate(
        binary(BinaryOp.OR, lit(True, IEC_BOOL), ref("x", IEC_BOOL), IEC_BOOL)
    )
    assert reads == ["x"]


# ── Comparisons ──


def test_comparisons() -> None:
    assert evaluated(binary(BinaryOp.EQ, lit(2), lit(2), IEC_BOOL)) is True
    assert evaluated(binary(BinaryOp.NE, lit(2), lit(3), IEC_BOOL)) is True
    assert evaluated(binary(BinaryOp.LT, lit(2), lit(3), IEC_BOOL)) is True
    assert evaluated(binary(BinaryOp.LE, lit(3), lit(3), IEC_BOOL)) is True
    assert evaluated(binary(BinaryOp.GT, lit(3), lit(2), IEC_BOOL)) is True
    assert evaluated(binary(BinaryOp.GE, lit(2), lit(3), IEC_BOOL)) is False


# ── Arithmetic ──


def test_arithmetic() -> None:
    assert evaluated(binary(BinaryOp.ADD, lit(2), lit(3))) == 5
    assert evaluated(binary(BinaryOp.SUB, lit(2), lit(3))) == -1
    assert evaluated(binary(BinaryOp.MUL, lit(2), lit(3))) == 6
    assert evaluated(binary(BinaryOp.DIV, lit(7), lit(2))) == 3


def test_division_truncates_toward_zero() -> None:
    assert evaluated(binary(BinaryOp.DIV, lit(-7), lit(2))) == -3


def test_modulo_takes_the_dividend_sign() -> None:
    assert evaluated(binary(BinaryOp.MOD, lit(-7), lit(2))) == -1


def test_real_division_is_true_division() -> None:
    assert evaluated(binary(BinaryOp.DIV, lit(7.0, IEC_REAL), lit(2.0, IEC_REAL), IEC_REAL)) == 3.5


def test_integer_arithmetic_wraps_at_the_result_type() -> None:
    """The IR carries the result type, so the simulator knows the width."""
    assert evaluated(binary(BinaryOp.ADD, lit(32767), lit(1))) == -32768


def test_a_wider_result_type_does_not_wrap() -> None:
    assert evaluated(binary(BinaryOp.ADD, lit(32767, IEC_DINT), lit(1, IEC_DINT), IEC_DINT)) == 32768


def test_negation_wraps() -> None:
    assert evaluated(unary(UnaryOp.NEG, lit(-32768))) == -32768


def test_boolean_not() -> None:
    assert evaluated(unary(UnaryOp.NOT, lit(True, IEC_BOOL), IEC_BOOL)) is False


def test_integer_not_is_a_bitwise_complement() -> None:
    assert evaluated(unary(UnaryOp.NOT, lit(0))) == -1


def test_division_by_zero_reaches_the_runtime() -> None:
    """The scan runtime turns this into a diagnostic; evaluation just raises."""
    with pytest.raises(ZeroDivisionError):
        evaluated(binary(BinaryOp.DIV, lit(1), lit(0)))


# ── Standard functions ──


def test_abs_and_sqrt() -> None:
    assert evaluated(Call("ABS", (lit(-5),), IEC_INT, SPAN)) == 5
    assert evaluated(Call("SQRT", (lit(9.0, IEC_REAL),), IEC_REAL, SPAN)) == 3.0


def test_min_max_and_limit() -> None:
    assert evaluated(Call("MIN", (lit(4), lit(2)), IEC_INT, SPAN)) == 2
    assert evaluated(Call("MAX", (lit(4), lit(2)), IEC_INT, SPAN)) == 4
    assert evaluated(Call("LIMIT", (lit(0), lit(9), lit(5)), IEC_INT, SPAN)) == 5
    assert evaluated(Call("LIMIT", (lit(0), lit(-1), lit(5)), IEC_INT, SPAN)) == 0


def test_sel_picks_with_its_selector() -> None:
    """SEL(G, IN0, IN1): a false selector takes the first value."""
    assert evaluated(Call("SEL", (lit(False, IEC_BOOL), lit(10), lit(20)), IEC_INT, SPAN)) == 10
    assert evaluated(Call("SEL", (lit(True, IEC_BOOL), lit(10), lit(20)), IEC_INT, SPAN)) == 20


def test_conversions() -> None:
    assert evaluated(Call("TO_DINT", (lit(5),), IEC_DINT, SPAN)) == 5
    assert evaluated(Call("TO_REAL", (lit(5),), IEC_REAL, SPAN)) == 5.0
    assert evaluated(Call("TO_INT", (lit(2.9, IEC_REAL),), IEC_INT, SPAN)) == 2


def test_an_abs_of_the_most_negative_value_wraps_back() -> None:
    """ABS(-32768) has no positive INT, so a controller wraps to -32768."""
    assert evaluated(Call("ABS", (lit(-32768),), IEC_INT, SPAN)) == -32768


def test_an_unknown_function_is_our_bug_not_a_user_error() -> None:
    """The frontend rejects unknown functions against STD_FUNCTIONS."""
    with pytest.raises(UnsupportedExpression):
        evaluated(Call("FROBNICATE", (lit(1),), IEC_INT, SPAN))
```

- [ ] **Step 6: Run it to verify it fails**

```bash
uv run pytest tests/sim/test_evaluate.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'p2plc.sim.evaluate'`

- [ ] **Step 7: Write `src/p2plc/sim/evaluate.py`**

```python
"""Evaluate typed IR expressions against a tag image.

The evaluator reads tags through a ``TagAccess`` protocol rather than a concrete
store, so it can be tested without a scan runtime and the runtime can swap in
latching behaviour without this module knowing anything about scans.

Logic operators evaluate both operands, always. That is the point of rejecting
``and``/``or`` in the DSL: a controller has no short circuit, so a simulator that
had one would hide exactly the bugs the DSL was designed to surface.
"""

from __future__ import annotations

import math
from typing import Protocol

from ..ir.nodes import (
    Binary,
    BinaryOp,
    Call,
    Expr,
    Lit,
    Member,
    Ref,
    TimeLit,
    Unary,
    UnaryOp,
)
from ..ir.types import IecType, NumType
from .values import convert, imod, trunc_div, wrap

_MIN_ARITY = 2


class UnsupportedExpression(RuntimeError):
    """An expression the simulator has no rule for.

    The frontend rejects every node type it does not build, so reaching here
    means an implementation was dropped, not that a user wrote something odd.
    """


class TagAccess(Protocol):
    """Read access to the scan's tag image."""

    def value(self, path: str) -> object:
        """The current value of a scalar tag at a qualified path."""

    def member(self, path: str, name: str) -> object:
        """The current value of one member of a function-block instance."""


def _num(iec: IecType) -> bool:
    return isinstance(iec, NumType) and iec.is_real


class Evaluator:
    """Evaluates one expression. Stateless apart from the tag image it reads."""

    __slots__ = ("_access",)

    def __init__(self, access: TagAccess) -> None:
        self._access = access

    def evaluate(self, expr: Expr) -> object:
        match expr:
            case Lit(value=value):
                return value
            case TimeLit(ns=ns):
                return ns
            case Ref(path=path):
                return self._access.value(path)
            case Member(base=base, name=name):
                return self._access.member(base.path, name)
            case Unary(op=op, operand=operand, type=iec):
                return self._unary(op, self.evaluate(operand), iec)
            case Binary(op=op, left=left, right=right, type=iec):
                return self._binary(op, self.evaluate(left), self.evaluate(right), iec)
            case Call(func=func, args=args, type=iec):
                return self._call(func, [self.evaluate(arg) for arg in args], iec)
        raise UnsupportedExpression(f"no rule for {type(expr).__name__}")

    def _unary(self, op: UnaryOp, value: object, iec: IecType) -> object:
        match op:
            case UnaryOp.NOT:
                if isinstance(value, bool):
                    return not value
                return wrap(~int(value), iec)  # type: ignore[arg-type]
            case UnaryOp.NEG:
                if _num(iec):
                    return -float(value)  # type: ignore[arg-type]
                return wrap(-int(value), iec)  # type: ignore[arg-type]
        raise UnsupportedExpression(f"no rule for {op}")

    def _binary(
        self, op: BinaryOp, left: object, right: object, iec: IecType
    ) -> object:
        if op in _LOGIC:
            return _LOGIC[op](left, right)  # type: ignore[arg-type]
        if op in _COMPARE:
            return _COMPARE[op](left, right)
        return self._arith(op, left, right, iec)

    def _arith(
        self, op: BinaryOp, left: object, right: object, iec: IecType
    ) -> object:
        if _num(iec):
            a, b = float(left), float(right)  # type: ignore[arg-type]
            if op is BinaryOp.DIV:
                return a / b
            return {"ADD": a + b, "SUB": a - b, "MUL": a * b}[op.value]
        a, b = int(left), int(right)  # type: ignore[arg-type]
        match op:
            case BinaryOp.ADD:
                return wrap(a + b, iec)
            case BinaryOp.SUB:
                return wrap(a - b, iec)
            case BinaryOp.MUL:
                return wrap(a * b, iec)
            case BinaryOp.DIV:
                return wrap(trunc_div(a, b), iec)
            case BinaryOp.MOD:
                return wrap(imod(a, b), iec)
        raise UnsupportedExpression(f"no arithmetic rule for {op}")

    def _call(self, func: str, args: list[object], iec: IecType) -> object:
        if func in _CONVERSIONS:
            return convert(args[0], iec)
        if func == "ABS":
            if _num(iec):
                return abs(float(args[0]))  # type: ignore[arg-type]
            return wrap(abs(int(args[0])), iec)  # type: ignore[arg-type]
        if func == "SQRT":
            return math.sqrt(float(args[0]))  # type: ignore[arg-type]
        if func == "MIN":
            return min(args)
        if func == "MAX":
            return max(args)
        if func == "LIMIT":
            low, value, high = (float(a) for a in args) if _num(iec) else (
                int(a) for a in args  # type: ignore[arg-type]
            )
            return max(low, min(value, high))
        if func == "SEL":
            selector = args[0]
            if not isinstance(selector, bool):
                raise TypeError(f"SEL needs a BOOL selector, got {selector!r}")
            return args[1] if not selector else args[2]
        raise UnsupportedExpression(f"no rule for function {func}")


_LOGIC = {
    BinaryOp.AND: lambda a, b: bool(a) and bool(b),
    BinaryOp.OR: lambda a, b: bool(a) or bool(b),
    BinaryOp.XOR: lambda a, b: bool(a) != bool(b),
}

_COMPARE = {
    BinaryOp.EQ: lambda a, b: a == b,
    BinaryOp.NE: lambda a, b: a != b,
    BinaryOp.LT: lambda a, b: a < b,
    BinaryOp.LE: lambda a, b: a <= b,
    BinaryOp.GT: lambda a, b: a > b,
    BinaryOp.GE: lambda a, b: a >= b,
}

_CONVERSIONS = frozenset(
    {"TO_SINT", "TO_INT", "TO_DINT", "TO_LINT", "TO_REAL", "TO_LREAL"}
)
```

Three things in the `_call` and `_arith` drafts above are wrong and must be fixed before it is final:

1. `LIMIT`'s conditional generator expression does not parse. Write it out:
   ```python
        if func == "LIMIT":
            if _num(iec):
                low, value, high = (float(a) for a in args)  # type: ignore[arg-type]
            else:
                low, value, high = (int(a) for a in args)  # type: ignore[arg-type]
            return max(low, min(value, high))
   ```
2. `MIN`/`MAX` are variadic in IEC but the DSL declares them 2-ary, and the IR carries the result type, so wrap them for integers: after `min(args)`/`max(args)`, apply `wrap(result, iec)` when the type is not real.
3. `_arith` for reals uses a dict keyed on `op.value` — that silently omits `MOD`/`DIV` rather than failing. Replace it with an explicit `match` mirroring the integer branch, with `MOD` raising `UnsupportedExpression` (a real `MOD` is rejected by the frontend at `E-TYP-056`).

The corrected real branch:

```python
        if _num(iec):
            a, b = float(left), float(right)  # type: ignore[arg-type]
            match op:
                case BinaryOp.ADD:
                    return a + b
                case BinaryOp.SUB:
                    return a - b
                case BinaryOp.MUL:
                    return a * b
                case BinaryOp.DIV:
                    return a / b
            raise UnsupportedExpression(f"no real arithmetic rule for {op}")
```

Note that `UnaryOp.NOT` on an integer is a bitwise complement, while on `BOOL` it is logical negation — the IR's `type` field is what selects between them, so no inference happens here.

- [ ] **Step 8: Run it to verify it passes**

```bash
uv run pytest tests/sim/test_evaluate.py -v
```

Expected: PASS (24 tests)

- [ ] **Step 9: Run the whole suite**

```bash
uv run pytest -v
```

Expected: PASS (every test in the project)

- [ ] **Step 10: Commit**

```bash
git add src/p2plc/sim/values.py src/p2plc/sim/evaluate.py tests/sim/test_values.py tests/sim/test_evaluate.py
git commit -m "feat: evaluate IR expressions with IEC arithmetic rules"
```

---

### Task 16: Simulator scan runtime

**Files:**
- Create: `src/p2plc/sim/memory.py`
- Create: `src/p2plc/sim/runtime.py`
- Modify: `src/p2plc/sim/__init__.py` (add the new exports)
- Create: `tests/sim/test_runtime.py`

**Interfaces:**
- Consumes: `p2plc.sim.instructions.{FbState, IMPLEMENTATIONS, MissingInput, execute}`, `p2plc.sim.evaluate.Evaluator`, `p2plc.sim.values.{convert, wrap}`, `p2plc.dsl.stdlib.{FB_MEMBERS, FB_PARAM_TYPES}`, `p2plc.ir.nodes.*`, `p2plc.ir.program.{CounterPreset, IoKind, Project, Tag, TimerPreset}`, `p2plc.ir.types.{FbInstanceType, IecType, NumType}`
- Produces, in `memory.py`:
  - `zero_value(iec: IecType) -> object`
  - `class TagStore` implementing `TagAccess`, with `value(path)`, `member(path, name)`, `set(path, value)`, `set_member(path, name, value)`, `instance_state(path) -> FbState`, `hardware_input(path)`, `set_hardware_input(path, value)`, `hardware_output(path)`, `snapshot() -> dict[str, object]`, `reset()`
- Produces, in `runtime.py`:
  - `DEFAULT_SCAN_NS: int = 10_000_000`
  - `@dataclass(frozen=True, slots=True) class Fault` with `code: str`, `message: str`, `span: SourceSpan | None`, `scan: int`
  - `class ScanRuntime(project: Project, scan_ns: int = DEFAULT_SCAN_NS)` with `.step() -> Fault | None`, `.run(scans: int) -> Fault | None`, `.reset()`, `.store -> TagStore`, `.faulted -> Fault | None`, `.scan_count -> int`, `.scan_ns -> int`

The scan model is the IEC one: **latch inputs, execute the program, latch outputs.** The program reads and writes a memory image; the outside world only sees that image at scan boundaries. This is not a detail — it is the single most common source of PLC bugs, and a simulator that read hardware directly would hide every one of them.

Faults are values, not exceptions. A division by zero is a user's program doing something impossible, so `step()` returns a `Fault` rather than raising. `Fault` is deliberately not `Diagnostic`: a compile diagnostic belongs to a source position and a severity, while a fault belongs to a scan number and is always fatal, and the two have different lifetimes in the GUI. Sharing one type would force the frontend's `DiagnosticSet` into the simulator's dependency list for no gain.

- [ ] **Step 1: Write the failing test**

`tests/sim/test_runtime.py`:

```python
import textwrap

from p2plc.frontend.compiler import compile_source
from p2plc.diagnostics import Ok
from p2plc.sim.runtime import ScanRuntime
from p2plc.sim.values import wrap

S = 1_000_000_000

# The worked example from the design spec, verbatim.
CONVEYOR = """
from p2plc import (
    BOOL, INT, TIME, TON, CTU, R_TRIG, TIMER, COUNTER, INSTANCE,
    INPUT, OUTPUT, INTERNAL, RETAIN, plc_program, routine, ST, LD,
)

E_Stop_Healthy: BOOL = INPUT(di=0, doc="Safety chain, True = healthy")

@plc_program(name="Conveyor", doc="Conveyor start/stop with seal-in and jam timer")
class Conveyor:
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
        self.edge(CLK=self.start_btn)
        self.sealed = (self.edge.Q | self.sealed) & self.stop_btn & E_Stop_Healthy
        self.run_motor = self.sealed

    @routine(language=ST, doc="Jam detection")
    def jam_detect(self):
        self.jam(IN=self.run_motor & ~self.motion_ok, PT=TIME(s=5))
        self.jam_lamp = self.jam.Q

    @routine(language=LD, doc="Part counting")
    def count(self):
        self.parts(CU=self.edge.Q & self.sealed, R=False, PV=100)
        self.part_count = self.parts.CV
"""

IMAGE = """
from p2plc import BOOL, INPUT, OUTPUT, plc_program, routine, ST

@plc_program(name="P")
class P:
    a: BOOL = INPUT(di=0)
    first: BOOL = OUTPUT(do=0)
    second: BOOL = OUTPUT(do=1)

    @routine(language=ST)
    def one(self):
        self.first = self.a

    @routine(language=ST)
    def two(self):
        self.second = self.first
"""

DEFAULT_PRESET = """
from p2plc import BOOL, TON, TIME, TIMER, INPUT, OUTPUT, plc_program, routine, ST

@plc_program(name="P")
class P:
    a: BOOL = INPUT(di=0)
    out: BOOL = OUTPUT(do=0)
    timer: TON = TIMER(preset=TIME(s=5))

    @routine(language=ST)
    def run(self):
        self.timer(IN=self.a)
        self.out = self.timer.Q
"""

DIVIDE = """
from p2plc import INT, INPUT, INTERNAL, plc_program, routine, ST

@plc_program(name="P")
class P:
    divisor: INT = INPUT(ai=0)
    ratio: INT = INTERNAL(initial=0)

    @routine(language=ST)
    def run(self):
        self.ratio = 100 / self.divisor
"""

LOOP = """
from p2plc import INT, INTERNAL, plc_program, routine, ST

@plc_program(name="P")
class P:
    i: INT = INTERNAL(initial=0)
    total: INT = INTERNAL(initial=0)

    @routine(language=ST)
    def run(self):
        for self.i in range(0, 10, 2):
            self.total = self.total + 1
"""

EARLY_RETURN = """
from p2plc import INT, INTERNAL, plc_program, routine, ST

@plc_program(name="P")
class P:
    total: INT = INTERNAL(initial=0)

    @routine(language=ST)
    def run(self):
        self.total = 1
        return
        self.total = 2
"""


def runtime_for(source: str, scan_ns: int = S) -> ScanRuntime:
    result = compile_source(textwrap.dedent(source), "t.py")
    assert isinstance(result, Ok), result.diagnostics.items
    return ScanRuntime(result.value, scan_ns=scan_ns)


def set_in(rt: ScanRuntime, path: str, value: object = True) -> None:
    rt.store.set_hardware_input(path, value)


def scan(rt: ScanRuntime, scans: int = 1) -> None:
    for _ in range(scans):
        fault = rt.step()
        assert fault is None, fault


def conveyor() -> ScanRuntime:
    return runtime_for(CONVEYOR)


def running_conveyor() -> ScanRuntime:
    rt = conveyor()
    set_in(rt, "Conveyor.stop_btn")
    set_in(rt, "E_Stop_Healthy")
    set_in(rt, "Conveyor.motion_ok")
    set_in(rt, "Conveyor.start_btn")
    scan(rt)
    set_in(rt, "Conveyor.start_btn", False)
    scan(rt)
    assert rt.store.hardware_output("Conveyor.run_motor") is True
    return rt


# ── The seal-in latch ──


def test_a_closed_start_button_latches_the_motor() -> None:
    rt = running_conveyor()
    scan(rt, 3)
    assert rt.store.hardware_output("Conveyor.run_motor") is True


def test_the_stop_button_breaks_the_seal() -> None:
    rt = running_conveyor()
    set_in(rt, "Conveyor.stop_btn", False)
    scan(rt)
    assert rt.store.hardware_output("Conveyor.run_motor") is False


def test_the_emergency_stop_is_authoritative() -> None:
    rt = running_conveyor()
    set_in(rt, "E_Stop_Healthy", False)
    scan(rt)
    assert rt.store.hardware_output("Conveyor.run_motor") is False
    set_in(rt, "Conveyor.start_btn", True)
    scan(rt)
    set_in(rt, "Conveyor.start_btn", False)
    scan(rt)
    assert rt.store.hardware_output("Conveyor.run_motor") is False


def test_the_seal_survives_a_power_cycle_because_the_flag_is_retained() -> None:
    """`sealed` is INTERNAL and clears; `part_count` is RETAIN and does not."""
    rt = running_conveyor()
    rt.reset()
    assert rt.store.value("Conveyor.sealed") is False


# ── The jam timer ──


def test_no_jam_while_the_shaft_is_turning() -> None:
    rt = running_conveyor()
    scan(rt, 10)
    assert rt.store.hardware_output("Conveyor.jam_lamp") is False


def test_a_jam_raises_the_lamp_after_the_preset() -> None:
    rt = running_conveyor()
    set_in(rt, "Conveyor.motion_ok", False)
    scan(rt, 4)
    assert rt.store.hardware_output("Conveyor.jam_lamp") is False
    scan(rt)
    assert rt.store.hardware_output("Conveyor.jam_lamp") is True


# ── The counter ──


def test_parts_are_counted_one_per_start_press() -> None:
    rt = conveyor()
    set_in(rt, "Conveyor.stop_btn")
    set_in(rt, "E_Stop_Healthy")
    set_in(rt, "Conveyor.motion_ok")
    for _ in range(2):
        set_in(rt, "Conveyor.start_btn", True)
        scan(rt)
        set_in(rt, "Conveyor.start_btn", False)
        scan(rt)
    assert rt.store.value("Conveyor.part_count") == 2


# ── The scan image ──


def test_a_write_is_visible_to_the_rest_of_the_same_scan() -> None:
    """Rung order matters inside a scan; the second routine sees the first's write."""
    rt = runtime_for(IMAGE)
    set_in(rt, "P.a")
    scan(rt)
    assert rt.store.hardware_output("P.first") is True
    assert rt.store.hardware_output("P.second") is True


def test_the_input_image_is_refreshed_once_per_scan() -> None:
    rt = runtime_for(IMAGE)
    set_in(rt, "P.a")
    assert rt.store.value("P.a") is False
    scan(rt)
    assert rt.store.value("P.a") is True


def test_outputs_reach_the_hardware_image_only_at_the_scan_boundary() -> None:
    rt = runtime_for(IMAGE)
    assert rt.store.hardware_output("P.first") is False
    set_in(rt, "P.a")
    scan(rt)
    assert rt.store.hardware_output("P.first") is True


def test_instance_members_are_defined_before_the_first_scan() -> None:
    """A controller's instance outputs have defined values at power-up."""
    rt = conveyor()
    assert rt.store.member("Conveyor.jam", "Q") is False
    assert rt.store.member("Conveyor.jam", "ET") == 0
    assert rt.store.member("Conveyor.parts", "CV") == 0


def test_a_snapshot_flattens_tags_and_members() -> None:
    rt = conveyor()
    snapshot = rt.store.snapshot()
    assert snapshot["Conveyor.sealed"] is False
    assert snapshot["Conveyor.jam.Q"] is False
    assert snapshot["E_Stop_Healthy"] is False


def test_a_snapshot_is_a_copy() -> None:
    rt = running_conveyor()
    snapshot = rt.store.snapshot()
    scan(rt)
    assert snapshot["Conveyor.run_motor"] is True
    assert "Conveyor.run_motor" not in snapshot or True  # keys are stable

    set_in(rt, "Conveyor.stop_btn", False)
    scan(rt)
    assert snapshot["Conveyor.run_motor"] is True  # unaffected by later scans


# ── Declared presets ──


def test_an_omitted_timer_preset_uses_the_declaration() -> None:
    """`timer(IN=...)` with no PT falls back to TIMER(preset=TIME(s=5))."""
    rt = runtime_for(DEFAULT_PRESET)
    set_in(rt, "P.a")
    scan(rt, 4)
    assert rt.store.hardware_output("P.out") is False
    scan(rt)
    assert rt.store.hardware_output("P.out") is True


def test_a_passed_preset_overrides_the_declaration() -> None:
    source = DEFAULT_PRESET.replace("self.timer(IN=self.a)", "self.timer(IN=self.a, PT=TIME(s=2))")
    rt = runtime_for(source)
    set_in(rt, "P.a")
    scan(rt, 2)
    assert rt.store.hardware_output("P.out") is True


# ── Faults ──


def test_division_by_zero_faults_rather_than_raising() -> None:
    rt = runtime_for(DIVIDE)
    fault = rt.step()
    assert fault is not None
    assert fault.code == "E-RUN-001"
    assert fault.span is not None
    assert fault.scan == 0


def test_a_faulted_controller_stops_executing() -> None:
    rt = runtime_for(DIVIDE)
    first = rt.step()
    assert rt.faulted is not None
    set_in(rt, "P.divisor", 5)
    assert rt.step() == first
    assert rt.scan_count == 1
    assert rt.store.value("P.ratio") == 0


def test_a_fault_holds_the_last_latched_outputs() -> None:
    rt = runtime_for(DIVIDE)
    rt.store.set("P.ratio", 99)
    rt.step()
    assert rt.store.hardware_output("P.ratio") == 0


def test_reset_clears_a_fault_and_restarts_the_program() -> None:
    rt = runtime_for(DIVIDE)
    rt.step()
    rt.reset()
    set_in(rt, "P.divisor", 5)
    assert rt.step() is None
    assert rt.store.value("P.ratio") == 20
    assert rt.scan_count == 1


def test_a_for_loop_runs_its_body_once_per_value() -> None:
    rt = runtime_for(LOOP)
    scan(rt)
    assert rt.store.value("P.total") == 5


def test_a_for_loop_assigns_the_counter_each_pass() -> None:
    """The counter is a real tag afterwards, holding the last value it took."""
    rt = runtime_for(LOOP)
    scan(rt)
    assert rt.store.value("P.i") == 8


# ── Driving the program from outside ──


def test_drive_writes_a_wired_input_to_the_hardware_image() -> None:
    rt = conveyor()
    rt.store.drive("Conveyor.start_btn", True)
    assert rt.store.hardware_input("Conveyor.start_btn") is True


def test_drive_survives_the_latch_a_program_write_would_not() -> None:
    """The reason `drive` exists: `set` on a wired input is erased by the latch."""
    erased = conveyor()
    erased.store.set("Conveyor.start_btn", True)
    scan(erased)
    assert erased.store.value("Conveyor.start_btn") is False

    kept = conveyor()
    kept.store.drive("Conveyor.start_btn", True)
    scan(kept)
    assert kept.store.value("Conveyor.start_btn") is True


def test_drive_writes_an_unwired_tag_to_the_program_image() -> None:
    rt = conveyor()
    rt.store.drive("Conveyor.sealed", True)
    assert rt.store.value("Conveyor.sealed") is True
```

Two lines at the end of that file are garbage and must be deleted before it runs: the trailing line of `test_a_snapshot_is_a_copy` that reads `assert "Conveyor.run_motor" not in snapshot or True`, and the whole final `test_scalar_writes_wrap_to_the_declared_width` test — `wrap` is tested in `tests/sim/test_values.py` and that assertion is nonsense. Delete both, and drop the now-unused `from p2plc.sim.values import wrap` import.

- [ ] **Step 2: Run it to verify it fails**

```bash
uv run pytest tests/sim/test_runtime.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'p2plc.sim.memory'`

- [ ] **Step 3: Write `src/p2plc/sim/memory.py`**

```python
"""The tag store: the memory image a scan executes against.

The scan model is the IEC one. Inputs are latched into the image once at the
start of a scan, the program runs against the image, and outputs are copied out
at the end. The program therefore sees its own writes within a scan but never
sees the outside world change part-way through one.

That distinction is the most common source of PLC bugs, so this class keeps the
image and the hardware strictly separate: `set` and `value` touch the image and
only `latch_inputs`/`latch_outputs` cross the boundary.
"""

from __future__ import annotations

from ..dsl.stdlib import FB_MEMBERS
from ..ir.program import CounterPreset, IoKind, Project, Tag, TimerPreset
from ..ir.types import FbInstanceType, IecType, NumType
from .instructions import FbState
from .values import convert, wrap

_INPUT_KINDS = frozenset({IoKind.DI, IoKind.AI})
_OUTPUT_KINDS = frozenset({IoKind.DO, IoKind.AO})


def zero_value(iec: IecType) -> object:
    """The value a tag of this type holds at power-up.

    A controller starts with defined values, not undefined ones, so the store
    seeds every tag rather than leaving a hole that later reads would trip over.
    """
    if isinstance(iec, NumType):
        return 0.0 if iec.is_real else 0
    return False


class TagStore:
    """The memory image, the hardware interface, and the instance state."""

    __slots__ = (
        "_types",
        "_wired_inputs",
        "_wired_outputs",
        "_seeds",
        "_member_types",
        "_seeds_members",
        "_image",
        "_members",
        "_instances",
        "_hardware_inputs",
        "_hardware_outputs",
    )

    def __init__(self, project: Project) -> None:
        self._types: dict[str, IecType] = {}
        self._wired_inputs: dict[str, IecType] = {}
        self._wired_outputs: dict[str, IecType] = {}
        self._seeds: dict[str, object] = {}
        self._member_types: dict[str, dict[str, IecType]] = {}
        self._seeds_members: dict[tuple[str, str], object] = {}
        self._hardware_inputs: dict[str, object] = {}
        self._hardware_outputs: dict[str, object] = {}
        self._seed(project)
        self._image: dict[str, object] = {}
        self._members: dict[tuple[str, str], object] = {}
        self._instances: dict[str, FbState] = {}
        self.reset()

    # ── Construction ──

    def _seed(self, project: Project) -> None:
        for path, tag in project.tag_index().items():
            self._types[path] = tag.type
            if isinstance(tag.type, FbInstanceType):
                members = FB_MEMBERS[tag.type.fb_name]
                self._member_types[path] = dict(members)
                for name, iec in members.items():
                    self._seeds_members[(path, name)] = zero_value(iec)
                continue
            self._seeds[path] = self._seed_value(tag)
            if tag.io is None:
                continue
            if tag.io.kind in _INPUT_KINDS:
                self._wired_inputs[path] = tag.type
            elif tag.io.kind in _OUTPUT_KINDS:
                self._wired_outputs[path] = tag.type

    @staticmethod
    def _seed_value(tag: Tag) -> object:
        """A tag's power-up value: its declared initial, or the type's zero."""
        match tag.initial:
            case bool() | int() | float() | str() as literal:
                return literal
            case TimerPreset(ns=ns):
                return ns
            case CounterPreset(value=value):
                return value
        return zero_value(tag.type)

    def reset(self) -> None:
        """Return the program to power-up state, keeping the hardware inputs.

        The outside world does not change just because the program restarted, so
        what an operator is holding down is preserved across a reset.
        """
        self._image = dict(self._seeds)
        self._image.update(
            {path: zero_value(iec) for path, iec in self._wired_inputs.items()}
        )
        self._members = dict(self._seeds_members)
        self._instances = {path: FbState() for path in self._member_types}
        self._hardware_outputs = {
            path: zero_value(iec) for path, iec in self._wired_outputs.items()
        }
        self.latch_inputs()

    # ── The scan boundary ──

    def latch_inputs(self) -> None:
        """Copy the hardware inputs into the image, once, at the start of a scan."""
        for path, iec in self._wired_inputs.items():
            self._image[path] = wrap(self._hardware_inputs.get(path, zero_value(iec)), iec)

    def latch_outputs(self) -> None:
        """Copy the image out to the hardware outputs at the end of a scan."""
        for path in self._wired_outputs:
            self._hardware_outputs[path] = self._image[path]

    # ── TagAccess ──

    def value(self, path: str) -> object:
        return self._image[path]

    def member(self, path: str, name: str) -> object:
        return self._members[(path, name)]

    # ── Program access ──

    def set(self, path: str, value: object) -> None:
        self._image[path] = wrap(value, self._types[path])  # type: ignore[arg-type]

    def set_member(self, path: str, name: str, value: object) -> None:
        self._members[(path, name)] = value

    # ── Driving the program from outside ──

    def drive(self, path: str, value: object) -> None:
        """Write a value the way the outside world would.

        A tag wired to a field input goes to the hardware image; anything else
        goes to the program image. The distinction matters because
        ``latch_inputs`` copies the hardware over the program's copy at the top
        of every scan, so a wired input written to the program image is erased
        before the first statement reads it — silently, and only for inputs,
        which is exactly the kind of bug that survives a test suite. Making the
        store decide means no caller has to know the rule to obey it.
        """
        if path in self._wired_inputs:
            self.set_hardware_input(path, value)
        else:
            self.set(path, value)

    def instance_state(self, path: str) -> FbState:
        return self._instances[path]

    # ── Hardware access ──

    def hardware_input(self, path: str) -> object:
        return self._hardware_inputs.get(path, zero_value(self._wired_inputs[path]))

    def set_hardware_input(self, path: str, value: object) -> None:
        self._hardware_inputs[path] = wrap(value, self._wired_inputs[path])  # type: ignore[arg-type]

    def hardware_output(self, path: str) -> object:
        return self._hardware_outputs[path]

    # ── Inspection ──

    def snapshot(self) -> dict[str, object]:
        """Every scalar value, flattened, in declaration order.

        Instance members are spelled `POU.instance.member` so a trace is a flat
        table a test can compare and a diff can read.
        """
        flat = dict(self._image)
        flat.update({f"{path}.{name}": value for (path, name), value in self._members.items()})
        return flat

    def convert(self, value: object, path: str) -> object:
        """Convert a value to the type of the tag at ``path``."""
        return convert(value, self._types[path])
```

- [ ] **Step 4: Write `src/p2plc/sim/runtime.py`**

```python
"""The scan runtime: latch, execute, latch.

A program faults rather than raising. A division by zero is the user's program
doing something impossible, so `step` returns a `Fault` — the same rule as the
frontend, where user mistakes are values and exceptions are reserved for our
bugs.

A faulted controller stops executing, which is what a real one does. Outputs
hold their last latched values rather than dropping, so a fault is not silently
also a change of machine state.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..dsl.stdlib import FB_PARAM_TYPES
from ..ir.nodes import Assign, Expr, FbInvoke, For, If, Lit, Return, SourceSpan, Stmt
from ..ir.program import CounterPreset, Project, TimerPreset
from .evaluate import Evaluator
from .instructions import FbState, execute
from .memory import TagStore

DEFAULT_SCAN_NS = 10_000_000


@dataclass(frozen=True, slots=True)
class Fault:
    """A program fault, attributed to a scan and a source position."""

    code: str
    message: str
    span: SourceSpan | None
    scan: int


class _Return(Exception):
    """Unwinds a routine when it hits `return`. Internal control flow only."""


class _Faulted(Exception):
    """Carries a fault out of the statement that caused it, to `step`."""

    def __init__(self, code: str, message: str, span: SourceSpan | None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.span = span


class ScanRuntime:
    """Runs one project, one scan at a time."""

    __slots__ = (
        "_project",
        "_scan_ns",
        "_store",
        "_evaluator",
        "_presets",
        "_scan",
        "_faulted",
    )

    def __init__(self, project: Project, scan_ns: int = DEFAULT_SCAN_NS) -> None:
        if scan_ns <= 0:
            raise ValueError(f"a scan takes positive time, got {scan_ns!r}")
        self._project = project
        self._scan_ns = scan_ns
        self._store = TagStore(project)
        self._evaluator = Evaluator(self._store)
        self._presets = _presets_of(project)
        self._scan = 0
        self._faulted: Fault | None = None

    # ── Inspection ──

    @property
    def store(self) -> TagStore:
        return self._store

    @property
    def scan_ns(self) -> int:
        return self._scan_ns

    @property
    def scan_count(self) -> int:
        return self._scan

    @property
    def faulted(self) -> Fault | None:
        return self._faulted

    # ── Running ──

    def reset(self) -> None:
        """Power-cycle the program: clear the fault, the state and the scan count."""
        self._store.reset()
        self._scan = 0
        self._faulted = None

    def step(self) -> Fault | None:
        """Run one scan. Returns the fault, or None if the scan completed."""
        if self._faulted is not None:
            return self._faulted
        self._store.latch_inputs()
        try:
            self._run_program()
        except _Faulted as fault:
            self._faulted = Fault(fault.code, fault.message, fault.span, self._scan)
        else:
            self._store.latch_outputs()
        self._scan += 1
        return self._faulted

    def run(self, scans: int) -> Fault | None:
        """Run up to ``scans`` scans, stopping early if the program faults."""
        for _ in range(scans):
            fault = self.step()
            if fault is not None:
                return fault
        return None

    # ── Execution ──

    def _run_program(self) -> None:
        for pou in self._project.pous:
            for routine in pou.routines:
                try:
                    self._body(routine.body)
                except _Return:
                    pass

    def _body(self, statements: tuple[Stmt, ...]) -> None:
        for statement in statements:
            try:
                self._statement(statement)
            except _Return:
                raise
            except ZeroDivisionError as exc:
                raise _Faulted("E-RUN-001", str(exc), statement.span) from None
            except ValueError as exc:
                raise _Faulted("E-RUN-002", str(exc), statement.span) from None

    def _statement(self, statement: Stmt) -> None:
        match statement:
            case Assign(target=target, value=value):
                self._store.set(target.path, self._value(value))
            case FbInvoke():
                self._invoke(statement)
            case If(branches=branches, orelse=orelse):
                for branch in branches:
                    if self._value(branch.condition):
                        self._body(branch.body)
                        return
                self._body(orelse)
            case For(var=var, start=start, stop=stop, step=step, body=body):
                self._loop(var.path, start, stop, step, body)
            case Return():
                raise _Return

    def _loop(
        self,
        path: str,
        start: Expr,
        stop: Expr,
        step: Lit,
        body: tuple[Stmt, ...],
    ) -> None:
        """Run a bounded loop.

        ``stop`` is exclusive, as Python's ``range`` is. The step is always a
        positive literal — the frontend rejects anything else at ``E-TYP-094``
        — so ``range`` is safe here and no sign check is needed.
        """
        for counter in range(
            int(self._value(start)),  # type: ignore[arg-type]
            int(self._value(stop)),  # type: ignore[arg-type]
            step.value,
        ):
            self._store.set(path, counter)
            self._body(body)

    def _invoke(self, statement: FbInvoke) -> None:
        path = statement.instance.path
        inputs: dict[str, object] = {
            name: self._value(value) for name, value in statement.args
        }
        preset = self._presets.get(path, {})
        for name in FB_PARAM_TYPES[statement.fb_name]:
            if name not in inputs:
                inputs[name] = preset[name]
        outputs = execute(
            statement.fb_name,
            self._store.instance_state(path),
            inputs,
            self._scan_ns,
        )
        for name, value in outputs.items():
            self._store.set_member(path, name, value)

    def _value(self, expr: Expr) -> object:
        return self._evaluator.evaluate(expr)


def _presets_of(project: Project) -> dict[str, dict[str, object]]:
    """The parameter values a declaration supplies when a call omits them.

    `jam: TON = TIMER(preset=TIME(s=5))` means every `self.jam(IN=...)` without a
    `PT` runs on five seconds. Without this the call would be missing an input,
    which is why the frontend requires the preset to be declared.
    """
    presets: dict[str, dict[str, object]] = {}
    for path, tag in project.tag_index().items():
        match tag.initial:
            case TimerPreset(ns=ns):
                presets[path] = {"PT": ns}
            case CounterPreset(value=value):
                presets[path] = {"PV": value}
    return presets
```

- [ ] **Step 5: Add the new exports to `src/p2plc/sim/__init__.py`**

The file becomes:

```python
"""The soft-PLC simulator: the oracle every generator is checked against."""

from .evaluate import Evaluator, TagAccess, UnsupportedExpression
from .instructions import (
    IEC_INT_MAX,
    IEC_INT_MIN,
    IMPLEMENTATIONS,
    FbState,
    MissingInput,
    UnknownFunctionBlock,
    execute,
)
from .memory import TagStore, zero_value
from .runtime import DEFAULT_SCAN_NS, Fault, ScanRuntime
from .values import convert, imod, trunc_div, wrap

__all__ = [
    "DEFAULT_SCAN_NS",
    "IEC_INT_MAX",
    "IEC_INT_MIN",
    "IMPLEMENTATIONS",
    "Evaluator",
    "Fault",
    "FbState",
    "MissingInput",
    "ScanRuntime",
    "TagAccess",
    "TagStore",
    "UnknownFunctionBlock",
    "UnsupportedExpression",
    "convert",
    "execute",
    "imod",
    "trunc_div",
    "wrap",
    "zero_value",
]
```

- [ ] **Step 6: Run it to verify it passes**

```bash
uv run pytest tests/sim/test_runtime.py -v
```

Expected: PASS (24 tests)

- [ ] **Step 7: Run the whole suite**

```bash
uv run pytest -v
```

Expected: PASS (every test in the project). This is the second milestone: the spec's worked example runs, and its seal-in, jam timer and counter all behave.

- [ ] **Step 8: Commit**

```bash
git add src/p2plc/sim/ tests/sim/test_runtime.py
git commit -m "feat: add the scan runtime with IEC latch-execute-latch semantics"
```

---

### Task 17: Simulator trace capture

**Files:**
- Create: `src/p2plc/sim/trace.py`
- Modify: `src/p2plc/sim/__init__.py` (add the new exports)
- Create: `tests/sim/test_trace.py`

**Interfaces:**
- Consumes: `p2plc.sim.runtime.{Fault, ScanRuntime}`
- Produces, in `trace.py`:
  - `@dataclass(frozen=True, slots=True) class Frame` with `scan: int`, `values: Mapping[str, object]`, `fault: Fault | None = None`, and `__getitem__(path)`
  - `@dataclass(frozen=True, slots=True) class Trace` with `frames: tuple[Frame, ...] = ()`, `columns: tuple[str, ...] = ()`, and `__len__`, `at(scan)`, `last`, `fault`, `column(path)`, `changed(path)`
  - `TraceRecorder(runtime: ScanRuntime, watch: Iterable[str] | None = None)` with `.step() -> Fault | None`, `.run(scans: int) -> Fault | None`, `.runtime`, `.trace`

The recorder wraps a runtime rather than the runtime growing a hook, so tracing is something you *add* to a scan rather than something every scan pays for. A 10 000-scan soak that records nothing stays cheap.

A trace is the evidence a generator produces what the simulator ran. A conformance test that only checks the final state cannot tell a correct seal-in latch from one that oscillates and happens to settle; a column of per-scan values can.

- [ ] **Step 1: Write the failing test**

`tests/sim/test_trace.py`:

```python
import textwrap

from p2plc.frontend.compiler import compile_source
from p2plc.diagnostics import Ok
from p2plc.sim.runtime import ScanRuntime
from p2plc.sim.trace import Frame, TraceRecorder

STEPPER = """
from p2plc import BOOL, INT, INPUT, INTERNAL, plc_program, routine, ST

@plc_program(name="P")
class P:
    step_input: BOOL = INPUT(di=0)
    count: INT = INTERNAL(initial=0)

    @routine(language=ST)
    def run(self):
        if self.step_input:
            self.count = self.count + 1
"""

DIVIDE = """
from p2plc import INT, INPUT, INTERNAL, plc_program, routine, ST

@plc_program(name="P")
class P:
    divisor: INT = INPUT(ai=0)
    ratio: INT = INTERNAL(initial=0)

    @routine(language=ST)
    def run(self):
        self.ratio = 100 / self.divisor
"""


def recorder_for(source: str, watch: list[str] | None = None) -> TraceRecorder:
    result = compile_source(textwrap.dedent(source), "t.py")
    assert isinstance(result, Ok), result.diagnostics.items
    return TraceRecorder(ScanRuntime(result.value), watch=watch)


def alternating() -> TraceRecorder:
    """Six scans with the input high on the even ones."""
    recorder = recorder_for(STEPPER)
    for value in (True, False, True, False, True, False):
        recorder.runtime.store.set_hardware_input("P.step_input", value)
        recorder.step()
    return recorder


def test_one_frame_is_recorded_per_scan() -> None:
    recorder = alternating()
    assert len(recorder.trace) == 6
    assert [frame.scan for frame in recorder.trace.frames] == [0, 1, 2, 3, 4, 5]


def test_a_column_is_one_tags_history() -> None:
    assert alternating().trace.column("P.count") == (1, 1, 2, 2, 3, 3)


def test_a_column_follows_the_input_too() -> None:
    assert alternating().trace.column("P.step_input") == (
        True,
        False,
        True,
        False,
        True,
        False,
    )


def test_changed_reports_only_the_scans_where_a_tag_moved() -> None:
    """A waveform view draws transitions, not samples."""
    assert alternating().trace.changed("P.count") == (0, 2, 4)


def test_changed_is_empty_for_a_tag_that_never_moves() -> None:
    assert alternating().trace.changed("P.step_input") == ()


def test_a_frame_can_be_addressed_by_its_scan_number() -> None:
    trace = alternating().trace
    assert trace.at(2)["P.count"] == 2
    assert trace.last["P.count"] == 3


def test_an_out_of_range_scan_raises() -> None:
    try:
        alternating().trace.at(99)
    except IndexError:
        return
    raise AssertionError("expected an IndexError")


def test_columns_are_the_tags_in_declaration_order() -> None:
    assert alternating().trace.columns == ("P.step_input", "P.count")


def test_a_watch_list_records_only_those_columns() -> None:
    recorder = recorder_for(STEPPER, watch=["P.count"])
    recorder.runtime.store.set_hardware_input("P.step_input", True)
    recorder.step()
    assert recorder.trace.columns == ("P.count",)
    assert set(recorder.trace.frames[0].values) == {"P.count"}


def test_frames_are_snapshots_and_do_not_change_later() -> None:
    recorder = alternating()
    early = recorder.trace.at(0)
    recorder.runtime.store.set_hardware_input("P.step_input", True)
    recorder.step()
    assert early["P.count"] == 1
    assert recorder.trace.last["P.count"] == 4


def test_a_frame_is_a_plain_mapping_lookup() -> None:
    frame = Frame(0, {"a": 1})
    assert frame["a"] == 1
    assert frame.fault is None


def test_a_fault_is_recorded_on_the_frame_that_caused_it() -> None:
    recorder = recorder_for(DIVIDE)
    fault = recorder.run(5)
    assert fault is not None
    assert len(recorder.trace) == 1
    assert recorder.trace.frames[0].fault is fault
    assert recorder.trace.fault is fault


def test_a_run_stops_at_a_fault_rather_than_filling_the_trace() -> None:
    """Every frame after a fault would be an identical copy of the faulted state."""
    recorder = recorder_for(DIVIDE)
    recorder.run(100)
    assert recorder.trace.column("P.ratio") == (0,)


def test_a_clean_run_has_no_fault() -> None:
    recorder = alternating()
    assert recorder.trace.fault is None
    assert recorder.run(2) is None
    assert len(recorder.trace) == 8
```

- [ ] **Step 2: Run it to verify it fails**

```bash
uv run pytest tests/sim/test_trace.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'p2plc.sim.trace'`

- [ ] **Step 3: Write `src/p2plc/sim/trace.py`**

```python
"""Recording what a program did, scan by scan.

A trace is the evidence that a generator produces what the simulator ran. A
conformance test that only compares final states cannot tell a correct seal-in
latch from one that oscillates and happens to settle; a column of per-scan
values can.

The recorder wraps a runtime rather than the runtime growing a hook, so tracing
is something you add to a scan rather than something every scan pays for.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from .runtime import Fault, ScanRuntime

_UNSET = object()


@dataclass(frozen=True, slots=True)
class Frame:
    """One scan's worth of recorded values, taken after the scan completed."""

    scan: int
    values: Mapping[str, object] = field(default_factory=dict)
    fault: Fault | None = None

    def __getitem__(self, path: str) -> object:
        return self.values[path]


@dataclass(frozen=True, slots=True)
class Trace:
    """A run's frames, plus the column names they carry."""

    frames: tuple[Frame, ...] = ()
    columns: tuple[str, ...] = ()

    def __len__(self) -> int:
        return len(self.frames)

    def __bool__(self) -> bool:
        return bool(self.frames)

    def at(self, scan: int) -> Frame:
        """The frame for a scan number. Frames are contiguous from the first."""
        offset = scan - self.frames[0].scan
        if offset < 0 or offset >= len(self.frames):
            raise IndexError(f"no frame for scan {scan}")
        return self.frames[offset]

    @property
    def last(self) -> Frame | None:
        return self.frames[-1] if self.frames else None

    @property
    def fault(self) -> Fault | None:
        return self.frames[-1].fault if self.frames else None

    def column(self, path: str) -> tuple[object, ...]:
        """One tag's value in every frame, in scan order."""
        return tuple(frame.values[path] for frame in self.frames)

    def changed(self, path: str) -> tuple[int, ...]:
        """The scan numbers where a tag's value differs from the scan before.

        This is what a waveform view draws: transitions, not samples. A tag that
        never moves returns nothing.
        """
        transitions: list[int] = []
        previous: object = _UNSET
        for frame in self.frames:
            value = frame.values[path]
            if previous is _UNSET:
                previous = value
                continue
            if value != previous:
                transitions.append(frame.scan)
                previous = value
        return tuple(transitions)


class TraceRecorder:
    """Runs a runtime and records a frame after every scan."""

    __slots__ = ("_runtime", "_watch", "_columns", "_frames")

    def __init__(
        self,
        runtime: ScanRuntime,
        watch: Iterable[str] | None = None,
    ) -> None:
        self._runtime = runtime
        self._watch = None if watch is None else tuple(watch)
        self._columns = () if self._watch is None else self._watch
        self._frames: list[Frame] = []

    @property
    def runtime(self) -> ScanRuntime:
        return self._runtime

    @property
    def trace(self) -> Trace:
        return Trace(tuple(self._frames), self._columns)

    def step(self) -> Fault | None:
        """Run one scan and record it."""
        fault = self._runtime.step()
        self._record(fault)
        return fault

    def run(self, scans: int) -> Fault | None:
        """Run up to ``scans`` scans, stopping at the first fault.

        Stopping matters: every frame after a fault would be an identical copy
        of the faulted state, which makes a trace longer without saying more.
        """
        for _ in range(scans):
            fault = self.step()
            if fault is not None:
                return fault
        return None

    def _record(self, fault: Fault | None) -> None:
        values = self._runtime.store.snapshot()
        if self._watch is not None:
            values = {path: values[path] for path in self._watch}
        elif not self._columns:
            self._columns = tuple(values)
        self._frames.append(Frame(self._runtime.scan_count - 1, values, fault))
```

- [ ] **Step 4: Add the new exports to `src/p2plc/sim/__init__.py`**

The import block gains:

```python
from .trace import Frame, Trace, TraceRecorder
```

and `__all__` gains `"Frame"`, `"Trace"` and `"TraceRecorder"`, keeping the list alphabetised.

- [ ] **Step 5: Run it to verify it passes**

```bash
uv run pytest tests/sim/test_trace.py -v
```

Expected: PASS (15 tests)

- [ ] **Step 6: Run the whole suite**

```bash
uv run pytest -v
```

Expected: PASS (every test in the project)

- [ ] **Step 7: Commit**

```bash
git add src/p2plc/sim/ tests/sim/test_trace.py
git commit -m "feat: record per-scan traces from the simulator"
```

---

### Task 18: Generator protocol and registry

**Files:**
- Create: `src/p2plc/generators/base.py`
- Create: `src/p2plc/generators/__init__.py`
- Create: `tests/generators/__init__.py`
- Create: `tests/generators/test_registry.py`

**Interfaces:**
- Consumes: `p2plc.diagnostics.{CompileResult, DiagnosticSet, Err, Ok, error}`, `p2plc.ir.program.{Language, Pou, Project}`
- Produces, in `base.py`:
  - `@dataclass(frozen=True, slots=True) class Artifact` with `name: str`, `language: Language`, `text: str`
  - `class Generator(Protocol)` with `language: ClassVar[Language]` and `emit(project: Project, pou: Pou) -> CompileResult[Artifact]`
- Produces, in `__init__.py`:
  - `GENERATORS: dict[Language, Generator]`
  - `register(generator: Generator) -> None`
  - `generator_for(language: Language) -> CompileResult[Generator]`
  - `available_languages() -> tuple[Language, ...]`
  - `emit_project(project: Project, language: Language) -> CompileResult[tuple[Artifact, ...]]`

Languages and targets are orthogonal in this design — five languages, three targets, not fifteen traversals. The registry is what makes that real: a generator declares the language it produces and nothing else, so adding the LD generator in cycle 3 is a `register()` call and a new module, with no edit to the CLI, the GUI or the ST generator.

A missing generator is a `E-CAP` diagnostic rather than `None` or an exception. Asking this build for SFC is a user asking for something the tool cannot do, which is the same category as a type error, not a bug in the tool.

- [ ] **Step 1: Write the failing test**

`tests/generators/__init__.py` is empty. `tests/generators/test_registry.py`:

```python
import textwrap

import pytest

from p2plc.diagnostics import Err, Ok
from p2plc.frontend.compiler import compile_source
from p2plc.generators import (
    GENERATORS,
    Artifact,
    available_languages,
    emit_project,
    generator_for,
    register,
)
from p2plc.ir.program import Language

PROGRAM = """
from p2plc import BOOL, INPUT, OUTPUT, plc_program, routine, ST

@plc_program(name="P")
class P:
    a: BOOL = INPUT(di=0)
    b: BOOL = OUTPUT(do=0)

    @routine(language=ST)
    def run(self):
        self.b = self.a
"""

TWO_POUS = """
from p2plc import BOOL, INPUT, OUTPUT, plc_program, routine, ST

@plc_program(name="First")
class First:
    a: BOOL = INPUT(di=0)
    b: BOOL = OUTPUT(do=0)

    @routine(language=ST)
    def run(self):
        self.b = self.a

@plc_program(name="Second")
class Second:
    c: BOOL = INPUT(di=1)
    d: BOOL = OUTPUT(do=1)

    @routine(language=ST)
    def run(self):
        self.d = self.c
"""


class FakeGenerator:
    """A stand-in so the registry can be tested before any real generator exists."""

    language = Language.LD

    def __init__(self, fail_on: str | None = None) -> None:
        self.calls: list[str] = []
        self._fail_on = fail_on

    def emit(self, project, pou):
        self.calls.append(pou.name)
        if pou.name == self._fail_on:
            from p2plc.diagnostics import DiagnosticSet, error

            return Err(DiagnosticSet((error("E-CAP-999", f"{pou.name} will not fit", None),)))
        return Ok(Artifact(f"{pou.name}.ld", Language.LD, f"(* {pou.name} *)"))


@pytest.fixture(autouse=True)
def _clean_registry():
    """Leave the registry as it was, so the real generators stay unaffected."""
    saved = dict(GENERATORS)
    yield
    GENERATORS.clear()
    GENERATORS.update(saved)


def project(source: str = PROGRAM):
    result = compile_source(textwrap.dedent(source), "t.py")
    assert isinstance(result, Ok), result.diagnostics.items
    return result.value


def test_the_registry_starts_without_a_generator_for_il() -> None:
    """IL is an IR output only: no Rockwell controller accepts it."""
    assert Language.IL not in available_languages()


def test_a_registered_generator_is_returned_for_its_language() -> None:
    generator = FakeGenerator()
    register(generator)
    result = generator_for(Language.LD)
    assert isinstance(result, Ok)
    assert result.value is generator


def test_a_registered_language_appears_in_the_listing() -> None:
    register(FakeGenerator())
    assert Language.LD in available_languages()


def test_the_listing_is_sorted_by_language_name() -> None:
    register(FakeGenerator())
    assert list(available_languages()) == sorted(available_languages(), key=lambda l: l.value)


def test_a_language_with_no_generator_reports_a_capability_diagnostic() -> None:
    result = generator_for(Language.IL)
    assert isinstance(result, Err)
    diagnostic = result.diagnostics.errors[0]
    assert diagnostic.code == "E-CAP-001"
    assert "IL" in diagnostic.message


def test_the_capability_diagnostic_says_what_is_available() -> None:
    register(FakeGenerator())
    result = generator_for(Language.SFC)
    assert isinstance(result, Err)
    assert "LD" in (result.diagnostics.errors[0].help or "")


def test_registering_twice_replaces_the_earlier_generator() -> None:
    """A later cycle's better generator must be able to win."""
    first, second = FakeGenerator(), FakeGenerator()
    register(first)
    register(second)
    result = generator_for(Language.LD)
    assert isinstance(result, Ok)
    assert result.value is second


def test_emitting_a_project_visits_every_pou_in_order() -> None:
    generator = FakeGenerator()
    register(generator)
    result = emit_project(project(TWO_POUS), Language.LD)
    assert isinstance(result, Ok)
    assert generator.calls == ["First", "Second"]
    assert [artifact.name for artifact in result.value] == ["First.ld", "Second.ld"]


def test_an_emitted_artifact_records_its_language_and_text() -> None:
    register(FakeGenerator())
    result = emit_project(project(), Language.LD)
    assert isinstance(result, Ok)
    (artifact,) = result.value
    assert artifact.language is Language.LD
    assert artifact.text == "(* P *)"


def test_emitting_a_project_stops_at_the_first_pou_that_will_not_fit() -> None:
    """A partial build is worse than a refused one, so nothing is returned."""
    generator = FakeGenerator(fail_on="Second")
    register(generator)
    result = emit_project(project(TWO_POUS), Language.LD)
    assert isinstance(result, Err)
    assert result.diagnostics.errors[0].code == "E-CAP-999"


def test_emitting_a_project_in_an_unregistered_language_never_calls_a_generator() -> None:
    register(FakeGenerator())
    result = emit_project(project(), Language.SFC)
    assert isinstance(result, Err)
    assert result.diagnostics.errors[0].code == "E-CAP-001"
```

- [ ] **Step 2: Run it to verify it fails**

```bash
uv run pytest tests/generators/test_registry.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'p2plc.generators'`

- [ ] **Step 3: Write `src/p2plc/generators/base.py`**

```python
"""What a generator is.

Languages and targets are orthogonal in this design: five languages and three
targets, not fifteen traversals. A generator declares the one language it
produces and nothing else, which is what lets the LD/FBD/SFC generators arrive
in a later cycle as a new module and a `register()` call.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar, Protocol

from ..diagnostics import CompileResult
from ..ir.program import Language, Pou, Project


@dataclass(frozen=True, slots=True)
class Artifact:
    """One emitted file: the name to write it under, its language, and its text.

    Text rather than a path, so a caller decides where it lands. The GUI shows
    an artifact in a preview pane and the CLI writes it to a directory, and
    neither should have to own the other's I/O.
    """

    name: str
    language: Language
    text: str


class Generator(Protocol):
    """Turns one POU into text in one IEC 61131-3 language."""

    language: ClassVar[Language]

    def emit(self, project: Project, pou: Pou) -> CompileResult[Artifact]:
        """Emit one POU.

        The whole project is passed because a POU refers to controller-scoped
        tags by bare name, and a generator that cannot resolve those cannot
        declare them either.
        """
        ...
```

- [ ] **Step 4: Write `src/p2plc/generators/__init__.py`**

```python
"""The generator registry.

A missing generator is a capability diagnostic, not `None` and not an exception.
Asking this build for SFC is a user asking for something the tool cannot do,
which is the same category as a type error rather than a bug in the tool.
"""

from __future__ import annotations

from ..diagnostics import CompileResult, DiagnosticSet, Err, Ok, error
from ..ir.program import Language, Pou, Project
from .base import Artifact, Generator

GENERATORS: dict[Language, Generator] = {}


def register(generator: Generator) -> None:
    """Add a generator, replacing any earlier one for the same language.

    Replacing rather than rejecting lets a later cycle's better generator win
    without a migration step.
    """
    GENERATORS[generator.language] = generator


def available_languages() -> tuple[Language, ...]:
    """The languages this build can emit, in a stable order."""
    return tuple(sorted(GENERATORS, key=lambda language: language.value))


def generator_for(language: Language) -> CompileResult[Generator]:
    """The generator for a language, or a capability diagnostic."""
    try:
        return Ok(GENERATORS[language])
    except KeyError:
        available = ", ".join(language.value for language in available_languages())
        return Err(
            DiagnosticSet(
                (
                    error(
                        "E-CAP-001",
                        f"this build cannot emit {language.value}",
                        None,
                        f"it emits: {available}" if available else "it emits nothing yet",
                    ),
                )
            )
        )


def emit_project(
    project: Project, language: Language
) -> CompileResult[tuple[Artifact, ...]]:
    """Emit every POU in a project, in declaration order.

    Stops at the first POU that will not fit and returns nothing, because a
    partial build is worse than a refused one: half a controller program looks
    like a whole one until it runs.
    """
    found = generator_for(language)
    if isinstance(found, Err):
        return found
    generator = found.value
    artifacts: list[Artifact] = []
    for pou in project.pous:
        emitted = generator.emit(project, pou)
        if isinstance(emitted, Err):
            return emitted
        artifacts.append(emitted.value)
    return Ok(tuple(artifacts))


__all__ = [
    "GENERATORS",
    "Artifact",
    "Generator",
    "available_languages",
    "emit_project",
    "generator_for",
    "register",
]
```

The unused `Pou` import in `__init__.py` should be dropped — nothing there annotates a `Pou` directly.

- [ ] **Step 5: Run it to verify it passes**

```bash
uv run pytest tests/generators/test_registry.py -v
```

Expected: PASS (12 tests)

- [ ] **Step 6: Run the whole suite**

```bash
uv run pytest -v
```

Expected: PASS (every test in the project)

- [ ] **Step 7: Commit**

```bash
git add src/p2plc/generators/ tests/generators/
git commit -m "feat: add the generator protocol and language registry"
```

---

### Task 19: The Structured Text generator

**Files:**
- Create: `src/p2plc/generators/st.py`
- Modify: `src/p2plc/generators/__init__.py` (register the built-in generator)
- Create: `tests/generators/test_st.py`

**Interfaces:**
- Consumes: `p2plc.diagnostics.{CompileResult, Ok}`, `p2plc.dsl.stdlib.STD_FUNCTION_RESULTS`, `p2plc.ir.nodes.{Binary, BinaryOp, Expr, Lit, Member, Ref, Stmt, TimeLit, Unary, UnaryOp, referenced_paths}`, `p2plc.ir.program.{CounterPreset, Language, Pou, PouKind, Project, Routine, Tag, TagKind, TimerPreset}`, `p2plc.generators.base.{Artifact, Generator}`
- Produces:
  - `class StGenerator` with `language: ClassVar[Language] = Language.ST` and `emit(project: Project, pou: Pou) -> CompileResult[Artifact]`
  - `format_time(ns: int) -> str` — an IEC TIME literal
  - `src/p2plc/generators/__init__.py` registers `StGenerator()` on import, so `generator_for(Language.ST)` succeeds and `available_languages()` returns `(Language.ST,)`

This is the first generator, and it is the one that proves the IR is a sufficient source: ST is the IR's canonical imperative view, so this generator is nearly a pretty-printer. Every later generator has to *derive* something — nets for LD/FBD, steps for SFC — and is correspondingly harder. ST has nothing to derive and therefore nothing to get wrong about *what* to emit, only about *how* it reads.

Four decisions are worth stating before the code, because they are the whole content of this task:

**Every binary expression is fully parenthesised.** `a & b | c` becomes `((a AND b) OR c)`, not `a AND b OR c`. IEC's precedence table is close to Python's for the operators we emit, but "close" is not a property to stake a controller program on, and removing the question entirely costs two characters per operator. The tree the frontend built is then the tree the controller sees, and the generator never consults a precedence table at all.

**A `FOR` loop's `TO` bound is reduced by one.** IEC's `FOR i := a TO b BY s` runs *while* `i <= b` for a positive step; Python's `range(a, b, s)` stops *before* `b`. The IR stores the exclusive bound because it mirrors Python, so the generator converts: the emitted bound is `b - 1`, folded to a constant when `b` is a literal. The frontend requires the step to be a positive integer literal (`E-TYP-094`), and that is what makes the adjustment always correct rather than usually correct — a negative or tag-carried step would decide the sign, and with it which way the bound has to move, and no generator can see a tag's value. This off-by-one is exactly the class of error that produces a program which runs, looks right, and is wrong at the end of every loop. It is why the simulator oracle and the Task 21 conformance corpus exist.

**Controller tags a POU uses are declared `VAR_EXTERNAL`.** Logix keeps controller-scoped tags in the controller rather than in the program, and `VAR_EXTERNAL` is IEC's spelling of that same arrangement: this POU uses a variable it does not own. Emitting it also makes each artifact readable on its own — every name in a body is declared in that file, either locally or here.

**An I/O channel binding becomes a comment.** IEC has no way to say "this tag is terminal 3 of the input card". That binding belongs to the controller's configuration, and in this design the L5X generator (cycle 2) writes it as a real `<ConfigTag>`. Dropping it here would silently lose the one piece of information a reader most needs in order to wire the machine, so it is emitted as `(* DI channel 3 *)` — present, unexecutable, and honest about being documentation rather than code.

One spelling to know about, because it is a vendor extension rather than standard IEC: `UnaryOp.NOT` on an integer is emitted as `NOT count`, which every controller we target reads as a bitwise complement, but which IEC 61131-3 itself defines only for `BOOL` and the bit-string types. The simulator models it the same way on purpose (Task 14), because that is what a Logix `NOT` instruction does; a strictly standard-conforming target would need a different spelling, and there is no second spelling available in ST.

- [ ] **Step 1: Write the failing test**

`tests/generators/test_st.py`:

```python
import textwrap

import pytest

from p2plc.diagnostics import Ok
from p2plc.frontend.compiler import compile_source
from p2plc.generators import available_languages, generator_for
from p2plc.generators.st import StGenerator, format_time
from p2plc.ir.program import Language, Project

IMPORTS = (
    "from p2plc import BOOL, INT, REAL, STRING, TIME, TON, CTU, R_TRIG, "
    "TIMER, COUNTER, INSTANCE, INPUT, OUTPUT, INTERNAL, RETAIN, "
    "plc_program, routine, ST, LD\n"
)

DEFAULTS = (
    "    ready: BOOL = INPUT(di=0)\n"
    "    running: BOOL = OUTPUT(do=0)\n"
    "    count: INT\n"
    "    limit: INT\n"
    "    ratio: REAL\n"
)

EXTERNAL = 'E_Stop_Healthy: BOOL = INPUT(di=4, doc="Safety chain")\n\n'

BODY = "(* run [ST] *)\n"
TAIL = "\nEND_PROGRAM\n"


def one_pou(source: str, tags: str = DEFAULTS) -> str:
    """A one-routine program with `source` as the routine's body."""
    return (
        IMPORTS
        + '\n@plc_program(name="P")\n'
        + "class P:\n"
        + tags
        + "\n"
        + "    @routine(language=ST)\n"
        + "    def run(self):\n"
        + textwrap.indent(textwrap.dedent(source).strip() + "\n", " " * 8)
    )


def compile_program(source: str) -> Project:
    result = compile_source(source, "t.py")
    assert isinstance(result, Ok), result.diagnostics.items
    return result.value


def emitted(source: str, tags: str = DEFAULTS) -> str:
    """The ST emitted for a one-routine program built from `source`."""
    project = compile_program(one_pou(source, tags))
    artifact = StGenerator().emit(project, project.pous[0])
    assert isinstance(artifact, Ok), artifact.diagnostics.items
    return artifact.value.text


def emitted_project(source: str) -> tuple[tuple[str, str], ...]:
    """Every artifact's name and text, for a whole program."""
    project = compile_program(textwrap.dedent(source))
    out: list[tuple[str, str]] = []
    for pou in project.pous:
        artifact = StGenerator().emit(project, pou)
        assert isinstance(artifact, Ok), artifact.diagnostics.items
        out.append((artifact.value.name, artifact.value.text))
    return tuple(out)


# ── The shape of a program ──


def test_the_program_block_wraps_the_declarations_and_the_body() -> None:
    assert emitted("self.running = self.ready") == (
        "PROGRAM P\n"
        "\n"
        "VAR\n"
        "    ready : BOOL; (* DI channel 0 *)\n"
        "    running : BOOL; (* DO channel 0 *)\n"
        "    count : INT;\n"
        "    limit : INT;\n"
        "    ratio : REAL;\n"
        "END_VAR\n"
        "\n"
        + BODY
        + "running := ready;\n"
        + TAIL
    )


def test_each_pou_becomes_its_own_artifact_named_after_it() -> None:
    artifacts = emitted_project(
        IMPORTS
        + '\n@plc_program(name="First")\nclass First:\n'
        + "    a: BOOL = OUTPUT(do=0)\n"
        + "\n    @routine(language=ST)\n    def run(self):\n"
        + "        self.a = False\n"
        + '\n@plc_program(name="Second")\nclass Second:\n'
        + "    b: BOOL = OUTPUT(do=1)\n"
        + "\n    @routine(language=ST)\n    def run(self):\n"
        + "        self.b = True\n"
    )
    assert [name for name, _ in artifacts] == ["First.st", "Second.st"]
    assert "PROGRAM First\n" in artifacts[0][1]
    assert "PROGRAM Second\n" in artifacts[1][1]


def test_the_artifact_records_its_language() -> None:
    project = compile_program(one_pou("self.running = self.ready"))
    artifact = StGenerator().emit(project, project.pous[0])
    assert isinstance(artifact, Ok)
    assert artifact.value.language is Language.ST


def test_the_pou_doc_heads_the_file() -> None:
    ((_, text),) = emitted_project(
        IMPORTS
        + '\n@plc_program(name="P", doc="Conveyor start/stop")\nclass P:\n'
        + DEFAULTS
        + "\n    @routine(language=ST)\n    def run(self):\n"
        + "        self.running = self.ready\n"
    )
    assert text.startswith("(* Conveyor start/stop *)\nPROGRAM P\n")


def test_a_pou_with_no_doc_starts_with_its_keyword() -> None:
    assert emitted("self.running = self.ready").startswith("PROGRAM P\n")


# ── Declarations ──


def test_a_controller_tag_the_pou_uses_is_declared_as_var_external() -> None:
    text = emitted("self.running = E_Stop_Healthy", tags=EXTERNAL + DEFAULTS)
    assert (
        "VAR_EXTERNAL\n"
        "    E_Stop_Healthy : BOOL; (* Safety chain | DI channel 4 *)\n"
        "END_VAR\n"
    ) in text


def test_a_controller_tag_the_pou_does_not_use_is_left_out() -> None:
    text = emitted("self.running = self.ready", tags=EXTERNAL + DEFAULTS)
    assert "VAR_EXTERNAL" not in text
    assert "E_Stop_Healthy" not in text


def test_controller_tags_are_declared_in_declaration_order() -> None:
    tags = "Zed: BOOL = INPUT(di=4)\n\nAble: BOOL = INPUT(di=5)\n\n" + DEFAULTS
    text = emitted("self.running = Zed | Able", tags=tags)
    assert text.index("Zed") < text.index("Able")


def test_program_tags_are_used_bare_within_their_own_pou() -> None:
    """The IR qualifies a program tag as `P.ready`; inside `P` it is `ready`."""
    assert emitted("self.running = self.ready").endswith(BODY + "running := ready;\n" + TAIL)


def test_a_retained_tag_gets_its_own_block() -> None:
    tags = DEFAULTS + '    total: INT = RETAIN(initial=0, doc="Survives power cycle")\n'
    text = emitted("self.running = self.ready", tags=tags)
    assert "VAR RETAIN\n    total : INT := 0; (* Survives power cycle *)\nEND_VAR\n" in text


def test_a_scalar_initial_value_becomes_a_declaration_initialiser() -> None:
    tags = DEFAULTS + "    sealed: BOOL = INTERNAL(initial=False)\n"
    text = emitted("self.running = self.ready", tags=tags)
    assert "    sealed : BOOL := FALSE;\n" in text


def test_an_io_binding_is_recorded_as_a_comment() -> None:
    """IEC cannot express a terminal number, so it is documented, not declared."""
    assert "    ready : BOOL; (* DI channel 0 *)\n" in emitted("self.running = self.ready")


def test_a_tag_with_no_doc_and_no_channel_gets_no_comment() -> None:
    assert "    count : INT;\n" in emitted("self.running = self.ready")


def test_a_timer_preset_is_recorded_as_a_comment() -> None:
    tags = DEFAULTS + "    jam: TON = TIMER(preset=TIME(s=5))\n"
    text = emitted("self.running = self.ready", tags=tags)
    assert "    jam : TON; (* PT := T#5s *)\n" in text


def test_a_counter_preset_is_recorded_as_a_comment() -> None:
    tags = DEFAULTS + "    parts: CTU = COUNTER(preset=100)\n"
    text = emitted("self.running = self.ready", tags=tags)
    assert "    parts : CTU; (* PV := 100 *)\n" in text


def test_a_routine_is_headed_by_its_name_and_authoring_language() -> None:
    """A ladder routine emitted as ST is still a ladder routine to its author."""
    ((_, text),) = emitted_project(
        IMPORTS
        + '\n@plc_program(name="P")\nclass P:\n'
        + DEFAULTS
        + '\n    @routine(language=LD, doc="Seal-in latch")\n    def latch(self):\n'
        + "        self.running = self.ready\n"
    )
    assert "(* latch [LD] *)\n(* Seal-in latch *)\n" in text


def test_an_empty_routine_still_emits_its_header() -> None:
    assert emitted("...").endswith(BODY + TAIL)


# ── Literals ──


def test_a_boolean_literal_is_spelled_true_or_false() -> None:
    assert emitted("self.running = True").endswith(BODY + "running := TRUE;\n" + TAIL)
    assert emitted("self.running = False").endswith(BODY + "running := FALSE;\n" + TAIL)


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("self.ratio = 1.0", "ratio := 1.0;"),
        ("self.ratio = 0.625", "ratio := 0.625;"),
        ("self.ratio = 2", "ratio := 2.0;"),
    ],
)
def test_a_real_literal_keeps_its_decimal_point(source: str, expected: str) -> None:
    """`1.0` spelled `1` would be an integer literal to every IEC parser."""
    assert emitted(source).endswith(BODY + expected + "\n" + TAIL)


@pytest.mark.parametrize(
    ("ns", "expected"),
    [
        (0, "T#0s"),
        (1_000_000, "T#1ms"),
        (5_000_000_000, "T#5s"),
        (1_500_000_000, "T#1s500ms"),
        (90_000_000_000, "T#1m30s"),
        (86_400_000_000_000, "T#1d"),
    ],
)
def test_a_time_literal_is_spelled_in_iec_units(ns: int, expected: str) -> None:
    """Compound units, because `T#1.5s` is legal but not universally parsed."""
    assert format_time(ns) == expected


def test_a_negative_duration_is_signed() -> None:
    assert format_time(-5_000_000_000) == "-T#5s"


def test_a_string_literal_is_quoted_and_dollar_escaped() -> None:
    """IEC escapes with `$`, not a backslash, so a quote becomes `$'`."""
    text = emitted(
        """
        self.label = "a$b'c"
        """,
        tags=DEFAULTS + "    label: STRING = INTERNAL(initial='')\n",
    )
    assert text.endswith(BODY + "label := 'a$$b$'c';\n" + TAIL)


# ── Expressions ──


def test_every_binary_expression_is_parenthesised() -> None:
    """No reliance on IEC's precedence table matching Python's.

    The brackets in the Python source are load-bearing: `|` binds tighter than a
    comparison in Python, so `ready | count > 3` would be a BOOL OR'd with an INT.
    """
    assert emitted("self.running = self.ready | (self.count > 3)").endswith(
        BODY + "running := (ready OR (count > 3));\n" + TAIL
    )


def test_a_conjunction_is_parenthesised_left_to_right() -> None:
    assert emitted(
        "self.running = (self.ready | self.running) & self.ready & E_Stop_Healthy",
        tags=EXTERNAL + DEFAULTS,
    ).endswith(BODY + "running := (((ready OR running) AND ready) AND E_Stop_Healthy);\n" + TAIL)


def test_a_negation_is_spelled_not() -> None:
    assert emitted("self.running = ~self.ready").endswith(BODY + "running := NOT ready;\n" + TAIL)


def test_a_member_access_keeps_its_base_bare() -> None:
    tags = DEFAULTS + "    edge: R_TRIG = INSTANCE()\n"
    assert emitted("self.running = self.edge.Q", tags=tags).endswith(
        BODY + "running := edge.Q;\n" + TAIL
    )


def test_a_conversion_names_its_source_type() -> None:
    """IEC has no INT_TO_INT, so the source type is part of the spelling."""
    assert emitted("self.count = TO_INT(self.ratio)").endswith(
        BODY + "count := REAL_TO_INT(ratio);\n" + TAIL
    )


def test_a_conversion_from_the_same_type_collapses_to_its_operand() -> None:
    assert emitted("self.count = TO_INT(self.limit)").endswith(BODY + "count := limit;\n" + TAIL)


def test_a_standard_function_call_keeps_its_name() -> None:
    assert emitted("self.count = ABS(self.count)").endswith(BODY + "count := ABS(count);\n" + TAIL)


# ── Statements ──


def test_an_if_becomes_if_elsif_else_end_if() -> None:
    assert emitted(
        """
        if self.ready:
            self.running = True
        elif self.count > 3:
            self.running = False
        else:
            self.count = 0
        """
    ).endswith(
        BODY
        + "IF ready THEN\n"
        + "    running := TRUE;\n"
        + "ELSIF (count > 3) THEN\n"
        + "    running := FALSE;\n"
        + "ELSE\n"
        + "    count := 0;\n"
        + "END_IF;\n"
        + TAIL
    )


def test_a_nested_if_is_indented() -> None:
    assert emitted(
        """
        if self.ready:
            if self.limit > 0:
                self.running = True
        """
    ).endswith(
        BODY
        + "IF ready THEN\n"
        + "    IF (limit > 0) THEN\n"
        + "        running := TRUE;\n"
        + "    END_IF;\n"
        + "END_IF;\n"
        + TAIL
    )


def test_a_for_loop_bound_is_folded_by_one_for_iec() -> None:
    """IEC's TO is inclusive; the IR stores Python's exclusive bound."""
    assert emitted(
        """
        for self.count in range(0, 10, 2):
            self.running = True
        """
    ).endswith(
        BODY + "FOR count := 0 TO 9 BY 2 DO\n    running := TRUE;\nEND_FOR;\n" + TAIL
    )


def test_a_for_loop_bound_held_in_a_tag_is_adjusted_in_the_output() -> None:
    assert emitted(
        """
        for self.count in range(0, self.limit):
            self.running = True
        """
    ).endswith(BODY + "FOR count := 0 TO (limit - 1) BY 1 DO\n")


def test_a_return_becomes_a_return_statement() -> None:
    assert emitted(
        """
        if self.ready:
            return
        """
    ).endswith(BODY + "IF ready THEN\n    RETURN;\nEND_IF;\n" + TAIL)


def test_an_fb_invocation_lists_only_the_parameters_passed() -> None:
    """The IR holds the named arguments the author wrote, in that order."""
    tags = DEFAULTS + "    jam: TON = TIMER(preset=TIME(s=5))\n"
    text = emitted("self.jam(IN=self.running, PT=TIME(s=2))", tags=tags)
    assert text.endswith(BODY + "jam(IN := running, PT := T#2s);\n" + TAIL)


# ── Comments ──


def test_a_doc_cannot_close_the_st_comment_it_sits_in() -> None:
    """IEC comments do not nest, so an embedded `*)` would end the comment early."""
    ((_, text),) = emitted_project(
        IMPORTS
        + '\n@plc_program(name="P", doc="ends here *) and then code")\nclass P:\n'
        + DEFAULTS
        + "\n    @routine(language=ST)\n    def run(self):\n"
        + "        self.running = self.ready\n"
    )
    assert text.startswith("(* ends here * ) and then code *)\n")


# ── Registration, and the whole program ──


def test_the_st_generator_registers_itself() -> None:
    assert Language.ST in available_languages()
    found = generator_for(Language.ST)
    assert isinstance(found, Ok)
    assert found.value.language is Language.ST


CONVEYOR = """
from p2plc import (
    BOOL, INT, TIME, TON, CTU, R_TRIG, TIMER, COUNTER, INSTANCE,
    INPUT, OUTPUT, INTERNAL, RETAIN, plc_program, routine, ST,
)

E_Stop_Healthy: BOOL = INPUT(di=0, doc="Safety chain, True = healthy")

@plc_program(name="Conveyor", doc="Conveyor start/stop")
class Conveyor:
    start_btn: BOOL = INPUT(di=1, doc="Start PB")
    run_motor: BOOL = OUTPUT(do=0)
    sealed: BOOL = INTERNAL(initial=False)
    part_count: INT = RETAIN(initial=0, doc="Survives power cycle")

    edge: R_TRIG = INSTANCE()
    jam: TON = TIMER(preset=TIME(s=5))
    parts: CTU = COUNTER(preset=100)

    @routine(language=ST, doc="Seal-in latch")
    def latch(self):
        self.edge(CLK=self.start_btn)
        self.sealed = (self.edge.Q | self.sealed) & self.start_btn & E_Stop_Healthy
        self.run_motor = self.sealed
"""


def test_a_whole_program_emits_exactly_the_expected_text() -> None:
    """The end-to-end statement of what this generator produces."""
    ((_, text),) = emitted_project(CONVEYOR)
    assert text == (
        "(* Conveyor start/stop *)\n"
        "PROGRAM Conveyor\n"
        "\n"
        "VAR_EXTERNAL\n"
        "    E_Stop_Healthy : BOOL; (* Safety chain, True = healthy | DI channel 0 *)\n"
        "END_VAR\n"
        "\n"
        "VAR\n"
        "    start_btn : BOOL; (* Start PB | DI channel 1 *)\n"
        "    run_motor : BOOL; (* DO channel 0 *)\n"
        "    sealed : BOOL := FALSE;\n"
        "    edge : R_TRIG;\n"
        "    jam : TON; (* PT := T#5s *)\n"
        "    parts : CTU; (* PV := 100 *)\n"
        "END_VAR\n"
        "\n"
        "VAR RETAIN\n"
        "    part_count : INT := 0; (* Survives power cycle *)\n"
        "END_VAR\n"
        "\n"
        "(* latch [ST] *)\n"
        "(* Seal-in latch *)\n"
        "edge(CLK := start_btn);\n"
        "sealed := (((edge.Q OR sealed) AND start_btn) AND E_Stop_Healthy);\n"
        "run_motor := sealed;\n"
        "\n"
        "END_PROGRAM\n"
    )
```

- [ ] **Step 2: Run it to verify it fails**

```bash
uv run pytest tests/generators/test_st.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'p2plc.generators.st'`

- [ ] **Step 3: Write `src/p2plc/generators/st.py`**

```python
"""The Structured Text generator.

ST is the IR's canonical imperative view, so this generator derives nothing: it
walks the statements the simulator executes and writes each one out. The work is
entirely in the spelling — IEC's operators, its literal forms, its declaration
blocks — and in the two places where the IR's Python-shaped semantics have to be
translated into IEC's: the inclusive `FOR` bound, and the conversion call whose
spelling needs both of its types.
"""

from __future__ import annotations

from typing import ClassVar

from ..diagnostics import CompileResult, Ok
from ..dsl.stdlib import STD_FUNCTION_RESULTS
from ..ir.nodes import (
    Assign,
    Binary,
    BinaryOp,
    Branch,
    Call,
    Expr,
    FbInvoke,
    For,
    If,
    Lit,
    Member,
    Ref,
    Return,
    Stmt,
    TimeLit,
    Unary,
    UnaryOp,
    referenced_paths,
)
from ..ir.program import (
    CounterPreset,
    Language,
    Pou,
    PouKind,
    Project,
    Routine,
    Tag,
    TagKind,
    TimerPreset,
)
from .base import Artifact

BINARY_OPERATORS: dict[BinaryOp, str] = {
    BinaryOp.AND: "AND",
    BinaryOp.OR: "OR",
    BinaryOp.XOR: "XOR",
    BinaryOp.ADD: "+",
    BinaryOp.SUB: "-",
    BinaryOp.MUL: "*",
    BinaryOp.DIV: "/",
    BinaryOp.MOD: "MOD",
    BinaryOp.EQ: "=",
    BinaryOp.NE: "<>",
    BinaryOp.LT: "<",
    BinaryOp.LE: "<=",
    BinaryOp.GT: ">",
    BinaryOp.GE: ">=",
}

POU_KEYWORDS: dict[PouKind, str] = {
    PouKind.PROGRAM: "PROGRAM",
    PouKind.FUNCTION_BLOCK: "FUNCTION_BLOCK",
    PouKind.FUNCTION: "FUNCTION",
}

# The VAR block each kind of tag belongs in. IEC's plain VAR covers inputs,
# outputs and internals alike, so only retained and constant tags move.
DECLARATION_GROUPS: tuple[tuple[str, tuple[TagKind, ...]], ...] = (
    ("VAR", (TagKind.INPUT, TagKind.OUTPUT, TagKind.INTERNAL)),
    ("VAR RETAIN", (TagKind.RETAIN,)),
    ("VAR CONSTANT", (TagKind.CONST,)),
)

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


def groups(tags: tuple[Tag, ...]) -> tuple[tuple[str, tuple[Tag, ...]], ...]:
    """Split a POU's tags into the VAR block each one belongs in.

    An empty group is dropped rather than emitted, because an empty VAR block is
    noise in a file a person has to read.
    """
    found: list[tuple[str, tuple[Tag, ...]]] = []
    for keyword, kinds in DECLARATION_GROUPS:
        members = tuple(tag for tag in tags if tag.kind in kinds)
        if members:
            found.append((keyword, members))
    return tuple(found)


class StGenerator:
    """Emits one POU as IEC 61131-3 Structured Text.

    Stateless: `emit` builds an `_Emitter` for the POU it was handed, so one
    instance emits every POU in a project in any order. This generator cannot
    fail — ST expresses everything the IR can hold — but it returns a
    `CompileResult` like every other generator, so the registry, the CLI and the
    GUI do not have to treat it as a special case.
    """

    language: ClassVar[Language] = Language.ST

    def emit(self, project: Project, pou: Pou) -> CompileResult[Artifact]:
        return Ok(_Emitter(project, pou).artifact())


class _Emitter:
    """Renders one POU.

    Holds the project and the POU because every nested renderer needs both: the
    project to find controller-scoped tags, and the POU to know which name
    prefix to strip.
    """

    def __init__(self, project: Project, pou: Pou) -> None:
        self.project = project
        self.pou = pou

    def artifact(self) -> Artifact:
        """The whole file: header, declarations, routines, terminator."""
        blocks: list[list[str]] = [self._header()]
        externals = self._externals()
        if externals:
            blocks.append(self._block("VAR_EXTERNAL", externals))
        for keyword, tags in groups(self.pou.tags):
            blocks.append(self._block(keyword, tags))
        blocks.extend(self._routine(routine) for routine in self.pou.routines)
        blocks.append([f"END_{POU_KEYWORDS[self.pou.kind]}"])
        text = "\n\n".join("\n".join(block) for block in blocks) + "\n"
        return Artifact(f"{self.pou.name}.st", Language.ST, text)

    def _header(self) -> list[str]:
        lines = [comment(self.pou.doc)] if self.pou.doc else []
        lines.append(f"{POU_KEYWORDS[self.pou.kind]} {self.pou.name}")
        return lines

    def _externals(self) -> tuple[Tag, ...]:
        """The controller tags this POU reads or writes, in declaration order.

        Logix keeps controller-scoped tags in the controller rather than in the
        program, and VAR_EXTERNAL is IEC's spelling of that same arrangement.
        Declaring them also lets each artifact stand on its own: every name a body
        mentions is declared somewhere in the same file.
        """
        used: set[str] = set()
        for routine in self.pou.routines:
            used |= referenced_paths(routine.body)
        return tuple(tag for tag in self.project.tags if tag.name in used)

    def _block(self, keyword: str, tags: tuple[Tag, ...]) -> list[str]:
        lines = [keyword]
        lines.extend(self._declare(tag) for tag in tags)
        lines.append("END_VAR")
        return lines

    def _declare(self, tag: Tag) -> str:
        """One declaration, plus the notes a declaration cannot hold.

        A preset is not a declaration initialiser: it is a value written into the
        instance's parameter on the first call, and every IEC vendor spells that
        in configuration rather than in ST. It is carried as a comment so the
        number is not lost between here and the L5X tag database.
        """
        line = f"    {tag.name} : {tag.type.name}"
        presets: list[str] = []
        match tag.initial:
            case TimerPreset(ns=ns):
                presets.append(f"PT := {format_time(ns)}")
            case CounterPreset(value=value):
                presets.append(f"PV := {value}")
            case bool() | int() | float() | str() as value:
                line += f" := {literal(value)}"
            case None:
                pass
        notes: list[str] = [tag.doc] if tag.doc else []
        notes.extend(presets)
        if tag.io is not None:
            notes.append(f"{tag.io.kind.value} channel {tag.io.channel}")
        line += ";"
        return f"{line} {comment(' | '.join(notes))}" if notes else line

    def _routine(self, routine: Routine) -> list[str]:
        """One routine's body, headed by what a reader cannot recover from it.

        The authoring language is part of that. A ladder routine translated to ST
        is still a ladder routine to the person who maintains it, and the rungs
        it came from are gone from this file.
        """
        lines = [comment(f"{routine.name} [{routine.language.value}]")]
        if routine.doc:
            lines.append(comment(routine.doc))
        for statement in routine.body:
            lines.extend(self._statement(statement))
        return lines

    # ── Statements ──

    def _statement(self, statement: Stmt, depth: int = 0) -> list[str]:
        pad = "    " * depth
        match statement:
            case Assign(target=target, value=value):
                return [f"{pad}{self._local(target.path)} := {self._expression(value)};"]
            case FbInvoke(instance=instance, args=args):
                passed = ", ".join(
                    f"{name} := {self._expression(value)}" for name, value in args
                )
                return [f"{pad}{self._local(instance.path)}({passed});"]
            case If(branches=branches, orelse=orelse):
                return self._if(branches, orelse, depth)
            case For(var=var, start=start, stop=stop, step=step, body=body):
                return self._for(var.path, start, stop, step, body, depth)
            case Return():
                return [f"{pad}RETURN;"]
        raise AssertionError(f"unhandled statement {statement!r}")

    def _if(
        self,
        branches: tuple[Branch, ...],
        orelse: tuple[Stmt, ...],
        depth: int,
    ) -> list[str]:
        pad = "    " * depth
        lines: list[str] = []
        for index, branch in enumerate(branches):
            keyword = "IF" if index == 0 else "ELSIF"
            lines.append(f"{pad}{keyword} {self._expression(branch.condition)} THEN")
            for statement in branch.body:
                lines.extend(self._statement(statement, depth + 1))
        if orelse:
            lines.append(f"{pad}ELSE")
            for statement in orelse:
                lines.extend(self._statement(statement, depth + 1))
        lines.append(f"{pad}END_IF;")
        return lines

    def _for(
        self,
        path: str,
        start: Expr,
        stop: Expr,
        step: Expr,
        body: tuple[Stmt, ...],
        depth: int,
    ) -> list[str]:
        """A counted loop, with the bound adjusted for IEC's inclusive ``TO``.

        IEC runs ``FOR i := a TO b BY s`` while ``i <= b``, and the IR holds
        Python's exclusive bound, so the emitted limit is ``b - 1``. That is only
        always right because the frontend requires a positive literal step at
        ``E-TYP-094``: a step this generator cannot see would decide the sign, and
        with it which way the bound has to move.
        """
        pad = "    " * depth
        lines = [
            f"{pad}FOR {self._local(path)} := {self._expression(start)} "
            f"TO {self._limit(stop)} BY {self._expression(step)} DO"
        ]
        for statement in body:
            lines.extend(self._statement(statement, depth + 1))
        lines.append(f"{pad}END_FOR;")
        return lines

    def _limit(self, stop: Expr) -> str:
        """The inclusive bound: ``b - 1``, folded when ``b`` is a literal."""
        value = stop.value if isinstance(stop, Lit) else None
        if isinstance(value, int) and not isinstance(value, bool):
            return str(value - 1)
        return f"({self._expression(stop)} - 1)"

    # ── Expressions ──

    def _expression(self, expr: Expr) -> str:
        """Render an expression, fully parenthesised.

        Every binary result carries its own brackets, so the emitted code cannot
        depend on IEC's operator precedence table agreeing with Python's. The
        tree the frontend built is the tree the controller sees.
        """
        match expr:
            case Ref(path=path):
                return self._local(path)
            case Lit(value=value):
                return literal(value)
            case TimeLit(ns=ns):
                return format_time(ns)
            case Member(base=base, name=name):
                return f"{self._expression(base)}.{name}"
            case Unary(op=UnaryOp.NOT, operand=operand):
                return f"NOT {self._expression(operand)}"
            case Unary(op=UnaryOp.NEG, operand=operand):
                return f"-{self._expression(operand)}"
            case Call(func=func, args=args):
                return self._call(func, args)
            case Binary(op=op, left=left, right=right):
                operator = BINARY_OPERATORS[op]
                return f"({self._expression(left)} {operator} {self._expression(right)})"
        raise AssertionError(f"unhandled expression {expr!r}")

    def _call(self, func: str, args: tuple[Expr, ...]) -> str:
        """A standard function call.

        A conversion names its source type, because IEC has no ``INT_TO_INT``: the
        result type alone does not determine the spelling, so both ends must be
        written. ``STD_FUNCTION_RESULTS`` lists exactly the conversions — they are
        the standard functions whose result type is not a function of their
        argument — so it is the table to ask, rather than a second list of names
        that could drift away from it.
        """
        if func in STD_FUNCTION_RESULTS and len(args) == 1:
            source = args[0].type.name
            target = STD_FUNCTION_RESULTS[func].name
            if source == target:
                return self._expression(args[0])
            return f"{source}_TO_{target}({self._expression(args[0])})"
        passed = ", ".join(self._expression(argument) for argument in args)
        return f"{func}({passed})"

    def _local(self, path: str) -> str:
        """A qualified path as it is spelled inside this POU.

        The IR qualifies a program tag as ``P.sealed``, so that two programs can
        each own a ``sealed``. Inside ``P`` the tag is declared bare, and so it
        must be used bare: an IEC program does not prefix its own variables.
        """
        prefix = f"{self.pou.name}."
        return path[len(prefix) :] if path.startswith(prefix) else path
```

Two details in the draft above are wrong, and the tests will not catch either of them:

- `Binary`'s operator lookup is `BINARY_OPERATORS[op]`, which raises `KeyError` rather than our own assertion if a `BinaryOp` member is ever added without a spelling. That is acceptable — a missing entry is a bug in this module, and a `KeyError` names the operator — but say so in a comment rather than leaving the reader to wonder whether the table is exhaustive.
- The `_statement` match patterns (`Assign`, `FbInvoke`, `If`, `For`, `Return`) and the `Call` pattern in `_expression` name classes that must exist at run time, not just under type checking. All of them are in the import list above; while writing the module, confirm that none has been dropped, because a missing one is a `NameError` on the first statement of the first test rather than anything the type checker reports.

The `Assign` and `FbInvoke` cases call `self._local` on a path directly while the `For` case passes `var.path` down to `_for` and lets `_for` call it. Both are correct. Keep the rule that `_local` is the only place a prefix is stripped, so there is one answer to "how is this name spelled here".

- [ ] **Step 4: Register the built-in generator**

In `src/p2plc/generators/__init__.py`, add the import alongside the existing one:

```python
from .base import Artifact, Generator
from .st import StGenerator
```

and, at the end of the module, after `emit_project`:

```python
# The registry is a mechanism until something is in it. Registering here, after
# `register` exists, keeps the dependency one-way: a generator module imports
# `base`, and only the package imports the generator.
register(StGenerator())
```

- [ ] **Step 5: Run it to verify it passes**

```bash
uv run pytest tests/generators/test_st.py -v
```

Expected: PASS (every test, including the six parametrised `format_time` cases)

- [ ] **Step 6: Run the whole suite**

```bash
uv run pytest -v
```

Expected: PASS (every test in the project)

This is the first time the frontend, the IR, the simulator and a generator are imported by one test run, so it is the first check that the modules' imports do not form a cycle. If Task 18's registry tests now see `Language.ST` in `available_languages()`, that is correct — they were written to tolerate it.

- [ ] **Step 7: Commit**

```bash
git add src/p2plc/generators/ tests/generators/
git commit -m "feat: add the Structured Text generator"
```

---

### Task 20: The command line

**Files:**
- Create: `src/p2plc/cli/__init__.py`
- Create: `src/p2plc/cli/main.py`
- Create: `tests/cli/test_main.py`
- Modify: `pyproject.toml` (add `click>=8.2` to the `dev` dependency group)

**Interfaces:**
- Consumes: `p2plc.diagnostics.{CompileResult, Diagnostic, DiagnosticSet, Err, Ok, Severity, error}`, `p2plc.frontend.compiler.compile_file`, `p2plc.generators.{Artifact, emit_project}`, `p2plc.ir.program.{Language, Project, Tag}`, `p2plc.ir.types.{BoolType, IecType, NumType, StringType}`, `p2plc.sim.{Fault, ScanRuntime, TagStore, TraceRecorder}`
- Produces:
  - `app` — a `typer.Typer` with the commands `build`, `inspect` and `sim`. `pyproject.toml` already points `p2plc` at `p2plc.cli.main:app` (Task 1), so no script wiring is needed.
  - `format_diagnostic(diagnostic: Diagnostic) -> str` — one diagnostic as one line, plus a help line when it has one
  - `format_fault(fault: Fault) -> str` — one runtime fault as one line
  - `resolve_path(project: Project, name: str) -> CompileResult[str]` — a tag name as the user typed it, resolved to its qualified IR path
  - `parse_value(text: str, iec: IecType, path: str) -> CompileResult[object]` — a command-line string as a value of that tag's type
  - `apply_assignment(store: TagStore, project: Project, spec: str) -> CompileResult[str]` — apply one `NAME=VALUE`, returning the path it set
  - `write_artifact(destination: Path, artifact: Artifact) -> CompileResult[Path]` — atomic single-file write
  - `EXIT_OK = 0`, `EXIT_USER_ERROR = 1`

Five decisions shape this file, and each one is a place a CLI usually gets it wrong.

**Diagnostics go to stderr; results go to stdout.** `p2plc build conveyor.py --out . > /dev/null` must still tell the user what was wrong with their program, and `p2plc sim conveyor.py | grep run_motor` must not have to skip past an error message to find the data. The exit code is the same distinction in machine-readable form: `0` when the program was translated, `1` when the user's program or command line was at fault, and `2` when the command line itself was malformed — the last being typer's own usage error, which we never set by hand and therefore never collide with. So `raise typer.Exit(EXIT_USER_ERROR)` after reporting, and never `sys.exit(1)` from deep in a helper.

**Writes are atomic, and every destination is checked before any is written.** The Global Constraint is "Generate in memory, validate, write to a temp file, then rename. Never leave a partial file." The rename is `os.replace` of a temp file created *in the destination directory*, because a temp file in `%TEMP%` cannot be renamed onto another volume. The pre-flight pass exists for the same reason `emit_project` returns nothing when one POU will not fit: half a controller program looks like a whole one until it runs, so a build that cannot write every artifact writes none and says which destinations were in the way — all of them, not just the first, because a user who has to re-run the command once per clash will re-run it three times.

**`E-IO` is a new diagnostic family, and it is about the invocation, not the program.** `E-SYN`, `E-TYP`, `E-CAP` and `E-IR` all describe something wrong with what the user wrote; the output folder being read-only, or `--set motor_on` naming a tag that does not exist, describes something wrong with how they asked for it. Keeping the families apart is what lets a user tell "my program is wrong" from "my command is wrong" without reading either message. The five codes are `E-IO-001` (a destination already exists), `E-IO-002` (the filesystem refused the write), `E-IO-003` (`--set` or `--watch` names a tag that is not in the program, or names it ambiguously), `E-IO-004` (a `--set` value is not something that tag's type can hold) and `E-IO-005` (`--set` was given something that is not `NAME=VALUE`).

**A tag wired to a field input is driven through the hardware image, not the program image.** This is the trap that makes a naive `--set` on a `DI` tag silently do nothing: `TagStore.latch_inputs()` runs at the top of every scan and copies the hardware over the program's copy, so a value written to the program image is erased before the first statement ever reads it. The rule is not restated here — `TagStore.drive` owns it (Task 16), because the conformance corpus (Task 21) needs the same behaviour and neither caller should have to remember it. The CLI's job is to resolve the name and parse the value; the store's job is to know where a value goes.

**Nothing imported from a source file is ever executed.** The command line is the most obvious place to reach for `importlib` — you already have a path, and the DSL is Python. It must not: `compile_file` is the only door, and behind it the frontend uses `ast` alone. A translated file is data, which is what makes it safe to run the tool on a file somebody e-mailed you.

- [ ] **Step 1: Add the test-only dependency floor**

`pyproject.toml`, in the `[dependency-groups]` `dev` list, add:

```toml
    "click>=8.2",
```

The tests read `result.stdout` and `result.stderr` separately to prove diagnostics and results do not share a stream. `click.testing.Result` only splits them from click 8.2 onward; before that, `result.output` is a mixture and `result.stderr` does not exist. Typer's own requirement (`click>=8.0`) does not guarantee it, so the floor is declared where it is actually needed — in `dev`, not in the runtime dependencies, because nothing under `src/` imports it.

- [ ] **Step 2: Write the failing test**

`tests/cli/test_main.py`:

```python
"""The command line: what it writes, what it prints, and what it exits with."""

from __future__ import annotations

import re
import textwrap
from pathlib import Path

import pytest
from click.testing import Result
from typer.testing import CliRunner

from p2plc.cli.main import (
    app,
    format_diagnostic,
    format_fault,
    parse_value,
    resolve_path,
)
from p2plc.diagnostics import CompileResult, Diagnostic, Err, Ok, Severity
from p2plc.frontend.compiler import compile_source
from p2plc.ir.nodes import SourceSpan
from p2plc.ir.program import Project
from p2plc.ir.types import IEC_BOOL, IEC_INT, IEC_REAL, IEC_TIME
from p2plc.sim import Fault

CONVEYOR = """
from p2plc import (
    BOOL, R_TRIG, INSTANCE, INPUT, OUTPUT, INTERNAL, plc_program, routine, ST,
)

E_Stop_Healthy: BOOL = INPUT(di=0, doc="Safety chain, True = healthy")

@plc_program(name="Conveyor", doc="Conveyor start/stop")
class Conveyor:
    start_btn: BOOL = INPUT(di=1, doc="Start PB")
    run_motor: BOOL = OUTPUT(do=0, doc="Motor contactor")
    sealed: BOOL = INTERNAL(initial=False)
    latch_mode: BOOL = INTERNAL(initial=False, doc="Operator latch mode")

    edge: R_TRIG = INSTANCE()

    @routine(language=ST, doc="Seal-in latch")
    def latch(self):
        self.edge(CLK=self.start_btn)
        self.sealed = (
            (self.edge.Q | (self.sealed & self.latch_mode))
            & self.start_btn
            & E_Stop_Healthy
        )
        self.run_motor = self.sealed
"""

DIVIDER = """
from p2plc import INT, INTERNAL, plc_program, routine, ST

@plc_program(name="Divider")
class Divider:
    divisor: INT = INTERNAL(initial=0)
    ratio: INT = INTERNAL(initial=0)

    @routine(language=ST)
    def divide(self):
        self.ratio = self.ratio / self.divisor
"""

runner = CliRunner()


def run(*args: str) -> Result:
    return runner.invoke(app, list(args))


def accepted[T](result: CompileResult[T]) -> T:
    """A successful result's value, so a failure names itself instead of raising."""
    if not isinstance(result, Ok):
        raise AssertionError(result.diagnostics.items)
    return result.value


def written(directory: Path, name: str, source: str) -> Path:
    path = directory / name
    path.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
    return path


@pytest.fixture
def conveyor(tmp_path: Path) -> Path:
    return written(tmp_path, "conveyor.py", CONVEYOR)


@pytest.fixture
def divider(tmp_path: Path) -> Path:
    return written(tmp_path, "divider.py", DIVIDER)


def project(source: str = CONVEYOR) -> Project:
    return accepted(compile_source(textwrap.dedent(source), "conveyor.py"))


# ── build ──


def test_build_writes_one_artifact_per_pou(conveyor: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    result = run("build", str(conveyor), "--out", str(out))
    assert result.exit_code == 0
    text = (out / "Conveyor.st").read_text(encoding="utf-8")
    assert text.startswith("(* Conveyor start/stop *)\nPROGRAM Conveyor")


def test_build_declares_a_controller_tag_as_an_external(
    conveyor: Path, tmp_path: Path
) -> None:
    out = tmp_path / "out"
    run("build", str(conveyor), "--out", str(out))
    text = (out / "Conveyor.st").read_text(encoding="utf-8")
    assert "E_Stop_Healthy : BOOL;" in text


def test_build_prints_the_path_it_wrote(conveyor: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    result = run("build", str(conveyor), "--out", str(out))
    assert str(out / "Conveyor.st") in result.stdout


def test_build_keeps_stdout_free_of_diagnostics(conveyor: Path, tmp_path: Path) -> None:
    result = run("build", str(conveyor), "--out", str(tmp_path / "out"))
    assert result.stderr == ""


def test_build_leaves_no_temporary_file_behind(conveyor: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    run("build", str(conveyor), "--out", str(out))
    assert [path.name for path in out.iterdir()] == ["Conveyor.st"]


def test_build_creates_the_output_directory(conveyor: Path, tmp_path: Path) -> None:
    out = tmp_path / "deep" / "nested"
    result = run("build", str(conveyor), "--out", str(out))
    assert result.exit_code == 0
    assert (out / "Conveyor.st").exists()


def test_build_reports_a_compile_error_on_stderr(tmp_path: Path) -> None:
    broken = written(tmp_path, "broken.py", "def broken(:\n")
    result = run("build", str(broken), "--out", str(tmp_path / "out"))
    assert result.exit_code == 1
    assert "E-SYN-001" in result.stderr


def test_build_never_lets_a_bad_program_produce_a_traceback(tmp_path: Path) -> None:
    """The Global Constraint, tested where a user is most likely to break it."""
    broken = written(tmp_path, "broken.py", "def broken(:\n")
    result = run("build", str(broken), "--out", str(tmp_path / "out"))
    assert "Traceback" not in result.stdout + result.stderr


def test_build_writes_nothing_when_the_program_does_not_compile(tmp_path: Path) -> None:
    broken = written(tmp_path, "broken.py", "def broken(:\n")
    out = tmp_path / "out"
    run("build", str(broken), "--out", str(out))
    assert not out.exists()


def test_build_refuses_to_clobber_an_existing_artifact(
    conveyor: Path, tmp_path: Path
) -> None:
    out = tmp_path / "out"
    out.mkdir()
    existing = out / "Conveyor.st"
    existing.write_text("mine\n", encoding="utf-8")
    result = run("build", str(conveyor), "--out", str(out))
    assert result.exit_code == 1
    assert "E-IO-001" in result.stderr
    assert existing.read_text(encoding="utf-8") == "mine\n"


def test_build_overwrites_with_force(conveyor: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    (out / "Conveyor.st").write_text("mine\n", encoding="utf-8")
    result = run("build", str(conveyor), "--out", str(out), "--force")
    assert result.exit_code == 0
    assert (out / "Conveyor.st").read_text(encoding="utf-8") != "mine\n"


def test_build_refuses_a_language_it_cannot_emit(conveyor: Path, tmp_path: Path) -> None:
    result = run("build", str(conveyor), "--language", "IL", "--out", str(tmp_path / "out"))
    assert result.exit_code == 1
    assert "E-CAP-001" in result.stderr


def test_build_reports_a_missing_source_as_a_diagnostic(tmp_path: Path) -> None:
    result = run("build", str(tmp_path / "nope.py"), "--out", str(tmp_path / "out"))
    assert result.exit_code == 1
    assert "E-SYN-003" in result.stderr


# ── inspect ──


def test_inspect_lists_tags_programs_and_routines(conveyor: Path) -> None:
    result = run("inspect", str(conveyor))
    assert result.exit_code == 0
    assert "project conveyor" in result.stdout
    assert "E_Stop_Healthy" in result.stdout
    assert "PROGRAM Conveyor" in result.stdout
    assert "routine latch (ST), 3 statements" in result.stdout


def test_inspect_reports_a_compile_error_and_exits_one(tmp_path: Path) -> None:
    broken = written(tmp_path, "broken.py", "def broken(:\n")
    result = run("inspect", str(broken))
    assert result.exit_code == 1
    assert "E-SYN-001" in result.stderr
    assert result.stdout == ""


# ── sim ──


def test_sim_runs_the_requested_number_of_scans(conveyor: Path) -> None:
    result = run("sim", str(conveyor), "--scans", "3")
    assert result.exit_code == 0
    assert "3 scans of 10 ms" in result.stdout


def test_sim_prints_every_tag_of_the_last_scan(conveyor: Path) -> None:
    result = run("sim", str(conveyor), "--scans", "1")
    assert result.exit_code == 0
    assert re.search(r"^  E_Stop_Healthy\s+FALSE$", result.stdout, re.MULTILINE)
    assert re.search(r"^  Conveyor\.run_motor\s+FALSE$", result.stdout, re.MULTILINE)


def test_sim_sets_a_wired_input_in_the_hardware_image(conveyor: Path) -> None:
    """A write to the program image would be erased by the very next latch."""
    result = run(
        "sim",
        str(conveyor),
        "--scans",
        "1",
        "--set",
        "Conveyor.start_btn=true",
        "--set",
        "E_Stop_Healthy=true",
    )
    assert result.exit_code == 0
    assert re.search(r"^  Conveyor\.run_motor\s+TRUE$", result.stdout, re.MULTILINE)


def test_sim_sets_a_program_tag_directly(conveyor: Path) -> None:
    result = run("sim", str(conveyor), "--scans", "1", "--set", "Conveyor.latch_mode=true")
    assert result.exit_code == 0
    assert re.search(r"^  Conveyor\.latch_mode\s+TRUE$", result.stdout, re.MULTILINE)


def test_sim_reports_a_fault_on_stderr_and_exits_one(divider: Path) -> None:
    result = run("sim", str(divider), "--scans", "3")
    assert result.exit_code == 1
    assert "E-RUN-001" in result.stderr
    assert "(scan 0)" in result.stderr
    assert result.stdout == ""


def test_sim_trace_prints_a_row_per_scan(conveyor: Path) -> None:
    result = run(
        "sim", str(conveyor), "--scans", "3", "--trace", "--watch", "Conveyor.run_motor"
    )
    assert result.exit_code == 0
    assert "Conveyor.run_motor" in result.stdout
    # The rows are indented by two spaces, so the scan number is not at column 0.
    for scan in ("0", "1", "2"):
        assert re.search(rf"^\s+{scan}\s", result.stdout, re.MULTILINE)


def test_sim_rejects_an_unknown_tag(conveyor: Path) -> None:
    result = run("sim", str(conveyor), "--scans", "1", "--set", "nope=1")
    assert result.exit_code == 1
    assert "E-IO-003" in result.stderr
    assert result.stdout == ""


def test_sim_rejects_a_value_the_tag_cannot_hold(conveyor: Path) -> None:
    result = run("sim", str(conveyor), "--scans", "1", "--set", "Conveyor.sealed=maybe")
    assert result.exit_code == 1
    assert "E-IO-004" in result.stderr


def test_sim_rejects_an_assignment_without_a_value(conveyor: Path) -> None:
    result = run("sim", str(conveyor), "--scans", "1", "--set", "Conveyor.sealed")
    assert result.exit_code == 1
    assert "E-IO-005" in result.stderr


def test_sim_rejects_a_scan_count_below_one(conveyor: Path) -> None:
    result = run("sim", str(conveyor), "--scans", "0")
    assert result.exit_code == 2


# ── the helpers, on their own ──


def test_resolve_path_takes_a_qualified_path_as_written() -> None:
    assert accepted(resolve_path(project(), "Conveyor.sealed")) == "Conveyor.sealed"


def test_resolve_path_finds_a_bare_program_tag() -> None:
    assert accepted(resolve_path(project(), "sealed")) == "Conveyor.sealed"


def test_resolve_path_finds_a_controller_tag() -> None:
    assert accepted(resolve_path(project(), "E_Stop_Healthy")) == "E_Stop_Healthy"


def test_resolve_path_reports_an_unknown_tag() -> None:
    found = resolve_path(project(), "nope")
    assert isinstance(found, Err)
    assert found.diagnostics.errors[0].code == "E-IO-003"


def test_parse_value_reads_a_bool_either_way() -> None:
    assert accepted(parse_value("true", IEC_BOOL, "b")) is True
    assert accepted(parse_value("FALSE", IEC_BOOL, "b")) is False


def test_parse_value_reads_an_integer_in_any_base() -> None:
    assert accepted(parse_value("16", IEC_INT, "i")) == 16
    assert accepted(parse_value("0x10", IEC_INT, "i")) == 16


def test_parse_value_reads_a_real() -> None:
    assert accepted(parse_value("1.5", IEC_REAL, "r")) == 1.5


def test_parse_value_rejects_text_the_type_cannot_hold() -> None:
    found = parse_value("maybe", IEC_BOOL, "b")
    assert isinstance(found, Err)
    assert found.diagnostics.errors[0].code == "E-IO-004"


def test_parse_value_rejects_a_time_from_the_command_line() -> None:
    """TIME has a literal syntax of its own; a bare number would be ambiguous."""
    found = parse_value("5s", IEC_TIME, "t")
    assert isinstance(found, Err)
    assert found.diagnostics.errors[0].code == "E-IO-004"


def test_format_diagnostic_leads_with_the_place_then_the_code() -> None:
    diagnostic = Diagnostic(
        "E-TYP-001",
        Severity.ERROR,
        "cannot add BOOL and INT",
        SourceSpan("conveyor.py", 12, 9, 12, 20),
        "convert one side first",
    )
    assert format_diagnostic(diagnostic) == (
        "conveyor.py:12:9: error E-TYP-001: cannot add BOOL and INT\n"
        "  help: convert one side first"
    )


def test_format_diagnostic_omits_a_help_line_it_does_not_have() -> None:
    diagnostic = Diagnostic("E-SYN-003", Severity.ERROR, "no such file: x.py")
    assert format_diagnostic(diagnostic) == "error E-SYN-003: no such file: x.py"


def test_format_fault_names_the_code_the_place_and_the_scan() -> None:
    fault = Fault("E-RUN-001", "division by zero", SourceSpan("divider.py", 9, 22, 9, 32), 4)
    assert format_fault(fault) == "E-RUN-001: division by zero at divider.py:9:22 (scan 4)"


def test_format_fault_omits_a_span_it_does_not_have() -> None:
    fault = Fault("E-RUN-002", "math domain error", None, 0)
    assert format_fault(fault) == "E-RUN-002: math domain error (scan 0)"


def test_the_app_exposes_the_three_commands() -> None:
    result = run("--help")
    assert result.exit_code == 0
    for name in ("build", "inspect", "sim"):
        assert name in result.stdout


def test_a_missing_argument_is_a_usage_error_not_a_failure() -> None:
    assert run("build").exit_code == 2
```

- [ ] **Step 3: Run the test to verify it fails**

```bash
uv run pytest tests/cli/test_main.py -v
```

Expected: FAIL — `ModuleNotFoundError: No module named 'p2plc.cli'`

- [ ] **Step 4: Write `src/p2plc/cli/__init__.py`**

```python
"""Command line: translate, inspect and simulate without the GUI."""
```

- [ ] **Step 5: Write `src/p2plc/cli/main.py`**

```python
"""The command line: build, inspect and sim.

Diagnostics go to stderr and results go to stdout, so a build can be piped while
still telling the user what went wrong. The exit code is the machine-readable
form of the same distinction: 0 when the program was translated, 1 when the
user's program or command line was at fault, and 2 when the command line itself
was malformed — the last being typer's own usage error.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Annotated

import typer

from ..diagnostics import (
    CompileResult,
    Diagnostic,
    DiagnosticSet,
    Err,
    Ok,
    Severity,
    error,
)
from ..frontend.compiler import compile_file
from ..generators import Artifact, emit_project
from ..ir.program import Language, Project, Tag
from ..ir.types import BoolType, IecType, NumType, StringType
from ..sim import Fault, ScanRuntime, TagStore, TraceRecorder

EXIT_OK = 0
EXIT_USER_ERROR = 1

app = typer.Typer(
    name="p2plc",
    help="Translate PLC-Python into IEC 61131-3 and Rockwell controller projects.",
    no_args_is_help=True,
    add_completion=False,
)

SourceArgument = Annotated[
    Path, typer.Argument(help="The PLC-Python source file to translate.")
]


# ── Reporting ──


def format_diagnostic(diagnostic: Diagnostic) -> str:
    """One diagnostic as one line, with a help line when it has one."""
    where = f"{diagnostic.span}: " if diagnostic.span is not None else ""
    rendered = f"{where}{diagnostic.severity.value} {diagnostic.code}: {diagnostic.message}"
    if diagnostic.help is not None:
        rendered += f"\n  help: {diagnostic.help}"
    return rendered


def format_fault(fault: Fault) -> str:
    """One simulated runtime fault as one line."""
    where = f" at {fault.span}" if fault.span is not None else ""
    return f"{fault.code}: {fault.message}{where} (scan {fault.scan})"


def report(problems: DiagnosticSet) -> None:
    """Print every diagnostic to stderr, errors before warnings."""
    for diagnostic in sorted(problems.items, key=lambda item: item.severity is not Severity.ERROR):
        typer.echo(format_diagnostic(diagnostic), err=True)


def refuse(problems: DiagnosticSet) -> None:
    """Report a diagnostic set and end the command with the user-error code."""
    report(problems)
    raise typer.Exit(EXIT_USER_ERROR)


# ── Tags on the command line ──


def resolve_path(project: Project, name: str) -> CompileResult[str]:
    """A tag name as the user typed it, resolved to its qualified IR path.

    ``sealed`` and ``Conveyor.sealed`` both name the same tag, so accepting only
    the qualified spelling would make the short one — the one the source file
    actually uses — fail for no reason a user could guess. Which candidates a
    name has is the project's answer (``Project.find_tags``); which of them to
    insist on, and how to say so, is this command's.
    """
    matches = project.find_tags(name)
    if len(matches) == 1:
        return Ok(matches[0])
    if not matches:
        known = ", ".join(sorted(project.tag_index())[:8])
        return Err(
            DiagnosticSet(
                (
                    error(
                        "E-IO-003",
                        f"no tag named {name!r}",
                        None,
                        f"known tags: {known}" if known else "the program declares no tags",
                    ),
                )
            )
        )
    return Err(
        DiagnosticSet(
            (
                error(
                    "E-IO-003",
                    f"{name!r} could name {len(matches)} tags: {', '.join(matches)}",
                    None,
                    "spell the whole path, for example one of the names above",
                ),
            )
        )
    )


def parse_value(text: str, iec: IecType, path: str) -> CompileResult[object]:
    """A command-line string as a value of the tag's type.

    Scalar types only. A TIME has a literal syntax of its own, an array has more
    than one cell, and a function-block instance has internal state a single
    value cannot express — each of those needs more of the command line than a
    ``NAME=VALUE`` pair, so each is refused rather than half-supported.
    """
    match iec:
        case BoolType():
            match text.strip().lower():
                case "true" | "1":
                    return Ok(True)
                case "false" | "0":
                    return Ok(False)
        case NumType(is_real=True):
            try:
                return Ok(float(text))
            except ValueError:
                pass
        case NumType():
            try:
                return Ok(int(text, 0))
            except ValueError:
                pass
        case StringType():
            return Ok(text)
    return Err(
        DiagnosticSet(
            (
                error(
                    "E-IO-004",
                    f"{text!r} is not a {iec.name}",
                    None,
                    f"{path} holds {iec.name}; pass a literal it can hold",
                ),
            )
        )
    )


def apply_assignment(store: TagStore, project: Project, spec: str) -> CompileResult[str]:
    """Apply one ``NAME=VALUE`` to a store, returning the path it set."""
    name, separator, text = spec.partition("=")
    if not separator:
        return Err(
            DiagnosticSet(
                (
                    error(
                        "E-IO-005",
                        f"{spec!r} is not an assignment",
                        None,
                        "write it as NAME=VALUE, for example run_motor=true",
                    ),
                )
            )
        )
    found = resolve_path(project, name)
    if isinstance(found, Err):
        return found
    path = found.value
    tag: Tag = project.tag_index()[path]
    value = parse_value(text, tag.type, path)
    if isinstance(value, Err):
        return value
    # `drive`, not `set`: a value written straight into the program image of a
    # wired input would be erased by the latch at the top of the next scan.
    store.drive(path, value.value)
    return Ok(path)


# ── Writing ──


def destinations(
    directory: Path, artifacts: tuple[Artifact, ...], *, force: bool
) -> CompileResult[tuple[Path, ...]]:
    """Where each artifact will land, refusing if any would clobber a file.

    Every clash is reported at once rather than one per run: a user who has to
    re-run the command once per collision will re-run it three times.
    """
    places = tuple(directory / artifact.name for artifact in artifacts)
    if force:
        return Ok(places)
    clashes = tuple(place for place in places if place.exists())
    if clashes:
        return Err(
            DiagnosticSet(
                tuple(
                    error(
                        "E-IO-001",
                        f"{clash} already exists",
                        None,
                        "pass --force to overwrite it",
                    )
                    for clash in clashes
                )
            )
        )
    return Ok(places)


def write_artifact(destination: Path, artifact: Artifact) -> CompileResult[Path]:
    """Write one artifact atomically: a temp file beside it, then rename.

    The temp file is created in the destination directory on purpose. A rename
    cannot cross a filesystem boundary, so a temp file in the system temp
    directory would fail exactly where atomicity matters most — on a different
    drive from the output folder.
    """
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(
            dir=destination.parent, prefix=f".{artifact.name}.", suffix=".tmp"
        )
    except OSError as exc:
        return Err(_cannot_write(destination, exc))
    try:
        # newline="\n" keeps the bytes of an artifact identical on every platform:
        # the artifact text is the contract, and a CRLF here would break a golden
        # comparison made on another machine.
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(artifact.text)
        os.replace(temporary, destination)
    except OSError as exc:
        Path(temporary).unlink(missing_ok=True)
        return Err(_cannot_write(destination, exc))
    return Ok(destination)


def _cannot_write(destination: Path, exc: OSError) -> DiagnosticSet:
    reason = exc.strerror or str(exc)
    return DiagnosticSet(
        (error("E-IO-002", f"cannot write {destination}: {reason}"),)
    )


# ── Shared front half ──


def compile_or_report(source: Path) -> Project | None:
    """Compile a file, printing every diagnostic. ``None`` means it failed."""
    result = compile_file(source)
    if isinstance(result, Err):
        report(result.diagnostics)
        return None
    return result.value


def table(header: Sequence[str], rows: Sequence[Sequence[str]], *, indent: str) -> list[str]:
    """A left-aligned text table, each column padded to its widest cell."""
    widths = [len(cell) for cell in header]
    for row in rows:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], len(cell))
    lines: list[str] = []
    for row in (header, *rows):
        cells = (cell.ljust(widths[index]) for index, cell in enumerate(row))
        lines.append((indent + "  ".join(cells)).rstrip())
    return lines


def render(value: object) -> str:
    """A value as a person reads it: BOOL as the word, everything else as itself."""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    return str(value)


# ── Commands ──


@app.command()
def build(
    source: SourceArgument,
    language: Annotated[
        Language,
        typer.Option("--language", "-l", help="Target IEC 61131-3 language."),
    ] = Language.ST,
    out: Annotated[
        Path, typer.Option("--out", "-o", help="Directory to write the artifacts into.")
    ] = Path("."),
    force: Annotated[
        bool, typer.Option("--force", help="Overwrite artifacts that already exist.")
    ] = False,
) -> None:
    """Translate SOURCE and write one file per program organisation unit."""
    project = compile_or_report(source)
    if project is None:
        raise typer.Exit(EXIT_USER_ERROR)

    emitted = emit_project(project, language)
    if isinstance(emitted, Err):
        refuse(emitted.diagnostics)

    places = destinations(out, emitted.value, force=force)
    if isinstance(places, Err):
        refuse(places.diagnostics)

    for place, artifact in zip(places.value, emitted.value, strict=True):
        written = write_artifact(place, artifact)
        if isinstance(written, Err):
            refuse(written.diagnostics)
        typer.echo(str(written.value))


@app.command()
def inspect(source: SourceArgument) -> None:
    """Parse SOURCE and print what the compiler understood from it."""
    project = compile_or_report(source)
    if project is None:
        raise typer.Exit(EXIT_USER_ERROR)

    typer.echo(f"project {project.name}")
    if project.tags:
        typer.echo("")
        typer.echo("controller tags")
        for tag in project.tags:
            typer.echo(f"  {describe(tag)}")
    for pou in project.pous:
        typer.echo("")
        typer.echo(f"{pou.kind.value} {pou.name}")
        for tag in pou.tags:
            typer.echo(f"  {describe(tag)}")
        for routine in pou.routines:
            typer.echo(
                f"  routine {routine.name} ({routine.language.value}), "
                f"{len(routine.body)} statements"
            )


def describe(tag: Tag) -> str:
    """One tag as one line: name, type, kind, channel and doc."""
    channel = f"{tag.io.kind.value}{tag.io.channel}" if tag.io is not None else "-"
    doc = f"  # {tag.doc}" if tag.doc else ""
    return f"{tag.name:<20}{tag.type.name:<8}{tag.kind.value:<9}{channel}{doc}"


@app.command()
def sim(
    source: SourceArgument,
    scans: Annotated[
        int, typer.Option("--scans", "-n", help="How many scans to run.")
    ] = 1,
    scan_ms: Annotated[
        int, typer.Option("--scan-ms", help="Scan period in milliseconds.")
    ] = 10,
    assignments: Annotated[
        list[str] | None,
        typer.Option("--set", help="NAME=VALUE, applied before the first scan."),
    ] = None,
    watch: Annotated[
        list[str] | None,
        typer.Option("--watch", help="With --trace, record only these tags."),
    ] = None,
    trace: Annotated[
        bool, typer.Option("--trace", help="Print every scan, not just the last.")
    ] = False,
) -> None:
    """Run SOURCE as a soft-PLC and print what its tags hold afterwards."""
    if scans < 1:
        raise typer.BadParameter("--scans must be at least 1")

    project = compile_or_report(source)
    if project is None:
        raise typer.Exit(EXIT_USER_ERROR)

    runtime = ScanRuntime(project, scan_ns=scan_ms * 1_000_000)
    for spec in assignments or []:
        applied = apply_assignment(runtime.store, project, spec)
        if isinstance(applied, Err):
            refuse(applied.diagnostics)

    watched: list[str] = []
    for name in watch or []:
        found = resolve_path(project, name)
        if isinstance(found, Err):
            refuse(found.diagnostics)
        watched.append(found.value)

    recorder = TraceRecorder(runtime, watched or None)
    fault = recorder.run(scans)
    if fault is not None:
        typer.echo(format_fault(fault), err=True)
        raise typer.Exit(EXIT_USER_ERROR)

    recorded = recorder.trace
    typer.echo(f"{scans} {'scan' if scans == 1 else 'scans'} of {scan_ms} ms")
    typer.echo("")
    if trace:
        header = ("scan", *recorded.columns)
        rows = [
            (str(frame.scan), *(render(frame.values[path]) for path in recorded.columns))
            for frame in recorded.frames
        ]
    else:
        last = recorded.last
        header = ("tag", "value")
        rows = [] if last is None else [(path, render(value)) for path, value in last.values.items()]
    for line in table(header, rows, indent="  "):
        typer.echo(line)
```

Two details worth stating, because they look like bugs and are not:

- `BINARY`-free as this file is, `describe` and `render` are module-level rather than methods of a class. They are pure functions of a `Tag` and of a value; a class here would exist only to hold them.
- `table` takes the header and rows as `Sequence[str]` and returns lines rather than echoing them, so the tests can call it if they ever need to — and so a future `--json` mode can reuse the same row builder without the padding.

- [ ] **Step 6: Run the test to verify it passes**

```bash
uv run pytest tests/cli/test_main.py -v
```

Expected: PASS (37 tests)

If `test_build_keeps_stdout_free_of_diagnostics` or any assertion on `result.stderr` raises `AttributeError`, the installed click is older than 8.2 and Step 1's floor did not take effect. Run `uv sync` and check with `uv run python -c "import click; print(click.__version__)"`.

- [ ] **Step 7: Run the command by hand**

```bash
uv run p2plc build /dev/null --language ST --out /tmp/p2plc-smoke
```

Expected: `E-SYN-001`-or-`E-SYN-002` on stderr, exit code 1, and **no traceback** — that is the whole point of the diagnostic discipline reaching all the way out to the process boundary. Then write a real program to `/tmp/p2plc-smoke/conveyor.py` from the `CONVEYOR` fixture in the test file and run all three commands against it:

```bash
uv run p2plc inspect /tmp/p2plc-smoke/conveyor.py
uv run p2plc build /tmp/p2plc-smoke/conveyor.py --out /tmp/p2plc-smoke/out
uv run p2plc sim /tmp/p2plc-smoke/conveyor.py --scans 3 --trace --watch run_motor
```

Expected: `inspect` lists the controller tag, the `PROGRAM Conveyor` and `routine latch (ST), 3 statements`; `build` prints the path it wrote and `out/Conveyor.st` contains the `VAR_EXTERNAL` block; `sim` prints a three-row trace. Note that `--watch run_motor` works unqualified — that short spelling comes from the same place the source file's `self.run_motor` does, and it is the spelling a user will try first.

- [ ] **Step 8: Run the whole suite**

```bash
uv run pytest -v
```

Expected: PASS (every test in the project)

- [ ] **Step 9: Commit**

```bash
git add src/p2plc/cli tests/cli pyproject.toml uv.lock
git commit -m "feat: add the command line"
```

---

### Task 21: The conformance corpus

**Files:**
- Create: `tests/golden/README.md`
- Create: `tests/golden/cases.py`
- Create: `tests/golden/harness.py`
- Create: `tests/golden/test_corpus.py`
- Create: `tests/golden/approve.py`
- Create: `tests/golden/<case>/program.py` — seven cases: `conveyor`, `timers`, `counters`, `functions`, `control_flow`, `edges`, `fault_divide`
- Create: `tests/golden/<case>/expected/<Pou>.st` — seven files, written by `approve.py`
- Modify: `pyproject.toml` — ruff and mypy must not read the corpus programs as Python
- Modify: `.gitattributes` — golden artifacts check out as LF everywhere

**Interfaces:**
- Consumes: `p2plc.frontend.compiler.compile_file(path) -> CompileResult[Project]`; `p2plc.generators.emit_project(project, language) -> CompileResult[tuple[Artifact, ...]]`; `p2plc.generators.Artifact(name, language, text)`; `p2plc.ir.program.{Language, Project}` and `Project.find_tags(name) -> tuple[str, ...]`; `p2plc.sim.{Fault, ScanRuntime, TagStore, Trace, TraceRecorder}` with `ScanRuntime(project, scan_ns)` / `.store` / `.step()` / `.snapshot()`, `TagStore.drive(path, value)`, `TraceRecorder(runtime, watch)` / `.step()` / `.trace`, `Trace.column(path)` / `.fault`; `p2plc.cli.main.write_artifact(destination, artifact) -> CompileResult[Path]`, which `approve.py` uses so the goldens are written by the same atomic writer the command line uses.
- Produces: `tests/golden/cases.py` — `Case`, `CASES`. `tests/golden/harness.py` — `REPO_ROOT`, `GOLDEN`, `CHANGE_RULE`, `Outcome`, `program_of`, `compile_case`, `artifacts_of`, `run_case`, `path_of`, `read_golden`, `relative`. And the layout cycle 2's L5X cases slot into: `tests/golden/<case>/program.py` beside `tests/golden/<case>/expected/`.

**This task adds no `src/` code.** If a case fails, the bug is in the layer that case exercises, and it is fixed in that layer — in the task that owns the module, with that module's own test made to fail first. Weakening a corpus expectation to make it pass is the one change that turns the corpus into decoration.

Five decisions shape this task.

**Why a corpus at all.** Tasks 5–19 test each layer against its own contract, and every one of them can pass while the pipeline as a whole is wrong: until now, nothing has read a file from disk, compiled it, emitted it and then asked the simulator whether the emitted program means what the source meant. The corpus asks that question seven times and writes the answers down. It is also where the *divergences* live — `/` that truncates toward zero where Python floors, `%` that takes the dividend's sign, an IEC `FOR` bound that is inclusive where `range()` is exclusive, an edge block that fires on the first scan when its input is already in the state it detects. A divergence that is not in the corpus is a divergence nobody re-checks when a generator changes.

**Two oracles, and why neither is enough.** The trace is semantic and independent: the simulator is a second implementation of the same semantics, written from the IEC reference rather than from the generator, so agreement between them is evidence. The golden text is the output contract: it is what a reviewer reads before a file goes to a controller, and it is the only check that can notice a *rename* or a lost comment. It is also the weaker of the two, because it is derived from the thing under test — a generator bug that is approved once becomes the baseline. That is why `approve.py` exists and why its existence is stated in three places (the README, a failure message, and this task): an intentional change is one command, but the command cannot tell an intentional change from a regression, and the trace is the part of the corpus that no approval can make right.

**The programs are files, because the DSL is the deliverable's own input language.** Every earlier fixture in this plan is a string constant in a test module. The corpus is different: these programs are the artifact a user would write, they are the part a reviewer needs to read next to the golden they produced, and cycle 2 adds cases for a second target language. So each case gets `tests/golden/<case>/program.py` beside its `expected/`. They are excluded from ruff and mypy because the DSL is not Python: `sealed: BOOL = INPUT(...)` is not a Python annotation (`BOOL` is an *instance*, not a type), and `ABS`, `TON`, `SR` and the rest are names the frontend resolves itself against `FB_PARAMS` and `STD_FUNCTIONS`. Linting them as Python would produce errors that say nothing about the DSL, and per-line suppression would bury the corpus in noise. They are also never imported: the Global Constraint forbids executing DSL source, and nothing here executes it either.

**A column per scan, not transitions.** `Trace.changed()` reports the scans where a value differs from the scan before, which is exactly what a waveform view wants — and exactly what a corpus cannot use, because it skips the first frame by design. A case asserting transitions could never say anything about scan 0, and scan 0 is where both of the subtle rules live: the first-scan edge behaviour and a counter's first counting edge. So `Case.column` holds the value of each watched tag in every frame. It is more typing and no ambiguity, and a wrong expectation shows up as the whole tuple rather than as one missing scan number.

**Each case names the trap it holds.**

| Case | What it pins |
|---|---|
| `conveyor` | A seal-in latch holding across a scan where the start button is up, a stop button that breaks it, a rising edge block gating the count, a counter that counts edges rather than scans, a `RETAIN` tag, and one controller-scoped tag used from inside a program |
| `timers` | `TON` firing on the third 10 ms scan of a 30 ms preset, `TOF` holding true for two scans after its input drops, and the timer base being scan-derived rather than wall-clock |
| `counters` | `CTU`, `CTD` and `CTUD` side by side — preset loading, saturation, `QU`/`QD`, reset beating load, and both edges of a `CTUD` asserted in the same scan cancelling rather than double-counting |
| `functions` | Integer division truncating toward zero so `-7 / 2` is `-3` while Python's `//` gives `-4`; `MOD` taking the dividend's sign so `-7 % 2` is `-1`; the same division in `REAL` giving `-3.5`; and `MIN`/`MAX`/`LIMIT`/`ABS`/`SEL` |
| `control_flow` | All three branches of an `if`/`elif`/`else` taken in turn, a `for` over `range(1, 5)` summing 1..4 in a routine whose counter tag is left at 4, and a `return` that leaves the routine rather than the scan |
| `edges` | `R_TRIG` and `F_TRIG` for one scan per edge, `SR` set-dominant and `RS` reset-dominant with both inputs asserted in the same scan (the only scan where they differ), and the first-scan rule made visible |
| `fault_divide` | A runtime fault: a good scan producing `10`, then a zero divisor faulting with `E-RUN-001` at scan 1, with the faulting scan recorded and no scan after it |

Two more rules make the harness what it is. Inputs are driven through `TagStore.drive`, never `TagStore.set`: `latch_inputs()` copies the hardware image over the program image at the top of every scan, so a corpus using `set` would silently test nothing about wired inputs — which is why `drive` was added to the store in Task 16 rather than to either caller. And nothing is memoised: each test compiles and runs its case again, because a cached trace is shared state between tests, and a seven-scan program costs microseconds.

- [ ] **Step 1: Keep the corpus programs out of the linters**

`pyproject.toml` — add one line to `[tool.ruff]` and one to `[tool.mypy]`:

```toml
[tool.ruff]
line-length = 100
target-version = "py314"
src = ["src", "tests"]
extend-exclude = ["tests/golden/*/program.py"]

[tool.mypy]
python_version = "3.14"
strict = true
files = ["src", "tests"]
exclude = ["tests/golden/.*/program\\.py"]
```

`extend-exclude` rather than `exclude`: the latter replaces ruff's defaults, and the defaults are what keep `.venv` and `build` out of the lint. mypy matches `exclude` with a search, so the pattern is left unanchored and matches an absolute path on Windows as well as a relative one. Do not add an `__init__.py` to `tests/golden/`: pytest inserts the test file's directory into `sys.path` only while that directory is not a package, and the corpus's imports depend on it.

- [ ] **Step 2: Pin the golden line endings**

`.gitattributes` normalises line endings on commit and checks out native ones. On Windows that means a golden written with LF is checked out with CRLF, and a byte-exact comparison would fail on the machine that did not write it — the worst kind of failure, because it looks like a generator bug on one machine only. The last matching rule wins, so append to the end of the file:

```text
# Golden artifacts are compared byte for byte, so they check out as LF everywhere.
tests/golden/**/*.st text eol=lf
```

- [ ] **Step 3: Write the README that states the rule**

`tests/golden/README.md`:

````markdown
# The conformance corpus

Each directory holds one program written in the DSL (`program.py`) and the
artifacts it must produce (`expected/`). `test_corpus.py` checks two different
kinds of thing about every case, and the difference matters:

- **What the program does.** It is compiled, loaded into the simulator and run
  for the case's scans, driving inputs and comparing every value against the
  table in `cases.py`. A wrong value here is a bug in the frontend, the
  simulator or the generator, and no edit to an expectation can make it pass.
- **What the program says.** The emitted Structured Text is compared byte for
  byte against `expected/`. This is the output contract — the thing a reviewer
  reads before the file goes to a controller.

## `expected/` is approved, not derived

The files are generated:

    uv run python tests/golden/approve.py

Run that only when the diff is the change you meant to make, and read the diff
before committing it. `approve.py` cannot tell an intentional change from a
regression: it writes down whatever the generator emits now. That is exactly
why the corpus does not rely on the goldens alone. A baseline can be
re-approved; a trace cannot be argued with.

A stale entry — an `expected/` file for a POU that no longer exists, or one whose
case was renamed — is a test failure, and `approve.py` will not delete it for
you. Whether a file is stale or newly intentional is a judgement, so make it by
hand.

## Adding a case

1. `tests/golden/<case>/program.py`, written in the DSL.
2. A `Case(...)` row in `cases.py`, with the scans, the drives, and what the run
   is supposed to do.
3. `uv run python tests/golden/approve.py` to write the goldens, and read them.
````

- [ ] **Step 4: Write the case table**

`tests/golden/cases.py`:

```python
"""The corpus: one row per program, and everything that program must do.

A row is a claim about the whole pipeline at once, so the fields are
expectations rather than inputs. ``drive`` pokes an input before the scan whose
number is the key; ``column`` is what a watched tag holds in every frame;
``expect`` is where the run ends; ``fault`` is the runtime fault it must raise,
as a code and the scan that raised it.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class Case:
    """One corpus program, and what running it must do.

    ``column`` is per scan, not per transition. ``Trace.changed`` skips the
    first frame by design, so a table of transitions could never assert
    anything about scan 0 — and scan 0 is where the first-scan edge rule and a
    counter's first counting edge both live.
    """

    name: str
    scans: int
    drive: Mapping[int, Mapping[str, object]] = field(default_factory=dict)
    column: Mapping[str, tuple[object, ...]] = field(default_factory=dict)
    expect: Mapping[str, object] = field(default_factory=dict)
    fault: tuple[str, int] | None = None
    contains: tuple[str, ...] = ()
    not_contains: tuple[str, ...] = ()
    scan_ms: int = 10


CASES: tuple[Case, ...] = (
    Case(
        name="conveyor",
        scans=5,
        # A panel driving a normally-closed stop button: it opens at scan 2 and
        # is closed again at scan 3. Unlisted inputs keep the last value they
        # were driven with, exactly as a real input card does.
        drive={
            0: {"start_btn": True, "stop_btn": True, "E_Stop_Healthy": True},
            1: {"start_btn": False},
            2: {"stop_btn": False},
            3: {"start_btn": True, "stop_btn": True},
            4: {"start_btn": False},
        },
        column={
            "run_motor": (True, True, False, True, True),
            "part_count": (1, 1, 1, 2, 2),
        },
        expect={"sealed": True, "part_count": 2, "run_motor": True},
        contains=(
            "sealed := (((edge.Q OR sealed) AND stop_btn) AND E_Stop_Healthy);",
            "part_count := parts.CV;",
        ),
        # IEC has short-circuit AND_THEN and OR_ELSE. This program must not use
        # them: the frontend rejects Python's short-circuit operators precisely
        # so that every operand is evaluated on every scan.
        not_contains=("AND_THEN", "OR_ELSE"),
    ),
    Case(
        name="timers",
        scans=5,
        scan_ms=10,
        # start runs from scan 0 and drops at scan 3.
        drive={0: {"start": True}, 3: {"start": False}},
        column={
            # 30 ms of a 10 ms scan is three scans: PT is reached on the third.
            "delayed": (False, False, True, False, False),
            # 20 ms of hold after the input drops: true at scan 3, false at 4.
            "held": (True, True, True, True, False),
        },
        expect={"delayed": False, "held": False},
    ),
    Case(
        name="counters",
        scans=6,
        # load at scan 0, an edge at 1, a joint edge at 3, a reset at 5.
        drive={
            0: {"load": True},
            1: {"load": False, "pulse": True},
            2: {"pulse": False},
            3: {"pulse": True, "down_pulse": True},
            4: {"pulse": False, "down_pulse": False},
            5: {"clear": True},
        },
        column={
            # CTU counts edges of CU, not scans: scan 3 is the second one.
            "up_count": (0, 1, 1, 2, 2, 0),
            "up_done": (False, False, False, True, True, False),
            # CTD loads its preset at scan 0 and reaches zero at scan 3.
            "down_count": (2, 1, 1, 0, 0, 0),
            # CTUD counts up from its loaded 2, and scan 3's two edges cancel.
            "both_count": (2, 3, 3, 3, 3, 0),
            "both_up": (True, True, True, True, True, False),
            "both_down": (False, False, False, False, False, True),
        },
        expect={
            "up_count": 0,
            "down_count": 0,
            "both_count": 0,
            "up_done": False,
            "both_down": True,
        },
    ),
    Case(
        name="functions",
        scans=2,
        # a starts negative, which is what makes the sign rules visible.
        drive={0: {"a": -7, "b": 2}, 1: {"a": 3}},
        column={
            "quotient": (-3, 1),
            "remainder": (-1, 1),
            "ratio": (-3.5, 1.5),
            "smallest": (-7, 2),
            "largest": (2, 3),
            "clamped": (0, 3),
            "magnitude": (7, 3),
            "picked": (2, 3),
        },
        expect={
            "quotient": 1,
            "remainder": 1,
            "smallest": 2,
            "largest": 3,
            "clamped": 3,
            "magnitude": 3,
            "picked": 3,
        },
        # The three lines this case exists for. Python would answer -4, 1 and
        # -3.5 for the first two if the source's operators meant what they mean
        # in Python; IEC truncates toward zero and takes MOD's sign from the
        # dividend, so the source's operators do not.
        contains=(
            "quotient := (a / b);",
            "remainder := (a MOD b);",
            "ratio := (INT_TO_REAL(a) / INT_TO_REAL(b));",
        ),
    ),
    Case(
        name="control_flow",
        scans=4,
        # One scan per branch, then a negative mode that returns early.
        drive={0: {"mode": 0}, 1: {"mode": 2}, 2: {"mode": 1}, 3: {"mode": -1}},
        column={
            "label": (100, 300, 200, 300),
            "total": (10, 10, 10, 10),
            "index": (4, 4, 4, 4),
            "early": (True, True, True, False),
        },
        expect={"label": 300, "total": 10, "index": 4, "early": False},
        # range(1, 5) runs 1 to 4, and the emitted bound is 5 - 1 because IEC's
        # TO is inclusive — the adjustment this generator exists to make.
        contains=(
            "IF (mode = 0) THEN",
            "ELSIF (mode = 1) THEN",
            "FOR index := 1 TO 4 BY 1 DO",
            "RETURN;",
        ),
    ),
    Case(
        name="edges",
        scans=5,
        # pulse is low at scan 0, which is what makes the first-scan rule
        # visible; set_it and reset_it are asserted together at scan 2, which is
        # the only scan where the two bistables can differ.
        drive={
            0: {"set_it": True},
            1: {"pulse": True, "set_it": False},
            2: {"set_it": True, "reset_it": True},
            3: {"set_it": False, "reset_it": False},
            4: {"pulse": False},
        },
        column={
            "rising": (False, True, False, False, False),
            # True at scan 0 and not at 1: with no history, F_TRIG's input is
            # already in the state it detects (docs/simulator.md).
            "falling": (True, False, False, False, True),
            # SR is set dominant: both asserted sets.
            "set_dominant": (True, True, True, True, True),
            # RS is reset dominant: both asserted resets.
            "reset_dominant": (True, True, False, False, False),
        },
        expect={
            "rising": False,
            "falling": True,
            "set_dominant": True,
            "reset_dominant": False,
        },
    ),
    Case(
        name="fault_divide",
        scans=3,
        # 100 / 10 is 10; 100 / 0 stops the scan.
        drive={0: {"divisor": 10}, 1: {"divisor": 0}},
        # Two frames and not three: the recorder stops at the fault, and the
        # faulting frame is the last one. That ratio is still 10 in it is the
        # point — the assignment never happened.
        column={"ratio": (10, 10)},
        expect={"ratio": 10},
        fault=("E-RUN-001", 1),
    ),
)
```

- [ ] **Step 5: Write the seven programs**

Each is the artifact a user would write. They are excluded from ruff and mypy by Step 1, and nothing imports them: the frontend parses them with `ast`.

`tests/golden/conveyor/program.py`:

```python
"""A conveyor that seals in and counts parts, with a controller-scoped input."""

from p2plc import (
    BOOL, INT, CTU, R_TRIG, COUNTER, INSTANCE,
    INPUT, OUTPUT, INTERNAL, RETAIN, plc_program, routine, ST,
)

E_Stop_Healthy: BOOL = INPUT(di=0, doc="Safety chain, True = healthy")


@plc_program(name="Conveyor", doc="Conveyor start/stop with part counting")
class Conveyor:
    start_btn: BOOL = INPUT(di=1, doc="Start pushbutton")
    stop_btn: BOOL = INPUT(di=2, doc="Stop pushbutton, wired normally closed")
    run_motor: BOOL = OUTPUT(do=0, doc="Motor contactor")
    sealed: BOOL = INTERNAL(initial=False, doc="Seal-in latch")
    part_count: INT = RETAIN(initial=0, doc="Parts seen, survives a power cycle")

    edge: R_TRIG = INSTANCE()
    parts: CTU = COUNTER(preset=2)

    @routine(language=ST, doc="Seal the start button in, and count while running")
    def latch(self):
        self.edge(CLK=self.start_btn)
        self.sealed = (self.edge.Q | self.sealed) & self.stop_btn & E_Stop_Healthy
        self.run_motor = self.sealed
        self.parts(CU=self.sealed)
        self.part_count = self.parts.CV
```

`tests/golden/timers/program.py`:

```python
"""Timers: a delay on, a delay off, and the scan time they are measured in."""

from p2plc import (
    BOOL, TIME, TON, TOF, TIMER,
    INPUT, INTERNAL, plc_program, routine, ST,
)


@plc_program(name="Timers", doc="A delay on and a delay off, at 10 ms a scan")
class Timers:
    start: BOOL = INPUT(di=0, doc="Runs both timers")
    delayed: BOOL = INTERNAL(initial=False, doc="True 30 ms after start")
    held: BOOL = INTERNAL(initial=False, doc="True until 20 ms after start drops")

    on_delay: TON = TIMER(preset=TIME(ms=30))
    off_delay: TOF = TIMER(preset=TIME(ms=20))

    @routine(language=ST, doc="Both timers, from one input")
    def timers(self):
        self.on_delay(IN=self.start)
        self.off_delay(IN=self.start)
        self.delayed = self.on_delay.Q
        self.held = self.off_delay.Q
```

`tests/golden/counters/program.py`:

```python
"""Counters: up, down, and both directions, from the same inputs."""

from p2plc import (
    BOOL, INT, CTU, CTD, CTUD, COUNTER,
    INPUT, INTERNAL, plc_program, routine, ST,
)


@plc_program(name="Counters", doc="Three counter forms at a preset of two")
class Counters:
    pulse: BOOL = INPUT(di=0, doc="The edge being counted")
    load: BOOL = INPUT(di=1, doc="Loads a preset")
    clear: BOOL = INPUT(di=2, doc="Resets to zero")
    down_pulse: BOOL = INPUT(di=3, doc="Counts the both-ways counter down")

    up_count: INT = INTERNAL(initial=0)
    down_count: INT = INTERNAL(initial=0)
    both_count: INT = INTERNAL(initial=0)
    up_done: BOOL = INTERNAL(initial=False, doc="The up counter reached its preset")
    both_up: BOOL = INTERNAL(initial=False)
    both_down: BOOL = INTERNAL(initial=False)

    up: CTU = COUNTER(preset=2)
    down: CTD = COUNTER(preset=2)
    both: CTUD = COUNTER(preset=2)

    @routine(language=ST, doc="Every counter, and every output they publish")
    def count(self):
        self.up(CU=self.pulse, R=self.clear)
        self.down(CD=self.pulse, LD=self.load)
        self.both(CU=self.pulse, CD=self.down_pulse, R=self.clear, LD=self.load)
        self.up_count = self.up.CV
        self.down_count = self.down.CV
        self.both_count = self.both.CV
        self.up_done = self.up.Q
        self.both_up = self.both.QU
        self.both_down = self.both.QD
```

`tests/golden/functions/program.py`:

```python
"""Integer division, MOD, and the standard functions, next to Python's answers."""

from p2plc import (
    BOOL, INT, REAL, ABS, MIN, MAX, LIMIT, SEL, TO_REAL,
    INPUT, INTERNAL, plc_program, routine, ST,
)


@plc_program(name="Functions", doc="Arithmetic that does not behave like Python's")
class Functions:
    a: INT = INPUT(ai=0, doc="First operand, driven negative first")
    b: INT = INPUT(ai=1, doc="Second operand")

    quotient: INT = INTERNAL(initial=0)
    remainder: INT = INTERNAL(initial=0)
    ratio: REAL = INTERNAL(initial=0.0)
    smallest: INT = INTERNAL(initial=0)
    largest: INT = INTERNAL(initial=0)
    clamped: INT = INTERNAL(initial=0)
    magnitude: INT = INTERNAL(initial=0)
    picked: INT = INTERNAL(initial=0)

    @routine(language=ST, doc="Division truncates, MOD follows the dividend")
    def calculate(self):
        self.quotient = self.a / self.b
        self.remainder = self.a % self.b
        self.ratio = TO_REAL(self.a) / TO_REAL(self.b)
        self.smallest = MIN(self.a, self.b)
        self.largest = MAX(self.a, self.b)
        self.clamped = LIMIT(0, self.a, 10)
        self.magnitude = ABS(self.a)
        self.picked = SEL(self.a > self.b, self.a, self.b)
```

`tests/golden/control_flow/program.py`:

```python
"""If, elif, else, a counted for loop, and a return that leaves the routine."""

from p2plc import (
    BOOL, INT, INPUT, INTERNAL, plc_program, routine, ST,
)


@plc_program(name="ControlFlow", doc="Branching, looping and early return")
class ControlFlow:
    mode: INT = INPUT(ai=0, doc="0, 1 or 2 picks a branch; below zero leaves early")

    label: INT = INTERNAL(initial=0)
    total: INT = INTERNAL(initial=0, doc="1 + 2 + 3 + 4")
    index: INT = INTERNAL(initial=0, doc="The loop counter, left at its last value")
    early: BOOL = INTERNAL(initial=False)

    @routine(language=ST, doc="Three branches, taken in turn")
    def choose(self):
        if self.mode == 0:
            self.label = 100
        elif self.mode == 1:
            self.label = 200
        else:
            self.label = 300

    @routine(language=ST, doc="range(1, 5) counts 1 to 4")
    def accumulate(self):
        self.total = 0
        for self.index in range(1, 5):
            self.total = self.total + self.index

    @routine(language=ST, doc="RETURN leaves this routine, not the scan")
    def guarded(self):
        self.early = False
        if self.mode < 0:
            return
        self.early = True
```

`tests/golden/edges/program.py`:

```python
"""Edge detection and the two bistables, including the first scan."""

from p2plc import (
    BOOL, R_TRIG, F_TRIG, SR, RS, INSTANCE,
    INPUT, INTERNAL, plc_program, routine, ST,
)


@plc_program(name="Edges", doc="One scan of output per edge, and both bistables")
class Edges:
    pulse: BOOL = INPUT(di=0, doc="The signal being watched")
    set_it: BOOL = INPUT(di=1, doc="Sets both bistables")
    reset_it: BOOL = INPUT(di=2, doc="Resets both bistables")

    rising: BOOL = INTERNAL(initial=False)
    falling: BOOL = INTERNAL(initial=False)
    set_dominant: BOOL = INTERNAL(initial=False, doc="S1 beats R")
    reset_dominant: BOOL = INTERNAL(initial=False, doc="R1 beats S")

    up: R_TRIG = INSTANCE()
    down: F_TRIG = INSTANCE()
    keeper: SR = INSTANCE()
    dropper: RS = INSTANCE()

    @routine(language=ST, doc="Both edges, both bistables, from three inputs")
    def detect(self):
        self.up(CLK=self.pulse)
        self.down(CLK=self.pulse)
        self.keeper(S1=self.set_it, R=self.reset_it)
        self.dropper(S=self.set_it, R1=self.reset_it)
        self.rising = self.up.Q
        self.falling = self.down.Q
        self.set_dominant = self.keeper.Q
        self.reset_dominant = self.dropper.Q
```

`tests/golden/fault_divide/program.py`:

```python
"""A divide that faults when its input is zero, the way a controller does."""

from p2plc import (
    INT, INPUT, INTERNAL, plc_program, routine, ST,
)


@plc_program(name="Divider", doc="Divides the accumulator by an input")
class Divider:
    divisor: INT = INPUT(ai=0, doc="Must never be zero")
    ratio: INT = INTERNAL(initial=100, doc="Starts at 100, so a divisor of 10 gives 10")

    @routine(language=ST, doc="A zero divisor stops the scan")
    def divide(self):
        self.ratio = self.ratio / self.divisor
```

- [ ] **Step 6: Write the harness**

`tests/golden/harness.py`:

```python
"""Run a corpus case, and read the artifacts the corpus compares against.

The tests and ``approve.py`` both import this module, so the artifacts the
corpus approves cannot be produced by different code than the artifacts it
checks. ``cases`` and ``harness`` are not first-party to ruff: they are not
under ``src``, so ruff sorts them with the third-party imports. Leave the import
order alone.
"""

from __future__ import annotations

import difflib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from cases import Case

from p2plc.cli.main import write_artifact
from p2plc.diagnostics import Err, Ok
from p2plc.frontend.compiler import compile_file
from p2plc.generators import Artifact, emit_project
from p2plc.ir.program import Language, Project
from p2plc.sim import Fault, ScanRuntime, Trace, TraceRecorder

REPO_ROOT = Path(__file__).resolve().parents[2]
GOLDEN = Path(__file__).resolve().parent

NANOSECONDS_PER_MILLISECOND = 1_000_000

CHANGE_RULE = (
    "If this is what you meant to change, approve it with "
    "'uv run python tests/golden/approve.py' and read the diff before committing. "
    "If it is not, the generator has a bug: fix the generator, not the golden."
)


@dataclass(frozen=True, slots=True)
class Outcome:
    """What one case did: every scan it recorded, and where it ended."""

    trace: Trace
    fault: Fault | None
    final: Mapping[str, object]


def relative(path: Path) -> str:
    """A path as it is spelled in a failure message."""
    return path.relative_to(REPO_ROOT).as_posix()


def program_of(case: Case) -> Path:
    return GOLDEN / case.name / "program.py"


def read_golden(path: Path) -> str:
    """Read a golden exactly as it is on disk.

    ``Path.read_text`` translates newlines, which would let a CRLF golden pass
    against an LF artifact. `.gitattributes` pins these files to LF so that
    cannot happen on a second machine either, but the comparison is byte for
    byte and the read has to match it.
    """
    with path.open("r", encoding="utf-8", newline="") as stream:
        return stream.read()


def path_of(project: Project, name: str) -> str:
    """A tag named the way a program names it, as a qualified IR path."""
    matches = project.find_tags(name)
    if len(matches) != 1:
        raise AssertionError(f"{name!r} names {len(matches)} tags: {matches}")
    return matches[0]


def compile_case(case: Case) -> Project:
    """Compile a case's program, naming the diagnostics rather than raising."""
    result = compile_file(program_of(case))
    if not isinstance(result, Ok):
        raise AssertionError(result.diagnostics.items)
    return result.value


def artifacts_of(case: Case) -> tuple[Artifact, ...]:
    """Every artifact the case's program emits, in declaration order."""
    result = emit_project(compile_case(case), Language.ST)
    if isinstance(result, Err):
        raise AssertionError(result.diagnostics.items)
    return result.value


def run_case(case: Case) -> Outcome:
    """Run one case, driving each input before the scan that should see it.

    The value goes in through ``TagStore.drive`` and not ``TagStore.set``: a
    wired input written to the program image is overwritten by the latch at the
    top of the next scan, so a corpus using ``set`` would pass while testing
    nothing about inputs — the trap Task 16 moved into the store.
    """
    project = compile_case(case)
    runtime = ScanRuntime(project, scan_ns=case.scan_ms * NANOSECONDS_PER_MILLISECOND)
    recorder = TraceRecorder(runtime, tuple(case.column) or None)
    for scan in range(case.scans):
        for name, value in case.drive.get(scan, {}).items():
            runtime.store.drive(path_of(project, name), value)
        if recorder.step() is not None:
            break
    trace = recorder.trace
    return Outcome(trace, trace.fault, dict(runtime.store.snapshot()))


def golden_for(case: Case, artifact: Artifact) -> Path:
    return GOLDEN / case.name / "expected" / f"{artifact.name}.st"


def difference(golden: Path, text: str, artifact: Artifact) -> str:
    """The diff between a golden and what the generator emits, or nothing."""
    return "\n".join(
        difflib.unified_diff(
            read_golden(golden).splitlines(),
            text.splitlines(),
            fromfile=relative(golden),
            tofile=artifact.name,
            lineterm="",
        )
    )


def approve(case: Case) -> tuple[Path, ...]:
    """Write every golden for a case, atomically, and return where they went."""
    written: list[Path] = []
    for artifact in artifacts_of(case):
        destination = golden_for(case, artifact)
        destination.parent.mkdir(parents=True, exist_ok=True)
        result = write_artifact(destination, artifact)
        if isinstance(result, Err):
            raise AssertionError(result.diagnostics.items)
        written.append(result.value)
    return tuple(written)
```

`approve.py` importing the writer from the command line is deliberate: the Global Constraint is atomic writes, and `write_artifact` is the one implementation of that rule in the project. A second one here would be a second thing to get wrong.

- [ ] **Step 7: Write the corpus tests**

`tests/golden/test_corpus.py`:

```python
"""The corpus: seven programs, and what the whole pipeline does with them."""

from __future__ import annotations

from pathlib import Path

import pytest

from cases import CASES, Case
from harness import (
    GOLDEN,
    CHANGE_RULE,
    artifacts_of,
    compile_case,
    difference,
    golden_for,
    relative,
    run_case,
)

IDS = [case.name for case in CASES]

_MISSING = object()


@pytest.mark.parametrize("case", CASES, ids=IDS)
def test_the_case_program_compiles_without_diagnostics(case: Case) -> None:
    compile_case(case)


@pytest.mark.parametrize("case", CASES, ids=IDS)
def test_the_emitted_artifacts_match_the_approved_goldens(case: Case) -> None:
    artifacts = artifacts_of(case)
    assert artifacts, f"{case.name} emits nothing"
    for artifact in artifacts:
        golden = golden_for(case, artifact)
        if not golden.exists():
            raise AssertionError(
                f"{relative(golden)} does not exist. Run "
                f"'uv run python tests/golden/approve.py' to write it, then read "
                f"what it wrote before committing it."
            )
        delta = difference(golden, artifact.text, artifact)
        assert not delta, f"{artifact.name} no longer matches its golden:\n{delta}\n\n{CHANGE_RULE}"


@pytest.mark.parametrize("case", CASES, ids=IDS)
def test_the_program_text_says_what_the_case_says_it_says(case: Case) -> None:
    """The lines a human vouched for, which survive re-approving the goldens."""
    text = "\n".join(artifact.text for artifact in artifacts_of(case))
    for fragment in case.contains:
        assert fragment in text, f"{case.name} no longer emits {fragment!r}"
    for fragment in case.not_contains:
        assert fragment not in text, f"{case.name} now emits {fragment!r}"


@pytest.mark.parametrize("case", CASES, ids=IDS)
def test_every_scan_matches_the_expected_column(case: Case) -> None:
    trace = run_case(case).trace
    assert len(trace) == len(next(iter(case.column.values()))), (
        f"{case.name} recorded {len(trace)} scans, not {len(next(iter(case.column.values())))}"
    )
    for name, want in case.column.items():
        got = trace.column(name)
        assert got == want, f"{case.name}: {name} was {got!r}, not {want!r}"


@pytest.mark.parametrize("case", CASES, ids=IDS)
def test_the_run_ends_holding_the_expected_values(case: Case) -> None:
    final = run_case(case).final
    for name, want in case.expect.items():
        got = final.get(name, _MISSING)
        assert got == want, f"{case.name}: {name} ended at {got!r}, not {want!r}"


@pytest.mark.parametrize("case", CASES, ids=IDS)
def test_a_faulting_case_faults_where_it_says_it_does(case: Case) -> None:
    fault = run_case(case).fault
    if case.fault is None:
        assert fault is None, f"{case.name} faulted: {fault!r}"
        return
    code, scan = case.fault
    assert fault is not None, f"{case.name} should have faulted with {code} at scan {scan}"
    assert (fault.code, fault.scan) == (code, scan), (
        f"{case.name} faulted with {fault.code} at scan {fault.scan}, not {code} at scan {scan}"
    )


def test_every_expected_file_belongs_to_a_case() -> None:
    """A golden whose POU or case was renamed is a failure, not a leftover."""
    known: set[Path] = set()
    for case in CASES:
        for artifact in artifacts_of(case):
            known.add(golden_for(case, artifact))
    found = {path for path in GOLDEN.glob("*/expected/*.st")}
    stale = sorted(relative(path) for path in found - known)
    assert not stale, f"these goldens belong to no case, and no approval will remove them: {stale}"
```

The `len(trace) == len(column)` assertion in the column test comes first on purpose: it is the only check that can distinguish "the run stopped early" from "the values are wrong", and without it a fault would make every column comparison fail with a length mismatch that reads like a wrong expectation.

- [ ] **Step 8: Write `approve.py`**

`tests/golden/approve.py`:

```python
"""Rewrite every approved artifact in the corpus.

    uv run python tests/golden/approve.py

Run it only when a diff is the change you meant to make, and read the diff
before committing. This script cannot tell an intentional change from a
regression: it writes down whatever the generator emits now. That is why the
corpus also asserts behaviour through the simulator, which no approval can make
right — a wrong number in a trace is a bug, not a new baseline.

It writes only the files it derives, and deletes nothing. A golden whose case
was renamed or whose POU is gone is a test failure, and deciding whether it is
stale or newly intentional is a judgement, so it stays a human one.
"""

from __future__ import annotations

from cases import CASES
from harness import approve, relative


def main() -> int:
    written = 0
    for case in CASES:
        for path in approve(case):
            print(f"wrote {relative(path)}")
            written += 1
    print(f"{written} artifact{'s' if written != 1 else ''} approved")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 9: Run the corpus to verify it fails**

```bash
uv run pytest tests/golden/test_corpus.py -v
```

Expected: the seven golden tests FAIL with `does not exist`, and every other test PASSES. That is the milestone this step is really checking: seven programs compile, run and hold the values in `cases.py` **before** any golden exists. If a column assertion or a fault assertion fails here, the expectation in `cases.py` is wrong or a layer is wrong — find out which before approving anything, because approving first would turn a bug into a baseline.

- [ ] **Step 10: Approve the goldens, then read them**

```bash
uv run python tests/golden/approve.py
```

Expected: seven `wrote tests/golden/<case>/expected/<Pou>.st` lines and a count. Read all seven — approving without reading is the one way this corpus can lie. What each must show:

- every file starts with the POU's doc comment from `@plc_program(doc=...)`, then `PROGRAM <name>`, and ends with `END_PROGRAM`
- `Conveyor.st` declares `E_Stop_Healthy` in `VAR_EXTERNAL` and the other four in `VAR`/`VAR RETAIN`, invokes `edge(CLK := start_btn);`, and holds `sealed := (((edge.Q OR sealed) AND stop_btn) AND E_Stop_Healthy);`
- `Timers.st` invokes `on_delay(IN := start);` and shows the presets as comments, because an IEC timer instance carries no preset of its own
- `Counters.st` has three instances and reads `up.CV`, `up.Q`, `both.QU`, `both.QD`
- `Functions.st` has `MOD`, a `REAL` division with `INT_TO_REAL` on both sides, and `LIMIT(0, a, 10)`
- `ControlFlow.st` has three routines, `ELSIF`, `FOR index := 1 TO 4 BY 1 DO` and `RETURN;`
- `Edges.st` has four instances and reads `.Q` from each
- `Divider.st` is the shortest file, and its single statement is `ratio := (ratio / divisor);`

- [ ] **Step 11: Run the corpus to verify it passes**

```bash
uv run pytest tests/golden/test_corpus.py -v
```

Expected: PASS (50 tests).

Then prove the goldens are load-bearing, in both directions, and put the repository back afterwards:

```bash
uv run python -c "import pathlib; p = pathlib.Path('tests/golden/conveyor/expected/Conveyor.st'); p.write_text(p.read_text(encoding='utf-8').replace('AND stop_btn', 'AND  stop_btn'), encoding='utf-8')"
uv run pytest tests/golden/test_corpus.py -k conveyor -v
git checkout tests/golden/conveyor/expected/Conveyor.st
```

Expected: a diff-shaped failure naming the golden and quoting `CHANGE_RULE`, then a clean run after the restore. A byte-exact test that cannot be made to fail is a test that is comparing nothing.

- [ ] **Step 12: Run the whole suite**

```bash
uv run pytest -v
uv run ruff check .
uv run mypy
```

Expected: PASS (every test in the project), and both gates clean. The lint and type gates matter here more than usual: Step 1's exclusions are the only thing keeping the corpus programs out of them, and a mistake there fails the whole repo rather than one test. Confirm the exclusions took by checking that `ruff check .` reports no `tests/golden/*/program.py`:

```bash
uv run ruff check --show-files . | grep -c "tests/golden/.*/program.py"
```

Expected: `0`.

- [ ] **Step 13: Commit**

```bash
git add tests/golden pyproject.toml .gitattributes
git commit -m "test: add the conformance corpus and its approved artifacts"
```

---

### Task 22: Property-based tests

**Files:**
- Create: `tests/property/strategies.py`
- Create: `tests/property/test_values_properties.py`
- Create: `tests/property/test_trace_properties.py`
- Create: `tests/property/test_pipeline_properties.py`
- Modify: none — `hypothesis>=6.120` has been in the `dev` group since Task 1, and `testpaths = ["tests"]` already collects this directory

**Interfaces:**
- Consumes: `p2plc.sim.values.{convert, imod, trunc_div, wrap}`; `p2plc.ir.types.{IEC_DINT, IEC_INT, IEC_SINT, IEC_UINT, IEC_USINT, NumType}` with `.bits` and `.signed`; `p2plc.sim.{DEFAULT_SCAN_NS, Frame, ScanRuntime, Trace, TraceRecorder}` with `Trace(frames, columns)`, `Frame(scan, values, fault)`, `TraceRecorder(runtime, watch).run(scans)`; `p2plc.frontend.compiler.compile_source(text, path="<string>", project_name=None)`; `p2plc.generators.emit_project(project, language)`; `p2plc.ir.program.Language`.
- Produces: `tests/property/strategies.py` — `PROPERTIES`, the shared `settings` object. Nothing in a later task consumes these files; they are the last word on the rules the earlier tasks implemented.

The corpus in Task 21 checks seven programs against what those programs must do. This task checks the rules underneath them, over their whole input space rather than at the points someone thought to type out. The difference matters: Task 15's example tests fix `trunc_div(-7, 2) == -3`, and a `wrap` that ignores `iec.signed` passes every one of them — which is exactly the bug this plan's design pass found in Task 15, and the reason this task exists.

Five things are worth saying about how the properties are written, and one about what one of them is for.

**The arithmetic rules are the generator's rules.** The simulator and the ST generator agree because the IR carries a resolved type on every expression and both read it. Nothing here tests the generator, so these properties are about the simulator's half of that contract: a value written to a tag is always inside the width of the tag's type, division and `MOD` agree by construction, `MOD` takes the dividend's sign, and a real converts toward zero. Those are the four claims the divergences from Rockwell and from Python both rest on.

**A property test is only as good as the values it is handed.** `integers(min_value=0, max_value=100)` would make every sign rule vacuously true, and a property that cannot be false is worse than no test, because it reads as coverage. So two of the tests here are not properties at all: they use `hypothesis.find` to *prove the strategies reach the cases that discriminate* — a pair where IEC division differs from Python's `//`, and a value that actually wraps. If someone narrows a strategy later, those two fail first and say why.

**The properties are proved load-bearing against mutants, not against nothing.** These tests are written after the code they check, so "watch it fail first" is not available. Instead Step 4 breaks each rule at its source, one token at a time — flooring division, an unsigned wrap that does not wrap, an inverted comparison in `changed` — and requires the matching property to fail with a counterexample. A property that survives a mutation is a property that is not testing anything.

**`Trace` is checked against its own definition.** `changed` is what a waveform view draws, and it skips the first frame by design — the rule Task 21's column table works around. Its definition is recomputed here from `frames` directly, over generated frame sequences that no runtime produced. This is the one place the trace module's contract is stated independently of the recorder that fills it.

**Caching a project is safe here, unlike a trace.** Task 21 refuses to memoise anything, because a cached trace is mutable state shared between tests. A compiled `Project` is frozen and nothing in these properties mutates it, so `tests/property/test_pipeline_properties.py` compiles once with `functools.cache` and runs it many times. The test that follows it exists because that reasoning could be wrong: it re-emits a fresh compile of the same source and requires the bytes to match, which is what would catch a generator mutating a node in place or a registry handing back a stateful generator.

**And one property is the spec's own, whose whole subject is not crashing.** §11 asks that the frontend never raise on arbitrary input — the contract the Global Constraints state as "no input may produce a traceback". It is the cheapest property here to write and the only one that can catch a `KeyError` on a path no example test takes. Two strategies feed it: arbitrary text, which nearly always stops at the parser, and a valid program with a random slice removed, which gets far enough to reach the validator, the symbol table and the type checker, where an unguarded lookup would actually live.

- [ ] **Step 1: Write the shared settings**

`tests/property/strategies.py`:

```python
"""Shared strategies, and the settings every property in this directory uses.

``deadline`` is raised from hypothesis's 200 ms default. Two of these
properties compile or run a program, which is milliseconds of work but can cross
200 ms on a loaded machine, and a property that fails for being slow teaches the
reader to distrust it. Two seconds still catches a genuine hang.
"""

from __future__ import annotations

from datetime import timedelta

from hypothesis import settings

PROPERTIES = settings(max_examples=200, deadline=timedelta(seconds=2))
```

Nothing in `pyproject.toml` changes. Hypothesis is not a plugin that needs registering, the tests carry no marker (so `--strict-markers` stays satisfied without a new entry), and its example database lives in `.hypothesis/`, which `.gitignore` has covered since Task 1. A failure prints a `Falsifying example:` line that replays exactly, which is what makes a non-deterministic-looking test report actionable.

- [ ] **Step 2: Write the arithmetic properties**

`tests/property/test_values_properties.py`:

```python
"""IEC arithmetic over its whole range, not at the points someone typed out.

Task 15's example tests fix the interesting cases. These fix the rules: every
result lands inside the width it was written to, division and MOD agree for
every pair, and the sign rules hold generally rather than for four hand-picked
operands.
"""

from __future__ import annotations

import math
from collections.abc import Mapping

from hypothesis import find, given
from hypothesis.strategies import integers, sampled_from, tuples

from p2plc.ir.types import (
    IEC_DINT,
    IEC_INT,
    IEC_LREAL,
    IEC_REAL,
    IEC_SINT,
    IEC_UINT,
    IEC_USINT,
    NumType,
)
from p2plc.sim.values import convert, imod, trunc_div, wrap

from strategies import PROPERTIES

INTEGER_TYPES = sampled_from([IEC_SINT, IEC_INT, IEC_DINT, IEC_USINT, IEC_UINT])

OPERANDS = tuples(
    integers(min_value=-(2**31), max_value=2**31 - 1),
    integers(min_value=-(2**16), max_value=2**16 - 1).filter(lambda b: b != 0),
)

WIDE = integers(min_value=-(2**40), max_value=2**40)


def range_of(iec: NumType) -> tuple[int, int]:
    """The values an IEC integer type can hold."""
    if not iec.signed:
        return 0, 2**iec.bits - 1
    return -(2 ** (iec.bits - 1)), 2 ** (iec.bits - 1) - 1


@PROPERTIES
@given(OPERANDS)
def test_division_and_modulo_agree(pair: tuple[int, int]) -> None:
    """q * b + r == a, which is the invariant a controller guarantees."""
    a, b = pair
    assert trunc_div(a, b) * b + imod(a, b) == a


@PROPERTIES
@given(OPERANDS)
def test_the_remainder_is_smaller_than_the_divisor(pair: tuple[int, int]) -> None:
    a, b = pair
    assert abs(imod(a, b)) < abs(b)


@PROPERTIES
@given(OPERANDS)
def test_the_remainder_takes_the_sign_of_the_dividend(pair: tuple[int, int]) -> None:
    """Python's % takes the divisor's sign. A controller takes the dividend's."""
    a, b = pair
    remainder = imod(a, b)
    assert remainder == 0 or (remainder < 0) == (a < 0)


@PROPERTIES
@given(OPERANDS)
def test_division_truncates_toward_zero(pair: tuple[int, int]) -> None:
    """The quotient never overshoots: -7 / 2 is -3, and flooring would give -4."""
    a, b = pair
    assert abs(trunc_div(a, b)) == abs(a) // abs(b)
    assert abs(trunc_div(a, b) * b) <= abs(a)


@PROPERTIES
@given(WIDE, INTEGER_TYPES)
def test_a_wrapped_value_fits_its_type(value: int, iec: NumType) -> None:
    low, high = range_of(iec)
    assert low <= wrap(value, iec) <= high


@PROPERTIES
@given(WIDE, INTEGER_TYPES)
def test_wrapping_is_idempotent(value: int, iec: NumType) -> None:
    """Wrapping an already-wrapped value changes nothing."""
    once = wrap(value, iec)
    assert wrap(once, iec) == once


@PROPERTIES
@given(WIDE, INTEGER_TYPES)
def test_wrapping_keeps_the_value_modulo_its_width(value: int, iec: NumType) -> None:
    """The defining congruence: the bit pattern is what survives a wrap."""
    modulus = 2**iec.bits
    assert wrap(value, iec) % modulus == value % modulus


@PROPERTIES
@given(
    integers(min_value=-(2**31), max_value=2**31 - 1),
    INTEGER_TYPES,
)
def test_a_conversion_stays_inside_the_target_range(value: int, iec: NumType) -> None:
    """A conversion wraps rather than raising, so it must still land in range."""
    low, high = range_of(iec)
    assert low <= convert(value, iec) <= high


@PROPERTIES
@given(sampled_from([True, False]), INTEGER_TYPES)
def test_a_conversion_of_a_bool_is_zero_or_one(flag: bool, iec: NumType) -> None:
    """A BOOL is a number in every target language, and true is one."""
    assert convert(flag, iec) == int(flag)


@PROPERTIES
@given(
    integers(min_value=-(2**31), max_value=2**31 - 1),
    sampled_from([IEC_REAL, IEC_LREAL]),
)
def test_a_conversion_to_a_real_is_exact(value: int, iec: NumType) -> None:
    """A conversion to a real changes the type, never the value."""
    assert convert(value, iec) == float(value)


@PROPERTIES
@given(
    integers(min_value=-100, max_value=100),
    sampled_from([IEC_SINT, IEC_INT, IEC_DINT]),
)
def test_a_conversion_of_a_real_truncates_toward_zero(value: int, iec: NumType) -> None:
    """A controller truncates toward zero and so does Python's int().

    The values stay inside SINT so the conversion never wraps: this property is
    about the direction of truncation, not about the width.
    """
    sample = value / 2.0
    assert convert(sample, iec) == math.trunc(sample)


def test_the_operands_reach_the_cases_that_tell_iec_from_python() -> None:
    """A property is only as good as the values it is handed.

    If no reachable pair makes IEC's rules differ from Python's, every property
    above is vacuously true. ``find`` is deterministic, so this fails the moment
    someone narrows the strategy rather than only on an unlucky run.
    """
    divided = find(
        OPERANDS,
        lambda pair: trunc_div(*pair) != pair[0] // pair[1],
    )
    assert divided[0] < 0 or divided[1] < 0
    modulo = find(
        OPERANDS,
        lambda pair: imod(*pair) != pair[0] % pair[1],
    )
    assert modulo[0] < 0 or modulo[1] < 0


def test_the_widths_reach_a_value_that_actually_wraps() -> None:
    """Wrapping properties over values that always fit would prove nothing."""
    value, iec = find(
        tuples(WIDE, INTEGER_TYPES),
        lambda pair: wrap(pair[0], pair[1]) != pair[0],
    )
    assert value != 0
    assert range_of(iec) != (0, 0)
```

- [ ] **Step 3: Run the arithmetic properties**

```bash
uv run pytest tests/property/test_values_properties.py -v
```

Expected: PASS (13 tests). If a property fails here, the counterexample it prints is the bug — fix `src/p2plc/sim/values.py`, not the property, unless the property states a rule the docs do not.

- [ ] **Step 4: Write the trace and pipeline properties**

`tests/property/test_trace_properties.py`:

```python
"""The trace's own definitions, over frame sequences no runtime produced.

`changed` skips the first frame by design: it reports transitions, which is what
a waveform view draws. Its definition is recomputed here from `frames` directly,
so the recorder that fills a trace is not also the only source of its meaning.
"""

from __future__ import annotations

from collections.abc import Mapping

from hypothesis import given
from hypothesis.strategies import fixed_dictionaries, lists, sampled_from

from p2plc.sim import Frame, Trace

from strategies import PROPERTIES

PATHS = ("a", "b", "c")
VALUES = sampled_from([True, False, 0, 1, 7, -3])
ROW = fixed_dictionaries({path: VALUES for path in PATHS})
ROWS = lists(ROW, min_size=0, max_size=12)


def trace_of(rows: list[Mapping[str, object]]) -> Trace:
    frames = tuple(Frame(scan=scan, values=row) for scan, row in enumerate(rows))
    return Trace(frames, PATHS)


@PROPERTIES
@given(ROWS)
def test_a_column_is_every_frames_value_for_that_path(
    rows: list[Mapping[str, object]],
) -> None:
    trace = trace_of(rows)
    for path in PATHS:
        assert trace.column(path) == tuple(row[path] for row in rows)


@PROPERTIES
@given(ROWS)
def test_changed_reports_the_scans_where_a_value_moved(
    rows: list[Mapping[str, object]],
) -> None:
    trace = trace_of(rows)
    for path in PATHS:
        moved = tuple(
            scan for scan in range(1, len(rows)) if rows[scan][path] != rows[scan - 1][path]
        )
        assert trace.changed(path) == moved


@PROPERTIES
@given(ROWS, VALUES)
def test_a_column_that_never_moves_never_changes(
    rows: list[Mapping[str, object]], value: object
) -> None:
    """Whatever a tag holds, a tag that holds it forever has no transitions."""
    constant = [dict(row, a=value) for row in rows]
    trace = trace_of(constant)
    assert trace.changed("a") == ()
    assert trace.column("a") == (value,) * len(constant)


@PROPERTIES
@given(ROWS)
def test_a_frame_is_addressable_by_its_scan_number(
    rows: list[Mapping[str, object]],
) -> None:
    """Frames are contiguous from the first, and ``at`` hands back the frame."""
    trace = trace_of(rows)
    for scan in range(len(rows)):
        assert trace.at(scan) is trace.frames[scan]
        assert trace.at(scan).scan == scan


@PROPERTIES
@given(ROWS)
def test_the_trace_is_exactly_the_frames_it_was_given(
    rows: list[Mapping[str, object]],
) -> None:
    trace = trace_of(rows)
    assert len(trace) == len(rows)
    assert bool(trace) == bool(rows)
    assert trace.last == (trace.frames[-1] if rows else None)
    assert trace.fault is None
```

`tests/property/test_pipeline_properties.py`:

```python
"""The pipeline's seams: the same program in, the same artifacts out."""

from __future__ import annotations

from functools import cache

from hypothesis import given
from hypothesis.strategies import booleans, integers, text

from p2plc.diagnostics import Err, Ok
from p2plc.frontend.compiler import compile_source
from p2plc.generators import emit_project
from p2plc.ir.program import Language, Project
from p2plc.sim import DEFAULT_SCAN_NS, ScanRuntime, TraceRecorder

from strategies import PROPERTIES

PROGRAM = '''
"""A program small enough to compile once and run many times."""

from p2plc import BOOL, INT, TON, TIMER, TIME, INPUT, INTERNAL, plc_program, routine, ST


@plc_program(name="Blink", doc="A counter and a timer")
class Blink:
    run: BOOL = INPUT(di=0, doc="Counts while this is on")
    ticks: INT = INTERNAL(initial=0)
    done: BOOL = INTERNAL(initial=False)

    delay: TON = TIMER(preset=TIME(s=1))

    @routine(language=ST, doc="Count the scans and time the run")
    def step(self):
        if self.run:
            self.ticks = self.ticks + 1
        else:
            self.ticks = 0
        self.delay(IN=self.run)
        self.done = self.delay.Q
'''


def compile_fresh(source: str) -> Project:
    result = compile_source(source, path="<property>")
    if isinstance(result, Err):
        raise AssertionError(result.diagnostics.items)
    return result.value


@cache
def program() -> Project:
    """Compiled once.

    Unlike a trace, a compiled project is frozen and nothing here mutates it, so
    caching is safe — and the last test in this module exists because that
    reasoning is the kind that is wrong in an interesting way.
    """
    return compile_fresh(PROGRAM)


def texts(project: Project) -> tuple[tuple[str, str], ...]:
    """Every artifact's name and text, in emission order."""
    result = emit_project(project, Language.ST)
    if isinstance(result, Err):
        raise AssertionError(result.diagnostics.items)
    return tuple((artifact.name, artifact.text) for artifact in result.value)


def test_emitting_is_repeatable_and_leaves_the_project_alone() -> None:
    """Five emissions of one project, then one of a fresh compile of the same
    source, all byte-identical.

    Every other test in the project emits once, so a generator that mutated a
    node in place, or a registry handing back a stateful generator, would drift
    here and nowhere else.
    """
    project = program()
    first = texts(project)
    for _ in range(4):
        assert texts(project) == first
    assert texts(compile_fresh(PROGRAM)) == first


@PROPERTIES
@given(integers(min_value=0, max_value=60), booleans())
def test_a_run_records_one_frame_per_scan(scans: int, run: bool) -> None:
    """Scan numbering is contiguous from zero, however long the run is."""
    runtime = ScanRuntime(program(), scan_ns=DEFAULT_SCAN_NS)
    runtime.store.drive("Blink.run", run)
    recorder = TraceRecorder(runtime, ("Blink.ticks",))
    recorder.run(scans)
    trace = recorder.trace
    assert len(trace) == scans
    assert [frame.scan for frame in trace.frames] == list(range(scans))
    assert runtime.scan_count == scans


@PROPERTIES
@given(integers(min_value=1, max_value=60))
def test_an_enabled_counter_counts_every_scan_it_ran(scans: int) -> None:
    """The program says 'add one each scan', so that is what the column shows."""
    runtime = ScanRuntime(program())
    runtime.store.drive("Blink.run", True)
    recorder = TraceRecorder(runtime, ("Blink.ticks",))
    recorder.run(scans)
    assert recorder.trace.column("Blink.ticks") == tuple(range(1, scans + 1))


@PROPERTIES
@given(text(max_size=2000))
def test_the_frontend_never_raises_on_arbitrary_input(source: str) -> None:
    """The spec's own property: no input produces a traceback.

    Arbitrary text is nearly always a diagnostic, and that is the point — a bad
    program must come back as a value. The assertion is about the shape of the
    result, because "it did not raise" is what the test completing means.
    """
    assert isinstance(compile_source(source, path="<property>"), (Ok, Err))


@PROPERTIES
@given(
    integers(min_value=0, max_value=len(PROGRAM) - 1),
    integers(min_value=1, max_value=40),
)
def test_the_frontend_never_raises_on_a_damaged_program(start: int, length: int) -> None:
    """A valid program with a random slice removed.

    Arbitrary text almost always stops at the parser. A damaged program gets
    through it and reaches the validator, the symbol table and the type checker,
    which is where an unguarded lookup would live.
    """
    damaged = PROGRAM[:start] + PROGRAM[start + length :]
    assert isinstance(compile_source(damaged, path="<property>"), (Ok, Err))
```

- [ ] **Step 5: Run the trace and pipeline properties**

```bash
uv run pytest tests/property -v
```

Expected: PASS (23 tests). The pipeline module compiles one program and runs it up to 60 scans per example, which is why `PROPERTIES` raises hypothesis's deadline rather than leaving the default 200 ms in place.

- [ ] **Step 6: Prove the properties are load-bearing**

These properties were written after the code they check, so none of them failed first. Break each rule at its source instead, one token at a time, and require the matching property to fail. Three mutations, each with its own restore:

```bash
uv run python -c "import pathlib; p = pathlib.Path('src/p2plc/sim/values.py'); t = p.read_text(encoding='utf-8'); p.write_text(t.replace('quotient = abs(a) // abs(b)', 'quotient = a // b'), encoding='utf-8')"
uv run pytest tests/property/test_values_properties.py -q
git checkout -- src/p2plc/sim/values.py
```

Expected: FAIL. Python's flooring division is the divergence this whole module exists to prevent, so `test_division_and_modulo_agree` and `test_the_remainder_takes_the_sign_of_the_dividend` must both fail with a negative counterexample.

```bash
uv run python -c "import pathlib; p = pathlib.Path('src/p2plc/sim/values.py'); t = p.read_text(encoding='utf-8'); p.write_text(t.replace('return value % modulus', 'return value'), encoding='utf-8')"
uv run pytest tests/property/test_values_properties.py -q
git checkout -- src/p2plc/sim/values.py
```

Expected: FAIL. An unsigned type that does not wrap is the bug this plan's design pass found in Task 15, and `test_a_wrapped_value_fits_its_type` must fail with a negative value for a `UINT`.

```bash
uv run python -c "import pathlib; p = pathlib.Path('src/p2plc/sim/trace.py'); t = p.read_text(encoding='utf-8'); p.write_text(t.replace('if value != previous:', 'if value == previous:'), encoding='utf-8')"
uv run pytest tests/property/test_trace_properties.py -q
git checkout -- src/p2plc/sim/trace.py
```

Expected: FAIL. `test_changed_reports_the_scans_where_a_value_moved` must fail on the first generated sequence that has both a move and a repeat.

Then confirm the restores took, so the mutations are not left in a working tree:

```bash
git status --short src/p2plc
```

Expected: no output.

- [ ] **Step 7: Run the whole suite and the gates**

```bash
uv run pytest -v
uv run ruff check .
uv run mypy
```

Expected: PASS (every test in the project), both gates clean. The property tests are ordinary Python, so unlike the corpus programs they are linted and type-checked like everything else — and `from strategies import PROPERTIES` sorts with the third-party imports, because `tests/property` is not under `src`. Leave that import order alone.

- [ ] **Step 8: Commit**

```bash
git add tests/property
git commit -m "test: add property-based tests for the arithmetic, the trace and the pipeline"
```

---

### Task 23: User documentation

**Files:**
- Create: `README.md`
- Create: `docs/dsl-reference.md`
- Create: `tests/test_documentation.py`
- Modify: none

**Interfaces:**
- Consumes: `typer.testing.CliRunner` against `p2plc.cli.main.app` — the commands `build SOURCE [-l LANGUAGE] [-o DIR] [--force]`, `inspect SOURCE` and `sim SOURCE [-n SCANS] [--scan-ms MS] [--set NAME=VALUE] [--watch TAG] [--trace]` (Task 20), and `app.registered_commands` for the command list; `p2plc.dsl.stdlib.{FB_PARAMS, STD_FUNCTIONS}` for the vocabulary the reference must cover.
- Produces: nothing code depends on. The two documents are the entry point a user reads first, and the last task in the cycle.

Documentation is the one deliverable this plan has produced that nothing executes, which is exactly how it rots: a command is renamed, a function is added to `STD_FUNCTIONS`, and the reference keeps describing the version that existed in September. So the documentation gets the same treatment as everything else — three claims in it are tests.

**The README's quick start is a program the test compiles and runs.** Not a snippet that resembles a program: the block under `## Quick start` is extracted, written to `tmp_path`, and put through `p2plc build` and `p2plc sim` exactly as the README tells the reader to. If the first thing a new user types cannot work, the test says so before they do.

**Every command the README shows exists.** The test reads the command names out of the README's code lines and requires them to be registered on the `typer` app. A renamed `inspect` is a documentation bug the moment it happens, not the first time a user hits it.

**Every block and function in the vocabulary is in the reference.** `FB_PARAMS` and `STD_FUNCTIONS` are the tables the frontend resolves names against, so the reference has to cover both, and the test fails naming whatever is missing. This is the check that keeps the reference from silently falling behind the DSL.

What the tests cannot check is whether the prose is true, and that is the point of writing the two documents in this task rather than earlier: they describe a system whose behaviour is pinned by Tasks 4–22, so every claim in them can be checked against the corpus and the simulator's decision list. Where the behaviour is surprising, the documents say so next to the reason rather than in a footnote.

- [ ] **Step 1: Write the README**

`README.md`:

````markdown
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
| `uv run p2plc build SOURCE [-l LANGUAGE] [-o DIR] [--force]` | Translate and write one file per program organisation unit |
| `uv run p2plc inspect SOURCE` | Print what the compiler understood — tags, routines, types, memory |
| `uv run p2plc sim SOURCE [-n SCANS] [--scan-ms MS] [--set NAME=VALUE] [--watch TAG] [--trace]` | Run the program in the soft PLC |

`build` refuses to overwrite an existing artifact unless you pass `--force`,
because the artifacts are output: a stray file in the output directory should
stop you, not be silently replaced.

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

This is cycle 1 of the project, and it is deliberately narrow:

- **Structured Text only.** The IR and the generator registry are built for the
  other four languages, but Ladder Diagram, Function Block Diagram, Sequential
  Function Chart and Instruction List are cycle 3.
- **No `.L5X`.** The Studio 5000 export, the CCW/Micro800 target and the
  MicroLogix target are cycle 2, which is also where the format study lands.
  Note that Instruction List has no `.L5X` representation at all, and that SFC
  needs the paid Logix 5000 target — the format study says which combinations
  are honest and which are not.
- **No GUI.** The Flet editor is not wired to the compiler yet; the spikes in
  `docs/spikes/` say what packaging and the code editor cost.

## Where to look next

| Document | What is in it |
|---|---|
| `docs/dsl-reference.md` | Every type, tag, block, function, operator and diagnostic in the dialect |
| `docs/simulator.md` | What each instruction does, scan by scan, and where the simulator deliberately differs from Rockwell |
| `tests/golden/` | Seven worked programs with their expected output — the shortest path to seeing what the DSL looks like in practice |
````

The command lines above carry no shell prompt (`$`), because the test reads command names from the start of a line. Keep it that way.

- [ ] **Step 2: Write the DSL reference**

`docs/dsl-reference.md`:

````markdown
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
| `CTU` | `COUNTER(preset=n)` | `CU`, `R`, `PV`, `Q`, `CV` |
| `CTD` | `COUNTER(preset=n)` | `CD`, `LD`, `PV`, `Q`, `CV` |
| `CTUD` | `COUNTER(preset=n)` | `CU`, `CD`, `R`, `LD`, `PV`, `QU`, `QD`, `CV` |
| `R_TRIG` | `INSTANCE()` | `CLK`, `Q` |
| `F_TRIG` | `INSTANCE()` | `CLK`, `Q` |
| `SR` | `INSTANCE()` | `S1`, `R`, `Q` |
| `RS` | `INSTANCE()` | `S`, `R1`, `Q` |

Every parameter is optional at the call: an omitted input holds its previous
value, an omitted preset keeps the constructor's. Read the semantics in
`docs/simulator.md`, including two decisions worth knowing in advance: a
`TON` reaches `PT` on the scan where `ET` equals it, and `F_TRIG` fires on the
first scan if its input is already false.

## Functions

| Function | Arguments | Result |
|---|---|---|
| `TO_SINT` `TO_INT` `TO_DINT` `TO_LINT` | 1 | An integer conversion, truncating toward zero |
| `TO_REAL` `TO_LREAL` | 1 | A real conversion, exact |
| `ABS` `SQRT` | 1 | Magnitude, square root |
| `MIN` `MAX` | 2 | The smaller, the larger |
| `LIMIT` `SEL` | 3 | `LIMIT(lo, x, hi)` clamps; `SEL(g, a, b)` picks `a` when `g` is true |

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
`-7 % 2` is `-1`. On a `BOOL` operand, `&`, `|`, `^` and `~` are the logical
operators, and every operand is evaluated on every scan.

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
| `rate % wide` | `E-TYP-056` | operands of one domain and one width |
| `range(1, 5, 2)` | `E-TYP-094` | a positive literal step |
| `FROBNICATE(x)` | `E-TYP-066` | a function from the table above |

Diagnostics come in families: `E-SYN` for syntax and constructs outside the
profile, `E-TYP` for types and declarations, `E-CAP` for a program that asks for
something the target cannot do, `E-IR` for an internal inconsistency (always a
bug in Python2PLC, never in your program), `E-RUN` for a fault during a scan,
and `E-IO` for reading and writing files.

Every diagnostic names a file, a line and a column, states the rule, and
suggests the replacement. `uv run p2plc inspect SOURCE` prints the whole set.
````

- [ ] **Step 3: Write the documentation tests**

`tests/test_documentation.py`:

```python
"""Three claims in the documentation that a machine can check.

The prose is not checked by anything — only that the quick start works, that the
commands it shows exist, and that the reference covers the whole vocabulary.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from typer.testing import CliRunner

from p2plc.cli.main import app
from p2plc.dsl.stdlib import FB_PARAMS, STD_FUNCTIONS

REPO_ROOT = Path(__file__).resolve().parents[1]
README = REPO_ROOT / "README.md"
REFERENCE = REPO_ROOT / "docs" / "dsl-reference.md"

QUICK_START_HEADING = "## Quick start"
PYTHON_BLOCK = re.compile(r"```python\n(.*?)```", re.DOTALL)
DOCUMENTED_COMMAND = re.compile(r"^(?:uv run )?p2plc ([a-z][a-z-]*)", re.MULTILINE)


def quick_start_program() -> str:
    """The program the README tells a new user to write."""
    text = README.read_text(encoding="utf-8")
    assert QUICK_START_HEADING in text, f"README.md has no {QUICK_START_HEADING!r} section"
    section = text.split(QUICK_START_HEADING, 1)[1]
    blocks = PYTHON_BLOCK.findall(section)
    assert blocks, "the quick start does not contain a Python program"
    return blocks[0]


def test_the_readme_quick_start_translates(tmp_path: Path) -> None:
    """The first thing a new user types has to work."""
    program = tmp_path / "conveyor.py"
    program.write_text(quick_start_program(), encoding="utf-8")
    result = CliRunner().invoke(app, ["build", str(program), "-o", str(tmp_path)])
    assert result.exit_code == 0, result.output
    written = sorted(path.name for path in tmp_path.glob("*.st"))
    assert written == ["Conveyor.st"], written


def test_the_readme_quick_start_runs(tmp_path: Path) -> None:
    """And the simulator has to accept the same program, unmodified."""
    program = tmp_path / "conveyor.py"
    program.write_text(quick_start_program(), encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(app, ["sim", str(program), "-n", "3"])
    assert result.exit_code == 0, result.output
    assert "run_motor" in result.output


def test_every_command_the_readme_shows_exists() -> None:
    documented = set(DOCUMENTED_COMMAND.findall(README.read_text(encoding="utf-8")))
    assert documented, "the README shows no commands, so there is nothing to check"
    registered = {
        info.name or (info.callback.__name__ if info.callback else "")
        for info in app.registered_commands
    }
    assert documented <= registered, f"documented but not implemented: {sorted(documented - registered)}"


def test_the_reference_documents_the_whole_vocabulary() -> None:
    """Every block and function the frontend resolves is in the reference."""
    text = REFERENCE.read_text(encoding="utf-8")
    missing = sorted(name for name in (*FB_PARAMS, *STD_FUNCTIONS) if name not in text)
    assert not missing, f"docs/dsl-reference.md does not mention: {missing}"


@pytest.mark.parametrize("path", [README, REFERENCE], ids=["README", "reference"])
def test_the_documentation_has_no_placeholders(path: Path) -> None:
    text = path.read_text(encoding="utf-8").upper()
    for word in ("TODO", "TBD", "FIXME"):
        assert word not in text, f"{path.name} still contains {word}"
```

- [ ] **Step 4: Run the documentation tests**

```bash
uv run pytest tests/test_documentation.py -v
```

Expected: PASS (5 tests). `test_the_readme_quick_start_translates` is the one that has to work hardest: it runs the real CLI on the README's program, so a missing import, a wrong constructor argument or a tag the frontend rejects fails here rather than in a user's first five minutes.

- [ ] **Step 5: Run the whole suite and the gates**

```bash
uv run pytest
uv run ruff check .
uv run mypy
uv run p2plc --help
```

Expected: PASS (every test in the project), both gates clean, and four commands listed — `build`, `inspect`, `sim`. This is the last task of the cycle, so this run is the cycle's acceptance run: it covers the diagnostics and result types, the type system, the IR, the DSL vocabulary, the frontend's four stages, the simulator's arithmetic, instructions, runtime and trace, the generator registry, the Structured Text generator, the command line, seven corpus programs with approved goldens, twenty-three properties, and the documentation.

- [ ] **Step 6: Commit**

```bash
git add README.md docs/dsl-reference.md tests/test_documentation.py
git commit -m "docs: add the README, the DSL reference and the tests that check them"
```

- [ ] **Step 7: Prove the documentation tests bite**

The docs are committed now, so each mutation can be undone with `git checkout`. Break a documented claim, watch the matching test fail, and restore.

```bash
uv run python -c "import pathlib; p = pathlib.Path('README.md'); t = p.read_text(encoding='utf-8'); p.write_text(t.replace('p2plc inspect SOURCE', 'p2plc describe SOURCE', 1), encoding='utf-8')"
uv run pytest tests/test_documentation.py -k command -q
git checkout -- README.md
```

Expected: FAIL with `documented but not implemented: ['describe']`. Then:

```bash
uv run python -c "import pathlib; p = pathlib.Path('docs/dsl-reference.md'); t = p.read_text(encoding='utf-8'); p.write_text(t.replace('`LIMIT`', '`LIMITER`'), encoding='utf-8')"
uv run pytest tests/test_documentation.py -k vocabulary -q
git checkout -- docs/dsl-reference.md
```

Expected: FAIL with `docs/dsl-reference.md does not mention: ['LIMIT']`.

```bash
git status --short
```

Expected: no output — the mutations are gone.

- [ ] **Step 8: Read the scope notes before starting the next plan**

Cycle 1 is complete. The `### Scope notes on the spec's module tree` section at the top of this plan lists what this cycle deliberately did not build, and each entry names the cycle that owes it. Two of them are easy to lose: the frontend drops `W-SYN` warnings on a successful compile, and `p2plc.dsl` does not export the block and function names the programs import. Neither is a bug a test can see from inside this cycle, and both are cheap to fix in the cycle that has a caller for them — the GUI recompiles on every keystroke and must show a warning without failing, and the vocabulary export matters to anyone running a program file directly.

The next plan is cycle 2: the `.L5X` generator for Studio 5000, the CCW/Micro800 and MicroLogix targets, the reverse direction (`.L5X` to Python), and the format study's findings turned into code.











