"""The detached ladder window's data model, tested without Tk."""

from __future__ import annotations

from p2plc.gui.ladder_window import snapshot_from_json


def test_a_ladder_snapshot_parses_the_rung_list() -> None:
    snapshot = snapshot_from_json(
        {
            "title": "Conveyor",
            "file": "LAD 3 (INC)",
            "rungs": ["XIC B3:0/0 OTE B3:0/1", "BST XIC B3:0/0 NXB XIO B3:0/1 BND"],
            "selected_rung": 1,
            "selected_instruction": 2,
            "dirty": True,
        }
    )
    assert snapshot.title == "Conveyor"
    assert snapshot.file_label == "LAD 3 (INC)"
    assert len(snapshot.rungs) == 2
    assert snapshot.rungs[0].text == "XIC B3:0/0 OTE B3:0/1"
    assert snapshot.selected_rung == 1
    assert snapshot.selected_instruction == 2
    assert snapshot.dirty


def test_a_missing_or_malformed_snapshot_still_has_a_default() -> None:
    snapshot = snapshot_from_json(None)
    assert snapshot.title == "Program"
    assert snapshot.file_label == "LAD 2 (main)"
    assert snapshot.rungs == ()
    assert not snapshot.dirty
