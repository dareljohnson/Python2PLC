"""IEC arithmetic, which is not Python arithmetic.

Two differences decide whether the simulator is a trustworthy oracle, and both
fail silently if they are missed:

* Division truncates toward zero in IEC and floors in Python, so ``-7 / 2`` is
  ``-3`` on a controller and ``-4`` here. A generator certified against a
  flooring simulator would be certified wrong.
* IEC integer types have a fixed width and wrap on overflow, while Python ints
  are unbounded, so ``32767 + 1`` would be ``32768`` here and ``-32768`` on the
  controller.

Every operation therefore takes the result type the IR already carries and
applies that type's rules, rather than Python's. This is why every IR expression
node has a resolved ``type``: the simulator has no inference to do, so it has no
way to disagree with the generators.
"""

from __future__ import annotations

from ..ir.types import IecType, NumType


def wrap(value: object, iec: IecType) -> object:
    """Reduce a value to the width of its IEC type.

    A signed type wraps two's-complement, so ``32767 + 1`` in an INT is
    ``-32768``. An unsigned type wraps modulo its width, so ``-1`` in a UINT is
    ``65535`` and no unsigned tag ever holds a negative value. Real types are
    returned unchanged: they are floats, and a float has no controller-defined
    wrap. A value that is not an integer under a non-real numeric type is ours
    to reject, so it raises rather than truncating silently. Nothing a user can
    write reaches that raise: a REAL assigned to an integer tag is rejected at
    ``E-TYP-085`` and a REAL function-block argument at ``E-TYP-091`` (both
    measured), so it is our own invariant asserting itself, not a fault to
    report as one.
    """
    if not isinstance(iec, NumType) or iec.is_real or iec.bits <= 0:
        return value
    if not isinstance(value, int):
        raise TypeError(f"expected an integer value for {iec.name}, got {value!r}")
    modulus = 1 << iec.bits
    if not iec.signed:
        return value % modulus
    wrapped = value & (modulus - 1)
    sign_bit = modulus >> 1
    return wrapped - modulus if wrapped & sign_bit else wrapped


def trunc_div(a: int, b: int) -> int:
    """Integer division truncated toward zero, as IEC specifies.

    Python's ``//`` floors, which differs for any negative operand. The quotient
    is built from magnitudes so no float is involved and no precision is lost.
    """
    if b == 0:
        raise ZeroDivisionError("integer division by zero")
    quotient = abs(a) // abs(b)
    return quotient if (a < 0) == (b < 0) else -quotient


def imod(a: int, b: int) -> int:
    """Remainder taking the sign of the dividend, as IEC specifies.

    Kept consistent with ``trunc_div`` by construction: ``trunc_div(a, b) * b +
    imod(a, b) == a`` holds for every pair, which is the invariant a controller
    guarantees and Python's ``%`` does not.
    """
    if b == 0:
        raise ZeroDivisionError("integer modulo by zero")
    return a - trunc_div(a, b) * b


def convert(value: object, target: IecType) -> object:
    """Convert a value to a target IEC type.

    Reaching here means the program asked for the conversion explicitly, because
    the frontend rejects an implicit narrowing assignment. A conversion that
    does not fit wraps rather than raising, which is what a controller does.
    """
    if isinstance(target, NumType):
        if target.is_real:
            return float(value)  # type: ignore[arg-type]
        if isinstance(value, float | bool | int | str):
            return wrap(int(value), target)
        raise TypeError(f"cannot convert a {type(value).__name__} to {target.name}")
    return value
