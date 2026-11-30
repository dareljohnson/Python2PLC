"""The Logix spellings, and the evidence rule that keeps them honest.

Three groups, in this order: the evidence rule, the bindings to the capability
table, and the behaviour. Reaching this module with a construct the negotiation
refused is *this project's* bug, not a user's, so the behaviour tests assert an
exception rather than a fallback — a silent fallback would put a wrong
identifier in a file that imports.
"""

import re

import pytest

from p2plc.dsl.stdlib import FB_PARAM_TYPES
from p2plc.generators.dialect import format_time
from p2plc.ir.needs import LiteralKind
from p2plc.ir.program import CounterPreset, TimerPreset
from p2plc.targets.l5x.capabilities import CAPABILITIES, REFUSALS, identifier
from p2plc.targets.l5x.dialect import (
    COMMENT,
    COMMENT_BLOCK,
    CONVERSIONS,
    DURATION,
    INVOCATIONS,
    LITERALS,
    LOGIX,
    MEMBERS,
    PRESET_BLOCKS,
    Spelling,
    duration_ticks,
)
from p2plc.targets.l5x.writer import STRUCT_MEMBERS, STRUCT_TYPES


def invocation_as_spelling(name: str) -> Spelling:
    """An invocation read as a `Spelling`, so the citation rule covers it too."""
    rule = INVOCATIONS[name]
    return Spelling(f"{name}->{rule.call_name}", rule.source)


def duration_as_spelling() -> Spelling:
    assert DURATION is not None
    return Spelling(DURATION.template, DURATION.source)


# A source has to be a citation: a publication and a page ("RM014D p.221"), a
# publication alone where the row came from the whole document, or the real
# exported file ("test.L5X" / E2). Everything this project has measured so far
# is one of those, so anything else is a row somebody meant to fill in later.
# The page range's dash is taken from `chr`, not written here: the notes cite
# ranges with an en dash, and `ruff`'s RUF001 refuses a non-ASCII dash in a
# string. The pattern is otherwise unchanged, so it matches the same citations.
EN_DASH = chr(0x2013)
_CITATION = re.compile(
    rf"\b(?:p\.\s?\d+|\d+\s?{EN_DASH}\s?\d+|E\d|RM\d+|PM\d+|test\.L5X)\b"
)


def every_spelling() -> list[tuple[str, Spelling]]:
    """Every table entry, each named so a failure says which row is wrong."""
    found = [("comment", COMMENT)]
    found += [(f"invocation {name}", invocation_as_spelling(name)) for name in INVOCATIONS]
    found += [(f"conversion {name}", rule) for name, rule in CONVERSIONS.items()]
    found += [(f"literal {kind.value}", rule) for kind, rule in LITERALS.items()]
    for fb_name, members in MEMBERS.items():
        found += [(f"{fb_name}.{name}", rule) for name, rule in members.items()]
    if DURATION is not None:
        found.append(("duration", duration_as_spelling()))
    return found


def test_every_spelling_cites_its_source() -> None:
    """A spelling nobody measured is a guess, and §8 forbids mapping by inference.

    The rule is *positive*: a source has to name a publication and a page, or the
    real file it came from. A test that only rejected the word "open" would pass a
    filler — `"TODO"`, `"unmeasured"`, `"see the notes"` — and a filler is the same
    guess with a citation-shaped hole in it. `COMMENT`'s source was `"unmeasured"`
    until Task 1's comment row was transcribed here, and this test was red until it
    was, which is the point: an owed row is reported by the suite rather than by a
    reviewer having to notice.
    """
    for name, rule in every_spelling():
        assert not rule.source.lower().startswith("open"), (
            f"{name} is spelled {rule.text!r} from an open row: an open row is "
            f"refused by name, not guessed"
        )
        assert _CITATION.search(rule.source), (
            f"{name}'s source {rule.source!r} is not a citation: name the "
            f"publication and the page, or the real file, rather than saying where "
            f"to go and look"
        )


def test_every_block_the_dialect_spells_is_claimed() -> None:
    """One direction: a spelling the capability table does not claim would never
    be reached, because `negotiate` refuses the call first."""
    assert frozenset(INVOCATIONS) <= CAPABILITIES.blocks


