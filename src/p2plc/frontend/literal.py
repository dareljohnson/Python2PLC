"""Literal parsing shared by declaration handling and expression elaboration.

``TIME(s=5, ms=50)`` appears both as a timer preset in a declaration and as a
``PT`` argument in a routine body, so it is parsed in one place.
"""

from __future__ import annotations

import ast
import math

from ..diagnostics import CompileResult, DiagnosticSet, Err, Ok, error
from ..ir.types import (
    IEC_DINT,
    IEC_INT,
    IEC_LINT,
    BoolType,
    IecType,
    NumType,
    StringType,
    TimeType,
)
from .loader import SpanFactory

_NANOSECONDS: dict[str, int] = {
    "d": 86_400_000_000_000,
    "h": 3_600_000_000_000,
    "m": 60_000_000_000,
    "s": 1_000_000_000,
    "ms": 1_000_000,
    "us": 1_000,
    "ns": 1,
}


def int_constant(node: ast.expr) -> int | None:
    """The integer value of a literal, or None. Rejects bools, which are ints in Python."""
    if isinstance(node, ast.Constant) and isinstance(node.value, int):
        if isinstance(node.value, bool):
            return None
        return node.value
    return None


def str_constant(node: ast.expr) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def literal_constant(node: ast.expr) -> bool | int | float | str | None:
    """The value of a Python literal, or None when ``node`` is not one.

    A minus sign does not make an expression un-literal: Python parses ``-1`` as
    a `UnaryOp`, so a rule that accepted only `ast.Constant` refused every
    negative initial value. Only a sign in front of a number is folded here;
    ``-x`` is an expression, not a literal, and `None` is not a PLC value.
    """
    if isinstance(node, ast.Constant) and isinstance(node.value, (bool, int, float, str)):
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        value = literal_constant(node.operand)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return -value if isinstance(node.op, ast.USub) else value
    return None


def integer_type(value: int) -> NumType | None:
    """The narrowest IEC integer type that holds ``value``, or None when none does.

    A Python integer is unbounded and an IEC integer is not. Typing every literal
    as `INT` would make ``40000`` a 16-bit value that does not fit its own type —
    the generator then writes a number the declared type cannot hold, and the
    simulator wraps it — and would also make a literal narrower than `INT`
    unusable (`SINT` would need a conversion function for ``1``). The declared
    type follows the value, so the widest it can ever be is `LINT`; a value past
    that is not an IEC literal and the caller reports it.
    """
    if -(1 << 15) <= value < (1 << 15):
        return IEC_INT
    if -(1 << 31) <= value < (1 << 31):
        return IEC_DINT
    if -(1 << 63) <= value < (1 << 63):
        return IEC_LINT
    return None


def integer_fits(value: int, iec: NumType) -> bool:
    """Whether the integer ``value`` is representable in the integer type ``iec``."""
    if iec.is_real:
        return False
    if iec.signed:
        low = -(1 << (iec.bits - 1))
        high = (1 << (iec.bits - 1)) - 1
    else:
        low = 0
        high = (1 << iec.bits) - 1
    return low <= value <= high


def literal_fits(value: bool | int | float | str, iec: IecType) -> bool:
    """Whether a Python literal is a possible initial value for ``iec``.

    The rule is about the *declared* type, not about Python's: `True` is an
    `int` to Python and a `BOOL` to IEC, `3` is not a `BOOL`, and `'x'` is not an
    `INT`. An integer is checked against the type's own range, so an `INT` tag
    cannot be declared with `40000`. An array and a function-block instance take
    a structured initial that a scalar literal cannot express; the frontend
    accepts neither today, and this says so rather than treating a string as one.
    """
    if isinstance(iec, BoolType):
        return type(value) is bool
    if isinstance(iec, StringType):
        return type(value) is str
    if isinstance(iec, TimeType):
        # The IR holds a TIME as nanoseconds, and a negative duration is legal
        # arithmetic (the IEC generator spells it `-T#5s`), so the sign is not a
        # reason to refuse one.
        return isinstance(value, int) and not isinstance(value, bool)
    if isinstance(iec, NumType):
        if isinstance(value, bool):
            return False
        if iec.is_real:
            if not isinstance(value, (int, float)):
                return False
            try:
                return math.isfinite(float(value))
            except OverflowError:
                return False
        return isinstance(value, int) and integer_fits(value, iec)
    return False


def keyword_map(
    call: ast.Call,
    spans: SpanFactory,
) -> CompileResult[dict[str, ast.expr]]:
    """Named arguments as a dict, rejecting ``**kwargs`` and duplicates."""
    out: dict[str, ast.expr] = {}
    for kw in call.keywords:
        if kw.arg is None:
            return Err(
                DiagnosticSet(
                    (
                        error(
                            "E-SYN-042",
                            "argument unpacking is not a PLC construct",
                            spans.span(kw.value),
                            "pass each argument by name",
                        ),
                    )
                )
            )
        if kw.arg in out:
            return Err(
                DiagnosticSet(
                    (
                        error(
                            "E-SYN-043",
                            f"argument '{kw.arg}' is passed twice",
                            spans.span(kw.value),
                        ),
                    )
                )
            )
        out[kw.arg] = kw.value
    return Ok(out)


def parse_time_literal(node: ast.Call, spans: SpanFactory) -> CompileResult[int]:
    """``TIME(s=5, ms=50)`` -> 5_050_000_000.

    The DSL spells durations this way because IEC's ``T#5s`` is not valid
    Python: ``#`` starts a comment, so the whole literal would be unparseable.
    The ST generator emits the IEC spelling from the nanoseconds this returns.
    """
    keywords = keyword_map(node, spans)
    if isinstance(keywords, Err):
        return keywords
    if not keywords.value:
        return Err(
            DiagnosticSet(
                (
                    error(
                        "E-TYP-031",
                        "a TIME literal needs at least one unit",
                        spans.span(node),
                        "write TIME(s=5) or TIME(ms=500)",
                    ),
                )
            )
        )
    total = 0
    for unit, value_node in keywords.value.items():
        if unit not in _NANOSECONDS:
            return Err(
                DiagnosticSet(
                    (
                        error(
                            "E-TYP-030",
                            f"'{unit}' is not a TIME unit",
                            spans.span(value_node),
                            "use d, h, m, s, ms, us or ns",
                        ),
                    )
                )
            )
        amount = int_constant(value_node)
        if amount is None:
            return Err(
                DiagnosticSet(
                    (
                        error(
                            "E-TYP-032",
                            f"TIME unit '{unit}' must be a whole number",
                            spans.span(value_node),
                        ),
                    )
                )
            )
        total += amount * _NANOSECONDS[unit]
    return Ok(total)
