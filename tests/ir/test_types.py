import pytest

from p2plc.ir.types import (
    IEC_BOOL,
    IEC_DINT,
    IEC_INT,
    IEC_LINT,
    IEC_LREAL,
    IEC_REAL,
    IEC_SINT,
    IEC_TIME,
    IEC_UINT,
    ArrayType,
    IecType,
    can_widen,
    common_type,
)


@pytest.mark.parametrize(
    ("src", "dst"),
    [
        (IEC_SINT, IEC_INT),
        (IEC_INT, IEC_DINT),
        (IEC_DINT, IEC_LINT),
        (IEC_INT, IEC_INT),
        (IEC_REAL, IEC_LREAL),
        (IEC_UINT, IEC_DINT),      # unsigned 16 -> signed 32: value fits
    ],
)
def test_widening_is_allowed(src: IecType, dst: IecType) -> None:
    assert can_widen(src, dst) is True


@pytest.mark.parametrize(
    ("src", "dst"),
    [
        (IEC_INT, IEC_SINT),       # narrowing
        (IEC_DINT, IEC_INT),       # narrowing
        (IEC_LINT, IEC_DINT),      # narrowing
        (IEC_REAL, IEC_INT),       # real -> int is never implicit
        (IEC_LREAL, IEC_REAL),     # narrowing
        (IEC_BOOL, IEC_INT),       # bool does not implicitly become a number
        (IEC_INT, IEC_BOOL),       # nor the reverse
        (IEC_TIME, IEC_DINT),      # TIME is its own domain
    ],
)
def test_narrowing_and_mixed_domains_are_rejected(src: IecType, dst: IecType) -> None:
    assert can_widen(src, dst) is False


def test_integer_to_real_is_allowed_from_16_bits_up() -> None:
    assert can_widen(IEC_INT, IEC_REAL) is True
    assert can_widen(IEC_DINT, IEC_LREAL) is True


def test_widening_is_not_transitive_through_bool() -> None:
    """A chain that passes through BOOL must not silently bridge domains."""
    assert can_widen(IEC_BOOL, IEC_BOOL) is True
    assert can_widen(IEC_BOOL, IEC_REAL) is False


def test_common_type_picks_the_wider_operand() -> None:
    assert common_type(IEC_INT, IEC_DINT) is IEC_DINT
    assert common_type(IEC_DINT, IEC_INT) is IEC_DINT
    assert common_type(IEC_INT, IEC_REAL) is IEC_REAL


def test_common_type_returns_none_when_incompatible() -> None:
    assert common_type(IEC_BOOL, IEC_INT) is None
    assert common_type(IEC_INT, IEC_TIME) is None


def test_array_type_reports_its_element_and_name() -> None:
    arr = ArrayType(IEC_INT, length=8)
    assert arr.element is IEC_INT
    assert arr.name == "ARRAY[0..7] OF INT"


def test_types_are_hashable_and_compare_by_value() -> None:
    assert IEC_INT == IEC_INT
    assert len({IEC_INT, IEC_INT, IEC_DINT}) == 2
