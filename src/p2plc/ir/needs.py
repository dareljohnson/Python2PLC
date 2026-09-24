"""The literal families a target may or may not be able to spell."""

from __future__ import annotations

from enum import StrEnum


class LiteralKind(StrEnum):
    """The literal families a target may or may not be able to spell."""

    BOOL = "BOOL"
    NUMBER = "NUMBER"
    REAL = "REAL"
    STRING = "STRING"
    TIME = "TIME"