def test_every_claimed_block_is_spelled() -> None:
    """The other direction. `blocks` and `INVOCATIONS` are two tables in two
    files, and this pair of tests is the only place they are compared."""
    assert CAPABILITIES.blocks <= frozenset(INVOCATIONS)


def test_no_claimed_block_is_also_refused() -> None:
    assert not (CAPABILITIES.blocks & frozenset(REFUSALS))


def test_every_conversion_the_dialect_has_is_claimed() -> None:
    assert frozenset(CONVERSIONS) <= CAPABILITIES.functions


def test_every_claimed_function_is_spelled() -> None:
    """The other direction, and the one the brief originally lacked: a function
    the capability table claims must have a row here, or `function` raises on a
    program the pack promised to express."""
    assert CAPABILITIES.functions <= frozenset(CONVERSIONS)


def test_the_literal_kinds_are_partitioned() -> None:
    """`LITERALS` and `unspellable_literals` split the five kinds between them,
    with nothing in both and nothing in neither."""
    spelled = frozenset(LITERALS)
    assert spelled & CAPABILITIES.unspellable_literals == frozenset()
    assert spelled | CAPABILITIES.unspellable_literals == frozenset(LiteralKind)


def test_members_are_namespaced_by_their_block() -> None:
    """`Q` means one thing on a timer and another on a counter, so a member is
    only spellable in the context of the block it belongs to."""
    for fb_name, members in MEMBERS.items():
        assert fb_name in INVOCATIONS, f"{fb_name} has members but no invocation form"
        for name, rule in members.items():
            assert rule.text.strip(), (fb_name, name)


def test_every_setting_names_a_member_its_structure_has() -> None:
    """The IR's parameter names on the left, the manual's members on the right.

    A setting that names a parameter the block does not take is a row the
    frontend cannot reach; one that names a member the structure does not have is
    a routine that will not compile. Both are failures here rather than in a
    controller.
    """
    for fb_name, rule in INVOCATIONS.items():
        assert rule.call_name, fb_name
        members = STRUCT_MEMBERS[STRUCT_TYPES[fb_name]]
        assert rule.settings, fb_name
        for parameter, member in rule.settings.items():
            assert parameter in FB_PARAM_TYPES[fb_name], (fb_name, parameter)
            assert member in members, (fb_name, parameter, member)


def test_a_preset_is_written_even_though_a_time_literal_is_not() -> None:
    """The two halves are separate: no `T#…` literal, but a `PRE` count.

    `DURATION` is `None` because neither manual evidences a TIME literal for this
    target, so a TIME value in an expression is refused. A preset is a DINT count
    in milliseconds (RM003K p.116) and is written by `prologue` before the call.
    """
    assert DURATION is None
    assert LiteralKind.TIME in CAPABILITIES.unspellable_literals
    assert CAPABILITIES.blocks & PRESET_BLOCKS
    for block in PRESET_BLOCKS & CAPABILITIES.blocks:
        assert LOGIX.prologue(block, "t", TimerPreset(ns=5_000_000_000)) == "t.PRE := 5000"
    assert LOGIX.prologue("CTU", "c", CounterPreset(value=5)) == "c.PRE := 5"


def test_duration_ticks_counts_on_the_time_base_in_every_world() -> None:
    """The one rounding rule, pinned to numbers a reader can check by hand.

    `duration_ticks` reads the capability table and never `DURATION`, so a TIME
    literal having no spelling does not stop a preset from counting.
    `quantize` rounds half away from zero, which is why 1_500_000 ns on this
    pack's 1 ms base is 2 ticks and -1_500_000 ns is -2.
    """
    assert CAPABILITIES.time_base_ns == 1_000_000
    for ns, ticks in (
        (0, 0),
        (1_400_000, 1),
        (1_500_000, 2),
        (2_500_000, 3),
        (-1_500_000, -2),
        (5_000_000_000, 5000),
    ):
        assert duration_ticks(ns) == ticks, ns


