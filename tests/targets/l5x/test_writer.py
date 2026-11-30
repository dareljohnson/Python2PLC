"""The document: shape, names, escaping, and the two omissions.

Every assertion here is a claim from the manual's own structure pages or from
the real exported file, and the file is named where the claim's *spelling*
matters rather than its existence. Nothing asserts a byte-for-byte whole
document: that is the corpus's job (`tests/golden`), where a diff is readable.
"""

import xml.etree.ElementTree as ET
from dataclasses import replace
from typing import cast

import pytest

from p2plc.diagnostics import Ok
from p2plc.frontend.compiler import compile_source
from p2plc.generators.st import StGenerator
from p2plc.ir.program import CounterPreset, InitialValue, TimerPreset
from p2plc.ir.types import ArrayType, NumType, TimeType
from p2plc.targets.base import ControllerFacts
from p2plc.targets.l5x.capabilities import identifier
from p2plc.targets.l5x.dialect import LOGIX, duration_ticks
from p2plc.targets.l5x.writer import (
    SCHEMA_REVISION,
    SOFTWARE_REVISION,
    _counter_structure,
    _tag,
    _timer_structure,
    _value_element,
    artifact_name,
    document,
)

LONG_TAG = "a_very_long_tag_name_that_exceeds_forty_characters_one"

SOURCE = f'''
from p2plc import (
    BOOL, DINT, TIME, TON, TIMER,
    INPUT, OUTPUT, INTERNAL, RETAIN, plc_program, routine, ST,
)


E_Stop_Healthy: BOOL = INPUT(di=0, doc="Safety chain")
run_hours: DINT = RETAIN(initial=0)


@plc_program(name="Conveyor", doc="Conveyor start/stop")
class Conveyor:
    start_btn: BOOL = INPUT(di=1, doc="Start pushbutton")
    {LONG_TAG}: BOOL = INTERNAL(initial=False, doc="A name too long for Logix")
    run_motor: BOOL = OUTPUT(do=0)
    jam: TON = TIMER(preset=TIME(ms=250))

    @routine(language=ST, doc="Seal the button in")
    def latch(self) -> None:
        self.run_motor = self.start_btn
        self.{LONG_TAG} = self.start_btn
'''

# `jam` is declared here and deliberately never called. `TEXTS` below renders
# every routine through `LOGIX` at *module scope*, and a call is not renderable
# in either world this file runs in: `INVOCATIONS` is empty until Task 9 fills it
# from the notes, so `invoke`'s lookup raises `'TON' reached the dialect
# unspelled`; and once the row exists, `invoke` demands a feeder for every operand
# of it, which a call that passes only `IN` cannot supply. A raise at module scope
# is not one failing test but an uncollectable file. The declaration is what the
# timer-structure and tag tests need, and a rendered call inside the document is
# Task 9's dialect tests' and Task 15's corpus's to cover.

COMPILED = compile_source(SOURCE, project_name="Conveyor")
assert isinstance(COMPILED, Ok)
PROJECT = COMPILED.value.project

# The routine text the document carries, rendered through the *pack's* dialect —
# the same thing `build.py`'s `routine_texts` does at run time. `LOGIX.name` and
# `identifier` are one function (Task 11 asserts that identity), which is what
# makes the long-name test below a real question: the tag's `Name` attribute and
# the routine's reference go through the same rule or through two rules.
TEXTS = {
    (pou.name, routine.name): StGenerator().emit_routine(PROJECT, pou, routine, LOGIX)
    for pou in PROJECT.pous
    for routine in pou.routines
}


def rendered(facts: ControllerFacts | None = None) -> str:
    return document(PROJECT, TEXTS, facts or ControllerFacts())


def parsed(facts: ControllerFacts | None = None) -> ET.Element:
    """The document, parsed — which also proves it is well-formed."""
    return ET.fromstring(rendered(facts))


def test_the_root_declares_both_revisions() -> None:
    """`L5XContentNotSupportedNoVersion` is the SDK's name for content whose
    version cannot be determined, so a document without these is a named
    failure. E2 shows the spelling."""
    root = parsed()
    assert root.tag == "RSLogix5000Content"
    assert root.get("SchemaRevision") == SCHEMA_REVISION
    assert root.get("SoftwareRevision") == SOFTWARE_REVISION
    assert root.get("TargetType") == "Controller"
    assert root.get("ContainsContext") == "false"


