"""IEC arithmetic over its whole range, not at the points someone typed out.

Task 15's example tests fix the interesting cases. These fix the rules: every
result lands inside the width it was written to, division and MOD agree for
every pair, and the sign rules hold generally rather than for four hand-picked
operands.
"""

from __future__ import annotations

import math

from hypothesis import find, given
from hypothesis.strategies import integers, sampled_from, tuples
from strategies import PROPERTIES

from p2plc.ir.types import (
    IEC_DINT,
    IEC_INT,
    IEC_LREAL,
    IEC_REAL,
    IEC_SINT,
    IEC_UINT,
    IEC_USINT,
    NumType,
)
from p2plc.sim.values import convert, imod, trunc_div, wrap

INTEGER_TYPES = sampled_from([IEC_SINT, IEC_INT, IEC_DINT, IEC_USINT, IEC_UINT])

OPERANDS = tuples(
    integers(min_value=-(2**31), max_value=2**31 - 1),
    integers(min_value=-(2**16), max_value=2**16 - 1).filter(lambda b: b != 0),
)

WIDE = integers(min_value=-(2**40), max_value=2**40)


def range_of(iec: NumType) -> tuple[int, int]:
    """The values an IEC integer type can hold."""
    if not iec.signed:
        return 0, 2**iec.bits - 1
    return -(2 ** (iec.bits - 1)), 2 ** (iec.bits - 1) - 1


def truncated_pair(a: int, b: int) -> tuple[int, int]:
    """Truncated division and remainder, derived from Python's floored pair.

    Deliberately not a restatement of the implementation: this derives the
    truncated forms from ``divmod``, which floors, so agreement is evidence
    rather than arithmetic identity.
    """
    quotient, remainder = divmod(a, b)
    if remainder != 0 and (a < 0) != (b < 0):
        return quotient + 1, remainder - b
    return quotient, remainder


@PROPERTIES
@given(OPERANDS)
def test_division_and_modulo_agree(pair: tuple[int, int]) -> None:
    """Both halves match a truncated pair derived from Python's floored divmod.

    ``trunc_div(a, b) * b + imod(a, b) == a`` held here until this test replaced
    it, and it held by construction: ``imod`` is *defined* as
    ``a - trunc_div(a, b) * b``, so the identity restates the definition and
    passes for any ``trunc_div`` at all. It cannot fail, so it is not evidence,
    and it must not be reinstated as the oracle.
    """
    a, b = pair
    quotient, remainder = truncated_pair(a, b)
    assert trunc_div(a, b) == quotient
    assert imod(a, b) == remainder


@PROPERTIES
@given(OPERANDS)
def test_the_remainder_is_smaller_than_the_divisor(pair: tuple[int, int]) -> None:
    a, b = pair
    assert abs(imod(a, b)) < abs(b)


@PROPERTIES
@given(OPERANDS)
def test_the_remainder_takes_the_sign_of_the_dividend(pair: tuple[int, int]) -> None:
    """Python's % takes the divisor's sign. A controller takes the dividend's."""
    a, b = pair
    remainder = imod(a, b)
    assert remainder == 0 or (remainder < 0) == (a < 0)


@PROPERTIES
@given(OPERANDS)
def test_division_truncates_toward_zero(pair: tuple[int, int]) -> None:
    """The quotient never overshoots: -7 / 2 is -3, and flooring would give -4."""
    a, b = pair
    assert abs(trunc_div(a, b)) == abs(a) // abs(b)
    assert abs(trunc_div(a, b) * b) <= abs(a)


@PROPERTIES
@given(WIDE, INTEGER_TYPES)
def test_a_wrapped_value_fits_its_type(value: int, iec: NumType) -> None:
    low, high = range_of(iec)
    wrapped = wrap(value, iec)
    assert isinstance(wrapped, int)
    assert low <= wrapped <= high


@PROPERTIES
@given(WIDE, INTEGER_TYPES)
def test_wrapping_is_idempotent(value: int, iec: NumType) -> None:
    """Wrapping an already-wrapped value changes nothing."""
    once = wrap(value, iec)
    assert wrap(once, iec) == once


@PROPERTIES
@given(WIDE, INTEGER_TYPES)
def test_wrapping_keeps_the_value_modulo_its_width(value: int, iec: NumType) -> None:
    """The defining congruence: the bit pattern is what survives a wrap."""
    modulus = 2**iec.bits
    assert wrap(value, iec) % modulus == value % modulus


@PROPERTIES
@given(
    integers(min_value=-(2**31), max_value=2**31 - 1),
    INTEGER_TYPES,
)
def test_a_conversion_stays_inside_the_target_range(value: int, iec: NumType) -> None:
    """A conversion wraps rather than raising, so it must still land in range."""
    low, high = range_of(iec)
    converted = convert(value, iec)
    assert isinstance(converted, int)
    assert low <= converted <= high


@PROPERTIES
@given(sampled_from([True, False]), INTEGER_TYPES)
def test_a_conversion_of_a_bool_is_zero_or_one(flag: bool, iec: NumType) -> None:
    """A BOOL is a number in every target language, and true is one."""
    assert convert(flag, iec) == int(flag)


@PROPERTIES
@given(
    integers(min_value=-(2**31), max_value=2**31 - 1),
    sampled_from([IEC_REAL, IEC_LREAL]),
)
def test_a_conversion_to_a_real_is_exact(value: int, iec: NumType) -> None:
    """A conversion to a real changes the type, never the value."""
    assert convert(value, iec) == float(value)


@PROPERTIES
@given(
    integers(min_value=-100, max_value=100),
    sampled_from([IEC_SINT, IEC_INT, IEC_DINT]),
)
def test_a_conversion_of_a_real_truncates_toward_zero(value: int, iec: NumType) -> None:
    """A controller truncates toward zero and so does Python's int().

    The values stay inside SINT so the conversion never wraps: this property is
    about the direction of truncation, not about the width.
    """
    sample = value / 2.0
    assert convert(sample, iec) == math.trunc(sample)


def test_the_operands_reach_the_cases_that_tell_iec_from_python() -> None:
    """A property is only as good as the values it is handed.

    If no reachable pair makes IEC's rules differ from Python's, every property
    above is vacuously true. ``find`` is deterministic, so this fails the moment
    someone narrows the strategy rather than only on an unlucky run.
    """
    divided = find(
        OPERANDS,
        lambda pair: trunc_div(*pair) != pair[0] // pair[1],
    )
    assert divided[0] < 0 or divided[1] < 0
    modulo = find(
        OPERANDS,
        lambda pair: imod(*pair) != pair[0] % pair[1],
    )
    assert modulo[0] < 0 or modulo[1] < 0


def test_the_widths_reach_a_value_that_actually_wraps() -> None:
    """Wrapping properties over values that always fit would prove nothing."""
    value, iec = find(
        tuples(WIDE, INTEGER_TYPES),
        lambda pair: wrap(pair[0], pair[1]) != pair[0],
    )
    assert value != 0
    assert range_of(iec) != (0, 0)
