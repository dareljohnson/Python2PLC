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
DOCUMENTED_COMMAND = re.compile(r"(?:uv run )?p2plc (?!import(?![a-z-]))([a-z][a-z-]*)")


def quick_start_program() -> str:
    """The program the README tells a new user to write."""
    text = README.read_text(encoding="utf-8")
    assert QUICK_START_HEADING in text, f"README.md has no {QUICK_START_HEADING!r} section"
    section = text.split(QUICK_START_HEADING, 1)[1]
    blocks: list[str] = PYTHON_BLOCK.findall(section)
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
    missing = documented - registered
    assert not missing, f"documented but not implemented: {sorted(missing)}"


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
