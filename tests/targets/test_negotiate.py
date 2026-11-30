"""One pure function decides everything a target cannot express.

Each test names one row of the design's §10 table. Three cases are built from the
IR rather than from a program, on purpose: a POU with no routine, which the
frontend refuses long before this; a requirement that names a standard function,
which is how the function row of the table is reached; and an `ARRAY[0..3] OF
TIME` tag, which no DSL construct produces.
"""

from collections.abc import Callable
from dataclasses import replace
from typing import Any

from p2plc.diagnostics import Ok
from p2plc.frontend.compiler import compile_source
from p2plc.ir.needs import LiteralKind, Requirement, Text, requirement_of
from p2plc.ir.nodes import SourceSpan
from p2plc.ir.program import Language, Pou, PouKind, Project, Routine, Scope, Tag, TagKind
from p2plc.ir.types import IEC_BOOL, ArrayType, TimeType
from p2plc.targets.base import Capabilities, IoModel, quantize
from p2plc.targets.negotiate import negotiate

from .test_registry import Stub

# `Pou.span` is required, so the headless POU below needs a real one.
EMPTY_SPAN = SourceSpan("empty.py", 1, 1, 1, 6)

# The timers corpus, plus the shapes only the other corpora have: controller-scoped
# tags (conveyor's retained tag), two I/O-bound tags (every corpus), a TIME-typed
# tag, and a 5-second preset against a 250 ms call (timers). Every one of those is
# load-bearing below — the TIME tag is the only route to W-CAP-012 this corpus can
# take, the BOOL literal in the body is the only route to the unspellable-literal
# row, and the two I/O tags are what W-CAP-013 counts. It compiles today; if a
# later change to the DSL stops it, fix the source here rather than the assertion
# below it.
COMPILED = compile_source(
    '''
from p2plc import (
    BOOL, TIME, TON, TIMER, INPUT, OUTPUT, INTERNAL, RETAIN,
    plc_program, routine, ST,
)


sealed: BOOL = RETAIN(initial=False)


@plc_program(name="Conveyor")
class Conveyor:
    start: BOOL = INPUT(di=0)
    motor: BOOL = OUTPUT(do=0)
    elapsed: TIME = INTERNAL(initial=0)
    jam: TON = TIMER(preset=TIME(s=5))

    @routine(language=ST)
    def run(self) -> None:
        self.jam(IN=self.start, PT=TIME(ms=250))
        if self.jam.Q:
            self.motor = True
''',
    project_name="Conveyor",
)
assert isinstance(COMPILED, Ok)
NEED = requirement_of(COMPILED.value.project)


def codes(target: Stub) -> list[str]:
    return [d.code for d in negotiate(NEED, target).items]


def capable_capabilities() -> Capabilities:
    """Everything this program needs, and nothing more, so nothing fires.

    The three sets are *derived from `NEED`* rather than hand-written, because a
    hand-written set silently stops covering the program the moment the program
    gains a type, a block or a function — and the failure then looks like a
    capability bug in `negotiate` rather than a stale test. `io_model` is a
    data-table model, because a tag-based one warns about every I/O-bound tag
    (W-CAP-013); `time_base_ns=1` is "no rounding", so W-CAP-011 cannot fire; the
    identifier rule is `Stub`'s own, which is the identity, so W-CAP-014 cannot.
    """
    return replace(
        Stub("l5x").capabilities,
        languages=NEED.languages,
        types=NEED.types,
        blocks=NEED.blocks,
        functions=NEED.functions,
        io_model=IoModel.DATA_TABLE,
        time_base_ns=1,
        time_limit_ns=None,
        supports_retain=True,
    )


def a_target(**overrides: Any) -> Stub:
    """A capable target with capabilities replaced, so each test names its row.

    One spelling for every edit: `dataclasses.replace` on the capable set, which
    cannot silently drop a field the way a hand-written constructor can when
    `Capabilities` gains one.

    `**overrides: Any` rather than `object`: mypy checks a `**kwargs` dict
    against every field of the dataclass `replace` is called on, so `object`
    produces one `arg-type` per `Capabilities` field at the `replace` call below
    — nine today, one more per field the design adds — and each is a false
    alarm about a test that passes. A narrower annotation cannot be written
    (each caller names a different field), and `Any` is what this repo already
    uses where a test helper is genuinely dynamic (`dsl/decorators.py`,
    `frontend/builder.py`), so no `# type: ignore` is needed.
    """
    target = Stub("l5x")
    target.capabilities = replace(capable_capabilities(), **overrides)
    return target


