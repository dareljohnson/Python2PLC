"""The ladder editor's parsing and round-tripping, tested without a window."""

from __future__ import annotations

from p2plc.gui.ladder_editor import (
    BRANCHES,
    Instruction,
    LadderFile,
    ladder_files_text,
    palette_entry,
    parse_rung,
    parse_rungs,
    rungs_text,
    short_rung,
)


def test_ladder_files_label_the_main_and_subroutine_files() -> None:
    assert LadderFile(None, "main").label == "LAD 2 (main)"
    assert LadderFile(3, "INC").label == "LAD 3 (INC)"


def test_ladder_files_save_in_the_artifact_layout() -> None:
    files = [
        LadderFile(None, "main", parse_rungs(["XIC B3:0/0 OTE B3:0/1"])),
        LadderFile(3, "inc", parse_rungs(["SBR OTE B3:0/2", "RET"])),
    ]
    text = ladder_files_text(files)
    assert (
        "ASCII Edit Mode (paste one line per rung):\nXIC B3:0/0 OTE B3:0/1"
        in text
    )
    assert "Subroutine program files" in text
    assert "LAD 3 (inc):\nSBR OTE B3:0/2\nRET" in text


def test_a_rung_is_split_into_mnemonic_groups() -> None:
    rung = parse_rung("XIC I:0.0/0 BST XIC B3:0/0 NXB XIO B3:0/1 BND OTE B3:0/2")
    assert [(item.mnemonic, item.operands) for item in rung.instructions] == [
        ("XIC", ["I:0.0/0"]),
        ("BST", []),
        ("XIC", ["B3:0/0"]),
        ("NXB", []),
        ("XIO", ["B3:0/1"]),
        ("BND", []),
        ("OTE", ["B3:0/2"]),
    ]
    assert set(BRANCHES) == {"BST", "NXB", "BND"}


def test_an_unknown_mnemonic_still_round_trips() -> None:
    text = "FUTURE 12 A B OTE B3:0/0"
    rung = parse_rung(text)
    assert rung.instructions[0] == Instruction("FUTURE", ["12", "A", "B"])
    assert rung.text == text


def test_operands_that_are_not_uppercase_words_stay_with_their_instruction() -> None:
    rung = parse_rung("TON T4:0 0.01 10 0 OTE B3:0/0")
    assert rung.instructions[0].mnemonic == "TON"
    assert rung.instructions[0].operands == ["T4:0", "0.01", "10", "0"]
    assert rung.instructions[1].mnemonic == "OTE"


def test_a_leading_operand_is_ignored_rather_than_invented() -> None:
    rung = parse_rung("B3:0/0 XIC B3:0/0")
    assert [item.mnemonic for item in rung.instructions] == ["XIC"]


def test_parse_rungs_skips_empty_rungs_and_text_round_trips() -> None:
    rungs = parse_rungs(["XIC B3:0/0 OTE B3:0/1", "", "TON T4:0 0.01 10 0"])
    assert len(rungs) == 2
    assert rungs_text(rungs) == "XIC B3:0/0 OTE B3:0/1\nTON T4:0 0.01 10 0"


def test_palette_entries_are_parseable() -> None:
    for _heading, entries in (
        ("Contacts", (("XIC", "XIC B3:0/0"),)),
        ("Coils", (("OTE", "OTE B3:0/0"),)),
    ):
        for _name, text in entries:
            assert palette_entry(text).text == text


def test_short_rung_ellipsizes_long_text() -> None:
    rung = parse_rung("XIC B3:0/0 OTE B3:0/1")
    assert short_rung(rung, limit=10).endswith("…")
    assert short_rung(rung, limit=100) == rung.text
