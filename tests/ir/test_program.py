import pytest

from p2plc.ir.nodes import Assign, Lit, Ref, SourceSpan
from p2plc.ir.program import (
    CounterPreset,
    IoBinding,
    IoKind,
    Language,
    Pou,
    PouKind,
    Project,
    Routine,
    Scope,
    Tag,
    TagKind,
    TimerPreset,
)
from p2plc.ir.types import IEC_BOOL, FbInstanceType
from p2plc.ir.validate import IrInvariantError, validate_project


def sp() -> SourceSpan:
    return SourceSpan("ex.py", 1, 1, 1, 2)


def bool_tag(name: str, kind: TagKind = TagKind.INTERNAL, **kw: object) -> Tag:
    return Tag(
        name=name,
        type=IEC_BOOL,
        kind=kind,
        scope=Scope.CONTROLLER,
        io=kw.get("io"),  # type: ignore[arg-type]
        initial=None,
        doc=None,
        span=sp(),
    )


def routine(name: str = "run") -> Routine:
    body = (Assign(Ref("x", IEC_BOOL, sp()), Lit(True, IEC_BOOL, sp()), sp()),)
    return Routine(name=name, language=Language.ST, body=body, doc=None, span=sp())


def sample() -> Project:
    """A controller tag and a program-scoped tag of the same project."""
    program_tag = Tag(
        name="sealed",
        type=IEC_BOOL,
        kind=TagKind.INTERNAL,
        scope=Scope.PROGRAM,
        io=None,
        initial=None,
        doc=None,
        span=sp(),
    )
    pou = Pou(
        name="Conveyor",
        kind=PouKind.PROGRAM,
        tags=(program_tag,),
        routines=(routine(),),
        doc=None,
        span=sp(),
    )
    return Project(name="p", tags=(bool_tag("E_Stop"),), pous=(pou,))


def test_project_indexes_controller_and_program_tags_by_qualified_path() -> None:
    project = sample()
    index = project.tag_index()
    assert set(index) == {"E_Stop", "Conveyor.sealed"}
    assert index["Conveyor.sealed"] is project.pous[0].tags[0]


def test_find_tags_takes_a_qualified_path_as_written() -> None:
    assert sample().find_tags("Conveyor.sealed") == ("Conveyor.sealed",)


def test_find_tags_accepts_the_unqualified_name_a_source_file_uses() -> None:
    """`self.sealed` is the spelling in the source, so it must be a spelling here."""
    assert sample().find_tags("sealed") == ("Conveyor.sealed",)


def test_find_tags_reports_every_candidate_rather_than_picking_one() -> None:
    """Two tags with the same short name is the caller's problem to report."""
    first = Pou(
        name="First", kind=PouKind.PROGRAM, tags=(bool_tag("run"),),
        routines=(routine(),), doc=None, span=sp(),
    )
    second = Pou(
        name="Second", kind=PouKind.PROGRAM, tags=(bool_tag("run"),),
        routines=(routine(),), doc=None, span=sp(),
    )
    project = Project(name="p", tags=(), pous=(first, second))
    assert project.find_tags("run") == ("First.run", "Second.run")


def test_find_tags_returns_nothing_for_a_name_no_tag_has() -> None:
    assert sample().find_tags("nope") == ()


def test_valid_project_passes_validation() -> None:
    validate_project(Project(name="p", tags=(bool_tag("a"),), pous=()))


def test_input_tag_without_io_binding_is_an_internal_bug() -> None:
    bad = bool_tag("in1", TagKind.INPUT)
    with pytest.raises(IrInvariantError, match="IoBinding"):
        validate_project(Project(name="p", tags=(bad,), pous=()))


def test_duplicate_io_channel_is_an_internal_bug() -> None:
    a = bool_tag("a", TagKind.INPUT, io=IoBinding(IoKind.DI, 0))
    b = bool_tag("b", TagKind.INPUT, io=IoBinding(IoKind.DI, 0))
    with pytest.raises(IrInvariantError, match="channel"):
        validate_project(Project(name="p", tags=(a, b), pous=()))


