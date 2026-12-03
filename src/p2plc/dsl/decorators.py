"""POU and routine markers.

The frontend never executes these; it recognises the decorator names
syntactically. They are real decorators so the file imports cleanly and an
editor can resolve them.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, TypeVar

from ..ir.program import Language

LD = Language.LD
ST = Language.ST
FBD = Language.FBD
SFC = Language.SFC
IL = Language.IL

_T = TypeVar("_T", bound=type)


def plc_program(
    *,
    name: str | None = None,
    doc: str | None = None,
) -> Any:
    def decorate(cls: _T) -> _T:
        if name is not None:
            cls.__plc_program_name__ = name  # type: ignore[attr-defined]
        if doc is not None:
            cls.__plc_program_doc__ = doc  # type: ignore[attr-defined]
        return cls

    return decorate


def routine(
    *,
    language: Language = ST,
    doc: str | None = None,
    subroutine: bool = False,
) -> Callable[[Any], Any]:
    def decorate(fn: Any) -> Any:
        fn.__plc_routine_language__ = language
        if doc is not None:
            fn.__plc_routine_doc__ = doc
        if subroutine:
            fn.__plc_routine_subroutine__ = True
        return fn

    return decorate