def test_a_preset_rounds_once_and_the_warning_agrees() -> None:
    """`quantize` is the only rounding rule, and `prologue` applies it.

    The alternative — flooring where the value is written — disagrees with
    `W-CAP-011` for every duration in the upper half of a tick: on a 1 ms base the
    warning announces 3_000_000 ns for a 2_500_000 ns preset, and a floor where
    the value is written would put 2 in the document while the warning had said
    3.
    """
    for ns in (0, 1, 999_999, 1_000_000, 1_400_000, 1_500_000, 2_500_000, 5_000_000_000):
        assert LOGIX.prologue("TON", "jam", TimerPreset(ns=ns)) == (
            f"jam.PRE := {duration_ticks(ns)}"
        ), ns
    assert LOGIX.prologue("TON", "jam", TimerPreset(ns=2_500_000)) == "jam.PRE := 3"


def test_a_timer_call_sets_the_enable_and_then_invokes_tonr() -> None:
    """RM003K p.119: the enable is a member assignment, the call takes the tag."""
    assert LOGIX.invoke("TON", "jam", (("IN", "start"),)) == (
        "jam.TimerEnable := start; TONR(jam)"
    )


def test_a_counter_call_sets_its_inputs_and_invokes_ctud() -> None:
    assert LOGIX.invoke("CTU", "c", (("CU", "x"), ("R", "y"))) == (
        "c.CUEnable := x; c.Reset := y; CTUD(c)"
    )


def test_an_edge_call_sets_the_input_bit_and_invokes_the_oneshot() -> None:
    """RM003K pp.98, 101: OSRI/OSFI take InputBit and publish OutputBit."""
    assert LOGIX.invoke("R_TRIG", "e", (("CLK", "pulse"),)) == (
        "e.InputBit := pulse; OSRI(e)"
    )
    assert LOGIX.invoke("F_TRIG", "e", (("CLK", "pulse"),)) == (
        "e.InputBit := pulse; OSFI(e)"
    )


def test_members_map_to_the_manuals_names() -> None:
    """The behaviour rows: a done bit is `Q`, an accumulator is `CV`, a one-shot
    output is `Q`. The units and the comparison outputs are not mapped."""
    assert LOGIX.member("TON", "jam", "Q") == "jam.DN"
    assert LOGIX.member("TOF", "jam", "Q") == "jam.DN"
    assert LOGIX.member("CTU", "c", "Q") == "c.DN"
    assert LOGIX.member("CTU", "c", "CV") == "c.ACC"
    assert LOGIX.member("R_TRIG", "e", "Q") == "e.OutputBit"
    assert LOGIX.member("F_TRIG", "e", "Q") == "e.OutputBit"


def test_the_dialect_names_a_tag_exactly_as_the_target_does() -> None:
    """One rule, two entry points. `W-CAP-014` compares them, so they are the
    same function, and this test is what says so out loud."""
    for raw in ("1st_scan", "sealed*", "flow-a", "E_Stop_Healthy"):
        assert LOGIX.name(raw) == identifier(raw)


def test_the_comment_form_places_the_text() -> None:
    assert LOGIX.comment("why") == COMMENT.text.format(text="why")


def test_a_comment_of_one_line_keeps_the_line_form() -> None:
    """`//` is the form this pack wants wherever it fits — a note at the end of a
    statement's own line — so a one-line text must not drift to the block form as
    a side effect of that form existing."""
    assert LOGIX.comment("why") == "// why"


def test_a_comment_that_spans_lines_uses_the_block_form() -> None:
    """`//` runs to the end of its line, so a text spanning lines in that form
    would put everything after its first newline into the routine body as code.
    The newline has to fall *inside* the comment, which is what the exact
    rendering below pins; the carriage-return line ending is the same branch,
    since a text is split by either."""
    assert LOGIX.comment("first\nsecond") == "(* first\nsecond *)"
    assert LOGIX.comment("first\rsecond") == "(* first\rsecond *)"


def test_a_block_comment_cannot_be_closed_by_the_text_it_carries() -> None:
    """A text holding `*)` would end the comment early and leave the rest of the
    text as code after it, so the pair is spaced apart. A `//` needs no such
    treatment in either form. This is the whole reason the block form is not a
    bare substitution of the text into the braces."""
    assert LOGIX.comment("stop *) here\nsecond") == "(* stop * ) here\nsecond *)"


