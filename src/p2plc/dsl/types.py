"""DSL type vocabulary.

The frontend never executes this module. It recognises these names
syntactically. They are real classes so that this module imports cleanly and an
editor or ``mypy`` resolves them.
"""

from __future__ import annotations

from typing import ClassVar

from ..ir.types import (
    IEC_BOOL,
    IEC_DINT,
    IEC_INT,
    IEC_LINT,
    IEC_LREAL,
    IEC_REAL,
    IEC_SINT,
    IEC_STRING,
    IEC_TIME,
    IEC_UDINT,
    IEC_UINT,
    IEC_ULINT,
    IEC_USINT,
    IecType,
)


class _Annotation:
    """Base for DSL type annotations."""

    iec: ClassVar[IecType]


class BOOL(_Annotation):
    iec = IEC_BOOL


class SINT(_Annotation):
    iec = IEC_SINT


class INT(_Annotation):
    iec = IEC_INT


class DINT(_Annotation):
    iec = IEC_DINT


class LINT(_Annotation):
    iec = IEC_LINT


class USINT(_Annotation):
    iec = IEC_USINT


class UINT(_Annotation):
    iec = IEC_UINT


class UDINT(_Annotation):
    iec = IEC_UDINT


class ULINT(_Annotation):
    iec = IEC_ULINT


class REAL(_Annotation):
    iec = IEC_REAL


class LREAL(_Annotation):
    iec = IEC_LREAL


class STRING(_Annotation):
    iec = IEC_STRING


class TIME(_Annotation):
    """An IEC TIME.

    Doubles as the duration constructor: ``TIME(s=5, ms=50)``. Python has no
    syntax for the IEC literal ``T#5s`` (``#`` starts a comment), so the DSL
    spells it this way and the ST generator emits the IEC form.
    """

    iec = IEC_TIME

    __slots__ = ("ns",)

    def __init__(
        self,
        *,
        d: int = 0,
        h: int = 0,
        m: int = 0,
        s: int = 0,
        ms: int = 0,
        us: int = 0,
        ns: int = 0,
    ) -> None:
        self.ns = (
            d * 86_400_000_000_000
            + h * 3_600_000_000_000
            + m * 60_000_000_000
            + s * 1_000_000_000
            + ms * 1_000_000
            + us * 1_000
            + ns
        )


class ARRAY:
    """A one-dimensional array annotation: ``ARRAY[INT, 4]``.

    The first subscript is the element type and the second is the number of
    elements; indices run from 0 to ``length - 1``. The frontend parses this
    syntax and never executes it; this runtime form exists so the import and an
    editor's view of the annotation resolve.
    """

    def __class_getitem__(
        cls, item: tuple[type[_Annotation], int]
    ) -> ArrayAnnotation:
        element, length = item
        return ArrayAnnotation(element.iec, length)


class ArrayAnnotation:
    """What ``ARRAY[INT, 4]`` evaluates to when a program is imported."""

    __slots__ = ("element", "length")

    def __init__(self, element: IecType, length: int) -> None:
        self.element = element
        self.length = length


TYPE_BY_NAME: dict[str, IecType] = {
    name: cls.iec
    for name, cls in (
        ("BOOL", BOOL),
        ("SINT", SINT),
        ("INT", INT),
        ("DINT", DINT),
        ("LINT", LINT),
        ("USINT", USINT),
        ("UINT", UINT),
        ("UDINT", UDINT),
        ("ULINT", ULINT),
        ("REAL", REAL),
        ("LREAL", LREAL),
        ("STRING", STRING),
        ("TIME", TIME),
    )
}


class TimerSpec:
    __slots__ = ("preset_ns",)

    def __init__(self, *, preset: TIME) -> None:
        self.preset_ns = preset.ns


class CounterSpec:
    __slots__ = ("preset",)

    def __init__(self, *, preset: int) -> None:
        self.preset = preset


class InstanceSpec:
    __slots__ = ("is_instance",)

    def __init__(self) -> None:
        self.is_instance = True


def TIMER(*, preset: TIME) -> TimerSpec:
    return TimerSpec(preset=preset)


def COUNTER(*, preset: int) -> CounterSpec:
    return CounterSpec(preset=preset)


def INSTANCE() -> InstanceSpec:
    return InstanceSpec()
