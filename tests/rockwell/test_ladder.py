"""The rung list the Starter Lite export hands to the ladder editor."""

from __future__ import annotations

import pytest

from p2plc.diagnostics import Ok
from p2plc.gui.controller import SAMPLE_PROGRAM, TARGET_ML1100, translate
from p2plc.rockwell import (
    StarterLiteError,
    artifact_data_files,
    artifact_database_csv,
    artifact_rungs,
)
from p2plc.targets.micrologix.ladder import DataFile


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
