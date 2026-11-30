import pytest

from p2plc.ir.types import (
    IEC_DINT,
    IEC_INT,
    IEC_LREAL,
    IEC_REAL,
    IEC_SINT,
    IEC_UINT,
    IEC_USINT,
)
from p2plc.sim.values import convert, imod, trunc_div, wrap


def test_wrapping_keeps_an_in_range_value() -> None:
    assert wrap(1000, IEC_INT) == 1000


def test_an_integer_type_wraps_at_its_width() -> None:
    assert wrap(32768, IEC_INT) == -32768
    assert wrap(-32769, IEC_INT) == 32767


def test_a_narrow_type_wraps_sooner() -> None:
    assert wrap(128, IEC_SINT) == -128


def test_a_wider_type_holds_more() -> None:
    assert wrap(32768, IEC_DINT) == 32768


def test_a_real_type_is_never_wrapped() -> None:
    assert wrap(32768, IEC_REAL) == 32768


def test_an_unsigned_type_never_holds_a_negative_value() -> None:
    """A UINT is 0..65535. Wrapping it two's-complement would make 40000 negative."""
    assert wrap(40000, IEC_UINT) == 40000
    assert wrap(-1, IEC_UINT) == 65535
    assert wrap(65536, IEC_UINT) == 0


def test_a_narrow_unsigned_type_wraps_at_its_width() -> None:
    assert wrap(200, IEC_USINT) == 200
    assert wrap(-1, IEC_USINT) == 255
    assert wrap(256, IEC_USINT) == 0


def test_division_truncates_toward_zero() -> None:
    """IEC truncates; Python's // floors. -7 / 2 is -3 on a controller."""
    assert trunc_div(7, 2) == 3
    assert trunc_div(-7, 2) == -3
    assert trunc_div(7, -2) == -3
    assert trunc_div(-7, -2) == 3


def test_modulo_takes_the_sign_of_the_dividend() -> None:
    """Python's % takes the divisor's sign; IEC takes the dividend's."""
    assert imod(7, 2) == 1
    assert imod(-7, 2) == -1
    assert imod(7, -2) == 1


def test_division_and_modulo_match_a_known_table() -> None:
    """The pair checked against quotients and remainders written out by hand.

    Asserting ``trunc_div(a, b) * b + imod(a, b) == a`` would prove nothing:
    ``imod`` is *defined* as ``a - trunc_div(a, b) * b``, so the two sides differ
    by substitution alone and the assertion cannot fail. The table is the oracle
    instead. It covers all four sign combinations, a zero quotient with a
    non-zero remainder, and both extremes of DINT.
    """
    table = (
        (7, 2, 3, 1),
        (-7, 2, -3, -1),
        (7, -2, -3, 1),
        (-7, -2, 3, -1),
        (6, 3, 2, 0),
        (-6, 3, -2, 0),
        (0, 5, 0, 0),
        (1, 4, 0, 1),
        (-1, 4, 0, -1),
        (2147483647, 3, 715827882, 1),
        (-2147483647, 3, -715827882, -1),
    )
    for a, b, quotient, remainder in table:
        assert trunc_div(a, b) == quotient
        assert imod(a, b) == remainder
        # Checks the table itself: q * b + r == a is what defines the pair, so a
        # mis-transcribed row is caught here rather than passing silently.
        assert quotient * b + remainder == a


def test_the_most_negative_dint_divided_by_minus_one_wraps() -> None:
    """A decision, not an accident: the wrap is silent and deliberate.

    IEC 61131-3 leaves integer overflow implementation-defined, and a
    fixed-width controller wraps here too — so the simulator wraps, because
    being faithful to the target is what makes it a usable oracle. Python would
    have returned 2147483648, one past DINT's maximum, and inventing a fault a
    real controller does not raise would be the wrong direction. The intermediate
    is a Python int, so it is the assignment back to a DINT that wraps.
    """
    quotient = trunc_div(-2147483648, -1)
    assert quotient == 2147483648
    assert wrap(quotient, IEC_DINT) == -2147483648
    assert imod(-2147483648, -1) == 0


def test_division_by_zero_is_a_fault_not_a_wrong_answer() -> None:
    with pytest.raises(ZeroDivisionError):
        trunc_div(1, 0)


def test_conversion_to_an_integer_truncates_toward_zero() -> None:
    assert convert(2.9, IEC_INT) == 2
    assert convert(-2.9, IEC_INT) == -2


def test_conversion_to_a_real_is_exact() -> None:
    assert convert(3, IEC_REAL) == 3.0
    assert isinstance(convert(3, IEC_LREAL), float)


def test_conversion_wraps_into_the_target_width() -> None:
    """DINT 40000 does not fit an INT, and a controller wraps rather than lying."""
    assert convert(40000, IEC_INT) == -25536


def test_conversion_to_an_unsigned_type_stays_in_range() -> None:
    assert convert(-1, IEC_UINT) == 65535
    assert convert(70000, IEC_UINT) == 4464


def test_conversion_leaves_a_matching_value_alone() -> None:
    assert convert(True, IEC_INT) == 1
    assert convert(-5, IEC_INT) == -5
