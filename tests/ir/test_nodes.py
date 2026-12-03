from p2plc.ir.nodes import (
    Assign,
    Binary,
    BinaryOp,
    Branch,
    Call,
    FbInvoke,
    For,
    If,
    Index,
    Instruction,
    Lit,
    Member,
    Ref,
    Return,
    SourceSpan,
    TimeLit,
    referenced_paths,
)
from p2plc.ir.types import IEC_BOOL, IEC_INT, IEC_TIME, ArrayType, FbInstanceType


def span() -> SourceSpan:
    return SourceSpan("ex.py", 3, 5, 3, 12)


def test_span_renders_as_file_line_col() -> None:
    assert str(span()) == "ex.py:3:5"


def test_ir_nodes_are_immutable() -> None:
    ref = Ref("Conveyor.sealed", IEC_BOOL, span())
    try:
        ref.path = "other"  # type: ignore[misc]
    except AttributeError:
        return
    raise AssertionError("IR nodes must be frozen")


def test_nodes_compare_by_value() -> None:
    a = Ref("x", IEC_BOOL, span())
    b = Ref("x", IEC_BOOL, span())
    assert a == b
    assert hash(a) == hash(b)


def test_time_literal_carries_nanoseconds_and_the_time_type() -> None:
    lit = TimeLit(5_000_000_000, IEC_TIME, span())
    assert lit.ns == 5_000_000_000
    assert lit.type is IEC_TIME


def test_binary_expression_records_its_resolved_type() -> None:
    expr = Binary(
        BinaryOp.AND,
        Ref("a", IEC_BOOL, span()),
        Ref("b", IEC_BOOL, span()),
        IEC_BOOL,
        span(),
    )
    assert expr.type is IEC_BOOL
    assert expr.op is BinaryOp.AND


def test_if_statement_holds_branches_and_an_else_body() -> None:
    then = (Assign(Ref("y", IEC_BOOL, span()), Lit(True, IEC_BOOL, span()), span()),)
    otherwise = (Assign(Ref("y", IEC_BOOL, span()), Lit(False, IEC_BOOL, span()), span()),)
    stmt = If((Branch(Ref("x", IEC_BOOL, span()), then),), otherwise, span())
    assert len(stmt.branches) == 1
    assert stmt.orelse == otherwise


def test_for_loop_requires_a_declared_counter_reference() -> None:
    loop = For(
        Ref("Conveyor.i", IEC_INT, span()),
        Lit(0, IEC_INT, span()),
        Lit(10, IEC_INT, span()),
        Lit(1, IEC_INT, span()),
        (Return(span()),),
        span(),
    )
    assert loop.var.path == "Conveyor.i"
    assert isinstance(loop.step, Lit)
    assert loop.step.value == 1


def test_referenced_paths_finds_every_tag_a_statement_mentions() -> None:
    stmt = Assign(
        Ref("P.sealed", IEC_BOOL, span()),
        Binary(
            BinaryOp.OR,
            Ref("P.start", IEC_BOOL, span()),
            Ref("P.stop", IEC_BOOL, span()),
            IEC_BOOL,
            span(),
        ),
        span(),
    )
    assert referenced_paths((stmt,)) == frozenset({"P.sealed", "P.start", "P.stop"})


def test_referenced_paths_descends_into_nested_bodies() -> None:
    inner = Assign(Ref("P.deep", IEC_BOOL, span()), Lit(True, IEC_BOOL, span()), span())
    stmt = If((Branch(Ref("P.gate", IEC_BOOL, span()), (inner,)),), (Return(span()),), span())
    assert referenced_paths((stmt,)) == frozenset({"P.gate", "P.deep"})


def test_referenced_paths_reports_a_loop_bounds_and_counter() -> None:
    stmt = For(
        Ref("P.i", IEC_INT, span()),
        Ref("P.first", IEC_INT, span()),
        Ref("P.last", IEC_INT, span()),
        Lit(1, IEC_INT, span()),
        (Return(span()),),
        span(),
    )
    assert referenced_paths((stmt,)) == frozenset({"P.i", "P.first", "P.last"})


def test_referenced_paths_reaches_instruction_array_operands() -> None:
    source = Ref("P.values", ArrayType(IEC_INT, 4), span())
    destination = Ref("P.copied", ArrayType(IEC_INT, 4), span())
    statement = Instruction(
        "COP", (source, destination, Lit(4, IEC_INT, span())), span()
    )
    assert referenced_paths((statement,)) == frozenset({"P.values", "P.copied"})


def test_referenced_paths_reaches_an_array_element_and_its_index() -> None:
    base = Ref("P.values", ArrayType(IEC_INT, 4), span())
    element = Index(base, Lit(1, IEC_INT, span()), IEC_INT, span())
    statement = Assign(element, Lit(9, IEC_INT, span()), span())
    assert referenced_paths((statement,)) == frozenset({"P.values"})


def test_referenced_paths_reaches_through_a_member_access() -> None:
    r_trig = FbInstanceType("R_TRIG", ("CLK", "Q"))
    member = Member(Ref("P.edge", r_trig, span()), "Q", IEC_BOOL, span())
    invoke = FbInvoke(Ref("P.edge", r_trig, span()), "R_TRIG", (("CLK", member),), span())
    assert referenced_paths((invoke,)) == frozenset({"P.edge"})


def test_referenced_paths_finds_a_tag_passed_to_a_standard_function() -> None:
    stmt = Assign(
        Ref("P.magnitude", IEC_INT, span()),
        Call("ABS", (Ref("P.deviation", IEC_INT, span()),), IEC_INT, span()),
        span(),
    )
    assert referenced_paths((stmt,)) == frozenset({"P.magnitude", "P.deviation"})