def capable_target() -> Stub:
    """The stub target, able to do everything this program needs."""
    return a_target()


def a_tag_based_target() -> Stub:
    """A capable target that binds its I/O to module tags instead of a data table.

    This program has no such modules, so every I/O-bound tag of it is warned
    about — the one row `capable_target()` must never reach, and the reason it is
    not tag-based.
    """
    return a_target(io_model=IoModel.TAG_BASED)


def test_a_capable_target_produces_nothing() -> None:
    assert codes(capable_target()) == []


def test_e_cap_002_when_the_language_is_unsupported() -> None:
    """A language is a property of the whole program, so this error is the one
    diagnostic in the table that has no single line to point at."""
    diagnostics = negotiate(NEED, a_target(languages=frozenset()))
    assert [d.code for d in diagnostics.errors] == ["E-CAP-002"]
    assert diagnostics.errors[0].span is None
    assert diagnostics.errors[0].help is not None


def test_e_cap_003_names_the_block_and_uses_the_packs_reason() -> None:
    target = a_target(blocks=frozenset(), refusals={"TON": "no TIMER structure in Micro800"})
    diagnostics = negotiate(NEED, target)
    assert [d.code for d in diagnostics.errors] == ["E-CAP-003"]
    assert "TON" in diagnostics.errors[0].message
    assert diagnostics.errors[0].help == "no TIMER structure in Micro800"


def test_e_cap_003_for_a_block_the_pack_refuses_without_a_reason() -> None:
    """A pack that forgets the reason still gets a diagnostic, not a KeyError."""
    diagnostics = negotiate(NEED, a_target(blocks=frozenset(), refusals={}))
    assert "E-CAP-003" in [d.code for d in diagnostics.items]
    assert diagnostics.errors[0].help is not None


def test_e_cap_003_for_a_member_the_pack_refuses() -> None:
    """The block is expressible; one member of it is not.

    `NEED` reads `jam.Q`, so refusing `TON.Q` in the pack's own table has to
    become a diagnostic before the dialect is reached — otherwise `member` raises
    on a program `negotiate` had already approved, and `build_target` hands the
    caller a traceback rather than an `Err`.
    """
    target = a_target(refusals={"TON.Q": "no done bit with this spelling"})
    diagnostics = negotiate(NEED, target)
    assert [d.code for d in diagnostics.errors] == ["E-CAP-003"]
    assert "TON.Q" in diagnostics.errors[0].message
    assert diagnostics.errors[0].help == "no done bit with this spelling"
    assert diagnostics.errors[0].span is not None


def test_e_cap_003_for_a_type_with_no_counterpart() -> None:
    """One type removed from a target that covers every other one, so the row is
    the only thing that can fire — `NEED.types` holds three entries, and the two
    hand-written sets this used to carry could not have named them."""
    assert codes(a_target(types=NEED.types - {IEC_BOOL})) == ["E-CAP-003"]


def test_e_cap_003_for_a_function_the_target_lacks() -> None:
    """A function is a row of its own, reached through the same loop as a block.

    Built by replacing the requirement rather than by writing a program that calls
    one, because the fixture above needs no call for any other row.
    """
    need: Requirement = replace(NEED, functions=frozenset({"TO_INT"}))
    diagnostics = negotiate(need, capable_target())
    assert [d.code for d in diagnostics.errors] == ["E-CAP-003"]
    assert "TO_INT" in diagnostics.errors[0].message


def test_e_cap_003_for_a_headless_pou() -> None:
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
    diagnostics = negotiate(requirement_of(empty), capable_target())
    assert [d.code for d in diagnostics.errors] == ["E-CAP-003"]


def test_e_cap_003_for_a_duration_past_the_targets_range() -> None:
    """§10's third row: the pack knows its own word width, and this function
    does not — it only compares against `time_limit_ns`."""
    target = a_target(
        time_base_ns=1_000_000,
        time_limit_ns=1_000_000_000,  # one second; the program asks for five
    )
    assert "E-CAP-003" in codes(target)


