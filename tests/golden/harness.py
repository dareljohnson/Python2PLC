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

from p2plc.build import build_target
from p2plc.cli.main import write_artifact
from p2plc.diagnostics import Err, Ok
from p2plc.frontend.compiler import Compiled, compile_file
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
    """What one case did: every scan it recorded, and where it ended.

    ``paths`` is the translation the case's bare tag names went through —
    ``"delayed"`` to ``"Timers.delayed"`` — so a caller reads the trace and the
    snapshot, both of which are keyed by qualified IR path, with the same names
    the case table is written in. It is the one place that translation happens.
    """

    trace: Trace
    fault: Fault | None
    final: Mapping[str, object]
    paths: Mapping[str, str]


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
    return result.value.project


def compiled_case(case: Case) -> Compiled:
    """A case, compiled with its diagnostics.

    ``compile_case`` throws the diagnostics away, which is right for the eight
    tests in ``test_corpus.py``, which only need a project. The structural tests
    need the other half, so this is the one place a case's diagnostics are
    reachable.
    """
    source = program_of(case)
    result = compile_file(source)
    assert isinstance(result, Ok), result.diagnostics.items
    return result.value


def artifacts_of(case: Case) -> tuple[Artifact, ...]:
    """Every artifact the case's program emits, in declaration order."""
    result = emit_project(compile_case(case), Language.ST)
    if isinstance(result, Err):
        raise AssertionError(result.diagnostics.items)
    return result.value


def l5x_of(case: Case) -> Artifact | None:
    """The case's controller document, or ``None`` when the pack refuses it.

    ``None`` rather than an assertion, because five of the seven cases have no
    document at all: the pack refuses an edge block unconditionally (§10 names
    R_TRIG and F_TRIG) and refuses `TON`, `CTU` and every conversion function by
    name in `REFUSALS`, so `edges`, `timers`, `counters` and `functions` are
    refused for the same reason a construct is — and `conveyor` needs a `CTU` and
    a `R_TRIG` of its own. Only `control_flow` and `fault_divide` reach a writer.
    Returning ``None`` makes every caller
    state what it does about that, which is the point — ``approve`` writes no golden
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

    ``golden_for`` derives its path from the artifact's own name, so a ``.L5X`` needs
    no new path logic — which is the reason this is a tuple of artifacts rather
    than a second pair of functions.

    A refused document contributes nothing, so ``approve`` writes no golden for it
    and ``test_corpus.py`` has nothing to compare. That is the right outcome for a
    case the pack cannot build; where it would be *wrong* is if the refusal were
    new, and ``test_structure.py``'s pinned table is what fails then.
    """
    document = l5x_of(case)
    return (*artifacts_of(case), document) if document is not None else artifacts_of(case)


def run_case(case: Case) -> Outcome:
    """Run one case, driving each input before the scan that should see it.

    The value goes in through ``TagStore.drive`` and not ``TagStore.set``: a
    wired input written to the program image is overwritten by the latch at the
    top of the next scan, so a corpus using ``set`` would pass while testing
    nothing about inputs — the trap Task 16 moved into the store.

    A case names tags the way its program does, but the trace and the snapshot
    are both keyed by qualified IR path, so every name the case mentions is
    resolved once here, through ``path_of``, and handed back on the outcome.
    """
    project = compile_case(case)
    runtime = ScanRuntime(project, scan_ns=case.scan_ms * NANOSECONDS_PER_MILLISECOND)
    paths = {name: path_of(project, name) for name in (*case.column, *case.expect)}
    watched = tuple(paths[name] for name in case.column)
    recorder = TraceRecorder(runtime, watched or None)
    for scan in range(case.scans):
        for name, value in case.drive.get(scan, {}).items():
            runtime.store.drive(path_of(project, name), value)
        if recorder.step() is not None:
            break
    trace = recorder.trace
    return Outcome(trace, trace.fault, dict(runtime.store.snapshot()), paths)


def golden_for(case: Case, artifact: Artifact) -> Path:
    """Where a case's artifact is approved.

    ``Artifact.name`` is already a filename — the generator names it
    ``Timers.st`` and the command line writes it under that name — so it is
    used as one here rather than given an extension it already has.
    """
    return GOLDEN / case.name / "expected" / artifact.name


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
    for artifact in artifacts_of_every_kind(case):
        destination = golden_for(case, artifact)
        destination.parent.mkdir(parents=True, exist_ok=True)
        result = write_artifact(destination, artifact)
        if isinstance(result, Err):
            raise AssertionError(result.diagnostics.items)
        written.append(result.value)
    return tuple(written)
