from collections.abc import Mapping

import pytest

from p2plc.ir.nodes import (
    Binary,
    BinaryOp,
    Call,
    Expr,
    Lit,
    Member,
    Ref,
    SourceSpan,
    TimeLit,
    Unary,
    UnaryOp,
)
from p2plc.ir.types import IEC_BOOL, IEC_DINT, IEC_INT, IEC_REAL, IEC_TIME, IecType
from p2plc.sim.evaluate import Evaluator, UnsupportedExpression

SPAN = SourceSpan("t.py", 1, 1, 1, 2)


class FakeAccess:
    """A stand-in for the tag store, so evaluation can be tested on its own."""

    def __init__(
        self,
        values: Mapping[str, object] | None = None,
        members: Mapping[tuple[str, str], object] | None = None,
    ) -> None:
        self._values: Mapping[str, object] = values or {}
        self._members: Mapping[tuple[str, str], object] = members or {}

    def value(self, path: str) -> object:
        return self._values[path]

    def member(self, path: str, name: str) -> object:
        return self._members[(path, name)]


def lit(value: bool | int | float | str, iec: IecType = IEC_INT) -> Lit:
    return Lit(value, iec, SPAN)


def ref(path: str, iec: IecType = IEC_INT) -> Ref:
    return Ref(path, iec, SPAN)


def binary(op: BinaryOp, left: Expr, right: Expr, iec: IecType = IEC_INT) -> Binary:
    return Binary(op, left, right, iec, SPAN)


def unary(op: UnaryOp, operand: Expr, iec: IecType = IEC_INT) -> Unary:
    return Unary(op, operand, iec, SPAN)


def evaluated(expr: Expr, access: FakeAccess | None = None) -> object:
    return Evaluator(access or FakeAccess()).evaluate(expr)


def call(func: str, *args: Expr, iec: IecType = IEC_INT) -> Call:
    return Call(func, tuple(args), iec, SPAN)


def time(ns: int) -> TimeLit:
    return TimeLit(ns, IEC_TIME, SPAN)


def test_to_int_of_time_is_whole_milliseconds() -> None:
    assert evaluated(call("TO_INT", time(5_000_000))) == 5
    assert evaluated(call("TO_INT", time(5_500_000))) == 5
    assert evaluated(call("TO_INT", time(-5_500_000))) == -5


def test_to_int_of_an_int_is_the_value() -> None:
    assert evaluated(call("TO_INT", lit(7))) == 7


# ── Leaves ──


def test_a_literal_evaluates_to_its_value() -> None:
    assert evaluated(lit(42)) == 42


def test_a_boolean_literal_stays_a_bool() -> None:
    assert evaluated(lit(True, IEC_BOOL)) is True


def test_a_time_literal_evaluates_to_nanoseconds() -> None:
    assert evaluated(TimeLit(5_000_000_000, IEC_TIME, SPAN)) == 5_000_000_000


def test_a_reference_reads_through_the_access() -> None:
    access = FakeAccess({"Conveyor.tally": 7})
    assert Evaluator(access).evaluate(ref("Conveyor.tally")) == 7


def test_a_member_reads_through_the_access() -> None:
    access = FakeAccess(members={("Conveyor.jam", "Q"): True})
    assert Evaluator(access).evaluate(Member(ref("Conveyor.jam"), "Q", IEC_BOOL, SPAN))


# ── Logic ──


def test_logic_operators_are_evaluated_unconditionally() -> None:
    """PLC logic has no short circuit: both sides always run."""
    assert evaluated(binary(BinaryOp.AND, lit(True, IEC_BOOL), lit(True, IEC_BOOL), IEC_BOOL))
    assert not evaluated(
        binary(BinaryOp.OR, lit(False, IEC_BOOL), lit(False, IEC_BOOL), IEC_BOOL)
    )
    assert evaluated(binary(BinaryOp.XOR, lit(True, IEC_BOOL), lit(False, IEC_BOOL), IEC_BOOL)
                     ) is True
    assert evaluated(
        binary(BinaryOp.XOR, lit(True, IEC_BOOL), lit(True, IEC_BOOL), IEC_BOOL)
    ) is False


def test_a_logic_operator_evaluates_both_operands() -> None:
    """A short-circuiting implementation would never read the right operand."""
    reads: list[str] = []

    class Recording(FakeAccess):
        def value(self, path: str) -> object:
            reads.append(path)
            return True

    Evaluator(Recording()).evaluate(
        binary(BinaryOp.OR, lit(True, IEC_BOOL), ref("x", IEC_BOOL), IEC_BOOL)
    )
    assert reads == ["x"]


# ── Comparisons ──