def test_a_slash_slash_in_the_text_is_not_escaped_in_either_form() -> None:
    """Inside a block comment `//` is inert, and inside a line comment it is inert
    too — the comment is already running to the end of its line — so escaping it
    would change the text for nothing."""
    assert LOGIX.comment("see // the notes") == "// see // the notes"
    assert LOGIX.comment("see // the notes\nand more") == "(* see // the notes\nand more *)"


def test_the_single_line_comment_row_cannot_drift() -> None:
    """`COMMENT` is the row the tests above and later tasks cite by name, so its
    meaning has to survive a second form arriving beside it: the text stays the
    `//` form it was, and both forms keep the one citation they were read from
    rather than the block form acquiring evidence of its own."""
    assert (COMMENT.text, COMMENT.source) == ("// {text}", "PM007 p.10, p.33")
    assert COMMENT_BLOCK.source == COMMENT.source


@pytest.mark.parametrize(
    ("value", "rendered"),
    [
        ("a$b", "'a$$b'"),
        ("it's", "'it$'s'"),
        ("a\nb", "'a$Nb'"),
        ("a\rb", "'a$Rb'"),
        ("a\tb", "'a$Tb'"),
        ("a\fb", "'a$Pb'"),
        ("a\x01b", "'a$01b'"),
    ],
    ids=["dollar", "quote", "newline", "return", "tab", "form-feed", "control"],
)
def test_a_string_escapes_by_the_two_character_table(value: str, rendered: str) -> None:
    """One case per row of PM007 p.13's escape table, each asserted by the whole
    literal it renders — the quotes of the `STRING` row included, because the
    point is the text a controller would receive and not the escaping alone.

    The last case is the page's other rule, `$` and two hexadecimal characters
    (`'$0A'` is its example), and it is `\\x01` rather than `\\x0a` on purpose:
    the newline has a row of its own above it, and the fallback is what covers
    the code points no row names.
    """
    assert LOGIX.literal(value) == rendered


def test_the_manuals_own_example_for_a_string_holding_a_quote() -> None:
    """PM007 p.13 prints `'$''` as the string of length one holding the single
    quote, and that is what this renders — not the `''''` a reader might expect
    from IEC or from doubling the quote."""
    assert LOGIX.literal("'") == "'$''"


def test_a_string_with_nothing_to_escape_is_unchanged() -> None:
    """The table is exhaustive, not a filter: a character it has no row for is
    written as it stands rather than escaped into something the controller would
    read as a different character."""
    assert LOGIX.literal("valve 5") == "'valve 5'"
    assert LOGIX.literal("é") == "'é'"
    assert LOGIX.literal("\xa0") == "'\xa0'"


def test_a_member_of_a_non_block_is_spelled_as_it_stands() -> None:
    """An empty `fb_name` is the nested-structure case, and is not a lookup."""
    assert LOGIX.member("", "recipe.speed", "raw") == "recipe.speed.raw"


def test_a_member_of_a_block_that_has_none_raises() -> None:
    """`negotiate` refuses it first; reaching here is our bug. The tempting
    wrong answer is to fall through and spell `t.Q` because it looks plausible."""
    with pytest.raises(AssertionError):
        LOGIX.member("NOPE", "t1", "Q")


def test_an_unspelled_block_raises() -> None:
    with pytest.raises(AssertionError):
        LOGIX.invoke("NOPE", "n1", (("IN", "x"),))


def test_an_unspelled_function_raises_rather_than_passing_through() -> None:
    """The failure mode this catches is the quiet one: an IEC name passed
    through unchanged looks right in a diff and is wrong on a controller."""
    with pytest.raises(AssertionError):
        LOGIX.function("NOPE_TO_BOOL", ("x",))


def test_the_iec_dialect_is_untouched() -> None:
    """The IEC spelling of a duration is what makes the `.st` goldens byte-exact,
    and this task is not allowed to move them."""
    assert format_time(5_000_000_000) == "T#5s"
