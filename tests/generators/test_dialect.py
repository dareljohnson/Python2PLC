"""The IEC dialect reproduces this project's own spelling, and nothing else.

Every assertion here is a byte the corpus goldens already pin, restated as a
unit, so a change to the dialect that would move a golden fails here first and
with a name instead of a diff.
"""

from p2plc.generators.dialect import IEC
from p2plc.ir.program import CounterPreset, TimerPreset


def test_iec_prologue_sets_a_timer_preset() -> None:
    """A declared preset is an assignment before the call, not a comment.

    IEC keeps an instance's inputs between scans, but an input nobody assigns is
    zero. The declaration's comment records the number; this is the statement
    that makes the emitted program run on it.
    """
    assert IEC.prologue("TON", "jam", TimerPreset(ns=5_000_000_000)) == "jam.PT := T#5s"


def test_iec_prologue_sets_a_counter_preset() -> None:
    assert IEC.prologue("CTU", "parts", CounterPreset(value=5)) == "parts.PV := 5"


def test_iec_prologue_is_none_when_there_is_no_preset() -> None:
    assert IEC.prologue("R_TRIG", "edge", None) is None


def test_iec_name_is_the_name() -> None:
    assert IEC.name("sealed") == "sealed"


def test_iec_literals() -> None:
    assert IEC.literal(True) == "TRUE"
    assert IEC.literal(False) == "FALSE"
    assert IEC.literal(7) == "7"
    assert IEC.literal(1.0) == "1.0"
    assert IEC.literal("a'b") == "'a$'b'"


def test_iec_time_literal_uses_the_largest_units_that_divide() -> None:
    assert IEC.time_literal(5_000_000_000) == "T#5s"
    assert IEC.time_literal(1_500_000_000) == "T#1s500ms"
    assert IEC.time_literal(0) == "T#0s"
    assert IEC.time_literal(-2_000_000) == "-T#2ms"


def test_iec_function_call() -> None:
    assert IEC.function("ABS", ("x",)) == "ABS(x)"
    assert IEC.function("LIMIT", ("lo", "x", "hi")) == "LIMIT(lo, x, hi)"
    assert IEC.function("INT_TO_DINT", ("x",)) == "INT_TO_DINT(x)"


def test_iec_invocation_is_named_with_named_arguments() -> None:
    assert IEC.invoke("TON", "jam", (("IN", "TRUE"), ("PT", "T#5s"))) == (
        "jam(IN := TRUE, PT := T#5s)"
    )
    assert IEC.invoke("CTU", "count", ()) == "count()"


def test_iec_member_is_a_dot() -> None:
    assert IEC.member("TON", "jam", "Q") == "jam.Q"


def test_iec_comment_cannot_nest() -> None:
    assert IEC.comment("run") == "(* run *)"
    assert IEC.comment("a (* b *) c") == "(* a ( * b * ) c *)"