def test_a_zero_time_base_rounds_nothing_and_still_range_checks() -> None:
    """`base.py` documents a base of zero as the identity — "how a target says
    'no rounding'" — so it must not be read as a base that rounds every duration
    to 0 ns.

    Measured at `a13f670`, before the fix: this target warned on *every* time use
    (`rounded * 0` is 0, which differs from every nonzero duration) and could not
    refuse the overrun at all (`0` is inside any limit). Both assertions below
    fail there, and the second one is the false acceptance.
    """
    target = a_target(
        time_base_ns=0,
        time_limit_ns=1_000_000_000,  # one second; the program asks for five
    )
    diagnostics = negotiate(NEED, target)
    assert [d.code for d in diagnostics.errors] == ["E-CAP-003"]
    assert not diagnostics.warnings


def test_e_cap_003_for_a_literal_the_target_cannot_spell() -> None:
    target = a_target(unspellable_literals=frozenset({LiteralKind.BOOL}))
    diagnostics = negotiate(NEED, target)
    assert [d.code for d in diagnostics.errors] == ["E-CAP-003"]
    assert "BOOL" in diagnostics.errors[0].message


def test_e_cap_003_for_a_retained_tag_when_the_target_has_no_retain() -> None:
    assert "E-CAP-003" in codes(a_target(supports_retain=False))


def test_e_cap_003_for_text_xml_cannot_carry() -> None:
    """A control character in a doc is not an escaping problem: XML 1.0 cannot
    represent it at all, so no document any writer could produce will hold it."""
    hostile = replace(NEED, texts=(*NEED.texts, Text("a\x07b", "Conveyor", None)))
    assert "E-CAP-003" in [d.code for d in negotiate(hostile, capable_target()).items]


def test_the_xml_character_class_is_xml_1_0s_and_nothing_wider() -> None:
    """Every edge of XML 1.0's `Char` production, which is the claim the writer's
    text check makes.

    The two ends are asymmetric on purpose: ``FFFE`` and ``FFFF`` are excluded at
    the end of the BMP while ``10FFFE`` and ``10FFFF`` are legal. A predicate
    written `0xE000 <= ord(c) <= 0x10FFFF` would swallow the two BMP
    non-characters and emit a document Studio 5000 cannot read; these cases are
    what catch that.

    Only the text under test is present, so a legal character leaving no
    diagnostic is a fact about this character class and not about some other
    text the program carries.
    """
    legal = ("\t", "\n", "\r", "\x20", "퟿", "", "�", "\U00010000", "\U0010ffff")
    illegal = ("\x00", "\x1f", "\ud800", "\udfff", "￾", "￿")
    for character in legal:
        alone = replace(NEED, texts=(Text(f"a{character}b", "Conveyor", None),))
        codes = [d.code for d in negotiate(alone, capable_target()).items]
        assert "E-CAP-003" not in codes, repr(character)
    for character in illegal:
        alone = replace(NEED, texts=(Text(f"a{character}b", "Conveyor", None),))
        codes = [d.code for d in negotiate(alone, capable_target()).items]
        assert "E-CAP-003" in codes, repr(character)


def test_w_cap_011_when_a_duration_loses_precision() -> None:
    """A coarse time base rounds the smallest duration the program states.

    On this base the 5 s preset and the TIME tag are both exact — they are whole
    multiples of 100 ms — and the 250 ms literal is not, so the one warning comes
    from the literal. That is a fact about the program's numbers and the base, not
    about the declaration order, and the number on the controller is the one the
    author did not write.
    """
    target = a_target(time_base_ns=100_000_000, time_limit_ns=None)
    diagnostics = negotiate(NEED, target)
    assert not diagnostics.errors
    assert [d.code for d in diagnostics.warnings] == ["W-CAP-011"]
    assert diagnostics.warnings[0].span is not None


