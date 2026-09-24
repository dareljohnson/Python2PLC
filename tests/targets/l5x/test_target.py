"""The target, assembled — and the claims that belong to none of its three files.

Each of the three files has its own tests. This one exists for the claims that
belong to none of them: that `L5X` is what the registry holds, and that `write`
returns the artifact `negotiate` has already approved. The tie between the
dialect's member names and the writer's structure members is not checked here:
`MEMBERS` is empty, so no assertion exercises it until a row exists.
"""

from p2plc.diagnostics import Ok
from p2plc.frontend.compiler import compile_source
from p2plc.generators.base import Artifact
from p2plc.ir.program import Language
from p2plc.targets import available_targets, target_for
from p2plc.targets.base import ControllerFacts
from p2plc.targets.l5x import L5X, L5xTarget
from p2plc.targets.l5x.capabilities import CAPABILITIES
from p2plc.targets.l5x.dialect import LOGIX, MEMBERS
from p2plc.targets.l5x.writer import STRUCT_MEMBERS, STRUCT_TYPES

COMPILED = compile_source(
    '''
from p2plc import BOOL, TIME, TON, TIMER, INPUT, plc_program, routine, ST


@plc_program(name="Timers")
class Timers:
    start: BOOL = INPUT(di=0)
    on_delay: TON = TIMER(preset=TIME(ms=30))

    @routine(language=ST)
    def timers(self) -> None:
        self.on_delay(IN=self.start)
''',
    project_name="Timers",
)
assert isinstance(COMPILED, Ok)
PROJECT = COMPILED.value.project

LONG_TAG = "a_very_long_tag_name_that_exceeds_forty_characters_one"


def test_the_pack_is_registered_under_its_own_name() -> None:
    """`available_targets()` and `target_for` see the pack, and the one that is
    registered is this module's singleton — not a second, differently configured
    instance built by whoever asked.

    Registration itself is `targets/__init__.py`'s bottom line, not an import of
    this module (see Step 4): this test can see that the name resolves, but it
    cannot see whether a *production* import path can reach the pack, because
    this file imports the pack directly. `tests/cli/test_main.py` is where that
    is checked, and it is deliberately written without a pack import.
    """
    assert "l5x" in available_targets()
    found = target_for("l5x")
    assert isinstance(found, Ok)
    assert found.value is L5X


def test_the_target_is_a_target() -> None:
    """Structural, not nominal: `Target` is a `Protocol`, so this is the whole
    check that `L5X` conforms — `mypy` does the rest at each use site."""
    assert isinstance(L5X, L5xTarget)
    assert L5X.name == "l5x"
    assert L5X.capabilities is CAPABILITIES
    assert L5X.dialect is LOGIX


def test_write_returns_an_artifact_a_build_can_write() -> None:
    artifact = L5X.write(
        PROJECT, {("Timers", "timers"): "on_delay(IN := start);"}, ControllerFacts()
    )
    assert isinstance(artifact, Artifact)
    assert artifact.name == "Timers.L5X"
    assert artifact.language is Language.ST
    assert artifact.text.startswith("<?xml")


def test_write_is_total_for_a_project_negotiate_approved() -> None:
    """The protocol's word is "*total*": a project `negotiate` passed cannot make
    this raise. The only failure it can have is its own — malformed XML, which it
    catches itself."""
    for facts in (ControllerFacts(), ControllerFacts(processor="1769-L33ER")):
        assert L5X.write(PROJECT, {}, facts).text


def test_the_dialect_and_the_writer_name_the_same_members() -> None:
    """Two files spell a block's members: the dialect in routine text, the writer
    in XML. If they disagreed, a routine would read `t.DN` and the document would
    declare `TT`, and only a controller would notice.

    The loop below checks nothing until a `MEMBERS` row exists — the table is
    empty today, because a member is only spellable in the context of the block
    that owns it and `REFUSALS` carries `TON.Q` and its neighbours instead. The
    assertion above it is not a cross-file check either: both of its operands
    are the writer's own tables, and all it guarantees is that every
    `logix_type` is a key of `STRUCT_MEMBERS`, which is what makes the loop's
    lookup total the day a row appears. Until then, the tie between the
    dialect's member names and the writer's structure members is exercised by
    no assertion here.
    """
    assert set(STRUCT_TYPES.values()) <= set(STRUCT_MEMBERS)
    for fb_name, logix_type in STRUCT_TYPES.items():
        if fb_name not in MEMBERS:
            continue
        dialect_members = {rule.text for rule in MEMBERS[fb_name].values()}
        writer_members = set(STRUCT_MEMBERS[logix_type])
        assert dialect_members <= writer_members, (fb_name, dialect_members - writer_members)


def test_the_target_is_its_own_identifier_policy() -> None:
    """`L5X.identifier` and `LOGIX.name` spell a name the same way — one rule
    reached by two entry points. `W-CAP-014` compares the two, and this is where
    that claim is checked rather than assumed.

    Results rather than identity: the two are methods of two different instances,
    so `is` would compare bound-method objects rather than rules. The names are
    the pack's own awkward ones — a leading digit, characters no identifier may
    hold, a name past the length limit — so a rule that drifted on any of the
    three steps would show up here rather than passing trivially.
    """
    for raw in ("1st_scan", "sealed*", "flow-a", "E_Stop_Healthy", LONG_TAG):
        assert L5X.identifier(raw) == LOGIX.name(raw), raw


def test_the_supported_languages_are_what_the_writer_emits() -> None:
    for language in CAPABILITIES.languages:
        assert language is Language.ST
