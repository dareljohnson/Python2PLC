import ast
import textwrap

from p2plc.diagnostics import CompileResult, Err, Ok
from p2plc.frontend.builder import build_routine_body
from p2plc.frontend.loader import SpanFactory
from p2plc.frontend.symbols import SymbolTable, collect_declarations
from p2plc.ir.nodes import Assign, Binary, BinaryOp, FbInvoke, For, If, Lit, Member, Ref, Stmt
from p2plc.ir.types import IEC_DINT

SPANS = SpanFactory("ex.py")

PROGRAM = """
from p2plc import (
    BOOL, INT, DINT, SINT, UINT, TIME, TON, R_TRIG, TIMER,
    INPUT, OUTPUT, INTERNAL, plc_program, routine, ST
)

E_Stop: BOOL = INPUT(di=0)

@plc_program(name="P")
class P:
    start: BOOL = INPUT(di=1)
    run: BOOL = OUTPUT(do=0)
    tally: INT = INTERNAL(initial=0)
    index: INT = INTERNAL(initial=0)
    narrow: SINT = INTERNAL(initial=0)
    unsigned: UINT = INTERNAL(initial=0)
    sealed: BOOL = INTERNAL(initial=False)
    wide: DINT = INTERNAL(initial=0)
    edge: R_TRIG = INSTANCE()
    jam: TON = TIMER(preset=TIME(s=5))

    @routine(language=ST)
    def {name}(self):
{body}
"""


def symbols_for(source: str) -> SymbolTable:
    decls = collect_declarations(ast.parse(textwrap.dedent(source)), SPANS)
    assert isinstance(decls, Ok), decls.diagnostics.items
    (pou,) = decls.value.pous
    return SymbolTable(
        controller={t.name: t for t in decls.value.controller_tags},
        pou_name=pou.name,
        pou={t.name: t for t in pou.tags},
    )


def build(name: str, body: str) -> CompileResult[tuple[Stmt, ...]]:
    source = PROGRAM.replace("{name}", name).replace(
        "{body}", textwrap.indent(textwrap.dedent(body).strip("\n"), " " * 8)
    )
    symbols = symbols_for(source)
    tree = ast.parse(textwrap.dedent(source))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef))
    fn = next(n for n in cls.body if isinstance(n, ast.FunctionDef))
    return build_routine_body(fn, symbols, SPANS)


def built(name: str, body: str) -> tuple[Stmt, ...]:
    result = build(name, body)
    assert isinstance(result, Ok), result.diagnostics.items
    return result.value


def failure(name: str, body: str) -> str:
    result = build(name, body)
    assert isinstance(result, Err), result
    return result.diagnostics.errors[0].code


def test_a_docstring_produces_no_statement() -> None:
    stmts = built("run", '"""Docs only."""\nself.run = self.start')
    assert len(stmts) == 1


def test_a_placeholder_body_yields_no_statements() -> None:
    """A routine whose body is only ``...`` builds to nothing; the compiler
    then reports the empty routine as a user error."""
    symbols = symbols_for(PROGRAM.replace("{name}", "run").replace("{body}", "        ..."))
    tree = ast.parse(
        textwrap.dedent(PROGRAM.replace("{name}", "run").replace("{body}", "        ..."))
    )
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef))
    fn = next(n for n in cls.body if isinstance(n, ast.FunctionDef))
    result = build_routine_body(fn, symbols, SPANS)
    assert isinstance(result, Ok)
    assert result.value == ()


def test_assignment_records_the_target_path() -> None:
    (stmt,) = built("run", "self.sealed = self.start")
    assert isinstance(stmt, Assign)
    assert stmt.target.path == "P.sealed"
    assert isinstance(stmt.value, Ref)
    assert stmt.value.path == "P.start"


def test_a_controller_tag_is_assignable_from_anywhere_it_is_writable() -> None:
    (stmt,) = built("run", "self.run = E_Stop")
    assert isinstance(stmt, Assign)
    assert isinstance(stmt.value, Ref)
    assert stmt.value.path == "E_Stop"


def test_an_input_tag_is_read_only() -> None:
    assert failure("run", "E_Stop = self.start") == "E-TYP-080"


def test_assigning_an_incompatible_type_is_rejected() -> None:
    assert failure("run", "self.tally = self.start") == "E-TYP-085"


def test_assigning_a_narrower_type_is_rejected() -> None:
    """DINT -> INT is a loss of range, so it needs an explicit conversion."""
    assert failure("run", "self.tally = self.wide") == "E-TYP-085"


def test_a_literal_is_checked_by_its_value_not_by_its_width() -> None:
    """A literal has no stored width, so the question is whether its value fits.

    `40000` fits a DINT and not an INT; `1` fits a SINT even though the expression
    path types a small integer as `INT`; `-1` does not fit a UINT. Before this
    rule, the first was accepted (emitting an INT literal the controller cannot
    hold) and the other two were refused (asking for a conversion function that
    is not needed).
    """
    assert failure("run", "self.tally = 40000") == "E-TYP-085"
    (stmt,) = built("run", "self.wide = 40000")
    assert isinstance(stmt, Assign)
    assert isinstance(stmt.value, Lit)
    assert stmt.value.type is IEC_DINT
    assert built("run", "self.narrow = 1")
    assert failure("run", "self.narrow = 128") == "E-TYP-085"
    assert built("run", "self.unsigned = 1")
    assert failure("run", "self.unsigned = -1") == "E-TYP-085"


