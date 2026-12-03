import ast
import textwrap

from p2plc.diagnostics import CompileResult, Err, Ok
from p2plc.frontend.builder import build_routine_body
from p2plc.frontend.loader import SpanFactory
from p2plc.frontend.symbols import SymbolTable, collect_declarations
from p2plc.ir.nodes import (
    Assign,
    Binary,
    BinaryOp,
    Call,
    FbInvoke,
    For,
    If,
    Index,
    Instruction,
    Lit,
    Member,
    Ref,
    Stmt,
)
from p2plc.ir.types import IEC_DINT

SPANS = SpanFactory("ex.py")

PROGRAM = """
from p2plc import (
    ARRAY, BOOL, INT, DINT, SINT, STRING, UINT, TIME, TON, R_TRIG, TIMER,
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
    text: STRING = INTERNAL(initial="ABC")
    other_text: STRING = INTERNAL(initial="")
    edge: R_TRIG = INSTANCE()
    jam: TON = TIMER(preset=TIME(s=5))
    values: ARRAY[INT, 4] = INTERNAL(initial=(1, 2, 3, 4))
    other_values: ARRAY[INT, 4] = INTERNAL(initial=(0, 0, 0, 0))
    wide_values: ARRAY[DINT, 4] = INTERNAL(initial=(0, 0, 0, 0))
    bits: ARRAY[BOOL, 16] = INTERNAL()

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


def test_file_instructions_are_statement_nodes() -> None:
    (copy,) = built("run", "COP(self.values, self.other_values, 4)")
    assert isinstance(copy, Instruction)
    assert copy.name == "COP"
    assert isinstance(copy.args[0], Ref) and isinstance(copy.args[1], Ref)
    assert isinstance(copy.args[2], Lit) and copy.args[2].value == 4

    (fill,) = built("run", "FLL(7, self.values, 2)")
    assert isinstance(fill, Instruction) and fill.name == "FLL"
    assert isinstance(fill.args[0], Lit)

    (swap,) = built("run", "SWP(self.values, 4)")
    assert isinstance(swap, Instruction) and swap.name == "SWP"


def test_string_instructions_are_statement_nodes_with_writable_destinations() -> None:
    (aci,) = built("run", "ACI(self.text, self.tally)")
    assert isinstance(aci, Instruction) and aci.name == "ACI"
    assert isinstance(aci.args[0], Ref) and isinstance(aci.args[1], Ref)

    (aic,) = built("run", "AIC(self.tally, self.text)")
    assert isinstance(aic, Instruction) and aic.name == "AIC"
    assert isinstance(aic.args[1], Ref)

    (acn,) = built("run", "ACN(self.text, self.other_text, self.text)")
    assert isinstance(acn, Instruction) and acn.name == "ACN"
    assert len(acn.args) == 3

    (aex,) = built("run", "AEX(self.text, 1, 3, self.other_text)")
    assert isinstance(aex, Instruction) and aex.name == "AEX"
    assert isinstance(aex.args[1], Lit) and aex.args[1].value == 1
    assert isinstance(aex.args[2], Lit) and aex.args[2].value == 3

    (asc,) = built("run", "ASC(self.text, 2, self.other_text, self.tally)")
    assert isinstance(asc, Instruction) and asc.name == "ASC"
    assert isinstance(asc.args[1], Lit) and asc.args[1].value == 2


def test_the_string_instruction_operands_are_checked() -> None:
    assert failure("run", "ACI(self.tally, self.tally)") == "E-TYP-101"
    assert failure("run", "ACI(self.text, self.text)") == "E-TYP-103"
    assert failure("run", "AIC(self.text, self.text)") == "E-TYP-101"
    assert failure("run", "AIC(self.tally, self.tally)") == "E-TYP-103"
    assert failure("run", "ACN(self.text, self.tally, self.text)") == "E-TYP-101"
    assert failure("run", "AEX(self.text, 0, 3, self.text)") == "E-TYP-102"
    assert failure("run", "AEX(self.text, 1, 83, self.text)") == "E-TYP-102"
    assert failure("run", "ASC(self.tally, 1, self.text, self.tally)") == "E-TYP-101"


def test_asr_is_a_boolean_expression() -> None:
    (statement,) = built("run", "self.sealed = ASR(self.text, self.other_text)")
    assert isinstance(statement, Assign)
    assert isinstance(statement.value, Call) and statement.value.func == "ASR"


def test_stack_instructions_are_statement_nodes_with_a_default_length() -> None:
    (load,) = built("run", "FFL(self.tally, self.values)")
    assert isinstance(load, Instruction) and load.name == "FFL"
    assert isinstance(load.args[2], Lit) and load.args[2].value == 4

    (unload,) = built("run", "FFU(self.values, self.tally)")
    assert isinstance(unload, Instruction) and unload.name == "FFU"

    (limited,) = built("run", "LFL(self.tally, self.values, 2)")
    assert isinstance(limited, Instruction)
    assert isinstance(limited.args[2], Lit) and limited.args[2].value == 2


def test_sequencer_instructions_are_statement_nodes_with_a_default_length() -> None:
    (output,) = built("run", "SQO(self.values, -1, self.tally)")
    assert isinstance(output, Instruction) and output.name == "SQO"
    assert isinstance(output.args[3], Lit) and output.args[3].value == 3

    masked = built("run", "SQO(self.values, 65535, self.tally)")[0]
    assert isinstance(masked, Instruction)
    assert isinstance(masked.args[1], Lit) and masked.args[1].value == 65535

    (compare,) = built("run", "SQC(self.values, 255, self.tally, self.sealed)")
    assert isinstance(compare, Instruction) and compare.name == "SQC"

    (load,) = built("run", "SQL(self.values, self.tally)")
    assert isinstance(load, Instruction) and load.name == "SQL"


def test_bit_shift_instructions_are_statement_nodes_with_a_default_length() -> None:
    (left,) = built("run", "BSL(self.bits, self.start)")
    assert isinstance(left, Instruction) and left.name == "BSL"
    assert isinstance(left.args[2], Lit) and left.args[2].value == 16

    (right,) = built("run", "BSR(self.bits, self.start, 8)")
    assert isinstance(right, Instruction) and right.name == "BSR"
    assert isinstance(right.args[2], Lit) and right.args[2].value == 8


def test_immediate_io_instructions_take_a_mask() -> None:
    (read,) = built("run", "IIM(255)")
    assert isinstance(read, Instruction) and read.name == "IIM"
    assert isinstance(read.args[0], Lit) and read.args[0].value == 255

    (write,) = built("run", "IOM(-1)")
    assert isinstance(write, Instruction) and write.name == "IOM"
    assert isinstance(write.args[0], Lit) and write.args[0].value == -1


def test_immediate_io_masks_are_checked() -> None:
    assert failure("run", "IIM(70000)") == "E-TYP-085"
    assert failure("run", "IOM(self.sealed)") == "E-TYP-085"
    assert failure("run", "IIM()") == "E-TYP-068"


def test_jsr_takes_a_routine_name() -> None:
    (call,) = built("run", 'JSR("sub")')
    assert isinstance(call, Instruction)
    assert call.name == "JSR"
    assert call.target == "sub"
    assert call.args == ()


def test_jsr_refuses_a_non_string_name() -> None:
    assert failure("run", "JSR(self.start)") == "E-TYP-085"
    assert failure("run", "JSR()") == "E-TYP-068"


def test_interrupt_control_is_a_literal_mask() -> None:
    (enable,) = built("run", "UIE(36)")
    assert isinstance(enable, Instruction) and enable.name == "UIE"
    assert isinstance(enable.args[0], Lit) and enable.args[0].value == 36

    assert failure("run", "UID()") == "E-TYP-068"
    assert failure("run", "UID(self.tally)") == "E-TYP-104"
    assert failure("run", "UID(128)") == "E-TYP-104"


def test_service_communications_takes_a_channel_mask() -> None:
    (service,) = built("run", "SVC(1)")
    assert isinstance(service, Instruction) and service.name == "SVC"
    assert isinstance(service.args[0], Lit) and service.args[0].value == 1

    assert failure("run", "SVC()") == "E-TYP-068"
    assert failure("run", "SVC(4)") == "E-TYP-105"
    assert failure("run", "SVC(self.tally)") == "E-TYP-105"


def test_selectable_timed_start_takes_milliseconds() -> None:
    (immediate,) = built("run", "STS(500)")
    assert isinstance(immediate, Instruction) and immediate.name == "STS"
    assert isinstance(immediate.args[0], Lit) and immediate.args[0].value == 500

    (word,) = built("run", "STS(self.tally)")
    assert isinstance(word.args[0], Ref)

    assert failure("run", "STS()") == "E-TYP-068"
    assert failure("run", "STS(65536)") == "E-TYP-106"
    assert failure("run", "STS(self.sealed)") == "E-TYP-106"


def test_mcr_start_and_end_are_statement_nodes() -> None:
    (start,) = built("run", "MCR(self.start)")
    assert isinstance(start, Instruction) and start.name == "MCR"
    assert len(start.args) == 1
    assert isinstance(start.args[0], Ref)

    (end,) = built("run", "MCR()")
    assert isinstance(end, Instruction) and end.name == "MCR"
    assert end.args == ()


def test_mcr_enable_must_be_bool() -> None:
    assert failure("run", "MCR(self.tally)") == "E-TYP-085"
    assert failure("run", "MCR(True, False)") == "E-TYP-068"


def test_control_instructions_are_statement_nodes() -> None:
    (temporary_end,) = built("run", "TND()")
    assert isinstance(temporary_end, Instruction)
    assert temporary_end.name == "TND"
    assert temporary_end.args == ()

    (refresh,) = built("run", "REF()")
    assert isinstance(refresh, Instruction)
    assert refresh.name == "REF"
    assert refresh.args == ()

    (suspend,) = built("run", "SUS(7)")
    assert isinstance(suspend, Instruction) and suspend.name == "SUS"
    assert isinstance(suspend.args[0], Lit) and suspend.args[0].value == 7


def test_jump_and_label_instructions_are_statement_nodes() -> None:
    (jump,) = built("run", "JMP(10)")
    assert isinstance(jump, Instruction) and jump.name == "JMP"
    assert isinstance(jump.args[0], Lit) and jump.args[0].value == 10

    (label,) = built("run", "LBL(10)")
    assert isinstance(label, Instruction) and label.name == "LBL"


def test_a_known_but_unimplemented_instruction_is_refused_with_its_reason() -> None:
    result = build("run", "MSG(1)")
    assert isinstance(result, Err)
    assert any(
        diagnostic.code == "E-CAP-003"
        and "configuration" in (diagnostic.help or "")
        for diagnostic in result.diagnostics.errors
    )


def test_jump_labels_are_checked() -> None:
    assert failure("run", "JMP(1000)") == "E-TYP-085"
    assert failure("run", "JMP(-1)") == "E-TYP-085"
    assert failure("run", "JMP(self.tally)") == "E-TYP-085"
    assert failure("run", "LBL()") == "E-TYP-068"


def test_control_instruction_operands_are_checked() -> None:
    assert failure("run", "TND(1)") == "E-TYP-068"
    assert failure("run", "SUS()") == "E-TYP-068"
    assert failure("run", "SUS(40000)") == "E-TYP-085"
    assert failure("run", "SUS(-32769)") == "E-TYP-085"
    assert failure("run", "SUS(self.tally)") == "E-TYP-085"


def test_bit_shift_operands_are_checked() -> None:
    assert failure("run", "BSL(self.values, self.start)") == "E-TYP-085"
    assert failure("run", "BSL(self.bits, self.tally)") == "E-TYP-085"
    assert (
        failure("run", "BSL(self.bits, self.start & self.sealed)") == "E-TYP-085"
    )
    assert failure("run", "BSL(self.bits, self.start, 17)") == "E-TYP-099"
    assert failure("run", "BSL(self.bits, self.start, self.tally)") == "E-TYP-098"


def test_sequencer_instruction_operands_are_checked() -> None:
    assert failure("run", "SQO(self.values, 70000, self.tally)") == "E-TYP-085"
    assert failure("run", "SQO(self.values, -1, self.sealed)") == "E-TYP-085"
    assert (
        failure("run", "SQC(self.values, 255, self.tally, self.tally)")
        == "E-TYP-085"
    )
    assert failure("run", "SQL(self.values, self.wide)") == "E-TYP-085"
    assert failure("run", "SQL(self.values, self.tally, 4)") == "E-TYP-099"
    assert failure("run", "SQL(self.values, self.tally, self.tally)") == "E-TYP-098"
    assert failure("run", "SQL(self.start, self.tally)") == "E-TYP-072"


def test_stack_instruction_operands_are_checked() -> None:
    assert failure("run", "FFL(self.wide, self.values)") == "E-TYP-085"
    assert failure("run", "FFU(self.values, self.wide)") == "E-TYP-085"
    assert failure("run", "FFU(self.values, self.values[0])") == "E-TYP-085"
    assert failure("run", "FFL(self.tally, self.values, 5)") == "E-TYP-099"
    assert failure("run", "FFL(self.tally, self.values, self.tally)") == "E-TYP-098"


def test_file_instruction_operands_are_checked() -> None:
    assert (
        failure("run", "COP(self.values, self.other_values, self.tally)")
        == "E-TYP-098"
    )
    assert failure("run", "COP(self.values, self.other_values, 5)") == "E-TYP-099"
    assert failure("run", "COP(self.values, self.values, 4)") == "E-TYP-100"
    assert (
        failure("run", "COP(self.values, self.wide_values, 4)") == "E-TYP-085"
    )
    assert failure("run", "FLL(self.wide, self.values, 4)") == "E-TYP-085"
    assert (
        failure("run", "COP(self.start, self.other_values, 4)") == "E-TYP-072"
    )


def test_an_array_element_is_a_writable_target() -> None:
    (statement,) = built("run", "self.values[1] = 9")
    assert isinstance(statement, Assign)
    assert isinstance(statement.target, Index)
    assert statement.target.base.path == "P.values"
    assert isinstance(statement.target.index, Lit)
    assert statement.target.index.value == 1


def test_an_array_target_may_be_indexed_by_an_int_tag() -> None:
    (statement,) = built("run", "self.values[self.index] = 9")
    assert isinstance(statement, Assign)
    assert isinstance(statement.target, Index)
    assert isinstance(statement.target.index, Ref)


def test_an_array_target_needs_an_int_index_in_range() -> None:
    assert failure("run", "self.values[self.wide] = 9") == "E-TYP-072"
    assert failure("run", "self.values[4] = 9") == "E-TYP-073"


def test_an_array_element_cannot_be_a_for_counter() -> None:
    assert (
        failure("run", "for self.values[0] in range(0, 4):\n    self.tally = 1")
        == "E-TYP-093"
    )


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