def test_routine_with_empty_body_is_an_internal_bug() -> None:
    pou = Pou(
        name="P",
        kind=PouKind.PROGRAM,
        tags=(),
        routines=(Routine("empty", Language.ST, (), None, sp()),),
        doc=None,
        span=sp(),
    )
    with pytest.raises(IrInvariantError, match="empty"):
        validate_project(Project(name="p", tags=(), pous=(pou,)))


def test_duplicate_pou_names_are_an_internal_bug() -> None:
    def one() -> Pou:
        return Pou("Dup", PouKind.PROGRAM, (), (routine(),), None, sp())

    with pytest.raises(IrInvariantError, match="POU"):
        validate_project(Project(name="p", tags=(), pous=(one(), one())))


def test_duplicate_routine_names_are_an_internal_bug() -> None:
    """`run` twice in one POU: the API guarantee, now that source cannot reach it.

    The frontend reports a duplicate name as ``E-TYP-097``, so this asserts the
    invariant for a ``Project`` built by hand rather than through a compile.
    """
    pou = Pou(
        name="P",
        kind=PouKind.PROGRAM,
        tags=(),
        routines=(routine("run"), routine("run")),
        doc=None,
        span=sp(),
    )
    with pytest.raises(IrInvariantError, match="routine"):
        validate_project(Project(name="p", tags=(), pous=(pou,)))


def test_timer_tag_carries_a_preset_and_an_fb_instance_type() -> None:
    """A timer is a tag whose type is FbInstanceType and whose initial is a preset."""
    tag = Tag(
        name="jam",
        type=FbInstanceType("TON"),
        kind=TagKind.INTERNAL,
        scope=Scope.PROGRAM,
        io=None,
        initial=TimerPreset(ns=5_000_000_000),
        doc=None,
        span=sp(),
    )
    assert tag.type.name == "TON"
    assert isinstance(tag.initial, TimerPreset)
    assert tag.initial.ns == 5_000_000_000
    validate_project(Project(name="p", tags=(), pous=(Pou(
        "P", PouKind.PROGRAM, (tag,), (routine(),), None, sp(),
    ),)))


def test_fb_instance_tag_takes_no_io_binding() -> None:
    tag = Tag(
        name="c",
        type=FbInstanceType("CTU"),
        kind=TagKind.INTERNAL,
        scope=Scope.PROGRAM,
        io=None,
        initial=CounterPreset(value=100),
        doc=None,
        span=sp(),
    )
    assert isinstance(tag.initial, CounterPreset)
    assert tag.initial.value == 100


def test_find_tags_reports_a_controller_tag_and_a_program_tag_that_share_a_name() -> None:
    """A bare name that two tags answer to must be reported, not silently resolved."""
    program_tag = Tag(
        name="sealed",
        type=IEC_BOOL,
        kind=TagKind.INTERNAL,
        scope=Scope.PROGRAM,
        io=None,
        initial=None,
        doc=None,
        span=sp(),
    )
    pou = Pou(
        name="Conveyor",
        kind=PouKind.PROGRAM,
        tags=(program_tag,),
        routines=(routine(),),
        doc=None,
        span=sp(),
    )
    project = Project(name="p", tags=(bool_tag("sealed"),), pous=(pou,))
    assert project.find_tags("sealed") == ("Conveyor.sealed", "sealed")
    assert project.find_tags("Conveyor.sealed") == ("Conveyor.sealed",)


def test_two_tags_reaching_the_same_path_are_an_internal_bug() -> None:
    """Duplicate tag paths are detected, not only POU-name duplicates."""
    with pytest.raises(IrInvariantError, match="duplicate tag path"):
        validate_project(Project(name="p", tags=(bool_tag("x"), bool_tag("x")), pous=()))
