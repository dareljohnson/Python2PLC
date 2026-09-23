"""The IEC 61131-3 type system, plus the widening rules the frontend enforces."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


class IecType(ABC):
    """Base for every IEC 61131-3 data type."""

    @property
    @abstractmethod
    def name(self) -> str:
        """The IEC spelling of this type, as it appears in Structured Text."""

    def __str__(self) -> str:
        return self.name


@dataclass(frozen=True, slots=True)
class BoolType(IecType):
    @property
    def name(self) -> str:
        return "BOOL"


@dataclass(frozen=True, slots=True)
class NumType(IecType):
    """An integer or floating-point type.

    ``signed`` is None for real types, where signedness is not meaningful.
    """

    type_name: str
    bits: int
    signed: bool | None
    is_real: bool = False

    @property
    def name(self) -> str:
        return self.type_name

    @property
    def is_integer(self) -> bool:
        return not self.is_real


@dataclass(frozen=True, slots=True)
class TimeType(IecType):
    @property
    def name(self) -> str:
        return "TIME"


@dataclass(frozen=True, slots=True)
class StringType(IecType):
    @property
    def name(self) -> str:
        return "STRING"


@dataclass(frozen=True, slots=True)
class ArrayType(IecType):
    element: IecType
    length: int

    @property
    def name(self) -> str:
        return f"ARRAY[0..{self.length - 1}] OF {self.element.name}"


@dataclass(frozen=True, slots=True)
class FbInstanceType(IecType):
    """The type of a function-block instance tag, e.g. a TON or a CTU."""

    fb_name: str
    params: tuple[str, ...] = ()

    @property
    def name(self) -> str:
        return self.fb_name


# ── Canonical instances ──
# Prefixed to avoid shadowing builtins inside core modules. The DSL exposes the
# unprefixed spellings (BOOL, INT, …) as annotation classes in p2plc.dsl.types.

IEC_BOOL = BoolType()

IEC_SINT = NumType("SINT", 8, signed=True)
IEC_INT = NumType("INT", 16, signed=True)
IEC_DINT = NumType("DINT", 32, signed=True)
IEC_LINT = NumType("LINT", 64, signed=True)

IEC_USINT = NumType("USINT", 8, signed=False)
IEC_UINT = NumType("UINT", 16, signed=False)
IEC_UDINT = NumType("UDINT", 32, signed=False)
IEC_ULINT = NumType("ULINT", 64, signed=False)

IEC_REAL = NumType("REAL", 32, signed=None, is_real=True)
IEC_LREAL = NumType("LREAL", 64, signed=None, is_real=True)

IEC_TIME = TimeType()
IEC_STRING = StringType()


def can_widen(src: IecType, dst: IecType) -> bool:
    """Return True when ``src`` converts to ``dst`` implicitly.

    Implicit narrowing is rejected; the frontend requires an explicit
    conversion function (``TO_INT(x)``) for that.
    """
    if src == dst:
        return True

    if isinstance(src, NumType) and isinstance(dst, NumType):
        if src.is_real:
            # Real -> real only widens. Real -> integer is never implicit.
            return dst.is_real and dst.bits >= src.bits
        # src is an integer.
        if dst.is_real:
            # Integer -> real is allowed once the destination has a real
            # payload of 32 bits or more, matching IEC practice.
            return dst.bits >= 32
        # Integer -> integer: the destination must hold every source value.
        if src.signed and not dst.signed:
            # An unsigned destination cannot hold a negative.
            return False
        if dst.signed and not src.signed:
            # The extra bit pays for the sign: UINT (0..65535) fits a DINT,
            # but a USINT (0..255) does not fit a SINT.
            return dst.bits >= src.bits + 1
        return dst.bits >= src.bits

    return False


def common_type(a: IecType, b: IecType) -> IecType | None:
    """The type both operands can widen to, or None when there is none."""
    if a == b:
        return a
    if can_widen(a, b):
        return b
    if can_widen(b, a):
        return a
    return None
