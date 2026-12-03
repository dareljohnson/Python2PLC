"""The editor's translation logic, tested without opening a window."""

from __future__ import annotations

from pathlib import Path

from p2plc.diagnostics import DiagnosticSet, Err, Ok
from p2plc.generators.base import Artifact
from p2plc.gui.controller import (
    SAMPLE_PROGRAM,
    TARGET_IEC,
    TARGET_L5X,
    TARGET_ML1100,
    Translation,
    capability_hint,
    capability_report,
    default_rss_path,
    read_program,
    remember_recent,
    save,
    selection_for_span,
    translate,
    write_program,
)
from p2plc.ir.nodes import SourceSpan
from p2plc.ir.program import Language

REFUSED = '''
from p2plc import BOOL, INPUT, SR, INSTANCE, plc_program, routine, ST


@plc_program(name="Refused")
class Refused:
    set_it: BOOL = INPUT(di=0)
    reset_it: BOOL = INPUT(di=1)
    keeper: SR = INSTANCE()

    @routine(language=ST)
    def run(self):
        self.keeper(S1=self.set_it, R=self.reset_it)
'''


def test_the_sample_translates_to_iec() -> None:
    """The first thing a user sees in the window has to compile."""
    result = translate(SAMPLE_PROGRAM, target=TARGET_IEC, project_name="Conveyor")
    assert isinstance(result, Ok), result.diagnostics.items
    assert [artifact.name for artifact in result.value.artifacts] == ["Conveyor.st"]
    assert "PROGRAM Conveyor" in result.value.preview
    assert "edge(CLK := start_btn)" in result.value.preview
    assert "parts(CU := sealed)" in result.value.preview


def test_the_sample_translates_to_a_controller_document() -> None:
    """The quick start uses R_TRIG and CTU, both mapped to Logix ST instructions."""
    result = translate(SAMPLE_PROGRAM, target=TARGET_L5X, project_name="Conveyor")
    assert isinstance(result, Ok), result.diagnostics.items
    assert result.value.artifacts[0].name == "Conveyor.L5X"
    text = result.value.preview
    assert 'DataType="FBD_ONESHOT"' in text
    assert 'DataType="FBD_COUNTER"' in text
    assert "OSRI(edge)" in text
    assert "CTUD(parts)" in text


def test_the_sample_translates_to_a_micrologix_rung_listing() -> None:
    """The window's third target is the free Starter Lite route."""
    result = translate(SAMPLE_PROGRAM, target=TARGET_ML1100, project_name="Conveyor")
    assert isinstance(result, Ok), result.diagnostics.items
    assert result.value.artifacts[0].name == "Conveyor.LAD.txt"
    text = result.value.preview
    assert "SOR " in text and " EOR" in text
    assert "CTU C5:0" in text
    assert "Address/Symbol database (RSLogix 500 CSV import; 13 fields per row)" in text
    assert '"N7:0","0","part_count"' in text


def test_the_window_can_bind_a_chassis_channel() -> None:
    """The I/O alias field reaches the same fact `--io-map` does."""
    result = translate(
        SAMPLE_PROGRAM,
        target=TARGET_L5X,
        project_name="Conveyor",
        io_aliases={"DI0": "Local:1:I.Data.0"},
    )
    assert isinstance(result, Ok), result.diagnostics.items
    assert 'TagType="Alias" AliasFor="Local:1:I.Data.0"' in result.value.preview
    assert len(result.value.diagnostics.warnings) == 2  # DI1 and DO0 remain unbound


def test_a_broken_program_is_a_diagnostic_not_a_traceback() -> None:
    result = translate("def broken(:\n", target=TARGET_IEC, project_name="Broken")
    assert isinstance(result, Err)
    assert result.diagnostics.errors


def test_an_l5x_refusal_is_reported_as_a_diagnostic() -> None:
    """A construct the pack refuses must not reach the writer as an exception."""
    result = translate(REFUSED, target=TARGET_L5X, project_name="Refused")
    assert isinstance(result, Err)
    assert any(diagnostic.code == "E-CAP-003" for diagnostic in result.diagnostics.errors)
    assert "SR" in result.diagnostics.errors[0].message