def test_the_export_date_and_options_are_omitted() -> None:
    """§6: `ExportDate` would make every golden artifact nondeterministic, and
    nothing on this machine reads either attribute."""
    root = parsed()
    assert root.get("ExportDate") is None
    assert root.get("ExportOptions") is None


def test_the_controller_carries_use_target() -> None:
    root = parsed()
    controller = root.find("Controller")
    assert controller is not None
    assert controller.get("Use") == "Target"
    assert controller.get("Name") == "Conveyor"


def test_processor_type_is_omitted_when_unknown() -> None:
    """§6: never invent a controller the user may not own."""
    controller = parsed().find("Controller")
    assert controller is not None
    assert controller.get("ProcessorType") is None


def test_processor_type_is_written_when_given() -> None:
    controller = parsed(ControllerFacts(processor="1769-L33ER")).find("Controller")
    assert controller is not None
    assert controller.get("ProcessorType") == "1769-L33ER"


def test_the_component_order_is_the_manual_s_order() -> None:
    """E1 p.37-38 lists the components in order; `<Tags>` precedes `<Programs>`
    precedes `<Tasks>`. A reader of the diff sees it, and so does this."""
    controller = parsed().find("Controller")
    assert controller is not None
    assert [child.tag for child in controller] == ["Tags", "Programs", "Tasks"]


def test_a_controller_tag_is_in_the_controller_s_tags() -> None:
    controller = parsed().find("Controller")
    assert controller is not None
    names = [tag.get("Name") for tag in controller.findall("./Tags/Tag")]
    assert "E_Stop_Healthy" in names


def test_a_program_tag_is_in_the_program_s_tags() -> None:
    program = parsed().find("./Controller/Programs/Program")
    assert program is not None
    names = [tag.get("Name") for tag in program.findall("./Tags/Tag")]
    assert "start_btn" in names


def test_an_io_tag_records_its_channel_in_its_description() -> None:
    """§9: the channel cannot be derived into an `AliasFor`, so the intent goes
    where a person will find it — the tag's own description. `W-CAP-013` carries
    the same fact into the build log, and a log is not shipped with a controller.
    """
    tag = parsed().find("./Controller/Programs/Program/Tags/Tag[@Name='run_motor']")
    assert tag is not None
    assert "DO 0" in (tag.findtext("./Description") or "")


def test_a_mapped_channel_is_an_alias_without_the_unbound_note() -> None:
    """The user-supplied chassis address replaces the warning, not just the text.

    `run_motor` is DO 0 and `E_Stop_Healthy` is controller DI 0. Mapping only the
    output makes that tag an alias pointing at the address, with no `<Data>` of its
    own and no unbound note; the unmapped input keeps the base form and its note,
    so one map does not silence the other channel.
    """
    text = document(
        PROJECT,
        TEXTS,
        ControllerFacts(io_aliases={"DO0": "Local:1:O.Data.0"}),
    )
    root = ET.fromstring(text)
    alias = root.find("./Controller/Programs/Program/Tags/Tag[@Name='run_motor']")
    assert alias is not None
    assert alias.get("TagType") == "Alias"
    assert alias.get("AliasFor") == "Local:1:O.Data.0"
    assert alias.find("./Data") is None
    assert "emitted unbound" not in (alias.findtext("./Description") or "")

    unmapped = root.find("./Controller/Tags/Tag[@Name='E_Stop_Healthy']")
    assert unmapped is not None
    assert unmapped.get("TagType") == "Base"
    assert "emitted unbound" in (unmapped.findtext("./Description") or "")


def test_the_doc_comes_before_the_io_note() -> None:
    """Both sentences, the doc first: the description says what a tag
    is *for*, and the note about where it should have been bound comes after."""
    tag = parsed().find("./Controller/Programs/Program/Tags/Tag[@Name='start_btn']")
    assert tag is not None
    description = tag.findtext("./Description") or ""
    assert description.startswith("Start pushbutton")
    assert "DI 1" in description


def test_a_tag_with_no_io_and_no_doc_gets_no_description() -> None:
    """The note is not a substitute for a description, and a tag with neither
    gets no `<Description>` at all rather than an element that says nothing."""
    tag = parsed().find("./Controller/Programs/Program/Tags/Tag[@Name='jam']")
    assert tag is not None
    assert tag.find("./Description") is None


def test_a_controller_tag_with_io_is_noted_too() -> None:
    """The note is the *writer's* rule, not the program's: `E_Stop_Healthy` is a
    controller-scope tag and §9's reasoning does not care which scope a tag is
    in. A rule that only covered program tags would leave the tags most likely to
    be wired up unnoted."""
    tag = parsed().find("./Controller/Tags/Tag[@Name='E_Stop_Healthy']")
    assert tag is not None
    assert "DI 0" in (tag.findtext("./Description") or "")


