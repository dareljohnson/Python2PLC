"""The composition root: one document, or every reason there is not one.

The order of the three steps is the whole of this module's design, and each test
here is one of the three claims: nothing is written before `negotiate` has
decided, the frontend's warnings survive to the caller, and a refusal is an `Err`
that carries every diagnostic rather than only the first.
"""

import xml.etree.ElementTree as ET
from collections.abc import Mapping
from dataclasses import replace

from p2plc.build import BuildResult, build_target, routine_texts
from p2plc.diagnostics import DiagnosticSet, Err, Ok, warning
from p2plc.frontend.compiler import Compiled, compile_source
from p2plc.generators.base import Artifact
from p2plc.ir.needs import requirement_of
from p2plc.ir.program import Project
from p2plc.targets.base import ControllerFacts
from p2plc.targets.l5x import L5X, L5xTarget
from p2plc.targets.negotiate import negotiate

SOURCE = '''
from p2plc import BOOL, INPUT, OUTPUT, plc_program, routine, ST


@plc_program(name="Conveyor")
class Conveyor:
    start: BOOL = INPUT(di=0)
    motor: BOOL = OUTPUT(do=0)

    @routine(language=ST, doc="Follow the button")
    def run(self) -> None:
        self.motor = self.start
'''


def compiled() -> Compiled:
    """`Compiled` is Task 2's type and is not generic — it holds a `Project` and
    a `DiagnosticSet` — so the annotation is `Compiled`, not `Compiled[Project]`.
    Without it every call below is a `no-untyped-call` under the strict config,
    which is how six lines of test code become six gate errors."""
    result = compile_source(SOURCE, project_name="Conveyor")
    assert isinstance(result, Ok), result.diagnostics.items
    return result.value


def test_a_clean_program_builds_one_document() -> None:
    result = build_target(compiled(), "l5x")
    assert isinstance(result, Ok), result.diagnostics.items
    assert isinstance(result.value, BuildResult)
    assert result.value.artifact.name == "Conveyor.L5X"
    assert "<RSLogix5000Content" in result.value.artifact.text


def test_the_frontends_warnings_are_carried_through() -> None:
    """Spec §11: a build's diagnostics are the frontend's *and* the target's. A
    warning that stops at the frontend's edge is a warning nobody sees.

    The frontend emits no warning for this program — it emits none for any
    program in this cycle — so the left arm is populated here by hand. Without
    that, a `build_target` that dropped `compiled.diagnostics` entirely would
    pass this test, which made the merge's left half an assertion about an empty
    tuple rather than about the code. The right arm is still the two `W-CAP-013`
    warnings this program's two bound tags produce, so a build that dropped the
    target's half fails too.
    """
    program = compiled()
    injected = replace(
        program,
        diagnostics=DiagnosticSet((warning("W-SYN-001", "a frontend warning"),)),
    )
    problems = negotiate(requirement_of(injected.project), L5X)
    result = build_target(injected, "l5x")
    assert isinstance(result, Ok)
    assert list(result.value.diagnostics.items) == [
        *injected.diagnostics.items,
        *problems.items,
    ]


def test_the_targets_warnings_are_carried_too() -> None:
    """This program declares I/O, so `W-CAP-013` fires once per bound tag — and
    the document is still produced, because a warning is not a refusal."""
    result = build_target(compiled(), "l5x")
    assert isinstance(result, Ok)
    assert [d.code for d in result.value.diagnostics.warnings] == ["W-CAP-013", "W-CAP-013"]
    assert not result.value.diagnostics.has_errors()


def test_a_chassis_map_turns_an_io_tag_into_an_alias() -> None:
    """One mapped channel is bound; the other still warns and stays a base tag."""
    result = build_target(
        compiled(),
        "l5x",
        facts=ControllerFacts(io_aliases={"DI0": "Local:1:I.Data.0"}),
    )
    assert isinstance(result, Ok), result.diagnostics.items
    assert 'TagType="Alias" AliasFor="Local:1:I.Data.0"' in result.value.artifact.text
    assert [d.code for d in result.value.diagnostics.warnings] == ["W-CAP-013"]


def test_an_unknown_target_is_e_cap_004_and_nothing_is_written() -> None:
    result = build_target(compiled(), "no-such-controller")
    assert isinstance(result, Err)
    assert [d.code for d in result.diagnostics.items] == ["E-CAP-004"]


def test_a_refusal_carries_every_diagnostic_not_just_the_first() -> None:
    """Two I/O tags and a program that uses a conversion the target cannot
    spell: three things to say, and a caller that had to build twice to hear
    them all would build twice.

    Three, not one — which is why the refusal is asserted on `.errors` and not
    on `.items`: the same set also carries this program's two `W-CAP-013`, and
    `negotiate` reports those whether or not something else failed.
    """
    source = SOURCE.replace("self.motor = self.start", "self.motor = TO_INT(self.start) > 0")
    result = compile_source(source, project_name="Conveyor")
    assert isinstance(result, Ok), result.diagnostics.items

    class RefusesEveryFunction(L5xTarget):
        """The pack with `functions` emptied: everything else about it stands."""

        capabilities = replace(L5X.capabilities, functions=frozenset())

    failed = build_target(result.value, "l5x", target=RefusesEveryFunction())
    assert isinstance(failed, Err)
    assert [d.code for d in failed.diagnostics.errors] == ["E-CAP-003"]
    assert [d.code for d in failed.diagnostics.warnings] == ["W-CAP-013", "W-CAP-013"]


