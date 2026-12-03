import ast

import pytest

from p2plc.diagnostics import CompileResult, Err, Ok
from p2plc.frontend.loader import SpanFactory
from p2plc.frontend.symbols import SymbolTable
from p2plc.frontend.typecheck import Elaborator, elaborate_expression
from p2plc.ir.nodes import (
    Binary,
    BinaryOp,
    Call,
    Expr,
    Index,
    Lit,
    Member,
    Ref,
    SourceSpan,
    TimeLit,
    Unary,
    UnaryOp,
)
from p2plc.ir.program import Scope, Tag, TagKind
from p2plc.ir.types import (
    IEC_BOOL,
    IEC_DINT,
    IEC_INT,
    IEC_LINT,
    IEC_LREAL,
    IEC_REAL,
    IEC_STRING,
    IEC_TIME,
    IEC_UINT,
    ArrayType,
    FbInstanceType,
    IecType,
)

SPANS = SpanFactory("t.py")


def tag(name: str, iec: IecType, scope: Scope) -> Tag:
    return Tag(
        name=name,
        type=iec,
        kind=TagKind.INTERNAL,
        scope=scope,
        io=None,
        initial=None,
        doc=None,
        span=SourceSpan("t.py", 1, 1, 1, 2),
    )


def fb(name: str, fb_name: str, scope: Scope = Scope.PROGRAM) -> Tag:
    return Tag(
        name=name,
        type=FbInstanceType(fb_name),
        kind=TagKind.INTERNAL,
        scope=scope,
        io=None,
        initial=None,
        doc=None,
        span=SourceSpan("t.py", 1, 1, 1, 2),
    )


SYMBOLS = SymbolTable(
    controller={
        "E_Stop": tag("E_Stop", IEC_BOOL, Scope.CONTROLLER),
        "count": tag("count", IEC_INT, Scope.CONTROLLER),
        "big": tag("big", IEC_DINT, Scope.CONTROLLER),
        "rate": tag("rate", IEC_REAL, Scope.CONTROLLER),
        "wide": tag("wide", IEC_LREAL, Scope.CONTROLLER),
        "label": tag("label", IEC_STRING, Scope.CONTROLLER),
        "elapsed": tag("elapsed", IEC_TIME, Scope.CONTROLLER),
        "tally": tag("tally", IEC_INT, Scope.CONTROLLER),
        "total": tag("total", IEC_UINT, Scope.CONTROLLER),
        "words": tag("words", ArrayType(IEC_INT, length=4), Scope.CONTROLLER),
    },
    pou_name="Conveyor",
    pou={
        "sealed": tag("sealed", IEC_BOOL, Scope.PROGRAM),
        "jam": fb("jam", "TON"),
        "parts": fb("parts", "CTU"),
    },
)


def elab(source: str) -> CompileResult[Expr]:
    return elaborate_expression(ast.parse(source, mode="eval").body, SYMBOLS, SPANS)


def value(source: str) -> Expr:
    result = elab(source)
    assert isinstance(result, Ok), result.diagnostics.items
    return result.value


def code(source: str) -> str:
    result = elab(source)
    assert isinstance(result, Err), result
    return result.diagnostics.errors[0].code


# ── Literals ──


def test_boolean_literal_is_bool() -> None:
    node = value("True")
    assert isinstance(node, Lit)
    assert node.type is IEC_BOOL


def test_integer_literal_is_int_not_dint() -> None:
    assert value("7").type is IEC_INT


def test_an_array_subscript_reads_one_element() -> None:
    node = value("words[1]")
    assert isinstance(node, Index)
    assert node.type is IEC_INT
    assert isinstance(node.index, Lit)
    assert node.index.value == 1


def test_an_array_index_may_be_an_int_tag() -> None:
    node = value("words[count]")
    assert isinstance(node, Index)
    assert isinstance(node.index, Ref)
    assert node.type is IEC_INT


def test_an_array_index_must_be_int() -> None:
    assert code("words[big]") == "E-TYP-072"


def test_an_array_index_must_be_in_range() -> None:
    assert code("words[4]") == "E-TYP-073"
    assert code("words[-1]") == "E-TYP-073"


def test_a_bare_array_is_not_a_value() -> None:
    assert code("words") == "E-TYP-074"


def test_subscripting_a_scalar_is_refused() -> None:
    assert code("count[0]") == "E-TYP-072"