def test_the_attributes_every_tag_carries() -> None:
    """§7's list, and nothing else: `Radix` is a display preference."""
    program = parsed().find("./Controller/Programs/Program")
    assert program is not None
    tag = program.find("./Tags/Tag[@Name='run_motor']")
    assert tag is not None
    assert tag.get("TagType") == "Base"
    assert tag.get("DataType") == "BOOL"
    assert tag.get("ExternalAccess") == "Read/Write"
    assert tag.get("Constant") == "false"
    assert tag.get("Radix") is None


def test_the_program_names_its_first_routine() -> None:
    """§6: a program whose task runs no main routine imports and does nothing."""
    program = parsed().find("./Controller/Programs/Program")
    assert program is not None
    assert program.get("MainRoutineName") == "latch"


def test_the_routine_is_st_and_its_lines_are_zero_based() -> None:
    routine = parsed().find("./Controller/Programs/Program/Routines/Routine")
    assert routine is not None
    assert routine.get("Name") == "latch"
    assert routine.get("Type") == "ST"
    lines = routine.findall("./STContent/Line")
    assert [line.get("Number") for line in lines] == [
        str(index) for index in range(len(lines))
    ]
    assert lines, "the routine emitted no lines at all"


def test_the_routine_doc_is_a_description_in_cdata() -> None:
    routine = parsed().find("./Controller/Programs/Program/Routines/Routine")
    assert routine is not None
    description = routine.find("./Description")
    assert description is not None
    assert "Seal the button in" in (description.text or "")


def test_one_task_schedules_every_program() -> None:
    """§6: a program no task schedules does not run. `CONTINUOUS` uppercase is
    the real file's spelling (E2) against the manual's prose (E1)."""
    tasks = parsed().find("./Controller/Tasks")
    assert tasks is not None
    task = tasks.find("./Task")
    assert task is not None
    assert task.get("Type") == "CONTINUOUS"
    names = [item.get("Name") for item in task.findall("./ScheduledPrograms/ScheduledProgram")]
    assert names == [pou.name for pou in PROJECT.pous]


def test_a_long_name_is_spelled_the_same_on_both_sides() -> None:
    """The one test this task exists for.

    A name appears as a `Name` attribute and again inside the CDATA routine
    text, and `identifier` is what both go through. If the two disagree the file
    imports and its routine reads a tag that does not exist — the failure that
    no structural check on either half alone would catch.
    """
    spelled = identifier(LONG_TAG)
    assert spelled != LONG_TAG
    text = rendered()
    assert f'Name="{spelled}"' in text
    assert f"self.{spelled} " in text or f"{spelled} :=" in text
    assert LONG_TAG not in text


def test_artifact_name_is_the_sanitized_controller_name() -> None:
    """§6: `<ControllerName>.L5X`, and the controller's name is sanitized like
    every other name — so the file on disk matches the `Name` inside it."""
    assert artifact_name(PROJECT) == "Conveyor.L5X"
    assert artifact_name(replace(PROJECT, name=LONG_TAG)) == f"{identifier(LONG_TAG)}.L5X"


def test_the_document_is_deterministic() -> None:
    """Two runs, byte for byte. The goldens depend on this and so does a
    reviewer reading a diff."""
    assert rendered() == rendered()
    assert rendered(ControllerFacts(processor="1769-L33ER")) == rendered(
        ControllerFacts(processor="1769-L33ER")
    )


def test_cdata_and_illegal_characters() -> None:
    """Hostile text in a *routine* must not break the document.

    A routine's text is the one kind of text the writer puts in a routine's
    `<Line>` CDATA, and all three hazards belong to the CDATA section rather than
    to an attribute: `&` and `<` are literal inside CDATA — which is why the
    ampersand is carried as `&` and not as `&amp;`; `_escape` is the attribute
    rule and does not reach here — and `]]>` would end the section early if
    `_cdata` did not split it. A non-ASCII character is carried as itself.
    `negotiate` has already refused the characters XML cannot carry at all, so
    what is left for this test is well-formedness and the round trip.
    """
    hostile = {
        ("Conveyor", "latch"): "A ]]> terminator & a <bracket> and a café",
    }
    text = document(PROJECT, hostile, ControllerFacts())
    root = ET.fromstring(text)  # and the whole document still parses
    joined = "".join(element.text or "" for element in root.iter("Line"))
    assert "terminator & a" in joined, "the ampersand was not carried literally"
    assert "<bracket>" in joined
    assert "café" in joined
    assert "café" in text
    # The mechanism, pinned rather than assumed: no attribute-style escaping was
    # applied to the routine's text, and the `]]>` the text ends on was split so
    # that it could not close the section it is inside.
    assert "&amp;" not in text
    assert "]]]]><![CDATA[>" in text