def test_a_for_loop_bound_must_fit_its_int_counter() -> None:
    """The counter is an INT, so a bound the counter cannot hold is not a loop a
    controller can run: `range(0, 40000)` would emit `FOR i := 0 TO 39999` with an
    INT `i`."""
    assert (
        failure(
            "run",
            """
            for self.index in range(0, 40000):
                self.tally = self.index
            """,
        )
        == "E-TYP-082"
    )


def test_a_function_block_invocation_records_named_arguments() -> None:
    (stmt,) = built("run", "self.jam(IN=self.start, PT=TIME(s=2))")
    assert isinstance(stmt, FbInvoke)
    assert stmt.fb_name == "TON"
    assert [name for name, _ in stmt.args] == ["IN", "PT"]
    assert stmt.instance.path == "P.jam"


def test_a_function_block_invocation_rejects_an_unknown_input() -> None:
    assert failure("run", "self.jam(IN=self.start, PRESET=1)") == "E-TYP-090"


def test_a_function_block_invocation_rejects_a_wrongly_typed_input() -> None:
    assert failure("run", "self.jam(IN=self.tally)") == "E-TYP-091"


def test_a_function_block_invocation_rejects_a_positional_argument() -> None:
    assert failure("run", "self.jam(self.start)") == "E-TYP-089"


def test_an_edge_instance_takes_only_clk() -> None:
    assert failure("run", "self.edge(IN=self.start)") == "E-TYP-090"
    assert built("run", "self.edge(CLK=self.start)")


def test_invoking_an_ordinary_tag_is_rejected() -> None:
    assert failure("run", "self.sealed(IN=self.start)") == "E-TYP-088"


def test_an_if_else_becomes_branches_plus_orelse() -> None:
    (stmt,) = built(
        "run",
        """
        if self.start:
            self.run = True
        elif self.sealed:
            self.run = False
        else:
            self.run = True
        """,
    )
    assert isinstance(stmt, If)
    assert len(stmt.branches) == 2
    assert len(stmt.orelse) == 1


def test_a_non_boolean_condition_is_rejected() -> None:
    assert failure("run", "if self.tally:\n    self.run = True") == "E-TYP-081"


def test_a_bounded_for_loop_records_its_counter_and_bounds() -> None:
    (stmt,) = built(
        "run",
        """
        for self.index in range(0, 10):
            self.tally = self.tally
        """,
    )
    assert isinstance(stmt, For)
    assert isinstance(stmt.var, Ref)
    assert isinstance(stmt.start, Lit)
    assert isinstance(stmt.stop, Lit)
    assert isinstance(stmt.step, Lit)
    assert stmt.var.path == "P.index"
    assert stmt.start.value == 0
    assert stmt.stop.value == 10
    assert stmt.step.value == 1


def test_a_for_loop_step_is_recorded() -> None:
    (stmt,) = built(
        "run",
        """
        for self.index in range(0, 10, 2):
            self.tally = self.tally
        """,
    )
    assert isinstance(stmt, For)
    assert isinstance(stmt.step, Lit)
    assert stmt.step.value == 2


def test_a_for_loop_needs_range() -> None:
    assert failure(
        "run",
        """
        for self.index in [0, 1]:
            self.run = True
        """,
    ) == "E-TYP-082"


def test_a_for_loop_counter_must_be_an_integer_tag() -> None:
    assert failure(
        "run",
        """
        for self.sealed in range(0, 3):
            self.run = True
        """,
    ) == "E-TYP-093"


def test_a_for_loop_counter_must_be_a_declared_tag() -> None:
    assert failure(
        "run",
        """
        for index in range(0, 3):
            self.run = True
        """,
    ) == "E-TYP-052"


def test_a_zero_step_is_rejected() -> None:
    assert failure(
        "run",
        """
        for self.index in range(0, 10, 0):
            self.run = True
        """,
    ) == "E-TYP-094"


def test_a_tag_step_is_rejected() -> None:
    """IEC's FOR counts to a limit that depends on the step's sign, so a step
    this compiler cannot see cannot be translated faithfully."""
    assert (
        failure(
            "run",
            """
            for self.index in range(0, 10, self.tally):
                self.run = True
            """,
        )
        == "E-TYP-094"
    )


def test_return_becomes_a_return_statement() -> None:
    stmts = built(
        "run",
        """
        self.run = True
        return
        self.run = False
        """,
    )
    assert len(stmts) == 3
    assert type(stmts[1]).__name__ == "Return"


def test_an_fb_output_is_readable_as_a_member() -> None:
    (stmt,) = built("run", "self.sealed = self.jam.Q")
    assert isinstance(stmt, Assign)
    assert isinstance(stmt.value, Member)
    assert stmt.value.name == "Q"


def test_a_boolean_expression_keeps_its_operator() -> None:
    (stmt,) = built("run", "self.sealed = self.start & ~E_Stop")
    assert isinstance(stmt, Assign)
    assert isinstance(stmt.value, Binary)
    assert stmt.value.op is BinaryOp.AND
