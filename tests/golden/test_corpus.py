"""The corpus: seven programs, and what the whole pipeline does with them.

Four of the seven — `control_flow`, `fault_divide`, `conveyor` and `timers` —
produce a `.L5X`; the other three are refused by the pack, by name, and that
refusal is pinned per case in `test_structure.py` rather than asserted here.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from cases import CASES, Case
from harness import (
    CHANGE_RULE,
    GOLDEN,
    artifacts_of,
    compile_case,
    difference,
    golden_for,
    l5x_of,
    read_golden,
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
    outcome = run_case(case)
    trace = outcome.trace
    assert len(trace) == len(next(iter(case.column.values()))), (
        f"{case.name} recorded {len(trace)} scans, not {len(next(iter(case.column.values())))}"
    )
    for name, want in case.column.items():
        got = trace.column(outcome.paths[name])
        assert got == want, f"{case.name}: {name} was {got!r}, not {want!r}"


@pytest.mark.parametrize("case", CASES, ids=IDS)
def test_the_run_ends_holding_the_expected_values(case: Case) -> None:
    outcome = run_case(case)
    final = outcome.final
    for name, want in case.expect.items():
        got = final.get(outcome.paths[name], _MISSING)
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
    """A golden whose POU or case was renamed is a failure, not a leftover.

    Both kinds of artifact are expected, because a `.L5X` left behind by a case
    that began refusing, or by a rename, would otherwise be a file nothing reads
    and nothing notices — which is the one thing this check exists to prevent.
    A refused case contributes nothing on either side, exactly as before.
    """
    known: set[Path] = set()
    for case in CASES:
        for artifact in artifacts_of(case):
            known.add(golden_for(case, artifact))
        document = l5x_of(case)
        if document is not None:
            known.add(golden_for(case, document))
    found = {path for path in GOLDEN.glob("*/expected/*.st")} | {
        path for path in GOLDEN.glob("*/expected/*.L5X")
    }
    stale = sorted(relative(path) for path in found - known)
    assert not stale, f"these goldens belong to no case, and no approval will remove them: {stale}"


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
