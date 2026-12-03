"""The program organisation model: tags, routines, POUs and the project."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from .nodes import SourceSpan, Stmt
from .types import IecType


class TagKind(StrEnum):
    INPUT = "INPUT"
    OUTPUT = "OUTPUT"
    INTERNAL = "INTERNAL"
    RETAIN = "RETAIN"
    CONST = "CONST"


class IoKind(StrEnum):
    DI = "DI"
    DO = "DO"
    AI = "AI"
    AO = "AO"


class Scope(StrEnum):
    """Where a tag lives.

    Module-level declarations are CONTROLLER-scoped (global); declarations
    inside a ``@plc_program`` class are PROGRAM-scoped. This mirrors Logix's
    controller-scoped and program-scoped tags exactly.
    """

    CONTROLLER = "CONTROLLER"
    PROGRAM = "PROGRAM"


class Language(StrEnum):
    LD = "LD"
    ST = "ST"
    FBD = "FBD"
    SFC = "SFC"
    IL = "IL"


class PouKind(StrEnum):
    PROGRAM = "PROGRAM"
    FUNCTION_BLOCK = "FUNCTION_BLOCK"
    FUNCTION = "FUNCTION"


@dataclass(frozen=True, slots=True)
class IoBinding:
    kind: IoKind
    channel: int


@dataclass(frozen=True, slots=True)
class TimerPreset:
    """A timer instance's PT, in nanoseconds."""

    ns: int


@dataclass(frozen=True, slots=True)
class CounterPreset:
    """A counter instance's PV."""

    value: int


type InitialValue = (
    bool | int | float | str | TimerPreset | CounterPreset | tuple[bool | int | float | str, ...]
)


@dataclass(frozen=True, slots=True)
class Tag:
    name: str
    type: IecType
    kind: TagKind
    scope: Scope
    io: IoBinding | None
    initial: InitialValue | None
    doc: str | None
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class Routine:
    name: str
    language: Language
    body: tuple[Stmt, ...]
    doc: str | None
    span: SourceSpan
    subroutine: bool = False


@dataclass(frozen=True, slots=True)
class Pou:
    """A program organisation unit: an IEC PROGRAM, FUNCTION_BLOCK or FUNCTION."""

    name: str
    kind: PouKind
    tags: tuple[Tag, ...]
    routines: tuple[Routine, ...]
    doc: str | None
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class Project:
    name: str
    tags: tuple[Tag, ...]      # controller-scoped
    pous: tuple[Pou, ...]

    def all_tags(self) -> tuple[Tag, ...]:
        out: list[Tag] = list(self.tags)
        for pou in self.pous:
            out.extend(pou.tags)
        return tuple(out)

    def tag_index(self) -> dict[str, Tag]:
        """Every tag keyed by qualified path: ``Name`` or ``Pou.Name``."""
        index: dict[str, Tag] = {}
        for tag in self.tags:
            index[tag.name] = tag
        for pou in self.pous:
            for tag in pou.tags:
                index[f"{pou.name}.{tag.name}"] = tag
        return index

    def find_tags(self, name: str) -> tuple[str, ...]:
        """Every qualified path a name could mean, or nothing if none does.

        A source file writes ``self.sealed``, so ``sealed`` is the spelling a
        person has in front of them and the one they will type at a prompt or
        put in a test case. Reporting every candidate rather than choosing one
        keeps the decision — and the diagnostic that explains it — with the
        caller, which is the only place that knows how to phrase it.

        A controller tag's path is its bare name, so a name matching one exactly
        is reported alongside every program tag whose path ends in ``.<name>`` —
        both really are spelled that way, and the caller needs both to say which
        one it means.
        """
        index = self.tag_index()
        matches = {path for path in index if path == name or path.endswith(f".{name}")}
        return tuple(sorted(matches))
