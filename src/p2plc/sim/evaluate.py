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
    Index,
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


def _round_ratio(numerator: int, denominator: int) -> int:
    """Round a rational to the nearest integer, halves away from zero.

    The SCL and SCP descriptions say only that the result is "rounded"; neither
    pins a tie. This is the simulator's stated choice, recorded in
    ``docs/simulator.md``, rather than a rule read from the manual.
    """
    if denominator == 0:
        raise ZeroDivisionError("scaling with a zero divisor")
    if denominator < 0:
        numerator, denominator = -numerator, -denominator
    sign = -1 if numerator < 0 else 1
    magnitude = abs(numerator)
    return sign * ((magnitude + denominator // 2) // denominator)


def _saturate(value: int, iec: IecType) -> int:
    """Clamp a scaling result to its destination type.

    SCL and SCP write the type's extreme value when the result overflows and
    set ``S:0/1``; the simulator has no status word, so it keeps the extreme
    value. Other integer operations wrap instead — this is the instruction's
    documented behaviour, not a change to the arithmetic rule.
    """
    if isinstance(iec, NumType) and not iec.is_real and iec.bits > 0:
        if iec.signed:
            low = -(1 << (iec.bits - 1))
            high = (1 << (iec.bits - 1)) - 1
        else:
            low, high = 0, (1 << iec.bits) - 1
        return max(low, min(value, high))
    return value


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
            case Index(base=Ref(path=path), index=index):
                array = self._access.value(path)
                if not isinstance(array, list):
                    raise UnsupportedExpression(f"{path} is not an array")
                position = as_int(self.evaluate(index))
                if not 0 <= position < len(array):
                    raise ValueError(
                        f"array index {position} is outside 0..{len(array) - 1}"
                    )
                return array[position]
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
            if isinstance(left, bool) and isinstance(right, bool):
                return _LOGIC[op](left, right)
            a, b = as_int(left), as_int(right)
            match op:
                case BinaryOp.AND:
                    return wrap(a & b, iec)
                case BinaryOp.OR:
                    return wrap(a | b, iec)
                case BinaryOp.XOR:
                    return wrap(a ^ b, iec)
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
        if func == "ASR":
            return str(args[0]) == str(args[1])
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
        if func == "MEQ":
            source, mask, compare = (as_int(argument) for argument in args)
            return (source & mask) == (compare & mask)
        if func == "SCL":
            source, rate, offset = (as_int(argument) for argument in args)
            return _saturate(_round_ratio(source * rate, 10_000) + offset, iec)
        if func == "SCP":
            source, input_min, input_max, scaled_min, scaled_max = (
                as_int(argument) for argument in args
            )
            span = input_max - input_min
            if span == 0:
                raise ZeroDivisionError("SCP input span is zero")
            delta = _round_ratio(
                (scaled_max - scaled_min) * (source - input_min), span
            )
            return _saturate(delta + scaled_min, iec)
        if func == "MVM":
            source, mask, destination = (as_int(argument) for argument in args)
            return wrap((source & mask) | (destination & ~mask), iec)
        if func == "SWP":
            value = as_int(args[0]) & 0xFFFF
            return wrap(((value << 8) & 0xFF00) | (value >> 8), iec)
        if func == "DCD":
            # Only bits 0-3 of the source select one of the destination's 16 bits.
            return wrap(1 << (as_int(args[0]) & 0x000F), iec)
        if func == "ENC":
            value = as_int(args[0]) & 0xFFFF
            if value == 0:
                return wrap(0, iec)
            # The least significant set bit's position; multiple bits are not an
            # error on the controller, which reports overflow and encodes the LSB.
            return wrap((value & -value).bit_length() - 1, iec)
        if func == "TOD":
            # Four BCD digits; higher decimal digits overflow on the controller.
            value = abs(as_int(args[0]))
            result = 0
            for index in range(4):
                value, digit = divmod(value, 10)
                result |= digit << (4 * index)
            return wrap(result, iec)
        if func == "FRD":
            value = as_int(args[0])
            result = 0
            for index in range(4):
                digit = (value >> (4 * index)) & 0xF
                if digit > 9:
                    raise ValueError(f"FRD source is not BCD: {value}")
                result += digit * (10**index)
            return wrap(result, iec)
        if func == "GCD":
            value = as_int(args[0]) & 0xFFFF
            if value & 0x8000:
                # A negative Gray input clamps to the positive INT maximum.
                return wrap(32767, iec)
            result = 0
            while value:
                result ^= value
                value >>= 1
            return wrap(result, iec)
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