def test_nothing_is_written_before_negotiate_has_decided() -> None:
    """The order, as a test: a target whose `write` cannot run must never reach
    it when `negotiate` refused, so a caller that wrote first fails here rather
    than in a controller.

    `write` is overridden in a subclass rather than assigned over on an instance.
    A local class is the only shape that works: `write` is a method, and
    `target.write = never` is `method-assign` to `mypy` — the gate this task has
    to leave clean.
    """

    class NeverWrites(L5xTarget):
        """The pack, claiming no language it can write and unable to write one."""

        capabilities = replace(L5X.capabilities, languages=frozenset())

        def write(
            self,
            project: Project,
            texts: Mapping[tuple[str, str], str],
            facts: ControllerFacts,
        ) -> Artifact:
            raise AssertionError("write ran although negotiate refused")

    failed = build_target(compiled(), "l5x", target=NeverWrites())
    assert isinstance(failed, Err)
    assert [d.code for d in failed.diagnostics.errors] == ["E-CAP-002"]


def test_routine_texts_is_keyed_by_program_and_routine() -> None:
    """Two programs may each have a `run`, so a routine's name alone is not a
    key — and `Target.write` takes the mapping this returns."""
    texts = routine_texts(compiled().project, L5X)
    assert set(texts) == {("Conveyor", "run")}
    assert "motor := start;" in texts[("Conveyor", "run")]


def test_routine_texts_goes_through_the_targets_dialect() -> None:
    """The one thing this module must not do itself: rendering. It asks the
    generator, and the generator asks the dialect."""
    project = compiled().project
    iec = routine_texts(project, L5X)
    assert iec[("Conveyor", "run")].startswith("//")


# A TIME tag is the one type §7 does not refuse: its mapping row retypes the tag
# to `DINT` milliseconds and `W-CAP-012` is the record, so `negotiate`'s type loop
# must not refuse it — and the declared *value* is not a second question either.
# The IR holds a TIME in nanoseconds (`sim/memory.py`) and §7's row writes whole
# milliseconds, so the value is converted by `duration_ticks` — the one rounding
# rule, literally the call `negotiate` computes `W-CAP-011` with, so the warning
# and the file agree by construction rather than by two implementations being kept
# in step. The tests assert the converted *number*, not just the type: "not
# refused" is proved by the absent error, and "converted" only by the 250.
TIME_SOURCE = '''
from p2plc import BOOL, TIME, INTERNAL, plc_program, routine, ST


@plc_program(name="Timers")
class Timers:
    start: BOOL = INTERNAL(initial=False)
    {elapsed}

    @routine(language=ST, doc="Time nothing yet")
    def run(self) -> None:
        self.start = self.start
'''


def time_program(elapsed: str) -> Compiled:
    """The fixture above with the TIME tag's declaration supplied by the test.

    A hand-written source rather than a corpus case, because the point is the
    *declaration* and not the program: `INTERNAL()` is a tag with no initial
    value, which is a legal shape (`Review Focus` case 4), and
    `INTERNAL(initial=250_000_000)` is the same tag carrying one, in the unit the
    IR holds a TIME in — nanoseconds (`sim/memory.py`).
    """
    result = compile_source(TIME_SOURCE.format(elapsed=elapsed), project_name="Timers")
    assert isinstance(result, Ok), result.diagnostics.items
    return result.value


def test_a_time_tag_with_a_value_is_retyped_and_its_value_converted() -> None:
    """§7's mapping row, end to end: `| TimeType tag | DataType="DINT",
    milliseconds, with W-CAP-012 |`.

    Three claims in one build, and the third is the one that carries the weight:
    the tag is not refused (§7 retypes it, so there is no `E-CAP-003` beside the
    warning), the warning records that the type now belongs to the target, and
    `<Data>` carries **250** — the nanosecond value converted to whole
    milliseconds. An assertion on the type alone would pass for a writer that
    dropped 250000000 into a `DINT` field.
    """
    result = build_target(
        time_program("elapsed: TIME = INTERNAL(initial=250_000_000)"), "l5x"
    )
    assert isinstance(result, Ok), result.diagnostics.items
    assert not result.value.diagnostics.errors
    assert [d.code for d in result.value.diagnostics.warnings] == ["W-CAP-012"]
    root = ET.fromstring(result.value.artifact.text)
    tag = root.find("./Controller/Programs/Program/Tags/Tag[@Name='elapsed']")
    assert tag is not None
    assert tag.get("DataType") == "DINT"
    data_value = tag.find("./Data/DataValue")
    assert data_value is not None
    assert data_value.get("Value") == "250"


def test_a_time_tag_with_no_value_is_retyped_and_writes_no_value() -> None:
    """The same row with the declaration's value left out.

    Kept beside the test above because it is not a duplicate of it: `INTERNAL()`
    gives `Tag.initial is None`, and a declaration with no value must write an
    empty `<Data>` rather than a `DataValue` of some default — a writer that
    filled one in would satisfy every assertion above. The retype is the same
    one, and it is asserted here too so that the pair reads as one rule.
    """
    result = build_target(time_program("elapsed: TIME = INTERNAL()"), "l5x")
    assert isinstance(result, Ok), result.diagnostics.items
    assert not result.value.diagnostics.errors
    assert [d.code for d in result.value.diagnostics.warnings] == ["W-CAP-012"]
    root = ET.fromstring(result.value.artifact.text)
    tag = root.find("./Controller/Programs/Program/Tags/Tag[@Name='elapsed']")
    assert tag is not None
    assert tag.get("DataType") == "DINT"
    assert tag.find("./Data/DataValue") is None
