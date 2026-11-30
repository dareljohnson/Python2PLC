"""The command line: what it writes, what it prints, and what it exits with."""

from __future__ import annotations

import re
import tempfile
import textwrap
from pathlib import Path

import pytest
from typer.testing import CliRunner, Result

from p2plc.cli.main import (
    app,
    format_diagnostic,
    format_fault,
    parse_io_map,
    parse_value,
    resolve_path,
)
from p2plc.diagnostics import CompileResult, Diagnostic, Err, Ok, Severity
from p2plc.frontend.compiler import compile_source
from p2plc.ir.nodes import SourceSpan
from p2plc.ir.program import Project
from p2plc.ir.types import IEC_BOOL, IEC_INT, IEC_REAL, IEC_TIME
from p2plc.sim import Fault
from p2plc.targets import Target, target_for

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
    return accepted(compile_source(textwrap.dedent(source), "conveyor.py")).project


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


def test_build_reports_a_destination_it_cannot_write_without_a_traceback(
    conveyor: Path, tmp_path: Path
) -> None:
    """A directory sitting where the artifact belongs: the rename cannot land.

    `--force` is what reaches the write: without it the earlier `destinations`
    check refuses the clash as `E-IO-001`. The branch this test enters exists to
    guarantee three things — the code, the path in the message, and no traceback
    escaping — and the rest of the suite never makes the write fail.
    """
    out = tmp_path / "out"
    (out / "Conveyor.st").mkdir(parents=True)
    result = run("build", str(conveyor), "--out", str(out), "--force")
    assert result.exit_code == 1
    assert "E-IO-002" in result.stderr
    assert str(out / "Conveyor.st") in result.stderr
    assert "Traceback" not in result.stdout + result.stderr


def test_build_reports_a_temp_file_it_cannot_create_without_a_traceback(
    conveyor: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A different branch from the rename test: the temp file never gets made.

    `mkdir` and `mkstemp` share one `except OSError`, and this enters it from
    `mkstemp` — so it pins the same three things on the other side of the pair:
    the code, the path in the message, and no traceback escaping.
    """

    def refuse_mkstemp(*args: object, **kwargs: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(tempfile, "mkstemp", refuse_mkstemp)
    result = run("build", str(conveyor), "--out", str(tmp_path / "out"))
    assert result.exit_code == 1
    assert "E-IO-002" in result.stderr
    assert str(tmp_path / "out" / "Conveyor.st") in result.stderr
    assert "Traceback" not in result.stdout + result.stderr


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


def test_build_refuses_a_source_with_no_program_organisation_unit(
    tmp_path: Path,
) -> None:
    """A build that would write nothing is not a success."""
    empty = written(tmp_path, "empty.py", "from p2plc import ST\n")
    out = tmp_path / "out"
    result = run("build", str(empty), "--out", str(out))
    assert result.exit_code == 1
    assert "E-SYN-052" in result.stderr
    assert str(empty) in result.stderr
    assert "Traceback" not in result.stdout + result.stderr
    assert not out.exists()


def test_sim_refuses_a_source_with_no_program_organisation_unit(
    tmp_path: Path,
) -> None:
    """A simulation that runs nothing is not a success either.

    `sim` and `build` share one refusal, so they cannot answer this input
    differently again: before, `sim` printed an empty tag table and exited 0.
    """
    empty = written(tmp_path, "empty.py", "from p2plc import ST\n")
    result = run("sim", str(empty), "--scans", "1")
    assert result.exit_code == 1
    assert "E-SYN-052" in result.stderr
    assert str(empty) in result.stderr
    assert "Traceback" not in result.stdout + result.stderr
    assert result.stdout == ""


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


def test_parse_io_map_collects_channels_case_insensitively() -> None:
    found = parse_io_map(["DI0=Local:1:I.Data.0", "do0=Local:1:O.Data.0"])
    assert isinstance(found, Ok)
    assert found.value == {
        "DI0": "Local:1:I.Data.0",
        "DO0": "Local:1:O.Data.0",
    }


@pytest.mark.parametrize("item", ["DI0", "X0=Local:1:I.Data.0", "DIx=a", "DI0="])
def test_parse_io_map_rejects_a_pair_it_cannot_read(item: str) -> None:
    found = parse_io_map([item])
    assert isinstance(found, Err)
    assert found.diagnostics.errors[0].code == "E-IO-007"


def test_parse_io_map_rejects_a_channel_mapped_twice() -> None:
    found = parse_io_map(["DI0=Local:1:I.Data.0", "DI0=Local:2:I.Data.0"])
    assert isinstance(found, Err)
    assert found.diagnostics.errors[0].code == "E-IO-007"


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


def test_the_app_exposes_its_commands() -> None:
    result = run("--help")
    assert result.exit_code == 0
    for name in ("build", "inspect", "sim", "targets", "gui"):
        assert name in result.stdout


def test_a_missing_argument_is_a_usage_error_not_a_failure() -> None:
    assert run("build").exit_code == 2


# ── Targets, from cycle 2 ──
#
# The tests that pass `--target l5x` take `l5x_conveyor`, a minimal program with
# no function blocks. The fuller `conveyor` fixture also builds now that RM003K
# settles R_TRIG -> OSRI and CTU -> CTUD, but the minimal one keeps these tests
# about the command, the artifact name and the registry rather than about a
# target's instruction table.
#
# The program below is still named `Conveyor` in its `@plc_program`, and the
# artifact is `conveyor.L5X` anyway: a project's name is the **file stem**, not
# the `@plc_program` name (`frontend/compiler.py`: `name=project_name or
# Path(source.path).stem`), because a source may declare several POUs and no
# single one of them can name a one-controller document. These tests therefore
# assert the lowercase artifact a user who wrote `conveyor.py` actually gets,
# which is the spelling such a user meets.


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
    # `conveyor.L5X` naming `conveyor`: the controller takes its name from the
    # file stem, not from the `@plc_program` name `Conveyor` (see above).
    document = (tmp_path / "conveyor.L5X").read_text(encoding="utf-8")
    assert document.startswith("<?xml")
    assert "<RSLogix5000Content" in document
    assert '<Controller Use="Target" Name="conveyor">' in document


def test_build_with_a_target_writes_no_iec_files(l5x_conveyor: Path, tmp_path: Path) -> None:
    """One target, one artifact: a run that left a stray `.st` beside the `.L5X`
    would have a user importing the wrong file."""
    out = tmp_path / "out"
    run("build", str(l5x_conveyor), "--target", "l5x", "--out", str(out))
    assert sorted(path.name for path in out.iterdir()) == ["conveyor.L5X"]


def test_the_written_document_names_the_processor_when_given(
    l5x_conveyor: Path, tmp_path: Path
) -> None:
    run(
        "build", str(l5x_conveyor),
        "--target", "l5x", "--processor", "1769-L33ER", "--out", str(tmp_path),
    )
    assert 'ProcessorType="1769-L33ER"' in (tmp_path / "conveyor.L5X").read_text(encoding="utf-8")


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
        assert "ProcessorType" not in (out / "conveyor.L5X").read_text(encoding="utf-8")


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
    assert (tmp_path / "conveyor.L5X").exists()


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
