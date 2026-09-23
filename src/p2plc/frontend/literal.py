"""Literal parsing shared by declaration handling and expression elaboration.

``TIME(s=5, ms=50)`` appears both as a timer preset in a declaration and as a
``PT`` argument in a routine body, so it is parsed in one place.
"""

from __future__ import annotations

import ast

from ..diagnostics import CompileResult, DiagnosticSet, Err, Ok, error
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
