import ast

import pytest

from p2plc.diagnostics import Err, Ok
from p2plc.frontend.literal import (
    int_constant,
    integer_fits,
    integer_type,
    keyword_map,
    literal_constant,
    literal_fits,
    parse_time_literal,
    str_constant,
)
from p2plc.frontend.loader import SpanFactory
from p2plc.ir.types import (
    IEC_BOOL,
    IEC_DINT,
    IEC_INT,
    IEC_LINT,
    IEC_REAL,
    IEC_SINT,
    IEC_STRING,
    IEC_TIME,
    IEC_UINT,
    IecType,
    NumType,
)

SPANS = SpanFactory("t.py")


def call(source: str) -> ast.Call:
    node = ast.parse(source, mode="eval").body
    assert isinstance(node, ast.Call)
    return node


def test_keyword_map_rejects_argument_unpacking() -> None:
    result = keyword_map(call("f(**rest)"), SPANS)
    assert isinstance(result, Err)
    assert result.diagnostics.errors[0].code == "E-SYN-042"


def test_keyword_map_rejects_a_duplicate_argument() -> None:
    result = keyword_map(call("f(a=1, a=2)"), SPANS)
    assert isinstance(result, Err)
    assert result.diagnostics.errors[0].code == "E-SYN-043"


def test_keyword_map_collects_named_arguments() -> None:
    result = keyword_map(call("f(a=1, b=2)"), SPANS)
    assert isinstance(result, Ok)
    assert set(result.value) == {"a", "b"}


def test_time_literal_accumulates_units() -> None:
    result = parse_time_literal(call("TIME(s=5, ms=50)"), SPANS)
    assert isinstance(result, Ok)
    assert result.value == 5_050_000_000


def test_time_literal_rejects_an_unknown_unit() -> None:
    result = parse_time_literal(call("TIME(seconds=5)"), SPANS)
    assert isinstance(result, Err)
    assert result.diagnostics.errors[0].code == "E-TYP-030"


def test_time_literal_rejects_a_non_integer_unit() -> None:
    result = parse_time_literal(call("TIME(s=1.5)"), SPANS)
    assert isinstance(result, Err)


def test_time_literal_requires_at_least_one_unit() -> None:
    result = parse_time_literal(call("TIME()"), SPANS)
    assert isinstance(result, Err)


def test_helpers_read_plain_constants() -> None:
    assert int_constant(ast.parse("7", mode="eval").body) == 7
    assert str_constant(ast.parse("'hi'", mode="eval").body) == "hi"


def test_a_negated_number_is_still_a_literal() -> None:
    assert literal_constant(ast.parse("-1", mode="eval").body) == -1
    assert literal_constant(ast.parse("-2.5", mode="eval").body) == -2.5
    assert literal_constant(ast.parse("+1", mode="eval").body) == 1


def test_an_expression_is_not_a_literal() -> None:
    assert literal_constant(ast.parse("-x", mode="eval").body) is None
    assert literal_constant(ast.parse("None", mode="eval").body) is None


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (-32768, IEC_INT),
        (-1, IEC_INT),
        (0, IEC_INT),
        (32767, IEC_INT),
        (32768, IEC_DINT),
        (-2147483648, IEC_DINT),
        (2147483647, IEC_DINT),
        (2147483648, IEC_LINT),
    ],
)
def test_an_integer_literal_gets_the_narrowest_type_that_holds_it(
    value: int, expected: IecType
) -> None:
    assert integer_type(value) is expected


def test_an_integer_past_64_bits_has_no_iec_type() -> None:
    assert integer_type(1 << 63) is None
    assert integer_type(-(1 << 63)) is IEC_LINT
    assert integer_type(-(1 << 63) - 1) is None


@pytest.mark.parametrize(
    ("value", "iec_type", "fits"),
    [
        (127, IEC_SINT, True),
        (128, IEC_SINT, False),
        (-128, IEC_SINT, True),
        (-129, IEC_SINT, False),
        (65535, IEC_UINT, True),
        (-1, IEC_UINT, False),
        (40000, IEC_INT, False),
        (40000, IEC_DINT, True),
    ],
)
def test_an_integer_is_checked_against_the_type_width(
    value: int, iec_type: NumType, fits: bool
) -> None:
    assert integer_fits(value, iec_type) is fits


@pytest.mark.parametrize(
    ("value", "iec_type", "fits"),
    [
        (True, IEC_BOOL, True),
        (3, IEC_BOOL, False),
        ("x", IEC_STRING, True),
        (3, IEC_STRING, False),
        (3, IEC_INT, True),
        ("x", IEC_INT, False),
        (2.5, IEC_INT, False),
        (2, IEC_REAL, True),
        (2.5, IEC_REAL, True),
        (True, IEC_REAL, False),
        (250_000_000, IEC_TIME, True),
        (250.5, IEC_TIME, False),
    ],
)
def test_a_literal_is_checked_against_the_declared_type(
    value: bool | int | float | str, iec_type: IecType, fits: bool
) -> None:
    assert literal_fits(value, iec_type) is fits


def test_a_non_finite_real_is_not_an_initial_value() -> None:
    assert literal_fits(float("inf"), IEC_REAL) is False
    assert literal_fits(1e999, IEC_REAL) is False


def test_helpers_reject_values_of_the_wrong_kind() -> None:
    """``True`` is an ``int`` in Python; for a channel number it must not count."""
    assert int_constant(ast.parse("True", mode="eval").body) is None
    assert str_constant(ast.parse("True", mode="eval").body) is None
    assert int_constant(ast.parse("x", mode="eval").body) is None