def test_save_writes_what_the_preview_shows(tmp_path: Path) -> None:
    result = translate(SAMPLE_PROGRAM, target=TARGET_IEC, project_name="Conveyor")
    assert isinstance(result, Ok), result.diagnostics.items
    written = save(tmp_path, result.value)
    assert isinstance(written, Ok), written.diagnostics.items
    (path,) = written.value
    assert path.name == "Conveyor.st"
    with path.open("r", encoding="utf-8", newline="") as stream:
        assert stream.read() == result.value.preview


def test_a_refused_translation_has_no_artifacts() -> None:
    result = translate(REFUSED, target=TARGET_L5X, project_name="Refused")
    assert isinstance(result, Err)
    assert not hasattr(result, "value")


def test_the_compiled_project_path_follows_the_ladder_artifact() -> None:
    """The .RSS the Starter Lite export saves sits beside the .LAD.txt."""
    translation = Translation(
        artifacts=(Artifact(name="Conveyor.LAD.txt", language=Language.LD, text=""),),
        diagnostics=DiagnosticSet(()),
    )
    assert default_rss_path(Path("out"), translation) == Path("out") / "Conveyor.RSS"


def test_the_ml1100_capability_report_names_its_refusals() -> None:
    title, sections = capability_report(TARGET_ML1100)
    body = dict(sections)
    assert "MicroLogix 1100" in title
    assert "TON" in body["Blocks"]
    assert "PID" in body["Blocks"]
    assert "COP" in body["Instructions"]
    assert "PID -" not in body["Refuses"]
    hint = capability_hint(TARGET_ML1100)
    assert "12 blocks" in hint
    assert "ABL" in hint


def test_the_l5x_report_shortens_manual_evidence() -> None:
    _, sections = capability_report(TARGET_L5X)
    refuses = dict(sections)["Refuses"]
    assert "SR -" in refuses
    assert max(len(line) for line in refuses.splitlines()) <= 220


def test_the_iec_choice_reports_a_generator_not_a_pack() -> None:
    title, sections = capability_report(TARGET_IEC)
    body = dict(sections)
    assert "IEC 61131-3" in title
    assert body["Languages"] == "Structured Text"
    assert "no controller-specific refusals" in capability_hint(TARGET_IEC)


def test_a_diagnostic_span_selects_the_source_text() -> None:
    source = "first\nsecond = 1 / 0\n"
    span = SourceSpan(file="editor.py", line=2, col=10, end_line=2, end_col=15)
    start, end = selection_for_span(source, span)
    assert source[start:end] == "1 / 0"


def test_a_span_past_the_end_is_clamped() -> None:
    span = SourceSpan(file="editor.py", line=9, col=1, end_line=12, end_col=4)
    assert selection_for_span("short", span) == (5, 5)


def test_selection_offsets_are_utf16_units() -> None:
    """Flet counts UTF-16 units; the compiler counts Python characters."""
    source = 'name = "😀"\nx = 1 / 0\n'
    python_start = source.index("1 / 0")
    expected = len(source[:python_start].encode("utf-16-le")) // 2
    span = SourceSpan(file="editor.py", line=2, col=5, end_line=2, end_col=10)
    assert selection_for_span(source, span) == (expected, expected + 5)


def test_recent_programs_move_to_the_front_and_stay_capped() -> None:
    assert remember_recent(["a", "b", "c"], "b") == ["b", "a", "c"]
    assert remember_recent(["a", "b", "c"], "d", limit=3) == ["d", "a", "b"]


def test_program_files_are_saved_with_lf_and_a_py_suffix(tmp_path: Path) -> None:
    written = write_program(tmp_path / "plant", "x = 1\r\ny = 2\r\n")
    assert written == tmp_path / "plant.py"
    with written.open("r", encoding="utf-8", newline="") as stream:
        assert stream.read() == "x = 1\ny = 2\n"
    assert read_program(written) == "x = 1\ny = 2\n"

    upper = write_program(tmp_path / "upper.PY", "x = 1")
    assert upper.name == "upper.PY"
    assert sorted(path.name for path in tmp_path.iterdir()) == ["plant.py", "upper.PY"]
