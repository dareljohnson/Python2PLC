"""The industrial examples compile to MicroLogix ladder, with real branches."""

from __future__ import annotations

from pathlib import Path

import pytest

from p2plc.build import build_target
from p2plc.diagnostics import Ok
from p2plc.frontend.compiler import compile_file

EXAMPLES = Path(__file__).resolve().parents[3] / "examples"

CASES = (
    "water_treatment.py",
    "logistics_hub.py",
    "hvac.py",
    "brewery.py",
    "assembly_line.py",
)


@pytest.mark.parametrize("name", CASES)
def test_an_industrial_example_compiles_with_branch_rungs(name: str) -> None:
    compiled = compile_file(EXAMPLES / name)
    assert isinstance(compiled, Ok), compiled.diagnostics.items
    built = build_target(compiled.value, "ml1100")
    assert isinstance(built, Ok), built.diagnostics.items
    text = built.value.artifact.text
    assert "BST " in text
    assert "Data files (minimum element counts):" in text
