"""The pure parts of the Starter Lite project builder."""

from __future__ import annotations

from p2plc.rockwell.starter_lite import _program_file_name


def test_a_program_file_name_is_uppercase_and_at_most_eight_characters() -> None:
    assert _program_file_name("inc") == "INC"
    assert _program_file_name("feed_conveyor") == "FEED_CON"


def test_a_name_with_no_letters_or_digits_still_has_something_to_enter() -> None:
    assert _program_file_name("---") == "SUB"