# A TIME tag whose declaration carries an integer, which is the one input
# `W-CAP-011` could not see at all before the fix: `ir/needs.py` filed every TIME
# tag under a hard-coded `TimeUse(0, …)`, so the warning was unreachable for the
# shape it exists for and a `2_500_000` (2.5 ms) initial was written as `3` with
# nothing in the build saying so. `NEED` above cannot show this — its `elapsed` is
# initialised to `0`, and folding `0` gives `0`.
TIME_TAG_SOURCE = '''
from p2plc import BOOL, TIME, INTERNAL, plc_program, routine, ST


elapsed: TIME = INTERNAL(initial={initial})


@plc_program(name="Elapsed")
class Elapsed:
    flag: BOOL = INTERNAL(initial=False)

    @routine(language=ST)
    def run(self) -> None:
        self.flag = False
'''


def a_time_tag_need(initial: str) -> Requirement:
    """The requirement of a program whose only TIME is one tag's own initial."""
    compiled = compile_source(TIME_TAG_SOURCE.format(initial=initial), project_name="Elapsed")
    assert isinstance(compiled, Ok)
    return requirement_of(compiled.value.project)


def test_w_cap_011_for_a_time_tags_own_initial() -> None:
    """§10: "a `TIME` value lost precision on a 1 ms base", for the value a *tag*
    states rather than a preset or a literal.

    `2_500_000` is nanoseconds of IR (2.5 ms) and a 1 ms base cannot hold it, so
    the warning must fire — exactly once, and naming both numbers, because the
    point of the row is that the controller's value is the one the author did not
    write.
    """
    target = a_target(time_base_ns=1_000_000, time_limit_ns=None)
    diagnostics = negotiate(a_time_tag_need("2_500_000"), target)
    assert not diagnostics.errors
    assert [d.code for d in diagnostics.warnings] == ["W-CAP-011"]
    assert "2500000 ns" in diagnostics.warnings[0].message
    assert "3000000 ns" in diagnostics.warnings[0].message
    assert diagnostics.warnings[0].span is not None


def test_w_cap_011_does_not_fire_for_an_exact_millisecond() -> None:
    """The other side of the same rule, and the half a fix that warned on every
    numeric initial would fail: `1_000_000` ns *is* one millisecond, so a 1 ms
    base holds it exactly and there is nothing to announce."""
    target = a_target(time_base_ns=1_000_000, time_limit_ns=None)
    diagnostics = negotiate(a_time_tag_need("1_000_000"), target)
    assert not diagnostics.errors
    assert [d.code for d in diagnostics.warnings] == []


def test_w_cap_012_fires_once_for_a_time_tag_that_carries_a_value() -> None:
    """§10: "`W-CAP-011` and `W-CAP-012` can both fire on one tag" — and each once.

    The count is the claim. `W-CAP-012` is raised per `TimeUseKind.TAG` use, so a
    fix that *appended* a second TAG use to carry the duration would warn twice
    about one tag, which no reading of §10 asks for. `W-CAP-012` is listed first
    because its loop runs first; the ordering is `negotiate`'s, not this rule's.
    """
    target = a_target(
        types=capable_capabilities().types - {TimeType()},
        time_base_ns=1_000_000,
        time_limit_ns=None,
    )
    diagnostics = negotiate(a_time_tag_need("2_500_000"), target)
    assert [d.code for d in diagnostics.warnings] == ["W-CAP-012", "W-CAP-011"]
    assert [d.code for d in diagnostics.warnings].count("W-CAP-012") == 1


def test_w_cap_012_when_a_time_tag_is_retyped() -> None:
    """`TIME` is not in the target's types, which is the same fact as "a time tag
    becomes a DINT of milliseconds" seen from the type checker's side.

    The tag is the only use this fires for: a preset and a literal are values, and
    the row is about a declaration whose type the target cannot hold.
    """
    target = a_target(types=NEED.types - {TimeType()}, time_base_ns=1, time_limit_ns=None)
    diagnostics = negotiate(NEED, target)
    assert [d.code for d in diagnostics.warnings] == ["W-CAP-012"]
    assert diagnostics.warnings[0].span is not None