# A routine text that spans lines, which is an *ordinary* input rather than an
# exotic one: `generators/st.py` passes `routine.doc` straight to the dialect's
# `comment`, and Task 9's fix round 2 made that method emit the block form
# `(* … *)` for a text with a newline in it. So a two-line docstring produces a
# correct body whose comment spans two lines, and `_routine`'s `<Line>` splitting
# is the code that has to carry it.
#
# Three of these lines are chosen for what they would expose in a writer that
# handled them carelessly: a blank line (which a "drop the empty ones" writer
# would silently renumber past), a line indented the way a statement inside an IF
# is (which a trimming writer would flatten), and a line ending in spaces (which
# an `rstrip`ing writer would quietly change).
MULTI_LINE_LINES = (
    "First line.",
    "",
    "    indented, the way a statement inside an IF is",
    "(* a ]]> terminator & a café *)",
    "Fourth line, ending in two spaces.  ",
)
MULTI_LINE = "\n".join(MULTI_LINE_LINES)


def test_a_multi_line_routine_keeps_every_line_and_its_number() -> None:
    """The brief's hostile-text test feeds a *single* line, so a writer that
    dropped, merged, trimmed or renumbered lines would pass every other test in
    this file. Four things are pinned, each a way that writer could be wrong:

    the numbers are 0-based and contiguous with no gap; no line is collapsed,
    trimmed or dropped — the whole text round-trips through the `<Line>` elements,
    and the blank line is an *empty* `<Line>` rather than an absent one; the
    `]]>` is split on the line that carries it, so it cannot close the section it
    sits in; and the whole document still parses.
    """
    text = document(PROJECT, {("Conveyor", "latch"): MULTI_LINE}, ControllerFacts())
    root = ET.fromstring(text)  # and the whole document still parses
    routine = root.find("./Controller/Programs/Program/Routines/Routine")
    assert routine is not None
    lines = routine.findall("./STContent/Line")
    assert [line.get("Number") for line in lines] == [
        str(index) for index in range(len(MULTI_LINE_LINES))
    ]
    # No line collapsed, trimmed or dropped: the text round-trips, blank line and
    # all. A missing element would shorten this join, and a merged or trimmed one
    # would change it.
    assert "\n".join(line.text or "" for line in lines) == MULTI_LINE
    # The blank line is an *empty* `<Line>`, not an absent one — which is also why
    # its parsed text is `None` rather than `""`: an empty CDATA section carries
    # no character data at all, and ElementTree reports that as `None`.
    assert len(lines) == len(MULTI_LINE_LINES)
    assert (lines[1].text or "") == ""
    # The `]]>` is inside the section, and split where it sits.
    carried = text.split('<Line Number="3">', 1)[1].split("</Line>", 1)[0]
    assert "]]]]><![CDATA[>" in carried


# A routine text that ends in a newline, which is what every routine this project
# generates is: `StGenerator.emit_routine` returns `"\n".join(statements) + "\n"`,
# so the trailing newline is a *separator* and not a line. Splitting on it without
# removing it first answers with one more element than the text has lines — the
# phantom `<Line Number="N">` holding nothing that the corpus documents used to
# carry, numbered past the last line the routine has.
#
# The blank line is second and not last, which is the half of the rule that is not
# about the trailing newline: it must survive as an empty `<Line>` in the middle,
# so the text still round-trips and nothing after it is renumbered.
TRAILING_NEWLINE_LINES = (
    "First line.",
    "",
    "Third line.",
)
TRAILING_NEWLINE = "\n".join(TRAILING_NEWLINE_LINES) + "\n"


