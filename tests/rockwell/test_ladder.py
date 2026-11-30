"""The rung list the Starter Lite export hands to the ladder editor."""

from __future__ import annotations

import pytest

from p2plc.diagnostics import Ok
from p2plc.gui.controller import SAMPLE_PROGRAM, TARGET_ML1100, translate
from p2plc.rockwell import StarterLiteError, artifact_rungs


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