def test_w_cap_012_for_an_array_of_time() -> None:
    """A TIME tag is a TIME tag at its element type too, and only `base_type` says so.

    No DSL construct builds an `ArrayType` — measured, it appears in `ir/types.py`
    and in hand-built IRs, nowhere else — so this program is written out by hand,
    the way the cases above are. The tag's initial value is left off rather than
    given a sequence `InitialValue` does not admit: what is under test is the walk,
    and the walk reads the declaration.
    """
    arrays = Project(
        name="Arrays",
        tags=(),
        pous=(
            Pou(
                name="Arrays",
                kind=PouKind.PROGRAM,
                tags=(
                    Tag(
                        name="delays",
                        type=ArrayType(TimeType(), length=4),
                        kind=TagKind.INTERNAL,
                        scope=Scope.CONTROLLER,
                        io=None,
                        initial=None,
                        doc=None,
                        span=EMPTY_SPAN,
                    ),
                ),
                routines=(
                    Routine(
                        name="main",
                        language=Language.ST,
                        body=(),
                        doc=None,
                        span=EMPTY_SPAN,
                    ),
                ),
                doc=None,
                span=EMPTY_SPAN,
            ),
        ),
    )
    target = a_target(
        types=capable_capabilities().types - {TimeType()},
        time_base_ns=1,
        time_limit_ns=None,
    )
    diagnostics = negotiate(requirement_of(arrays), target)
    assert [d.code for d in diagnostics.warnings] == ["W-CAP-012"]


def test_w_cap_013_for_every_io_bound_tag() -> None:
    diagnostics = negotiate(NEED, a_tag_based_target())
    assert [d.code for d in diagnostics.warnings] == ["W-CAP-013"] * len(NEED.io_tags)
    assert diagnostics.warnings[0].span is not None
    assert len(NEED.io_tags) > 0


def test_w_cap_013_is_silent_for_a_mapped_channel() -> None:
    """A channel the user has given a chassis address is not emitted unbound.

    The map is keyed the way the DSL names the channel (`DI0`, `DO0`); only the
    mapped one loses its warning, so this cannot pass by silencing the whole row.
    """
    channels = [
        f"{tag.io.kind.value}{tag.io.channel}"
        for tag in NEED.io_tags
        if tag.io is not None
    ]
    assert len(channels) >= 2
    diagnostics = negotiate(NEED, a_tag_based_target(), aliased=frozenset({channels[0]}))
    assert [d.code for d in diagnostics.warnings] == ["W-CAP-013"] * (len(channels) - 1)


def test_w_cap_014_when_a_name_was_sanitized() -> None:
    """The naming row of §10, and the reason `identifier` lives in the pack: a rule
    that rewrites every name rewrites every name, so the count is the program's."""
    diagnostics = negotiate(NEED, Renaming(lambda raw: f"x_{raw}"))
    assert [d.code for d in diagnostics.warnings] == ["W-CAP-014"] * len(NEED.names)
    assert diagnostics.warnings[0].span is not None or NEED.names[0].span is None


def test_e_cap_003_when_two_names_sanitize_to_one() -> None:
    """Two tags sharing a sanitized spelling cannot both be written, so this is
    an error rather than a warning: no rename of one of them is derivable."""
    diagnostics = negotiate(NEED, Renaming(lambda raw: "same"))
    assert "E-CAP-003" in [d.code for d in diagnostics.errors]


class Renaming(Stub):
    """A stub whose identifier rule rewrites every name, for the naming rows.

    Capable by construction, so the only diagnostics these tests see are the ones
    about names: the rule is the one thing under test.
    """

    def __init__(self, rule: Callable[[str], str], name: str = "l5x") -> None:
        super().__init__(name)
        self.capabilities = capable_capabilities()
        self._rule = rule

    def identifier(self, raw: str) -> str:
        return self._rule(raw)


def test_quantize_rounds_to_the_nearest_and_ties_away_from_zero() -> None:
    assert quantize(1_400_000, 1_000_000) == 1
    assert quantize(1_500_000, 1_000_000) == 2
    assert quantize(2_500_000, 1_000_000) == 3
    assert quantize(-1_500_000, 1_000_000) == -2
    assert quantize(0, 1_000_000) == 0
    assert quantize(7, 1) == 7


def test_quantize_counts_the_multiple_not_the_remainder() -> None:
    """Its answer is a tick count, because that is what a preset is. Returning
    nanoseconds here and dividing in the dialect would be two chances to round."""
    assert quantize(5_000_000_000, 1_000_000) == 5000