def test_a_trailing_newline_does_not_become_a_line() -> None:
    """The phantom element, which no other test in this file can see.

    A text ending in a newline has no line after that newline, so a splitter that
    answers with the empty string following it manufactures a `<Line>` the routine
    does not have — and every generated routine ends in one, so the element count
    is one more than the line count for the whole corpus. The rule is one element
    per line *of the text*, and the round trip is therefore the text with a single
    trailing newline removed: the newline is the separator between lines, and the
    text does not end in an empty line.

    Three things are pinned, each a way a writer could be wrong in the other
    direction: the count and the numbers; the round trip, which a writer that
    dropped the *interior* blank line would also shorten; and that blank line
    being an empty element that is not the last one.
    """
    text = document(PROJECT, {("Conveyor", "latch"): TRAILING_NEWLINE}, ControllerFacts())
    root = ET.fromstring(text)  # and the whole document still parses
    routine = root.find("./Controller/Programs/Program/Routines/Routine")
    assert routine is not None
    lines = routine.findall("./STContent/Line")
    assert len(lines) == len(TRAILING_NEWLINE_LINES), (
        f"{len(lines)} <Line> elements for a {len(TRAILING_NEWLINE_LINES)}-line text: "
        f"{[line.text for line in lines]}"
    )
    assert [line.get("Number") for line in lines] == [
        str(index) for index in range(len(TRAILING_NEWLINE_LINES))
    ]
    # And the text has a trailing newline at all, so the splitter was exercised.
    assert TRAILING_NEWLINE.endswith("\n")
    expected = TRAILING_NEWLINE[:-1]
    assert "\n".join(line.text or "" for line in lines) == expected
    # The blank line survived as an empty element, and it is not the last: the
    # `Number` before the end is the one that would disappear with it.
    assert (lines[1].text or "") == ""
    assert lines[-1].get("Number") == str(len(TRAILING_NEWLINE_LINES) - 1)
    assert (lines[-1].text or "") == TRAILING_NEWLINE_LINES[-1]


def test_a_line_separator_inside_a_literal_is_not_a_line_break() -> None:
    """`str.splitlines()` is wider than the separator the generator emits.

    It also splits on `U+0085`, `U+2028` and `U+2029`. Each is an ordinary
    character in a string literal — no rule here refuses it, and the L5X escaping
    passes it through — so a writer that split on it would *delete* the character
    from the user's program while emitting a well-formed document. The three are
    pinned together because they are the whole reachable set: everything below
    `U+0020` is escaped by the dialect before the writer sees it.
    """
    next_line = chr(0x0085)
    line_separator = chr(0x2028)
    paragraph_separator = chr(0x2029)
    text = f"a{next_line}b{line_separator}c{paragraph_separator}d\nsecond line\n"
    root = ET.fromstring(document(PROJECT, {("Conveyor", "latch"): text}, ControllerFacts()))
    routine = root.find("./Controller/Programs/Program/Routines/Routine")
    assert routine is not None
    lines = routine.findall("./STContent/Line")
    assert [line.get("Number") for line in lines] == ["0", "1"]
    assert [line.text for line in lines] == [
        f"a{next_line}b{line_separator}c{paragraph_separator}d",
        "second line",
    ]


def test_a_routine_with_no_text_still_gets_a_routine_element() -> None:
    """`texts` is keyed by `(program, routine)` and a caller that omits a key is
    a caller bug, not a user's — but the document must still be well-formed and
    still name the routine, or `MainRoutineName` would point at nothing."""
    root = ET.fromstring(document(PROJECT, {}, ControllerFacts()))
    routine = root.find("./Controller/Programs/Program/Routines/Routine")
    assert routine is not None
    assert routine.get("Name") == "latch"
    # No text is no line, not one empty line: `"".split("\n")` would answer with
    # one element, and an empty `<Line>` would be a line the routine does not have.
    assert routine.findall("./STContent/Line") == []


def test_every_emitted_name_is_a_legal_identifier() -> None:
    """The invariant behind the attribute test above: walk every `Name`, and
    every one of them must already be what `identifier` would make of it."""
    root = parsed()
    for element in root.iter():
        name = element.get("Name")
        if name is not None:
            assert identifier(name) == name, (element.tag, name)
    assert len(list(root.iter())) > 8, "the walk found almost nothing to check"


def test_a_timer_tag_is_a_timer_structure() -> None:
    """RM003K p.116: a TONR is an `FBD_TIMER` structure, not an AOI or a ladder TIMER.

    The structured-text instruction takes that structure as its only operand, so
    the tag's `DataType` is the manual's type name.
    """
    tag = parsed().find("./Controller/Programs/Program/Tags/Tag[@Name='jam']")
    assert tag is not None
    assert tag.get("DataType") == "FBD_TIMER"


