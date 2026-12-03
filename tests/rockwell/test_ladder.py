"""The rung list the Starter Lite export hands to the ladder editor."""

from __future__ import annotations

import pytest

from p2plc.diagnostics import Ok
from p2plc.gui.controller import SAMPLE_PROGRAM, TARGET_ML1100, translate
from p2plc.rockwell import (
    StarterLiteError,
    artifact_data_files,
    artifact_database_csv,
    artifact_has_subroutines,
    artifact_rungs,
    artifact_subroutines,
)
from p2plc.targets.micrologix.ladder import DataFile, SubroutineFile

SUBS_PROGRAM = """
from p2plc import BOOL, INPUT, INT, INTERNAL, JSR, OUTPUT, plc_program, routine, ST


@plc_program(name="Subs")
class Subs:
    go: BOOL = INPUT(di=0)
    out: BOOL = OUTPUT(do=0)
    count: INT = INTERNAL(initial=0)

    @routine(language=ST)
    def main(self):
        if self.go:
            JSR("inc")

    @routine(language=ST, subroutine=True)
    def inc(self):
        self.count = self.count + 1
        self.out = True
"""


def test_the_paste_section_becomes_bare_rungs() -> None:
    result = translate(SAMPLE_PROGRAM, target=TARGET_ML1100, project_name="Conveyor")
    assert isinstance(result, Ok), result.diagnostics.items
    rungs = artifact_rungs(result.value.preview)
    assert rungs
    assert all("SOR" not in rung and "EOR" not in rung for rung in rungs)
    assert any("CTU C5:0" in rung for rung in rungs)


def test_a_text_without_the_paste_section_is_refused() -> None:
    with pytest.raises(StarterLiteError, match="ASCII Edit Mode"):
        artifact_rungs("Address,Symbol,Description\nB3:0/0,start,\n")


def test_an_empty_paste_section_is_refused() -> None:
    text = "ASCII Edit Mode (paste one line per rung):\n\nAddress,Symbol,Description\n"
    with pytest.raises(StarterLiteError, match="no rungs"):
        artifact_rungs(text)


def test_the_data_file_plan_is_parsed() -> None:
    result = translate(SAMPLE_PROGRAM, target=TARGET_ML1100, project_name="Conveyor")
    assert isinstance(result, Ok), result.diagnostics.items
    files = artifact_data_files(result.value.preview)
    assert DataFile("B3", 1) in files
    assert any(item.address == "N7" for item in files)
    assert any(item.address == "C5" for item in files)


def test_an_artifact_without_a_data_file_section_has_no_plan() -> None:
    text = "ASCII Edit Mode (paste one line per rung):\nXIC B3:0/0\n"
    assert artifact_data_files(text) == ()


def test_the_database_section_is_parsed() -> None:
    result = translate(SAMPLE_PROGRAM, target=TARGET_ML1100, project_name="Conveyor")
    assert isinstance(result, Ok), result.diagnostics.items
    rows = artifact_database_csv(result.value.preview)
    assert rows.startswith('"')
    assert '"part_count"' in rows
    assert rows.count("\n") >= 1


def test_an_artifact_without_a_database_section_has_no_rows() -> None:
    assert artifact_database_csv("ASCII Edit Mode (paste one line per rung):\n") == ""


def test_subroutine_program_files_are_detected() -> None:
    assert artifact_has_subroutines(
        "ASCII Edit Mode (paste one line per rung):\nXIC B3:0/0\n\n"
        "Subroutine program files (enter each as its own LAD file):\n"
        "LAD 3 (inc):\nSBR\nRET\n"
    )
    assert not artifact_has_subroutines("ASCII Edit Mode (paste one line per rung):\n")


def test_the_subroutine_section_becomes_program_files() -> None:
    result = translate(SUBS_PROGRAM, target=TARGET_ML1100, project_name="Subs")
    assert isinstance(result, Ok), result.diagnostics.items
    subroutines = artifact_subroutines(result.value.preview)
    assert len(subroutines) == 1
    assert subroutines[0].number == 3
    assert subroutines[0].name == "inc"
    assert subroutines[0].rungs[0].startswith("SBR OTE B3:")
    assert subroutines[0].rungs[-1] == "RET"
    assert "ADD N7:0 1 N7:0" in subroutines[0].rungs


def test_an_artifact_without_a_subroutine_section_has_no_program_files() -> None:
    assert artifact_subroutines("ASCII Edit Mode (paste one line per rung):\nXIC B3:0/0\n") == ()


def test_each_subroutine_heading_starts_a_new_program_file() -> None:
    text = (
        "ASCII Edit Mode (paste one line per rung):\nXIC B3:0/0\n\n"
        "Subroutine program files (enter each as its own LAD file):\n"
        "LAD 3 (inc):\nSBR\nXIC B3:0/0 OTE B3:0/1\nRET\n\n"
        "LAD 4 (dec):\nSBR\nXIC B3:0/1 OTE B3:0/2\nRET\n"
    )
    assert artifact_subroutines(text) == (
        SubroutineFile(3, "inc", ("SBR", "XIC B3:0/0 OTE B3:0/1", "RET")),
        SubroutineFile(4, "dec", ("SBR", "XIC B3:0/1 OTE B3:0/2", "RET")),
    )
