"""Evaluate typed IR expressions against a tag image.

The evaluator reads tags through a ``TagAccess`` protocol rather than a concrete
store, so it can be tested without a scan runtime and the runtime can swap in
latching behaviour without this module knowing anything about scans.

Logic operators evaluate both operands, always. That is the point of rejecting
``and``/``or`` in the DSL: a controller has no short circuit, so a simulator that
had one would hide exactly the bugs the DSL was designed to surface.
"""

from __future__ import annotations

import math
from typing import Protocol

from ..ir.nodes import (
    Binary,
    BinaryOp,
    Call,
    Expr,
    Lit,
    Member,
    Ref,
    TimeLit,
    Unary,
    UnaryOp,
)
from ..ir.types import IEC_INT, IEC_TIME, IecType, NumType
from .values import convert, imod, trunc_div, wrap


class UnsupportedExpression(RuntimeError):
    """An expression the simulator has no rule for.

    The frontend rejects every node type it does not build, so reaching here
    means an implementation was dropped, not that a user wrote something odd.
    """


class TagAccess(Protocol):
    """Read access to the scan's tag image."""

    def value(self, path: str) -> object:
        """The current value of a scalar tag at a qualified path."""

    def member(self, path: str, name: str) -> object:
        """The current value of one member of a function-block instance."""


def _num(iec: IecType) -> bool:
    return isinstance(iec, NumType) and iec.is_real


def as_int(value: object) -> int:
    """An IR value as an integer.

    The IR carries every expression's resolved type, so a value that is not
    numeric here is our bug, never a user error.
    """
    if isinstance(value, bool | int | float):
        return int(value)
    raise TypeError(f"expected a numeric value, got {value!r}")


def _real(value: object) -> float:
    """An IR value as a real, for the rules that compute in floating point."""
    if isinstance(value, bool | int | float):
        return float(value)
    raise TypeError(f"expected a numeric value, got {value!r}")


def _milliseconds(ns: int) -> int:
    """Whole milliseconds, truncating toward zero; TIME is nanoseconds here."""
    sign = -1 if ns < 0 else 1
    return sign * (abs(ns) // 1_000_000)


class Evaluator:
    """Evaluates one expression. Stateless apart from the tag image it reads."""

    __slots__ = ("_access",)

    def __init__(self, access: TagAccess) -> None:
        self._access = access

    def evaluate(self, expr: Expr) -> object:
        match expr:
            case Lit(value=value):
                return value
            case TimeLit(ns=ns):
                return ns
            case Ref(path=path):
                return self._access.value(path)
            case Member(base=base, name=name) if isinstance(base, Ref):
                return self._access.member(base.path, name)
            case Unary(op=op, operand=operand, type=iec):
                return self._unary(op, self.evaluate(operand), iec)
            case Binary(op=op, left=left, right=right, type=iec):
                return self._binary(op, self.evaluate(left), self.evaluate(right), iec)
            case Call(func=func, args=args, type=iec):
                values = [self.evaluate(arg) for arg in args]
                if (
                    func in _CONVERSIONS
                    and args
                    and args[0].type is IEC_TIME
                    and iec is IEC_INT
                ):
                    return wrap(_milliseconds(as_int(values[0])), iec)
                return self._call(func, values, iec)
        raise UnsupportedExpression(f"no rule for {type(expr).__name__}")

    def _unary(self, op: UnaryOp, value: object, iec: IecType) -> object:
        match op:
            case UnaryOp.NOT:
                if isinstance(value, bool):
                    return not value
                return wrap(~as_int(value), iec)
            case UnaryOp.NEG:
                if _num(iec):
                    return -_real(value)
                return wrap(-as_int(value), iec)
        raise UnsupportedExpression(f"no rule for {op}")

    def _binary(
        self, op: BinaryOp, left: object, right: object, iec: IecType
    ) -> object:
        if op in _LOGIC:
            return _LOGIC[op](left, right)
        if op in _COMPARE:
            return _COMPARE[op](left, right)
        return self._arith(op, left, right, iec)

    def _arith(
        self, op: BinaryOp, left: object, right: object, iec: IecType
    ) -> object:
        if _num(iec):
            a, b = _real(left), _real(right)
            match op:
                case BinaryOp.ADD:
                    return a + b
                case BinaryOp.SUB:
                    return a - b
                case BinaryOp.MUL:
                    return a * b
                case BinaryOp.DIV:
                    return a / b
            raise UnsupportedExpression(f"no real arithmetic rule for {op}")
        a, b = as_int(left), as_int(right)
        match op:
            case BinaryOp.ADD:
                return wrap(a + b, iec)
            case BinaryOp.SUB:
                return wrap(a - b, iec)
            case BinaryOp.MUL:
                return wrap(a * b, iec)
            case BinaryOp.DIV:
                return wrap(trunc_div(a, b), iec)
            case BinaryOp.MOD:
                return wrap(imod(a, b), iec)
        raise UnsupportedExpression(f"no arithmetic rule for {op}")

    def _call(self, func: str, args: list[object], iec: IecType) -> object:
        if func in _CONVERSIONS:
            return convert(args[0], iec)
        if func == "ABS":
            if _num(iec):
                return abs(_real(args[0]))
            return wrap(abs(as_int(args[0])), iec)
        if func == "SQRT":
            return math.sqrt(_real(args[0]))
        if func == "MIN":
            if _num(iec):
                return min(_real(a) for a in args)
            return wrap(min(as_int(a) for a in args), iec)
        if func == "MAX":
            if _num(iec):
                return max(_real(a) for a in args)
            return wrap(max(as_int(a) for a in args), iec)
        if func == "LIMIT":
            if _num(iec):
                low, value, high = (_real(a) for a in args)
            else:
                low, value, high = (as_int(a) for a in args)
            return max(low, min(value, high))
        if func == "SEL":
            selector = args[0]
            if not isinstance(selector, bool):
                raise TypeError(f"SEL needs a BOOL selector, got {selector!r}")
            return args[1] if not selector else args[2]
        raise UnsupportedExpression(f"no rule for function {func}")


_LOGIC = {
    BinaryOp.AND: lambda a, b: bool(a) and bool(b),
    BinaryOp.OR: lambda a, b: bool(a) or bool(b),
    BinaryOp.XOR: lambda a, b: bool(a) != bool(b),
}

_COMPARE = {
    BinaryOp.EQ: lambda a, b: a == b,
    BinaryOp.NE: lambda a, b: a != b,
    BinaryOp.LT: lambda a, b: a < b,
    BinaryOp.LE: lambda a, b: a <= b,
    BinaryOp.GT: lambda a, b: a > b,
    BinaryOp.GE: lambda a, b: a >= b,
}

_CONVERSIONS = frozenset(
    {"TO_SINT", "TO_INT", "TO_DINT", "TO_LINT", "TO_REAL", "TO_LREAL"}
)