def test_the_preset_is_written_where_the_warning_rounds() -> None:
    """The preset path holds the same number `W-CAP-011` announces.

    `_timer_structure` is the only writer of an `FBD_TIMER`'s `PRE`, and `PRE` is a
    count in the pack's base — so it counts with `duration_ticks`, the same call
    `negotiate` rounds with. A floor of this function's own would put `2` in the
    file for a 2_500_000 ns preset whose warning named 3 ms, and the fixture
    above could not catch that: its preset is an exact 250 ms.
    """
    for ns in (250_000_000, 1_500_000, 2_500_000):
        assert f'Value="{duration_ticks(ns)}"' in _timer_structure(TimerPreset(ns=ns)), ns


def test_a_counter_structure_writes_its_preset_unrounded() -> None:
    """`_counter_structure` writes the `FBD_COUNTER` shape and its raw preset.

    Three things are pinned: the structure's name (RM003K p.136 calls a CTUD's
    operand an `FBD_COUNTER`), the member's name (the table's key, read from the
    table), and the preset going in **raw** — the whole difference between the
    timer and counter structures, because a counter's `PRE` is a count and not a
    duration, so `duration_ticks` must not touch it. The fixture is chosen so the
    two answers differ, or a rounding writer would pass this test as well.
    """
    preset = CounterPreset(value=2_500_000)
    assert duration_ticks(preset.value) != preset.value, "this fixture cannot tell the two apart"
    assert _counter_structure(preset) == (
        '<Structure DataType="FBD_COUNTER">'
        '<DataValueMember Name="PRE" DataType="DINT" Value="2500000"/>'
        "</Structure>"
    )


def test_an_array_tag_writes_its_dimensions_and_each_element() -> None:
    """The array branch is unreachable from the frontend today — `grep -rn
    "ArrayType(" src/` finds only the class definition, so nothing constructs one
    — and the brief mandates it while carrying no test for it. It is pinned
    because it is the writer's contract, not because a user can reach it: the
    `<Array>` shape and its `Dimensions`, the per-element recursion in order, a
    `TIME` element rounded by `duration_ticks` exactly as a scalar is, and the
    `AssertionError` that documents the invariant a malformed IR would break.

    The `cast`s are not test scaffolding. `Tag.initial` is typed
    `InitialValue = bool | int | float | str | TimerPreset | CounterPreset`,
    which has **no sequence member**, so no `Tag` can legally carry the value this
    branch exists to render and `mypy .` rejects the fixture without them. The
    writer expects a `Sequence` and the IR's own type forbids one; that gap is
    carried to the final review, and `ir/` is not this task's to change.
    """
    tag = replace(
        PROJECT.pous[0].tags[0],
        name="readings",
        type=ArrayType(element=NumType("DINT", bits=32, signed=True), length=3),
        initial=cast(InitialValue, [1, 2, 3]),
        io=None,
        doc=None,
    )
    root = ET.fromstring(_tag(tag))
    assert root.get("Dimensions") == "3"
    array = root.find("./Data/Array")
    assert array is not None
    assert array.get("DataType") == "DINT"
    assert array.get("Dimensions") == "3"
    assert [(item.get("Index"), item.get("Value")) for item in array] == [
        ("[0]", "1"),
        ("[1]", "2"),
        ("[2]", "3"),
    ]

    # An element recurses through the same `_value_text` a scalar does, so a TIME
    # element is a `DINT` count of whole milliseconds: 1_500_000 ns is 1.5 ms and
    # quantizes away from zero to 2, where the raw nanoseconds would be written.
    durations = ET.fromstring(
        _tag(
            replace(
                tag,
                name="durations",
                type=ArrayType(element=TimeType(), length=2),
                initial=cast(InitialValue, [250_000_000, 1_500_000]),
            )
        )
    )
    time_elements = durations.find("./Data/Array")
    assert time_elements is not None
    assert time_elements.get("DataType") == "DINT"
    assert [item.get("Value") for item in time_elements] == ["250", "2"]
    assert duration_ticks(1_500_000) == 2, "the fixture cannot tell rounding from truncation"

    # The invariant the `AssertionError` documents, so a malformed IR fails loudly
    # here rather than writing an `<Array>` with no elements in it.
    with pytest.raises(AssertionError, match="an array's initial value is a sequence"):
        _value_element(tag.type, 5, tag.name)


def test_the_document_parses_with_the_standard_parser() -> None:
    """The self-check the writer runs is this one, so a writer that emits
    something `ElementTree` rejects fails here rather than at import."""
    ET.fromstring(rendered())
