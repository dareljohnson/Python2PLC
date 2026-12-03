"""The industrial examples compile to MicroLogix ladder, with real branches."""

from __future__ import annotations

from pathlib import Path

import pytest

from p2plc.build import build_target
from p2plc.diagnostics import Ok
from p2plc.frontend.compiler import compile_file

EXAMPLES = Path(__file__).resolve().parents[3] / "examples"

CASES = (
    ("water_treatment.py", "ml1100"),
    ("logistics_hub.py", "ml1100"),
    ("hvac.py", "ml1100"),
    ("brewery.py", "ml1100"),
    ("assembly_line.py", "ml1100"),
    ("bottling_line.py", "ml1100"),
    ("flow_meter.py", "ml1100"),
    ("compressor.py", "ml1100"),
    ("water_treatment_pid.py", "ml1100"),
    ("water_treatment_pid.py", "ml1400"),
)


@pytest.mark.parametrize(("name", "target"), CASES)
def test_an_industrial_example_compiles_with_branch_rungs(
    name: str, target: str
) -> None:
    compiled = compile_file(EXAMPLES / name)
    assert isinstance(compiled, Ok), compiled.diagnostics.items
    built = build_target(compiled.value, target)
    assert isinstance(built, Ok), built.diagnostics.items
    text = built.value.artifact.text
    assert "BST " in text
    assert "Data files (minimum element counts):" in text
