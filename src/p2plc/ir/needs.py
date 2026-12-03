"""What a program needs of a target, derived from the IR.

A derived view, like ``net.py`` and ``step.py``: computed from a ``Project`` and
from nothing else, so it is true of the program rather than of any particular
controller. `targets/negotiate.py` compares it with a target's `Capabilities`,
which is the only place the two meet.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from .nodes import (
    Call,
    FbInvoke,
    Instruction,
    Lit,
    Member,
    Ref,
    SourceSpan,
    Stmt,
    TimeLit,
    walk,
)
from .program import (
    CounterPreset,
    InitialValue,
    Language,
    Pou,
    Project,
    Tag,
    TagKind,
    TimerPreset,
)
from .types import ArrayType, FbInstanceType, IecType, TimeType


class TimeUseKind(StrEnum):
    """Where a duration came from, which is what decides who may refuse it."""

    TAG = "TAG"          # a time-typed tag
    PRESET = "PRESET"    # a timer instance's PT
    LITERAL = "LITERAL"  # a duration written in an expression


@dataclass(frozen=True, slots=True)
class TimeUse:
    ns: int
    kind: TimeUseKind
    where: str
    span: SourceSpan | None


class LiteralKind(StrEnum):
    """The literal families a target may or may not be able to spell."""

    BOOL = "BOOL"
    NUMBER = "NUMBER"
    REAL = "REAL"
    STRING = "STRING"
    TIME = "TIME"


@dataclass(frozen=True, slots=True)
class MemberUse:
    """One read of a block's member, e.g. ``jam.Q`` or ``c.CV``.

    A block can be expressible while one of its members is not: Logix has a
    done bit where IEC has ``Q``, but no member for a timer's elapsed time in the
    unit our IR carries. Recording the use lets `negotiate` refuse that member by
    name instead of letting the dialect raise on a program the pack promised to
    build.
    """

    block: str
    member: str
    where: str
    span: SourceSpan | None


@dataclass(frozen=True, slots=True)
class LiteralUse:
    kind: LiteralKind
    where: str
    span: SourceSpan | None


class NameKind(StrEnum):
    CONTROLLER = "CONTROLLER"
    PROGRAM = "PROGRAM"
    ROUTINE = "ROUTINE"
    TAG = "TAG"


@dataclass(frozen=True, slots=True)
class Name:
    """One declared name, with what it is and where it lives.

    ``scope`` is the empty string for anything controller-wide and the owning
    POU's name for anything program-scoped — the pair that makes two programs'
    ``run`` routines distinguishable.
    """

    raw: str
    kind: NameKind
    scope: str
    span: SourceSpan | None


@dataclass(frozen=True, slots=True)
class Text:
    """A string the document has to carry: a doc, or a ``STRING`` value."""

    value: str
    where: str
    span: SourceSpan | None


@dataclass(frozen=True, slots=True)
class Requirement:
    """Everything about a program that a target has to be able to express.

    Tag-shaped facts carry the ``Tag`` rather than its name, so every diagnostic
    derived from them can point at the line the author wrote.
    """

    languages: frozenset[Language]
    types: frozenset[IecType]
    blocks: frozenset[str]
    functions: frozenset[str]
    members: tuple[MemberUse, ...]
    time_uses: tuple[TimeUse, ...]
    literals: tuple[LiteralUse, ...]
    io_tags: tuple[Tag, ...]
    retains: tuple[Tag, ...]
    names: tuple[Name, ...]
    texts: tuple[Text, ...]
    headless_pous: tuple[Pou, ...]
    instructions: frozenset[str] = frozenset()


def base_type(iec: IecType) -> IecType:
    """The element type of an array; anything else is itself.

    A target's ``types`` speaks of elements, because ``ARRAY[0..3] OF INT`` needs
    only ``INT`` to exist.
    """
    return iec.element if isinstance(iec, ArrayType) else iec


def _literal_kind(value: bool | int | float | str) -> LiteralKind:
    match value:
        case bool():
            return LiteralKind.BOOL
        case float():
            return LiteralKind.REAL
        case str():
            return LiteralKind.STRING
        case int():
            return LiteralKind.NUMBER
    raise AssertionError(f"unhandled literal {value!r}")


def requirement_of(project: Project) -> Requirement:
    """Derive the requirement. Pure, and independent of any target."""
    languages: set[Language] = set()
    types: set[IecType] = set()
    blocks: set[str] = set()
    functions: set[str] = set()
    members: list[MemberUse] = []
    time_uses: list[TimeUse] = []
    literals: list[LiteralUse] = []
    io_tags: list[Tag] = []
    retains: list[Tag] = []
    names: list[Name] = []
    texts: list[Text] = []
    instructions: set[str] = set()

    names.append(Name(project.name, NameKind.CONTROLLER, "", None))
    for tag in project.tags:
        _take_tag(tag, tag.name, "", types, time_uses, literals, io_tags, retains, names, texts)

    headless: list[Pou] = []
    for pou in project.pous:
        names.append(Name(pou.name, NameKind.PROGRAM, "", pou.span))
        if pou.doc:
            texts.append(Text(pou.doc, pou.name, pou.span))
        if not pou.routines:
            headless.append(pou)
        for tag in pou.tags:
            _take_tag(
                tag, f"{pou.name}.{tag.name}", pou.name, types, time_uses, literals,
                io_tags, retains, names, texts,
            )
        for routine in pou.routines:
            languages.add(routine.language)
            names.append(Name(routine.name, NameKind.ROUTINE, pou.name, routine.span))
            if routine.doc:
                texts.append(Text(routine.doc, f"{pou.name}.{routine.name}", routine.span))
            _take_body(
                routine.body, f"{pou.name}.{routine.name}", types, blocks, functions,
                instructions, members, time_uses, literals,
            )

    # A declared FB instance is a block the program needs even before it is called:
    # the document has to declare the instance, not only invoke it.
    for tag in project.all_tags():
        if isinstance(tag.type, FbInstanceType):
            blocks.add(tag.type.fb_name)

    return Requirement(
        languages=frozenset(languages),
        types=frozenset(types),
        blocks=frozenset(blocks),
        functions=frozenset(functions),
        members=tuple(members),
        time_uses=tuple(time_uses),
        literals=tuple(literals),
        io_tags=tuple(io_tags),
        retains=tuple(retains),
        names=tuple(names),
        texts=tuple(texts),
        headless_pous=tuple(headless),
        instructions=frozenset(instructions),
    )


def _take_body(
    body: tuple[Stmt, ...],
    where: str,
    types: set[IecType],
    blocks: set[str],
    functions: set[str],
    instructions: set[str],
    members: list[MemberUse],
    time_uses: list[TimeUse],
    literals: list[LiteralUse],
) -> None:
    """Fold one routine's body into the accumulating requirement."""
    for node in walk(body):
        match node:
            case FbInvoke(fb_name=fb_name):
                blocks.add(fb_name)
            case Call(func=func):
                functions.add(func)
            case Instruction(name=name):
                instructions.add(name)
            case Member(base=Ref(type=FbInstanceType(fb_name=fb_name)), name=name, span=span):
                members.append(MemberUse(fb_name, name, where, span))
            case TimeLit(ns=ns, span=span):
                time_uses.append(TimeUse(ns, TimeUseKind.LITERAL, where, span))
                literals.append(LiteralUse(LiteralKind.TIME, where, span))
            case Lit(value=value, span=span):
                literals.append(LiteralUse(_literal_kind(value), where, span))
            case Ref(type=iec) if not isinstance(iec, FbInstanceType):
                types.add(base_type(iec))
            case _:
                pass