def test_comparisons() -> None:
    assert evaluated(binary(BinaryOp.EQ, lit(2), lit(2), IEC_BOOL)) is True
    assert evaluated(binary(BinaryOp.NE, lit(2), lit(3), IEC_BOOL)) is True
    assert evaluated(binary(BinaryOp.LT, lit(2), lit(3), IEC_BOOL)) is True
    assert evaluated(binary(BinaryOp.LE, lit(3), lit(3), IEC_BOOL)) is True
    assert evaluated(binary(BinaryOp.GT, lit(3), lit(2), IEC_BOOL)) is True
    assert evaluated(binary(BinaryOp.GE, lit(2), lit(3), IEC_BOOL)) is False


# ── Arithmetic ──


def test_arithmetic() -> None:
    assert evaluated(binary(BinaryOp.ADD, lit(2), lit(3))) == 5
    assert evaluated(binary(BinaryOp.SUB, lit(2), lit(3))) == -1
    assert evaluated(binary(BinaryOp.MUL, lit(2), lit(3))) == 6
    assert evaluated(binary(BinaryOp.DIV, lit(7), lit(2))) == 3


def test_division_truncates_toward_zero() -> None:
    assert evaluated(binary(BinaryOp.DIV, lit(-7), lit(2))) == -3


def test_modulo_takes_the_dividend_sign() -> None:
    assert evaluated(binary(BinaryOp.MOD, lit(-7), lit(2))) == -1


def test_real_division_is_true_division() -> None:
    assert evaluated(binary(BinaryOp.DIV, lit(7.0, IEC_REAL), lit(2.0, IEC_REAL), IEC_REAL)) == 3.5


def test_integer_arithmetic_wraps_at_the_result_type() -> None:
    """The IR carries the result type, so the simulator knows the width."""
    assert evaluated(binary(BinaryOp.ADD, lit(32767), lit(1))) == -32768


def test_a_wider_result_type_does_not_wrap() -> None:
    assert (
        evaluated(binary(BinaryOp.ADD, lit(32767, IEC_DINT), lit(1, IEC_DINT), IEC_DINT)) == 32768
    )


def test_negation_wraps() -> None:
    assert evaluated(unary(UnaryOp.NEG, lit(-32768))) == -32768


def test_boolean_not() -> None:
    assert evaluated(unary(UnaryOp.NOT, lit(True, IEC_BOOL), IEC_BOOL)) is False


def test_integer_not_is_a_bitwise_complement() -> None:
    assert evaluated(unary(UnaryOp.NOT, lit(0))) == -1


def test_division_by_zero_reaches_the_runtime() -> None:
    """The scan runtime turns this into a diagnostic; evaluation just raises."""
    with pytest.raises(ZeroDivisionError):
        evaluated(binary(BinaryOp.DIV, lit(1), lit(0)))


# ── Standard functions ──


def test_abs_and_sqrt() -> None:
    assert evaluated(Call("ABS", (lit(-5),), IEC_INT, SPAN)) == 5
    assert evaluated(Call("SQRT", (lit(9.0, IEC_REAL),), IEC_REAL, SPAN)) == 3.0


def test_min_max_and_limit() -> None:
    assert evaluated(Call("MIN", (lit(4), lit(2)), IEC_INT, SPAN)) == 2
    assert evaluated(Call("MAX", (lit(4), lit(2)), IEC_INT, SPAN)) == 4
    assert evaluated(Call("LIMIT", (lit(0), lit(9), lit(5)), IEC_INT, SPAN)) == 5
    assert evaluated(Call("LIMIT", (lit(0), lit(-1), lit(5)), IEC_INT, SPAN)) == 0


def test_sel_picks_with_its_selector() -> None:
    """SEL(G, IN0, IN1): a false selector takes the first value."""
    assert evaluated(Call("SEL", (lit(False, IEC_BOOL), lit(10), lit(20)), IEC_INT, SPAN)) == 10
    assert evaluated(Call("SEL", (lit(True, IEC_BOOL), lit(10), lit(20)), IEC_INT, SPAN)) == 20


def test_conversions() -> None:
    assert evaluated(Call("TO_DINT", (lit(5),), IEC_DINT, SPAN)) == 5
    assert evaluated(Call("TO_REAL", (lit(5),), IEC_REAL, SPAN)) == 5.0
    assert evaluated(Call("TO_INT", (lit(2.9, IEC_REAL),), IEC_INT, SPAN)) == 2


def test_an_abs_of_the_most_negative_value_wraps_back() -> None:
    """ABS(-32768) has no positive INT, so a controller wraps to -32768."""
    assert evaluated(Call("ABS", (lit(-32768),), IEC_INT, SPAN)) == -32768


def test_an_unknown_function_is_our_bug_not_a_user_error() -> None:
    """The frontend rejects unknown functions against STD_FUNCTIONS."""
    with pytest.raises(UnsupportedExpression):
        evaluated(Call("FROBNICATE", (lit(1),), IEC_INT, SPAN))
