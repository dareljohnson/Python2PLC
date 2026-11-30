"""What a program needs of a target, derived from the IR alone."""

from p2plc.diagnostics import Ok
from p2plc.frontend.compiler import compile_source
from p2plc.ir.needs import LiteralKind, NameKind, Requirement, TimeUseKind, requirement_of
from p2plc.ir.nodes import SourceSpan
from p2plc.ir.program import Language, Pou, PouKind, Project
from p2plc.ir.types import IEC_DINT

# `Pou.span` is required, so a POU built from the IR rather than from source still
# needs a real one: `span=None` is a mypy error in a strict repo.
EMPTY_SPAN = SourceSpan("empty.py", 1, 1, 1, 6)

SOURCE = '''
from p2plc import (
    BOOL, DINT, INT, TIME, TON, TIMER, INPUT, INTERNAL, RETAIN,
    plc_program, routine, ST,
)


speed: DINT = INTERNAL(initial=0)
sealed: BOOL = RETAIN(initial=False)


@plc_program
class Conveyor:
    start: BOOL = INPUT(di=0)
    motor: BOOL = INTERNAL(initial=False)
    count: INT = INTERNAL(initial=0)
    delay: TIME = INTERNAL(initial=0)
    jam: TON = TIMER(preset=TIME(s=5))

    @routine(language=ST)
    def run(self) -> None:
        self.jam(IN=self.start, PT=TIME(ms=250))
        self.motor = self.jam.Q & ~self.start
        if self.motor & True:
            self.count = self.count + 1
'''

# Every shape above is the accepted DSL, measured against the real compiler:
# `compile_source(SOURCE, project_name="Conveyor")` is `Ok`. Every declaration in
# it is load-bearing for a test below — the TON instance (NEED.blocks, and the
# FbInstanceType in NEED.types, which is there because the instance *is* the
# structure the document declares, not because a target has to spell it:
# `negotiate`'s type loop skips an `FbInstanceType` on purpose, and the block —
# `NEED.blocks` — is the fact a target must be able to express), the TIME
# tag (the only route to a TAG-kind time use, because a tag's own type is what
# produces one), the INPUT tag (nonzero NEED.io_tags), the RETAIN tag, the DINT
# in NEED.types, two controller-scoped tags (a CONTROLLER name with an empty
# scope, and the project's name, which is the one name written nowhere in the
# source), and a BOOL literal plus a NUMBER literal in the *body* — a tag's
# initializer is not a LiteralUse.
#
# The accepted forms are the ones tests/golden/*/program.py uses: an annotation
# and an initializer on every tag, INPUT(di=…), INTERNAL(initial=…),
# RETAIN(initial=…), TIMER(preset=TIME(…)), and `&`/`|`/`~` rather than
# `and`/`or`/`not` (E-SYN-010/E-SYN-011). A controller-scoped tag is referenced
# bare; `Conveyor.` in front of one is E-TYP-052.


def need_of(source: str = SOURCE) -> Requirement:
    compiled = compile_source(source, project_name="Conveyor")
    assert isinstance(compiled, Ok)
    return requirement_of(compiled.value.project)


def test_languages_and_blocks() -> None:
    need = need_of()
    assert need.languages == frozenset({Language.ST})
    assert need.blocks == frozenset({"TON"})
    assert need.functions == frozenset()


def test_members_are_recorded_as_uses() -> None:
    """A block can be expressible while one of its members is not.

    Recording the use is what lets `negotiate` say so by name instead of letting
    the dialect raise inside a build the pack promised would work.
    """
    need = need_of()
    assert [(use.block, use.member) for use in need.members] == [("TON", "Q")]
    assert need.members[0].where == "Conveyor.run"
    assert need.members[0].span is not None


def test_a_type_is_required_by_its_element() -> None:
    need = need_of()
    assert IEC_DINT in need.types


def test_time_uses_cover_the_preset_and_the_literal() -> None:
    need = need_of()
    found = {use.kind: use.ns for use in need.time_uses}
    assert found[TimeUseKind.PRESET] == 5_000_000_000
    assert found[TimeUseKind.LITERAL] == 250_000_000


def test_a_time_typed_tag_is_a_time_use_of_kind_tag() -> None:
    """The tag's own *type* produces the use, whatever the tag's value is.

    It is the case W-CAP-012 exists for — a target that cannot declare a TIME at
    all — and it is tag-shaped rather than value-shaped, so a program whose only
    times are presets and literals never reaches it.

    The `ns` is `0` here because this fixture's `delay` is initialised to `0`, and
    a TIME's IR unit is nanoseconds: the use carries the tag's own initial when it
    has an integer one, which `test_a_time_tags_initial_is_the_duration_it_requires`
    below is what pins — folding `0` gives `0`, the same answer the hard-coded `0`
    this replaced gave, so this fixture cannot show the rule at all.
    """
    need = need_of()
    assert {use.kind for use in need.time_uses} == {
        TimeUseKind.PRESET,
        TimeUseKind.LITERAL,
        TimeUseKind.TAG,
    }
    assert [use.ns for use in need.time_uses if use.kind is TimeUseKind.TAG] == [0]


