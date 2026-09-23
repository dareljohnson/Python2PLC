import ast

from p2plc.diagnostics import Err, Ok
from p2plc.frontend.literal import int_constant, keyword_map, parse_time_literal, str_constant
from p2plc.frontend.loader import SpanFactory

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


def test_helpers_reject_values_of_the_wrong_kind() -> None:
    """``True`` is an ``int`` in Python; for a channel number it must not count."""
    assert int_constant(ast.parse("True", mode="eval").body) is None
    assert str_constant(ast.parse("True", mode="eval").body) is None
    assert int_constant(ast.parse("x", mode="eval").body) is None