def test_a_large_integer_literal_takes_the_type_that_holds_it() -> None:
    """A Python integer is unbounded; an IEC one is not.

    Typing `40000` as a 16-bit `INT` makes the literal wider than its own type and
    lets it be assigned to an `INT` tag, where the generator writes a number the
    controller must either reject or wrap. The type follows the value instead.
    """
    assert value("40000").type is IEC_DINT
    assert value("2147483648").type is IEC_LINT


def test_an_integer_past_64_bits_is_not_a_literal() -> None:
    assert code("9223372036854775808") == "E-TYP-050"


def test_a_negated_literal_is_folded_and_typed_by_its_value() -> None:
    """`-32768` is the one INT literal on the boundary.

    Its magnitude, `32768`, is a DINT; its value is an INT. Folding the negation
    into the literal is what keeps the declared type and the written number in
    agreement.
    """
    node = value("-32768")
    assert isinstance(node, Lit)
    assert node.value == -32768
    assert node.type is IEC_INT


def test_float_literal_is_real() -> None:
    assert value("1.5").type is IEC_REAL


def test_string_literal_is_string() -> None:
    assert value("'hi'").type is IEC_STRING


def test_none_is_not_a_plc_literal() -> None:
    assert code("None") == "E-TYP-050"


def test_a_time_expression_becomes_a_time_literal() -> None:
    """``TIME(s=5)`` is valid as an argument, not only as a timer preset."""
    node = value("TIME(s=5, ms=50)")
    assert isinstance(node, TimeLit)
    assert node.ns == 5_050_000_000
    assert node.type is IEC_TIME


# ── References ──


def test_a_bare_name_resolves_in_controller_scope() -> None:
    node = value("count")
    assert isinstance(node, Ref)
    assert node.path == "count"
    assert node.type is IEC_INT


def test_self_dot_name_resolves_in_program_scope() -> None:
    node = value("self.sealed")
    assert isinstance(node, Ref)
    assert node.path == "Conveyor.sealed"
    assert node.type is IEC_BOOL


def test_a_program_tag_is_invisible_to_a_bare_name() -> None:
    assert code("sealed") == "E-TYP-052"


def test_a_controller_tag_is_invisible_to_self() -> None:
    assert code("self.count") == "E-TYP-052"


def test_an_fb_output_member_has_the_declared_type() -> None:
    node = value("self.jam.ET")
    assert isinstance(node, Member)
    assert node.name == "ET"
    assert node.type is IEC_TIME
    assert isinstance(node.base, Ref)
    assert node.base.path == "Conveyor.jam"


def test_an_fb_instance_is_not_a_value() -> None:
    assert code("self.jam") == "E-TYP-051"


def test_an_unknown_fb_member_is_rejected() -> None:
    assert code("self.jam.Z") == "E-TYP-058"


def test_a_member_of_an_ordinary_tag_is_rejected() -> None:
    assert code("self.sealed.Q") == "E-TYP-054"


# ── Operators ──


def test_and_of_two_bools_is_bool() -> None:
    node = value("E_Stop & self.sealed")
    assert isinstance(node, Binary)
    assert node.op is BinaryOp.AND
    assert node.type is IEC_BOOL


def test_and_of_two_integers_is_bitwise() -> None:
    assert value("count & tally").type is IEC_INT


def test_mixing_bool_and_integer_in_a_logic_operator_is_rejected() -> None:
    assert code("E_Stop & count") == "E-TYP-055"


def test_addition_widens_to_the_common_type() -> None:
    assert value("count + big").type is IEC_DINT


def test_integer_plus_real_is_real() -> None:
    assert value("count + rate").type is IEC_REAL


def test_real_plus_lreal_is_lreal() -> None:
    assert value("rate + wide").type is IEC_LREAL


def test_addition_of_a_bool_is_rejected() -> None:
    assert code("count + E_Stop") == "E-TYP-056"


def test_time_plus_time_is_time() -> None:
    assert value("elapsed + elapsed").type is IEC_TIME


def test_time_scaled_by_an_integer_is_time() -> None:
    assert value("elapsed * count").type is IEC_TIME


def test_time_plus_an_integer_is_rejected() -> None:
    assert code("elapsed + count") == "E-TYP-059"


def test_comparisons_yield_bool() -> None:
    node = value("count > tally")
    assert isinstance(node, Binary)
    assert node.type is IEC_BOOL