# `SOURCE` with one line changed, and `replace` rather than a second literal so
# the two programs cannot drift apart anywhere but in that line. Only the initial
# differs, and it must be nonzero: see the test above for why `SOURCE` cannot show
# this rule.
NONZERO_INITIAL_SOURCE = SOURCE.replace(
    "delay: TIME = INTERNAL(initial=0)", "delay: TIME = INTERNAL(initial=2_500_000)"
)


def test_a_time_tags_initial_is_the_duration_it_requires() -> None:
    """The tag's *value*, which is the half the type does not decide.

    A TIME's IR unit is nanoseconds (`sim/memory.py`), so `INTERNAL(initial=2_500_000)`
    asks a target for 2.5 ms — exactly the fact `W-CAP-011` is the warning about
    ("a `TIME` value lost precision on a 1 ms base", §10). Filing a hard-coded `0`
    for every TIME tag made that warning unreachable for the one input it exists
    for, and left `2_500_000` becoming `3` in an `.L5X` with nothing saying so.

    Two claims, and the second is the shape rather than the value: the fold is
    into the *existing* TAG use, never a second one, because `negotiate` raises
    `W-CAP-012` once per TAG use and two would make one change of type warn twice.
    """
    assert NONZERO_INITIAL_SOURCE != SOURCE, "the fixture's initial is not the one replaced"
    need = need_of(NONZERO_INITIAL_SOURCE)
    tag_uses = [use for use in need.time_uses if use.kind is TimeUseKind.TAG]
    assert [use.ns for use in tag_uses] == [2_500_000]
    assert len(tag_uses) == 1


def test_every_diagnostic_can_point_at_the_source_line() -> None:
    """A capability warning without a span is one a user cannot act on."""
    need = need_of()
    assert all(use.span is not None for use in need.time_uses)
    assert all(
        name.span is not None for name in need.names if name.kind is not NameKind.CONTROLLER
    )
    # The project's own name is the one declaration no source line holds, so it is
    # the one name with nowhere to point.
    assert [name.span for name in need.names if name.kind is NameKind.CONTROLLER] == [None]


def test_literals_are_classified() -> None:
    """Three kinds, and the third one is worth naming here rather than discovering.

    `TIME` is in the set because the fixture's routine body carries a `TIME(...)`
    *value* in `self.jam(IN=self.start, PT=TIME(ms=250))`, and a `TimeLit` is a
    `LiteralUse` of kind `TIME`. The fixture's `delay: TIME = INTERNAL(initial=0)`
    contributes nothing: a tag's initializer is not a `LiteralUse` at all, so this
    is the only TIME literal the walk can see.
    """
    need = need_of()
    assert {use.kind for use in need.literals} == {
        LiteralKind.BOOL, LiteralKind.NUMBER, LiteralKind.TIME
    }


def test_names_carry_their_kind_and_scope() -> None:
    need = need_of()
    found = {(name.kind, name.scope, name.raw) for name in need.names}
    # A controller-scoped tag is a `TAG`: `CONTROLLER` is the project's own name,
    # which is the one `Name` with no scope and no span (see the test above).
    assert (NameKind.TAG, "", "speed") in found
    assert (NameKind.PROGRAM, "", "Conveyor") in found
    assert (NameKind.ROUTINE, "Conveyor", "run") in found
    assert (NameKind.TAG, "Conveyor", "jam") in found


def test_retains_and_io_bindings_are_carried_whole() -> None:
    need = need_of()
    assert [tag.name for tag in need.retains] == ["sealed"]
    # The `io is not None` guard is the writer's own (`writer._io_note`), and the
    # line under it is what keeps the guard from quietly skipping a tag: this
    # program has one I/O-bound tag, and it must carry its binding.
    assert [tag.io.channel for tag in need.io_tags if tag.io is not None] == [0]
    assert all(tag.io is not None for tag in need.io_tags)


def test_texts_carry_every_doc_and_string() -> None:
    """A doc, or a STRING tag's initializer, is text the document has to carry.

    A source comment is not: nothing in the IR keeps one, so it cannot reach a
    target. The `]]>` in each value is the case that matters here, because a
    routine's logic goes into CDATA and that sequence ends it.
    """
    need = need_of(
        SOURCE.replace(
            "speed: DINT = INTERNAL(initial=0)",
            'speed: DINT = INTERNAL(initial=0, doc="a]]>b")\n'
            'note: STRING = INTERNAL(initial="c]]>d")',
        )
    )
    assert {text.value for text in need.texts} >= {"a]]>b", "c]]>d"}


def test_headless_pou_is_reported() -> None:
    """A POU with no routine is not a program, and a target must be able to refuse it.

    Built from the IR rather than from source: the frontend refuses a POU with no
    routine long before this, and this covers the pack's side of the contract for
    a value the IR can still hold.
    """
    empty = Project(
        name="Empty",
        tags=(),
        pous=(
            Pou(
                name="Empty",
                kind=PouKind.PROGRAM,
                tags=(),
                routines=(),
                doc=None,
                span=EMPTY_SPAN,
            ),
        ),
    )
    need = requirement_of(empty)
    assert [pou.name for pou in need.headless_pous] == ["Empty"]