def _tag_duration(initial: InitialValue | None) -> int:
    """A `TIME` tag's initial as nanoseconds, or 0 when it is not an integer.

    Only an `int` that is not a `bool` counts, and both exclusions are load
    bearing. `TimeUse.ns` is an `int`, so folding a `float` would break the type;
    and `bool` is a subclass of `int`, so `True` would become a one-nanosecond
    duration that the user never wrote. Neither can be ruled out upstream: the
    frontend accepts any literal for any declared type — `_initial_value`
    (`frontend/symbols.py`) names the `iec_type` it is handed in an error message
    and never compares the value against it — so `250.5`, `True` and `"two
    seconds"` all reach here on a `TIME` tag and all keep the `0` this use had
    before.
    """
    if isinstance(initial, int) and not isinstance(initial, bool):
        return initial
    return 0


def _take_tag(
    tag: Tag,
    path: str,
    scope: str,
    types: set[IecType],
    time_uses: list[TimeUse],
    literals: list[LiteralUse],
    io_tags: list[Tag],
    retains: list[Tag],
    names: list[Name],
    texts: list[Text],
) -> None:
    """Fold one tag into the accumulating requirement."""
    names.append(Name(tag.name, NameKind.TAG, scope, tag.span))
    if tag.doc:
        texts.append(Text(tag.doc, path, tag.span))
    types.add(base_type(tag.type))
    if isinstance(base_type(tag.type), TimeType):
        # `base_type`, not `tag.type`: an `ARRAY[0..3] OF TIME` is a TIME tag too,
        # and `_value_element` converts its elements to whole milliseconds exactly
        # as it does a scalar's — a retype nothing would record without this.
        #
        # The `ns` is the tag's own initial and not a hard-coded `0`: the IR holds
        # a `TIME` in nanoseconds (`sim/memory.py`), so `INTERNAL(initial=2_500_000)`
        # is 2.5 ms, and `W-CAP-011` exists to say a 1 ms base cannot hold it.
        # Filing `0` made that warning unreachable for every `TIME` tag — the one
        # input it is for — while `W-CAP-012` said the tag's type had changed, so
        # a user's 2.5 ms became 3 ms with nothing in the build saying so.
        #
        # Folded into *this* use rather than appended as a second one: `negotiate`
        # raises `W-CAP-012` once per `TimeUseKind.TAG` use (`:140`), so two uses
        # for one tag would make one change of type warn twice.
        time_uses.append(TimeUse(_tag_duration(tag.initial), TimeUseKind.TAG, path, tag.span))
    match tag.initial:
        case TimerPreset(ns=ns):
            time_uses.append(TimeUse(ns, TimeUseKind.PRESET, path, tag.span))
        case CounterPreset():
            pass
        case bool() | int() | float() as value:
            del value
        case str() as value:
            texts.append(Text(value, path, tag.span))
        case None:
            pass
    if tag.io is not None:
        io_tags.append(tag)
    if tag.kind is TagKind.RETAIN:
        retains.append(tag)