def test_comparing_incompatible_types_is_rejected() -> None:
    assert code("count > E_Stop") == "E-TYP-060"


def test_strings_compare_with_equality() -> None:
    assert value("label == label").type is IEC_BOOL


def test_strings_do_not_compare_with_ordering() -> None:
    assert code("label < label") == "E-TYP-061"


def test_modulo_needs_integers() -> None:
    assert value("count % tally").type is IEC_INT
    assert code("rate % wide") == "E-TYP-056"


def test_modulo_of_two_signednesses_says_which_rule_it_broke() -> None:
    """Both operands are numbers, so "needs two numbers" would misname this fault.

    The two ways MOD fails read differently, and the messages are asserted rather
    than the code alone: the code is the same for both, so a test checking only
    the code cannot tell them apart or notice either message regressing.
    """
    mixed = elab("count % total")
    assert isinstance(mixed, Err), mixed
    error = mixed.diagnostics.errors[0]
    assert error.code == "E-TYP-056"
    assert error.message == "'MOD' needs two integers of one signedness, not INT and UINT"

    not_integers = elab("rate % wide")
    assert isinstance(not_integers, Err), not_integers
    assert not_integers.diagnostics.errors[0].message == (
        "'MOD' needs two integers, not REAL and LREAL"
    )


def test_floor_division_is_not_structured_text() -> None:
    assert code("count // tally") == "E-SYN-045"


def test_exponentiation_is_not_structured_text() -> None:
    assert code("count ** tally") == "E-SYN-046"


def test_bitwise_not_of_a_bool_stays_bool() -> None:
    node = value("~E_Stop")
    assert isinstance(node, Unary)
    assert node.op is UnaryOp.NOT
    assert node.type is IEC_BOOL


def test_negation_of_a_number_keeps_its_type() -> None:
    assert value("-count").type is IEC_INT


def test_negation_of_a_bool_is_rejected() -> None:
    assert code("-E_Stop") == "E-TYP-063"


def test_unary_plus_is_the_identity() -> None:
    node = value("+count")
    assert isinstance(node, Ref)


# ── Standard functions ──


def test_a_conversion_pins_its_result_type() -> None:
    node = value("TO_REAL(count)")
    assert isinstance(node, Call)
    assert node.func == "TO_REAL"
    assert node.type is IEC_REAL


def test_abs_keeps_its_argument_type() -> None:
    assert value("ABS(count)").type is IEC_INT


def test_sqrt_is_real() -> None:
    assert value("SQRT(count)").type is IEC_REAL


def test_min_widens_its_arguments() -> None:
    assert value("MIN(count, big)").type is IEC_DINT


def test_limit_takes_three_arguments() -> None:
    assert value("LIMIT(tally, count, big)").type is IEC_DINT


def test_sel_is_controlled_by_a_bool() -> None:
    assert value("SEL(E_Stop, count, big)").type is IEC_DINT


def test_sel_with_a_non_bool_selector_is_rejected() -> None:
    assert code("SEL(count, tally, big)") == "E-TYP-070"


def test_min_of_incompatible_types_is_rejected() -> None:
    assert code("MIN(count, E_Stop)") == "E-TYP-071"


def test_an_unknown_function_is_rejected() -> None:
    assert code("FROBNICATE(count)") == "E-TYP-066"


def test_a_wrong_arity_is_rejected() -> None:
    assert code("MIN(count)") == "E-TYP-068"


def test_standard_functions_take_positional_arguments() -> None:
    assert code("ABS(x=count)") == "E-TYP-067"


def test_calling_a_function_block_like_a_function_is_rejected() -> None:
    assert code("TON(count)") == "E-TYP-065"


def test_a_function_block_invocation_is_a_statement_not_an_expression() -> None:
    assert code("self.jam(IN=E_Stop)") == "E-TYP-064"


# ── The elaborator is reusable and accumulates ──


def test_elaborator_reports_every_failure_in_one_pass() -> None:
    el = Elaborator(SYMBOLS, SPANS)
    tree = ast.parse("count + E_Stop", mode="eval").body
    assert el.elaborate(tree) is None
    assert len(el.diagnostics.errors) == 1


def test_elaborated_nodes_are_frozen() -> None:
    node = value("count")
    assert isinstance(node, Ref)
    with pytest.raises(AttributeError):
        node.path = "other"  # type: ignore[misc]
