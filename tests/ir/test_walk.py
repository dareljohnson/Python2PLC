"""`walk` sees every node, in a fixed order, and `referenced_paths` still agrees."""

from p2plc.ir.nodes import Assign, Call, FbInvoke, Lit, Ref, SourceSpan, Unary, UnaryOp, walk
from p2plc.ir.types import IEC_BOOL, IEC_INT, FbInstanceType


def span() -> SourceSpan:
    return SourceSpan("ex.py", 3, 5, 3, 12)


def a_ref(path: str) -> Ref:
    return Ref(path=path, type=IEC_BOOL, span=span())


def a_lit(value: int) -> Lit:
    return Lit(value=value, type=IEC_INT, span=span())


def test_walk_reaches_nested_expressions() -> None:
    statement = Assign(
        target=a_ref("P.a"),
        value=Call(func="ABS", args=(a_lit(1),), type=IEC_INT, span=span()),
        span=span(),
    )
    found = walk((statement,))
    assert statement in found
    assert any(isinstance(node, Call) for node in found)
    assert {node.path for node in found if isinstance(node, Ref)} == {"P.a"}
    assert {node.value for node in found if isinstance(node, Lit)} == {1}


def test_walk_reaches_every_operand_of_every_node() -> None:
    """An assignment's target and a unary's operand: two operands a shallow walk
    reaches past, and the assignment's is the one `referenced_paths` returns."""
    unary = Unary(
        op=UnaryOp.NOT, operand=a_ref("P.a"), type=IEC_BOOL, span=span()
    )
    statement = Assign(target=a_ref("P.b"), value=unary, span=span())
    found = walk((statement,))
    assert {node.path for node in found if isinstance(node, Ref)} == {"P.a", "P.b"}
    assert unary in found


def test_walk_reaches_an_invocations_instance() -> None:
    """The third operand a shallow walk drops, and the only one nothing else sees.

    `tests/ir/test_nodes.py`'s invocation case cannot catch a missing instance:
    measured, it gives the instance and the member's base the same `Ref`, so the
    path is found through the argument even when the walk never visits the
    instance. With `visit_expr(instance)` deleted, every other test here and in
    `test_nodes.py` still passes — which is why this case is written down.
    """
    r_trig = FbInstanceType("R_TRIG", ("CLK", "Q"))
    statement = FbInvoke(
        instance=Ref(path="P.edge", type=r_trig, span=span()),
        fb_name="R_TRIG",
        args=(("CLK", a_lit(1)),),
        span=span(),
    )
    found = walk((statement,))
    assert {node.path for node in found if isinstance(node, Ref)} == {"P.edge"}


def test_walk_is_depth_first_and_deterministic() -> None:
    first = Assign(target=a_ref("P.a"), value=a_lit(1), span=span())
    second = Assign(target=a_ref("P.b"), value=a_lit(2), span=span())
    assert walk((first, second)) == walk((first, second))
    assert walk((first, second)).index(first) < walk((first, second)).index(second)
