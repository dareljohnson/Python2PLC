"""Compile the IR's straight-line subset into MicroLogix ladder rungs.

The controller is ladder-only, so a program written in Structured Text cannot be
handed to it as text. This module is the bridge: it allocates data-table
addresses, turns BOOL assignments and the timer/counter/one-shot calls into rungs,
and refuses everything ladder cannot express *as a diagnostic* before `write`.

The first slice deliberately supports the straight-line corpus cases
(`conveyor`, `timers`) and refuses `If`, `For`, `Return`, arithmetic, functions and
the blocks the pack does not claim. Refusing by name is the same discipline the
L5X target follows; a guessed rung is a program that runs and is wrong.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass
from typing import assert_never

from ...diagnostics import Diagnostic, DiagnosticSet, error
from ...dsl.stdlib import (
    STD_INTERRUPTS,
    STD_JUMPS,
    STD_SEQUENCERS,
    STD_SERVICE,
    STD_STACKS,
    STD_STI,
    STD_STRINGS,
)
from ...ir.nodes import (
    Assign,
    Binary,
    BinaryOp,
    Call,
    Expr,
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
    Stmt,
    TimeLit,
    Unary,
    UnaryOp,
    walk,
)
from ...ir.program import (
    CounterPreset,
    IoKind,
    Project,
    Routine,
    Tag,
    TagKind,
    TimerPreset,
)
from ...ir.types import (
    IEC_BOOL,
    IEC_INT,
    ArrayType,
    BoolType,
    FbInstanceType,
    IecType,
    NumType,
    StringType,
    TimeType,
)
from ..base import quantize
from .ladder import (
    AddressBook,
    DataFile,
    SubroutineFile,
    absolute,
    add,
    ctd,
    ctu,
    div,
    io_address,
    mov,
    mul,
    negate,
    ons,
    ote,
    otl,
    otu,
    pid,
    res,
    rto,
    rung,
    square_root,
    sub,
    tof,
    ton,
    xic,
    xio,
)

TIME_BASE_NS = 10_000_000  # 0.01 s, the MicroLogix 1100/1400's finer base
TIME_BASE_TEXT = "0.01"
FIRST_SCAN = "S:1/15"
SUPPORTED_BLOCKS = frozenset(
    {
        "TON",
        "TOF",
        "TP",
        "RTO",
        "CTU",
        "CTD",
        "CTUD",
        "R_TRIG",
        "F_TRIG",
        "SR",
        "RS",
        "PID",
    }
)
SUPPORTED_FUNCTIONS = frozenset(
    {
        "ABS",
        "MIN",
        "MAX",
        "LIMIT",
        "SEL",
        "SQRT",
        "TO_INT",
        "MEQ",
        "SCL",
        "SCP",
        "MVM",
        "SWP",
        "DCD",
        "ENC",
        "TOD",
        "FRD",
        "GCD",
        "ASR",
    }
)
SUPPORTED_INSTRUCTIONS = frozenset(
    {
        "COP", "CPW", "FLL", "SWP",
        "FFL", "FFU", "LFL", "LFU",
        "SQO", "SQC", "SQL",
        "BSL", "BSR",
        "SUS", "TND",
        "JMP", "LBL", "REF", "IIM", "IOM", "MCR", "JSR",
        *STD_STRINGS,
        *STD_INTERRUPTS,
        *STD_SERVICE,
        *STD_STI,
    }
)
DIRECT_FUNCTIONS = frozenset(
    {
        "ABS",
        "MIN",
        "MAX",
        "LIMIT",
        "SEL",
        "SCL",
        "SCP",
        "MVM",
        "SWP",
        "DCD",
        "ENC",
        "TOD",
        "FRD",
        "GCD",
    }
)
MAX_UNROLL = 256
COMPARE = {
    BinaryOp.EQ: "EQU",
    BinaryOp.NE: "NEQ",
    BinaryOp.LT: "LES",
    BinaryOp.LE: "LEQ",
    BinaryOp.GT: "GRT",
    BinaryOp.GE: "GEQ",
}
NEGATED_COMPARE = {
    BinaryOp.EQ: BinaryOp.NE,
    BinaryOp.NE: BinaryOp.EQ,
    BinaryOp.LT: BinaryOp.GE,
    BinaryOp.LE: BinaryOp.GT,
    BinaryOp.GT: BinaryOp.LE,
    BinaryOp.GE: BinaryOp.LT,
}
_ARITHMETIC = frozenset(
    {BinaryOp.ADD, BinaryOp.SUB, BinaryOp.MUL, BinaryOp.DIV, BinaryOp.MOD}
)
LOGIC = {
    BinaryOp.AND: "AND",
    BinaryOp.OR: "OR",
    BinaryOp.XOR: "XOR",
}
MATH = {
    BinaryOp.ADD: add,
    BinaryOp.SUB: sub,
    BinaryOp.MUL: mul,
    BinaryOp.DIV: div,
}


@dataclass(frozen=True, slots=True)
class Symbol:
    """One address/symbol database row."""

    address: str
    name: str
    doc: str | None


def _csv_field(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def _description_lines(doc: str | None) -> tuple[str, str, str, str, str]:
    """The five 20-character description fields RSLogix 500 stores."""
    text = " ".join((doc or "").split())
    chunks = [text[index : index + 20] for index in range(0, min(len(text), 100), 20)]
    while len(chunks) < 5:
        chunks.append("")
    return chunks[0], chunks[1], chunks[2], chunks[3], chunks[4]


def _database_row(symbol: Symbol) -> str:
    """One RSLogix 500 address/symbol CSV record (13 quoted fields)."""
    desc = _description_lines(symbol.doc)
    fields = [symbol.address, "0", symbol.name, *desc, "0", "", "", "0", ""]
    return ",".join(_csv_field(field) for field in fields)


@dataclass(frozen=True, slots=True)
class Ladder:
    """A compiled program: the rungs, the symbols they use, and the data files."""

    rungs: tuple[str, ...]
    symbols: tuple[Symbol, ...]
    data_files: tuple[DataFile, ...] = ()
    notes: tuple[str, ...] = ()
    subroutines: tuple[SubroutineFile, ...] = ()

    def text(self, project_name: str, target: str = "MicroLogix 1100") -> str:
        """The artifact text: paste-ready rungs, COM rungs, data files, and CSV."""
        header = (
            f"{target} ladder for {project_name}\n"
            "ASCII Edit Mode takes the text between SOR and EOR, one line per rung.\n"
            "The automation helper takes the whole SOR ... EOR line.\n"
            "The CSV section is the RSLogix 500 address/symbol database "
            "(13 fields per row).\n"
        )
        manual = "\n".join(rung[4:-4] for rung in self.rungs)
        wrapped = "\n".join(self.rungs)
        rows = [
            "Address/Symbol database (RSLogix 500 CSV import; 13 fields per row):"
        ]
        rows.extend(_database_row(symbol) for symbol in self.symbols)
        plan = ""
        if self.data_files:
            lines = "\n".join(item.address + " " + str(item.size) for item in self.data_files)
            plan = f"Data files (minimum element counts):\n{lines}\n\n"
        notes = ""
        if self.notes:
            lines = "\n".join(self.notes)
            notes = f"PID setup (enter in the instruction's Setup Screen):\n{lines}\n\n"
        text = (
            f"{header}\n"
            f"ASCII Edit Mode (paste one line per rung):\n{manual}\n\n"
            f"Automation helper, InsertRungAsAscii (keep SOR/EOR):\n{wrapped}\n\n"
            f"{plan}"
            f"{notes}"
            f"{chr(10).join(rows)}\n"
        )
        if self.subroutines:
            sections = ["Subroutine program files (enter each as its own LAD file):"]
            for subroutine in self.subroutines:
                sections.append(f"LAD {subroutine.number} ({subroutine.name}):")
                sections.extend(rung[4:-4] for rung in subroutine.rungs)
                sections.append("")
            text += "\n" + "\n".join(sections).rstrip() + "\n"
        return text


def _unsupported(
    node: object, what: str, span: SourceSpan, help_text: str | None = None
) -> Diagnostic:
    return error(
        "E-CAP-003",
        f"target 'ml1100' cannot express {what}",
        span,
        help_text,
    )


def validate_project(project: Project) -> DiagnosticSet:
    """Every construct this first ladder slice cannot express, by name."""
    problems: list[Diagnostic] = []
    for tag in (*project.tags, *(tag for pou in project.pous for tag in pou.tags)):
        if isinstance(tag.type, ArrayType):
            element = tag.type.element
            if element is not IEC_INT and element is not IEC_BOOL:
                problems.append(
                    _unsupported(
                        tag,
                        f"an array of {element.name}",
                        tag.span,
                        "the ladder backend allocates INT and BOOL arrays",
                    )
                )
            if tag.io is not None:
                problems.append(
                    _unsupported(
                        tag,
                        "an array I/O point",
                        tag.span,
                        "an I/O channel is one scalar point; copy it into an "
                        "array element",
                    )
                )
            limit = 4096 if element is IEC_BOOL else 256
            if tag.type.length > limit:
                problems.append(
                    _unsupported(
                        tag,
                        f"an array of {tag.type.length} elements",
                        tag.span,
                        "a BOOL array holds at most 4096 bits; an integer "
                        "array at most 256 words",
                    )
                )
        if tag.io is not None and tag.io.kind not in (IoKind.DI, IoKind.DO):
            problems.append(
                _unsupported(
                    tag,
                    "an analog I/O point",
                    tag.span,
                    "the embedded analog address depends on the model and its "
                    "expansion modules, and this pack emits only the digital points",
                )
            )
    for pou in project.pous:
        for routine in pou.routines:
            problems.extend(_validate_block(routine.body, nested=False))
    problems.extend(_validate_strings(project))
    problems.extend(_validate_stack_pairs(project))
    problems.extend(_validate_jumps(project))
    problems.extend(_validate_mcr(project))
    problems.extend(_validate_jsr(project))
    return DiagnosticSet(tuple(problems))


def _validate_strings(project: Project) -> list[Diagnostic]:
    """STRING values are SLC bytes: at most 82 of them, each U+0000..U+00FF."""
    problems: list[Diagnostic] = []

    def check(node: object, text: str, what: str, span: SourceSpan) -> None:
        if len(text) > 82:
            problems.append(
                _unsupported(
                    node,
                    f"{what} longer than 82 characters",
                    span,
                    "an ST element holds 82 characters; string instructions "
                    "truncate longer results",
                )
            )
            return
        if any(ord(character) > 0xFF for character in text):
            problems.append(
                _unsupported(
                    node,
                    f"{what} outside the byte range",
                    span,
                    "a MicroLogix string stores bytes; use characters "
                    "U+0000..U+00FF",
                )
            )

    for tag in (*project.tags, *(tag for pou in project.pous for tag in pou.tags)):
        if isinstance(tag.type, StringType) and isinstance(tag.initial, str):
            check(tag, tag.initial, "an initial string", tag.span)
    for pou in project.pous:
        for routine in pou.routines:
            for node in walk(routine.body):
                if isinstance(node, Lit) and isinstance(node.value, str):
                    check(node, node.value, "a string literal", node.span)
    return problems


def _validate_jsr(project: Project) -> list[Diagnostic]:
    """JSR names a unique subroutine; the subroutine call graph is acyclic."""
    problems: list[Diagnostic] = []
    subroutines: dict[str, Routine] = {}
    for pou in project.pous:
        for routine in pou.routines:
            if not routine.subroutine:
                continue
            if routine.name in subroutines:
                problems.append(
                    _unsupported(
                        routine,
                        f"subroutine '{routine.name}'",
                        routine.span,
                        "subroutine names are global because JSR names one",
                    )
                )
            else:
                subroutines[routine.name] = routine

    edges: dict[str, set[str]] = {name: set() for name in subroutines}
    for pou in project.pous:
        for routine in pou.routines:
            for node in walk(routine.body):
                if not (
                    isinstance(node, Instruction)
                    and node.name == "JSR"
                ):
                    continue
                target = node.target
                if target is None or target not in subroutines:
                    problems.append(
                        _unsupported(
                            node,
                            f"JSR to '{target}'",
                            node.span,
                            "mark a routine @routine(subroutine=True) with "
                            "that name",
                        )
                    )
                elif routine.subroutine:
                    edges[routine.name].add(target)

    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(name: str) -> None:
        if name in visited:
            return
        if name in visiting:
            problems.append(
                _unsupported(
                    subroutines[name],
                    f"subroutine '{name}'",
                    subroutines[name].span,
                    "JSR recursion is not accepted",
                )
            )
            return
        visiting.add(name)
        for target in edges.get(name, set()):
            visit(target)
        visiting.remove(name)
        visited.add(name)

    for name in subroutines:
        visit(name)
    return problems


def _validate_mcr(project: Project) -> list[Diagnostic]:
    """MCR zones are one top-level start and one top-level end, in order."""
    problems: list[Diagnostic] = []
    for pou in project.pous:
        for routine in pou.routines:
            open_start: Instruction | None = None
            for statement in routine.body:
                if not (
                    isinstance(statement, Instruction)
                    and statement.name == "MCR"
                ):
                    continue
                if statement.args:
                    if open_start is not None:
                        problems.append(
                            _unsupported(
                                statement,
                                "a nested MCR zone",
                                statement.span,
                                "MCR zones cannot overlap or nest",
                            )
                        )
                    else:
                        open_start = statement
                elif open_start is None:
                    problems.append(
                        _unsupported(
                            statement,
                            "an unmatched MCR end",
                            statement.span,
                            "add MCR(enable) earlier in the routine",
                        )
                    )
                else:
                    open_start = None
            if open_start is not None:
                problems.append(
                    _unsupported(
                        open_start,
                        "an MCR start with no end",
                        open_start.span,
                        "close the zone with MCR()",
                    )
                )
    return problems


def _jump_label(statement: Instruction) -> int | None:
    if statement.name not in STD_JUMPS or not statement.args:
        return None
    label = statement.args[0]
    if (
        isinstance(label, Lit)
        and isinstance(label.value, int)
        and not isinstance(label.value, bool)
    ):
        return label.value
    return None


def _validate_jumps(project: Project) -> list[Diagnostic]:
    """Labels are unique in the merged ladder; jumps only go forward."""
    problems: list[Diagnostic] = []
    used: set[int] = set()
    for pou in project.pous:
        for routine in pou.routines:
            labels: dict[int, int] = {}
            for index, statement in enumerate(routine.body):
                if not (
                    isinstance(statement, Instruction)
                    and statement.name == "LBL"
                ):
                    continue
                label = _jump_label(statement)
                if label is None:
                    continue
                if label in used:
                    problems.append(
                        _unsupported(
                            statement,
                            f"the label {label}",
                            statement.span,
                            "another label already uses that number; the merged "
                            "ladder has one label namespace",
                        )
                    )
                else:
                    used.add(label)
                labels[label] = index

            def scan(
                statement: Stmt, top_index: int, labels: dict[int, int]
            ) -> None:
                if isinstance(statement, Instruction):
                    if statement.name != "JMP":
                        return
                    label = _jump_label(statement)
                    if label is None:
                        return
                    target = labels.get(label)
                    if target is None:
                        problems.append(
                            _unsupported(
                                statement,
                                f"the label {label}",
                                statement.span,
                                "the label is not in this routine",
                            )
                        )
                    elif target <= top_index:
                        problems.append(
                            _unsupported(
                                statement,
                                f"the label {label}",
                                statement.span,
                                "a backward jump is not accepted; the DSL keeps "
                                "every scan bounded",
                            )
                        )
                elif isinstance(statement, If):
                    for branch in statement.branches:
                        for nested in branch.body:
                            scan(nested, top_index, labels)
                    for nested in statement.orelse:
                        scan(nested, top_index, labels)
                elif isinstance(statement, For):
                    for nested in statement.body:
                        scan(nested, top_index, labels)

            for index, statement in enumerate(routine.body):
                scan(statement, index, labels)
    return problems


def _validate_stack_pairs(project: Project) -> list[Diagnostic]:
    """A FIFO or LIFO load/unload pair must agree on its stack length."""
    lengths: dict[tuple[str, str], int] = {}
    problems: list[Diagnostic] = []
    for pou in project.pous:
        for routine in pou.routines:
            for node in walk(routine.body):
                if not isinstance(node, Instruction) or node.name not in STD_STACKS:
                    continue
                spec = STD_STACKS[node.name]
                stack = node.args[1] if spec.source else node.args[0]
                length = node.args[2]
                if (
                    not isinstance(stack, Ref)
                    or not isinstance(stack.type, ArrayType)
                    or not isinstance(length, Lit)
                    or not isinstance(length.value, int)
                    or isinstance(length.value, bool)
                ):
                    continue
                key = (stack.path, spec.family)
                previous = lengths.get(key)
                if previous is None:
                    lengths[key] = length.value
                elif previous != length.value:
                    problems.append(
                        _unsupported(
                            node,
                            f"{node.name} length {length.value} for the "
                            f"{spec.family} stack",
                            node.span,
                            f"the paired {spec.family} instruction uses "
                            f"length {previous}; a stack pair shares one length",
                        )
                    )
    return problems


def _validate_block(
    statements: tuple[Stmt, ...], *, nested: bool, after_return: bool = False
) -> list[Diagnostic]:
    problems: list[Diagnostic] = []
    for statement in statements:
        problems.extend(
            _validate_statement(statement, nested=nested, after_return=after_return)
        )
        if _may_return(statement):
            after_return = True
    return problems


def _may_return(statement: Stmt) -> bool:
    """Whether any path through this statement leaves the routine."""
    match statement:
        case Return():
            return True
        case If(branches=branches, orelse=orelse):
            for branch in branches:
                if any(_may_return(item) for item in branch.body):
                    return True
            return any(_may_return(item) for item in orelse)
        case For(body=body):
            return any(_may_return(item) for item in body)
        case _:
            return False


def _for_values(start: Expr, stop: Expr, step: Expr) -> range | None:
    """The loop's iteration values when every bound is an integer literal."""
    if not (isinstance(start, Lit) and isinstance(stop, Lit) and isinstance(step, Lit)):
        return None
    values = (start.value, stop.value, step.value)
    if not all(
        isinstance(value, int) and not isinstance(value, bool) for value in values
    ):
        return None
    begin, end, stride = (int(value) for value in values)
    if stride <= 0:
        return None
    return range(begin, end, stride)


def _validate_statement(
    statement: Stmt, *, nested: bool = False, after_return: bool = False
) -> list[Diagnostic]:
    problems: list[Diagnostic]
    match statement:
        case Assign(target=target, value=value):
            problems = []
            if isinstance(target.type, TimeType):
                problems.append(
                    _unsupported(
                        statement,
                        "a TIME assignment",
                        target.span,
                        "this pack has not chosen a TIME representation yet; "
                        "compute with INT milliseconds",
                    )
                )
            if isinstance(target, Index):
                problems.extend(_validate_expression(target))
            problems.extend(_validate_expression(value))
            return problems
        case FbInvoke(fb_name=name, args=args, span=span):
            # An unsupported block is `negotiate`'s error, with the pack's own
            # reason; validating it here would report the same fact twice.
            if name not in SUPPORTED_BLOCKS:
                return []
            if nested:
                return [
                    _unsupported(
                        statement,
                        "a block call inside a branch or loop",
                        span,
                        "ladder updates every block every scan; move the call out "
                        "of the branch or loop, or assign its outputs",
                    )
                ]
            if after_return:
                return [
                    _unsupported(
                        statement,
                        "a block call after a return",
                        span,
                        "ladder updates every block every scan; keep the call on "
                        "the routine's unconditional path",
                    )
                ]
            problems = []
            passed = {arg: value for arg, value in args}
            if name in ("TON", "TOF", "TP", "RTO") and "IN" not in passed:
                problems.append(_unsupported(statement, f"a {name} with no IN", span, "pass IN="))
            if name == "CTU" and "CU" not in passed:
                problems.append(_unsupported(statement, "a CTU with no CU", span, "pass CU="))
            if name == "CTD" and ("CD" not in passed or "LD" not in passed):
                problems.append(
                    _unsupported(statement, "a CTD with no CD or LD", span, "pass CD= and LD=")
                )
            if name in ("TON", "TOF", "TP", "RTO") and "PT" in passed:
                problems.append(
                    _unsupported(
                        statement,
                        f"a {name} with an explicit PT",
                        span,
                        "this pack takes a timer preset from TIMER(preset=...); "
                        "remove PT= from the call",
                    )
                )
            if name in ("CTU", "CTD") and "PV" in passed:
                problems.append(
                    _unsupported(
                        statement,
                        f"a {name} with an explicit PV",
                        span,
                        "this pack takes a counter preset from COUNTER(preset=...); "
                        "remove PV= from the call",
                    )
                )
            if name == "CTUD" and ("CU" not in passed or "CD" not in passed):
                problems.append(
                    _unsupported(
                        statement, "a CTUD with no CU or CD", span, "pass CU= and CD="
                    )
                )
            if name in ("R_TRIG", "F_TRIG") and "CLK" not in passed:
                problems.append(
                    _unsupported(statement, f"an {name} with no CLK", span, "pass CLK=")
                )
            if name == "SR" and ("S1" not in passed or "R" not in passed):
                problems.append(
                    _unsupported(statement, "an SR with no S1 or R", span, "pass S1= and R=")
                )
            if name == "RS" and ("S" not in passed or "R1" not in passed):
                problems.append(
                    _unsupported(statement, "an RS with no S or R1", span, "pass S= and R1=")
                )
            if name == "PID":
                problems.extend(_validate_pid(statement, passed, span))
            for parameter, value in args:
                if isinstance(value, TimeLit):
                    if name in ("TON", "TOF", "TP", "RTO") and parameter == "PT":
                        continue
                    problems.append(_unsupported(value, "a TIME literal here", span))
                else:
                    problems.extend(_validate_expression(value))
            return problems
        case Instruction(name=name, args=args, span=span):
            # An unsupported instruction is `negotiate`'s error, with the pack's
            # own reason; validating it here would report the same fact twice.
            if name not in SUPPORTED_INSTRUCTIONS:
                return []
            if name == "LBL" and nested:
                return [
                    _unsupported(
                        statement,
                        "an LBL inside a branch or loop",
                        span,
                        "a label starts its own rung; keep it on the routine's "
                        "unconditional path",
                    )
                ]
            if name == "LBL" and after_return:
                return [
                    _unsupported(
                        statement,
                        "an LBL after a return",
                        span,
                        "the label would never be reached",
                    )
                ]
            if name == "MCR" and nested:
                return [
                    _unsupported(
                        statement,
                        "an MCR inside a branch or loop",
                        span,
                        "an MCR zone is a pair of top-level rungs",
                    )
                ]
            if name == "MCR" and after_return:
                return [
                    _unsupported(
                        statement,
                        "an MCR after a return",
                        span,
                        "the zone would never be reached",
                    )
                ]
            return _validate_instruction(statement, name, args, span)
        case If(branches=branches, orelse=orelse):
            problems = []
            for branch in branches:
                problems.extend(_validate_expression(branch.condition))
                problems.extend(_validate_block(branch.body, nested=True))
            problems.extend(_validate_block(orelse, nested=True))
            return problems
        case For(start=start, stop=stop, step=step, body=body, span=span):
            problems = []
            values = _for_values(start, stop, step)
            if values is None:
                problems.append(
                    _unsupported(
                        statement,
                        "a for loop with a non-literal bound",
                        span,
                        "ladder unrolls the loop, so its start and stop must be "
                        "literals",
                    )
                )
            elif len(values) > MAX_UNROLL:
                problems.append(
                    _unsupported(
                        statement,
                        f"a for loop with {len(values)} iterations",
                        span,
                        f"ladder unrolls the loop; keep it to {MAX_UNROLL} "
                        "iterations or fewer",
                    )
                )
            problems.extend(_validate_block(body, nested=True))
            return problems
        case Return():
            return []
        case _:
            assert_never(statement)


def _validate_expression(expression: Expr) -> list[Diagnostic]:
    """Only the expression *shapes* ladder cannot take.

    Literals, members and functions are capability facts `negotiate` already
    reports; this checks what a capability table cannot see — an operator or a
    statement form with no rung. Arithmetic is emitted through temporary N7
    words when it is nested or used as a comparison operand.
    """
    match expression:
        case Ref(type=FbInstanceType()):
            return [_unsupported(expression, "a block instance as a value", expression.span)]
        case Ref(type=TimeType()):
            return [
                _unsupported(
                    expression,
                    "a TIME tag as a value",
                    expression.span,
                    "this pack has not chosen a TIME representation yet; "
                    "compute with INT milliseconds",
                )
            ]
        case Ref(type=ArrayType()):
            return [
                _unsupported(
                    expression,
                    "an array tag as a value",
                    expression.span,
                    "index one of its elements, e.g. 'values[0]'",
                )
            ]
        case Index(base=base, index=index, span=span):
            if not isinstance(base.type, ArrayType):
                return [_unsupported(expression, "an index of a non-array", span)]
            if (
                isinstance(base.type.element, BoolType)
                and not isinstance(index, Lit)
            ):
                return [
                    _unsupported(
                        expression,
                        "a dynamic index into a BOOL array",
                        span,
                        "a bit array is addressed by a literal bit",
                    )
                ]
            index_problems = _validate_expression(index)
            if index.type is not IEC_INT:
                index_problems.append(
                    _unsupported(
                        expression,
                        f"an array index of {index.type.name}",
                        span,
                        "an array index is an INT value",
                    )
                )
            elif (
                isinstance(index, Lit)
                and isinstance(index.value, int)
                and not isinstance(index.value, bool)
                and not 0 <= index.value < base.type.length
            ):
                index_problems.append(
                    _unsupported(
                        expression,
                        f"array index {index.value}",
                        span,
                        f"indices run from 0 to {base.type.length - 1}",
                    )
                )
            return index_problems
        case Ref() | Lit() | TimeLit() | Member():
            return []
        case Call() as call:
            return _validate_call(call)
        case Unary(op=UnaryOp.NOT, operand=operand):
            return _validate_expression(operand)
        case Unary(op=UnaryOp.NEG, operand=operand):
            return _validate_expression(operand)
        case Unary():
            return []
        case Binary(op=op, left=left, right=right, span=span):
            if op in (BinaryOp.AND, BinaryOp.OR):
                return [*_validate_expression(left), *_validate_expression(right)]
            if op is BinaryOp.XOR and expression.type is IEC_INT:
                return [*_validate_expression(left), *_validate_expression(right)]
            if op in COMPARE:
                return [*_validate_expression(left), *_validate_expression(right)]
            if op in _ARITHMETIC:
                problems: list[Diagnostic] = []
                if (
                    op in (BinaryOp.DIV, BinaryOp.MOD)
                    and isinstance(right, Lit)
                    and right.value == 0
                ):
                    problems.append(
                        _unsupported(
                            expression,
                            "a division by a literal zero",
                            span,
                            "a SLC/MicroLogix divide-by-zero faults the processor",
                        )
                    )
                problems.extend(_validate_expression(left))
                problems.extend(_validate_expression(right))
                return problems
            return [_unsupported(expression, f"operator {op.value}", span)]
        case _:
            assert_never(expression)


PID_INPUTS = ("PV", "SP", "KC", "TI", "TD", "UPDATE", "REVERSE")


def _validate_pid(
    statement: FbInvoke, passed: dict[str, Expr], span: SourceSpan
) -> list[Diagnostic]:
    """A PID needs an addressable PV and literal tuning for its control block."""
    problems: list[Diagnostic] = []
    missing = [parameter for parameter in PID_INPUTS if parameter not in passed]
    if missing:
        problems.append(
            _unsupported(
                statement,
                "a PID with no " + ", ".join(missing),
                span,
                "pass PV=, SP=, KC=, TI=, TD=, UPDATE= and REVERSE=",
            )
        )
        return problems
    if isinstance(passed["PV"], Lit):
        problems.append(
            _unsupported(
                statement,
                "a PID with a literal PV",
                span,
                "pass the process-variable tag, not a constant",
            )
        )
    sp_value = passed["SP"]
    if not (
        isinstance(sp_value, Lit)
        and isinstance(sp_value.value, int)
        and not isinstance(sp_value.value, bool)
    ):
        problems.append(
            _unsupported(
                statement,
                "a PID with a non-literal SP",
                span,
                "SP is a Setup Screen value; pass a literal from 1 to 16383",
            )
        )
    elif not 1 <= int(sp_value.value) <= 16383:
        problems.append(
            _unsupported(
                statement,
                f"a PID with SP={sp_value.value}",
                span,
                "SP is the scaled setpoint, 1..16383",
            )
        )
    for parameter, low, high in (
        ("KC", 1, 32767),
        ("TI", 0, 32767),
        ("TD", 0, 32767),
        ("UPDATE", 1, 32767),
    ):
        value = passed[parameter]
        if not (
            isinstance(value, Lit)
            and isinstance(value.value, int)
            and not isinstance(value.value, bool)
        ):
            problems.append(
                _unsupported(
                    statement,
                    f"a PID with a non-literal {parameter}",
                    span,
                    "the SLC PID reads its tuning from the control block; "
                    "pass a literal",
                )
            )
            continue
        if not low <= int(value.value) <= high:
            problems.append(
                _unsupported(
                    statement,
                    f"a PID with {parameter}={value.value}",
                    span,
                    f"{parameter} must be {low}..{high}; the gains are hundredths",
                )
            )
    reverse = passed["REVERSE"]
    if not (
        isinstance(reverse, Lit) and isinstance(reverse.value, bool)
    ):
        problems.append(
            _unsupported(
                statement,
                "a PID with a non-literal REVERSE",
                span,
                "pass REVERSE=True (E = SP - PV) or REVERSE=False (E = PV - SP)",
            )
        )
    return problems


def _pid_literal(expression: Expr) -> int:
    assert isinstance(expression, Lit) and isinstance(expression.value, int)
    return int(expression.value)


def _validate_call(call: Call) -> list[Diagnostic]:
    """The pack spells the INT functions and MEQ, plus TO_INT(SQRT(x)) and TO_INT(ET).

    An unsupported function is `negotiate`'s error, with the pack's own reason,
    so it is not reported twice here.
    """
    if call.func == "MEQ":
        if all(argument.type is IEC_INT for argument in call.args):
            return []
        return [
            _unsupported(
                call,
                "a non-INT argument to MEQ",
                call.span,
                "MEQ needs INT source, mask and compare values",
            )
        ]
    if call.func == "ASR":
        if all(isinstance(argument.type, StringType) for argument in call.args):
            return []
        return [
            _unsupported(
                call,
                "an ASR operand that is not a STRING",
                call.span,
                "ASR compares two STRING tags or literals",
            )
        ]
    if call.func == "SQRT":
        return [
            _unsupported(
                call,
                "SQRT outside TO_INT",
                call.span,
                "write TO_INT(SQRT(x)) for the integer square root",
            )
        ]
    if call.func == "TO_INT":
        return _validate_to_int(call)
    if call.func not in DIRECT_FUNCTIONS:
        return []
    values = call.args[1:] if call.func == "SEL" else call.args
    if all(argument.type is IEC_INT for argument in values):
        return []
    return [
        _unsupported(
            call,
            f"a non-INT argument to {call.func}",
            call.span,
            "this pack spells ABS, MIN, MAX, LIMIT, SEL, SCL, SCP, MVM and SWP "
            "for INT values only",
        )
    ]


def _validate_to_int(call: Call) -> list[Diagnostic]:
    """TO_INT of INT is an identity; the two ladder conversions are SQR and ET."""
    argument = call.args[0]
    if isinstance(argument, Member) and argument.name == "ET":
        return []
    if isinstance(argument, Call) and argument.func == "SQRT":
        operand = argument.args[0]
        problems = _validate_expression(operand)
        if (
            isinstance(operand, Lit)
            and isinstance(operand.value, int)
            and not isinstance(operand.value, bool)
            and operand.value < 0
        ):
            problems.append(
                _unsupported(
                    argument,
                    "SQRT of a literal negative",
                    argument.span,
                    "a square root needs a non-negative value",
                )
            )
        return problems
    if argument.type is IEC_INT:
        return _validate_expression(argument)
    return [
        _unsupported(
            call,
            "TO_INT of a non-INT value",
            call.span,
            "TO_INT takes an INT, a timer's ET (milliseconds), or SQRT(x)",
        )
    ]


def _validate_instruction(
    statement: Instruction,
    name: str,
    args: tuple[Expr, ...],
    span: SourceSpan,
) -> list[Diagnostic]:
    """A file instruction's operands, as this ladder backend can address them."""
    problems: list[Diagnostic] = []

    def as_array(
        parameter: str, argument: Expr, element: IecType = IEC_INT
    ) -> ArrayType | None:
        if not isinstance(argument, Ref) or not isinstance(argument.type, ArrayType):
            problems.append(
                _unsupported(
                    statement,
                    f"{name}'s {parameter} as a non-array",
                    span,
                    "pass an ARRAY tag",
                )
            )
            return None
        if argument.type.element is not element:
            problems.append(
                _unsupported(
                    statement,
                    f"{name}'s {parameter} of {argument.type.element.name}",
                    span,
                    f"this instruction uses a {element.name} array",
                )
            )
            return None
        return argument.type

    def as_count(
        parameter: str, argument: Expr, arrays: list[ArrayType | None]
    ) -> None:
        if (
            not isinstance(argument, Lit)
            or not isinstance(argument.value, int)
            or isinstance(argument.value, bool)
            or argument.value <= 0
        ):
            problems.append(
                _unsupported(
                    statement,
                    f"{name}'s {parameter} that is not a positive literal",
                    span,
                    "a file instruction's length is fixed when the program is "
                    "translated",
                )
            )
            return
        count = int(argument.value)
        for array_type in arrays:
            if array_type is not None and count > array_type.length:
                problems.append(
                    _unsupported(
                        statement,
                        f"{name}'s {parameter} {count}",
                        span,
                        f"the array holds {array_type.length} elements",
                    )
                )

    match name:
        case "COP" | "CPW":
            if len(args) != 3:
                return [
                    _unsupported(
                        statement,
                        f"{name} with {len(args)} arguments",
                        span,
                        "pass source, destination and length",
                    )
                ]
            source = as_array("source", args[0])
            destination = as_array("destination", args[1])
            if source is not None and destination is not None:
                if source.element is not destination.element:
                    problems.append(
                        _unsupported(
                            statement,
                            f"a {name} from {source.element.name} to "
                            f"{destination.element.name}",
                            span,
                            "a copy keeps the element type",
                        )
                    )
                if (
                    isinstance(args[0], Ref)
                    and isinstance(args[1], Ref)
                    and args[0].path == args[1].path
                ):
                    problems.append(
                        _unsupported(
                            statement,
                            f"{name}'s source and destination",
                            span,
                            "an overlapping copy has no documented result",
                        )
                    )
            as_count("length", args[2], [source, destination])
        case "FLL":
            if len(args) != 3:
                return [
                    _unsupported(
                        statement,
                        f"{name} with {len(args)} arguments",
                        span,
                        "pass source, destination and length",
                    )
                ]
            destination = as_array("destination", args[1])
            problems.extend(_validate_expression(args[0]))
            if args[0].type is not IEC_INT:
                problems.append(
                    _unsupported(
                        statement,
                        f"an {name} source of {args[0].type.name}",
                        span,
                        "this pack's file instructions use INT values",
                    )
                )
            as_count("length", args[2], [destination])
        case "SWP":
            if len(args) != 2:
                return [
                    _unsupported(
                        statement,
                        f"{name} with {len(args)} arguments",
                        span,
                        "pass source and length",
                    )
                ]
            source = as_array("source", args[0])
            as_count("length", args[1], [source])
        case "FFL" | "LFL":
            if len(args) != 3:
                return [
                    _unsupported(
                        statement,
                        f"{name} with {len(args)} arguments",
                        span,
                        "pass source, stack and length",
                    )
                ]
            load_source = args[0]
            stack = as_array("stack", args[1])
            as_count("length", args[2], [stack])
            if load_source.type is not IEC_INT:
                problems.append(
                    _unsupported(
                        statement,
                        f"an {name} source of {load_source.type.name}",
                        span,
                        "a stack source is an INT value",
                    )
                )
            _check_stack_limit(problems, statement, name, args[2], span)
        case "FFU" | "LFU":
            if len(args) != 3:
                return [
                    _unsupported(
                        statement,
                        f"{name} with {len(args)} arguments",
                        span,
                        "pass stack, destination and length",
                    )
                ]
            stack = as_array("stack", args[0])
            unload_destination = args[1]
            as_count("length", args[2], [stack])
            if (
                not isinstance(unload_destination, Ref)
                or unload_destination.type is not IEC_INT
            ):
                problems.append(
                    _unsupported(
                        statement,
                        f"an {name} destination that is not a scalar INT tag",
                        span,
                        "write the unloaded value to an INTERNAL or RETAIN tag",
                    )
                )
            _check_stack_limit(problems, statement, name, args[2], span)
        case "SQO":
            if len(args) != 4:
                return [
                    _unsupported(
                        statement,
                        f"{name} with {len(args)} arguments",
                        span,
                        "pass file, mask, destination and length",
                    )
                ]
            file = as_array("file", args[0])
            _check_sequencer_mask(problems, statement, args[1], span)
            sqo_destination = args[2]
            if (
                not isinstance(sqo_destination, Ref)
                or sqo_destination.type is not IEC_INT
            ):
                problems.append(
                    _unsupported(
                        statement,
                        "an SQO destination that is not a scalar INT tag",
                        span,
                    )
                )
            _check_sequencer_length(
                problems,
                statement,
                name,
                args[3],
                file,
                span,
                STD_SEQUENCERS[name].length_limit,
            )
        case "SQC":
            if len(args) != 5:
                return [
                    _unsupported(
                        statement,
                        f"{name} with {len(args)} arguments",
                        span,
                        "pass file, mask, source, found and length",
                    )
                ]
            file = as_array("file", args[0])
            _check_sequencer_mask(problems, statement, args[1], span)
            sqc_source = args[2]
            if sqc_source.type is not IEC_INT:
                problems.append(
                    _unsupported(
                        statement,
                        f"an SQC source of {sqc_source.type.name}",
                        span,
                        "a sequencer source is an INT value",
                    )
                )
            found = args[3]
            if not isinstance(found, Ref) or found.type is not IEC_BOOL:
                problems.append(
                    _unsupported(
                        statement,
                        "an SQC found tag that is not a scalar BOOL",
                        span,
                    )
                )
            _check_sequencer_length(
                problems,
                statement,
                name,
                args[4],
                file,
                span,
                STD_SEQUENCERS[name].length_limit,
            )
        case "SQL":
            if len(args) != 3:
                return [
                    _unsupported(
                        statement,
                        f"{name} with {len(args)} arguments",
                        span,
                        "pass file, source and length",
                    )
                ]
            file = as_array("file", args[0])
            sql_source = args[1]
            if sql_source.type is not IEC_INT:
                problems.append(
                    _unsupported(
                        statement,
                        f"an SQL source of {sql_source.type.name}",
                        span,
                        "a sequencer source is an INT value",
                    )
                )
            _check_sequencer_length(
                problems,
                statement,
                name,
                args[2],
                file,
                span,
                STD_SEQUENCERS[name].length_limit,
            )
        case "BSL" | "BSR":
            if len(args) != 3:
                return [
                    _unsupported(
                        statement,
                        f"{name} with {len(args)} arguments",
                        span,
                        "pass bits, input bit and length",
                    )
                ]
            bits = as_array("bits", args[0], IEC_BOOL)
            bit_input = args[1]
            if (
                not isinstance(bit_input, (Ref, Member))
                or bit_input.type is not IEC_BOOL
            ):
                problems.append(
                    _unsupported(
                        statement,
                        f"{name}'s input that is not a BOOL bit",
                        span,
                        "a bit-shift input is a BOOL tag or member",
                    )
                )
            as_count("length", args[2], [bits])
        case "SUS":
            if len(args) != 1:
                return [
                    _unsupported(
                        statement,
                        f"{name} with {len(args)} arguments",
                        span,
                        "pass one suspend ID",
                    )
                ]
            suspend_id = args[0]
            if (
                not isinstance(suspend_id, Lit)
                or not isinstance(suspend_id.value, int)
                or isinstance(suspend_id.value, bool)
                or not -32768 <= suspend_id.value <= 32767
            ):
                problems.append(
                    _unsupported(
                        statement,
                        f"{name}'s suspend ID that is not a 16-bit literal",
                        span,
                        "pass a whole number from -32768 to 32767",
                    )
                )
        case "TND" | "REF":
            if args:
                return [
                    _unsupported(
                        statement,
                        f"{name} with {len(args)} arguments",
                        span,
                        f"{name} takes no arguments",
                    )
                ]
        case "JSR":
            if args:
                return [
                    _unsupported(
                        statement,
                        f"{name} with {len(args)} arguments",
                        span,
                        "JSR takes a routine name, not an operand",
                    )
                ]
            if not statement.target:
                problems.append(
                    _unsupported(
                        statement,
                        "a JSR with no routine name",
                        span,
                        'write JSR("subroutine")',
                    )
                )
        case "MCR":
            if len(args) > 1:
                return [
                    _unsupported(
                        statement,
                        f"{name} with {len(args)} arguments",
                        span,
                        "write MCR(enable) to start a zone and MCR() to end it",
                    )
                ]
            if args and args[0].type is not IEC_BOOL:
                problems.append(
                    _unsupported(
                        statement,
                        f"MCR's enable of {args[0].type.name}",
                        span,
                        "the zone enable is a BOOL",
                    )
                )
        case "IIM" | "IOM":
            if len(args) != 1:
                return [
                    _unsupported(
                        statement,
                        f"{name} with {len(args)} arguments",
                        span,
                        "pass one 16-bit mask",
                    )
                ]
            _check_sequencer_mask(problems, statement, args[0], span, "an I/O mask")
        case "UID" | "UIE" | "UIF":
            if len(args) != 1:
                return [
                    _unsupported(
                        statement,
                        f"{name} with {len(args)} arguments",
                        span,
                        "pass one interrupt-type mask",
                    )
                ]
            mask = args[0]
            if (
                not isinstance(mask, Lit)
                or not isinstance(mask.value, int)
                or isinstance(mask.value, bool)
                or not 0 <= mask.value <= 127
            ):
                problems.append(
                    _unsupported(
                        statement,
                        f"{name}'s mask that is not a whole number from 0 to 127",
                        span,
                        "bits 7-15 are reserved",
                    )
                )
        case "STS":
            if len(args) != 1:
                return [
                    _unsupported(
                        statement,
                        f"{name} with {len(args)} arguments",
                        span,
                        "pass one time in milliseconds",
                    )
                ]
            milliseconds = args[0]
            if isinstance(milliseconds, Lit):
                if (
                    not isinstance(milliseconds.value, int)
                    or isinstance(milliseconds.value, bool)
                    or not 0 <= milliseconds.value <= 65535
                ):
                    problems.append(
                        _unsupported(
                            statement,
                            f"{name}'s time that is not 0 to 65535 milliseconds",
                            span,
                            "0 disables the selectable timed interrupt",
                        )
                    )
            elif not (
                isinstance(milliseconds, (Ref, Index))
                and milliseconds.type is IEC_INT
            ):
                problems.append(
                    _unsupported(
                        statement,
                        f"{name}'s time that is not an INT word",
                        span,
                        "pass an INT tag or a literal from 0 to 65535",
                    )
                )
        case "SVC":
            if len(args) != 1:
                return [
                    _unsupported(
                        statement,
                        f"{name} with {len(args)} arguments",
                        span,
                        "pass one channel-select mask",
                    )
                ]
            channels = args[0]
            if (
                not isinstance(channels, Lit)
                or not isinstance(channels.value, int)
                or isinstance(channels.value, bool)
                or not 1 <= channels.value <= 3
            ):
                problems.append(
                    _unsupported(
                        statement,
                        f"{name}'s channel select that is not 1, 2 or 3",
                        span,
                        "bit 0 is RS-232 channel 0, bit 1 is Ethernet channel 1",
                    )
                )
        case "JMP" | "LBL":
            if len(args) != 1:
                return [
                    _unsupported(
                        statement,
                        f"{name} with {len(args)} arguments",
                        span,
                        "pass one label from 0 to 999",
                    )
                ]
            label = args[0]
            if (
                not isinstance(label, Lit)
                or not isinstance(label.value, int)
                or isinstance(label.value, bool)
                or not 0 <= label.value <= 999
            ):
                problems.append(
                    _unsupported(
                        statement,
                        f"{name}'s label that is not a whole number from 0 to 999",
                        span,
                    )
                )
        case "ACI":
            if len(args) != 2:
                return [
                    _unsupported(
                        statement,
                        f"{name} with {len(args)} arguments",
                        span,
                        "pass source string and destination word",
                    )
                ]
            if not isinstance(args[0].type, StringType):
                problems.append(
                    _unsupported(
                        statement,
                        f"{name}'s source of {args[0].type.name}",
                        span,
                        "ACI converts a STRING to an INT",
                    )
                )
            if not isinstance(args[1], Ref) or args[1].type is not IEC_INT:
                problems.append(
                    _unsupported(
                        statement,
                        f"{name}'s destination that is not a scalar INT tag",
                        span,
                    )
                )
        case "AIC":
            if len(args) != 2:
                return [
                    _unsupported(
                        statement,
                        f"{name} with {len(args)} arguments",
                        span,
                        "pass source word and destination string",
                    )
                ]
            if args[0].type is not IEC_INT:
                problems.append(
                    _unsupported(
                        statement,
                        f"{name}'s source of {args[0].type.name}",
                        span,
                        "AIC converts an INT to a STRING",
                    )
                )
            if not isinstance(args[1], Ref) or not isinstance(
                args[1].type, StringType
            ):
                problems.append(
                    _unsupported(
                        statement,
                        f"{name}'s destination that is not a STRING tag",
                        span,
                    )
                )
        case "ACN":
            if len(args) != 3:
                return [
                    _unsupported(
                        statement,
                        f"{name} with {len(args)} arguments",
                        span,
                        "pass two source strings and a destination string",
                    )
                ]
            for position in (0, 1):
                if not isinstance(args[position].type, StringType):
                    problems.append(
                        _unsupported(
                            statement,
                            f"{name}'s source of {args[position].type.name}",
                            span,
                            "ACN concatenates two STRING values",
                        )
                    )
            if not isinstance(args[2], Ref) or not isinstance(
                args[2].type, StringType
            ):
                problems.append(
                    _unsupported(
                        statement,
                        f"{name}'s destination that is not a STRING tag",
                        span,
                    )
                )
        case "AEX":
            problems.extend(
                _validate_ascii_range(statement, name, args, span)
            )
        case "ASC":
            problems.extend(
                _validate_ascii_range(statement, name, args, span)
            )
    return problems


def _validate_ascii_range(
    statement: Instruction,
    name: str,
    args: tuple[Expr, ...],
    span: SourceSpan,
) -> list[Diagnostic]:
    """AEX and ASC: STRING sources, a 1..82 literal index, and their outputs."""
    problems: list[Diagnostic] = []
    if len(args) != 4:
        return [
            _unsupported(
                statement,
                f"{name} with {len(args)} arguments",
                span,
                "pass string, index, number/search and destination",
            )
        ]
    if not isinstance(args[0].type, StringType):
        problems.append(
            _unsupported(
                statement,
                f"{name}'s source of {args[0].type.name}",
                span,
                "the source is a STRING",
            )
        )
    if (
        not isinstance(args[1], Lit)
        or not isinstance(args[1].value, int)
        or isinstance(args[1].value, bool)
        or not 1 <= args[1].value <= 82
    ):
        problems.append(
            _unsupported(
                statement,
                f"{name}'s index that is not a whole number from 1 to 82",
                span,
            )
        )
    if name == "AEX":
        if (
            not isinstance(args[2], Lit)
            or not isinstance(args[2].value, int)
            or isinstance(args[2].value, bool)
            or not 1 <= args[2].value <= 82
        ):
            problems.append(
                _unsupported(
                    statement,
                    f"{name}'s number that is not a whole number from 1 to 82",
                    span,
                )
            )
        if not isinstance(args[3], Ref) or not isinstance(
            args[3].type, StringType
        ):
            problems.append(
                _unsupported(
                    statement,
                    f"{name}'s destination that is not a STRING tag",
                    span,
                )
            )
    else:
        if not isinstance(args[2].type, StringType):
            problems.append(
                _unsupported(
                    statement,
                    f"{name}'s search of {args[2].type.name}",
                    span,
                    "ASC searches a STRING",
                )
            )
        if not isinstance(args[3], Ref) or args[3].type is not IEC_INT:
            problems.append(
                _unsupported(
                    statement,
                    f"{name}'s result that is not a scalar INT tag",
                    span,
                )
            )
    return problems


def _check_sequencer_mask(
    problems: list[Diagnostic],
    statement: Instruction,
    mask: Expr,
    span: SourceSpan,
    what: str = "a sequencer mask",
) -> None:
    if (
        isinstance(mask, Lit)
        and isinstance(mask.value, int)
        and not isinstance(mask.value, bool)
    ):
        if not -32768 <= mask.value <= 65535:
            problems.append(
                _unsupported(
                    statement,
                    f"{what} of {mask.value}",
                    span,
                    "a mask is a 16-bit word, -32768 to 65535",
                )
            )
        return
    if mask.type is not IEC_INT:
        problems.append(
            _unsupported(
                statement,
                f"{what} of {mask.type.name}",
                span,
                "a mask is a 16-bit literal or an INT word",
            )
        )


def _check_sequencer_length(
    problems: list[Diagnostic],
    statement: Instruction,
    name: str,
    length: Expr,
    file: ArrayType | None,
    span: SourceSpan,
    limit: int,
) -> None:
    if (
        not isinstance(length, Lit)
        or not isinstance(length.value, int)
        or isinstance(length.value, bool)
        or length.value <= 0
    ):
        problems.append(
            _unsupported(
                statement,
                f"{name}'s length that is not a positive literal",
                span,
                "a sequencer's length is fixed when the program is translated",
            )
        )
        return
    count = int(length.value)
    if file is not None and count + 1 > file.length:
        problems.append(
            _unsupported(
                statement,
                f"{name}'s length {count}",
                span,
                "position 0 is the startup element; the length counts the "
                "steps after it",
            )
        )
    if count > limit:
        problems.append(
            _unsupported(
                statement,
                f"{name}'s length {count}",
                span,
                f"a MicroLogix sequencer holds at most {limit} steps",
            )
        )


def _check_stack_limit(
    problems: list[Diagnostic],
    statement: Instruction,
    name: str,
    length: Expr,
    span: SourceSpan,
) -> None:
    if (
        isinstance(length, Lit)
        and isinstance(length.value, int)
        and not isinstance(length.value, bool)
        and length.value > 128
    ):
        problems.append(
            _unsupported(
                statement,
                f"{name}'s length {length.value}",
                span,
                "a stack holds at most 128 words",
            )
        )


class _RoutineDoneError(Exception):
    """An unconditional return: the rest of that routine is dead code."""


@dataclass(frozen=True, slots=True)
class _Pid:
    """The control-block base and the CV word of one PID instruction."""

    block: str
    cv: str


@dataclass(frozen=True, slots=True)
class _CountUpDown:
    """The addresses a software CTUD is built from: one word and four bits."""

    cv: str
    up_edge: str
    down_edge: str
    qu: str
    qd: str


class _Compiler:
    def __init__(self, project: Project) -> None:
        self.project = project
        self.book = AddressBook()
        self.addresses: dict[str, str] = {}
        self.arrays: dict[str, tuple[str, ...]] = {}
        self.triggers: dict[str, tuple[str, str, bool]] = {}
        self.bistables: dict[str, str] = {}
        self.pulses: dict[str, tuple[str, str]] = {}
        self.ctuds: dict[str, _CountUpDown] = {}
        self.pids: dict[str, _Pid] = {}
        self.subroutines: list[SubroutineFile] = []
        self.subroutine_numbers: dict[str, int] = {}
        self._returns: list[str] = []
        self.seeds: list[str] = []
        self._discard: str | None = None
        self.notes: list[str] = []
        self.symbols: list[Symbol] = []
        self.rungs: list[str] = []
        self._temps = 0
        self._never: str | None = None
        self._label_dummy: str | None = None
        self._string_literals: dict[str, str] = {}
        self._empty_string: str | None = None
        self._prepare()

    @property
    def never(self) -> str:
        """A bit nothing writes, used to make an always-false condition."""
        if self._never is None:
            self._never = self.book.bit("__never")
        return self._never

    @property
    def discard(self) -> str:
        """A bit that exists only to give a one-shot rung an output instruction."""
        if self._discard is None:
            self._discard = self.book.bit("__discard")
        return self._discard

    @property
    def label_bit(self) -> str:
        """A dummy output for an LBL rung; Verify rejects a rung without one."""
        if self._label_dummy is None:
            self._label_dummy = self.book.bit("__label")
        return self._label_dummy

    def _prepare(self) -> None:
        for tag in self.project.tags:
            self._take(tag, tag.name)
        for pou in self.project.pous:
            for tag in pou.tags:
                self._take(tag, f"{pou.name}.{tag.name}")

    def _take(self, tag: Tag, path: str) -> None:
        if tag.io is not None:
            if tag.io.kind not in (IoKind.DI, IoKind.DO):
                return
            address = io_address(tag.io.kind, tag.io.channel)
            self.addresses[path] = address
            self.symbols.append(Symbol(address, tag.name, tag.doc))
            return
        if isinstance(tag.type, ArrayType):
            element = tag.type.element
            if element is IEC_INT:
                addresses = self.book.integer_array(path, tag.type.length)
            elif element is IEC_BOOL:
                addresses = self.book.bit_array(path, tag.type.length)
            else:
                return
            self.arrays[path] = addresses
            self.symbols.append(Symbol(addresses[0], tag.name, tag.doc))
            if tag.kind is not TagKind.RETAIN:
                array_initial: tuple[object, ...] = (
                    tuple(tag.initial)
                    if isinstance(tag.initial, (tuple, list))
                    else ()
                )
                for offset, address in enumerate(addresses):
                    value: object = (
                        array_initial[offset] if offset < len(array_initial) else 0
                    )
                    if element is IEC_BOOL:
                        seed = otl(address) if value is True else otu(address)
                    else:
                        if not isinstance(value, int) or isinstance(value, bool):
                            value = 0
                        seed = mov(str(value), address)
                    self.seeds.append(rung(xic(FIRST_SCAN), seed))
            return
        if isinstance(tag.type, FbInstanceType):
            if tag.type.fb_name in ("TON", "TOF", "TP", "RTO"):
                address = self.book.timer(path)
                if tag.type.fb_name == "TP":
                    self.pulses[path] = (
                        self.book.bit(f"{path}.__edge"),
                        self.book.bit(f"{path}.__run"),
                    )
            elif tag.type.fb_name in ("CTU", "CTD"):
                address = self.book.counter(path)
            elif tag.type.fb_name == "CTUD":
                address = self.book.integer(f"{path}.__cv")
                self.ctuds[path] = _CountUpDown(
                    cv=address,
                    up_edge=self.book.bit(f"{path}.__cu_edge"),
                    down_edge=self.book.bit(f"{path}.__cd_edge"),
                    qu=self.book.bit(f"{path}.QU"),
                    qd=self.book.bit(f"{path}.QD"),
                )
            elif tag.type.fb_name in ("R_TRIG", "F_TRIG"):
                storage = self.book.bit(f"{path}.__storage")
                output = self.book.bit(f"{path}.Q")
                self.triggers[path] = (
                    storage,
                    output,
                    tag.type.fb_name == "F_TRIG",
                )
                return
            elif tag.type.fb_name in ("SR", "RS"):
                address = self.book.bit(f"{path}.Q1")
                self.bistables[path] = address
                self.symbols.append(Symbol(address, tag.name, tag.doc))
                return
            elif tag.type.fb_name == "PID":
                address = self.book.pid_block(23)
                self.pids[path] = _Pid(
                    block=address,
                    cv=self.book.integer(f"{path}.__cv"),
                )
            else:
                return
            self.addresses[path] = address
            self.symbols.append(Symbol(address, tag.name, tag.doc))
            return
        if isinstance(tag.type, StringType):
            address = self.book.string(path)
            if tag.kind is not TagKind.RETAIN:
                text = tag.initial if isinstance(tag.initial, str) else ""
                self.seed_string(address, text)
        elif isinstance(tag.type, BoolType):
            address = self.book.bit(path)
            if tag.kind is not TagKind.RETAIN:
                seed = otl(address) if tag.initial is True else otu(address)
                self.seeds.append(rung(xic(FIRST_SCAN), seed))
        elif isinstance(tag.type, NumType) and not tag.type.is_real:
            address = self.book.integer(path)
            if tag.kind is not TagKind.RETAIN:
                initial = tag.initial
                value = (
                    initial
                    if isinstance(initial, int) and not isinstance(initial, bool)
                    else 0
                )
                self.seeds.append(rung(xic(FIRST_SCAN), mov(str(value), address)))
        else:
            return
        self.addresses[path] = address
        self.symbols.append(Symbol(address, tag.name, tag.doc))

    def seed_string(self, address: str, text: str) -> None:
        """First-scan seeding of an ST element: its length and its data words.

        An ST element is 42 words: word 0 is the length and words 1-41 hold two
        characters each, low byte first. Words past the text are left at zero,
        which the length already excludes. A word above 0x7FFF is written as the
        negative integer with the same 16-bit pattern, because the ladder's MOV
        source is a signed INT.
        """
        text = text[:82]
        self.seeds.append(
            rung(xic(FIRST_SCAN), mov(str(len(text)), f"{address}.LEN"))
        )
        for index in range((len(text) + 1) // 2):
            pair = text[index * 2 : index * 2 + 2]
            word = ord(pair[0]) | ((ord(pair[1]) << 8) if len(pair) == 2 else 0)
            if word > 0x7FFF:
                word -= 0x10000
            self.seeds.append(
                rung(xic(FIRST_SCAN), mov(str(word), f"{address}.DATA[{index}]"))
            )

    def string_address(self, expression: Expr) -> str:
        """An ST element address for a STRING operand.

        A literal is placed in the compiler's string pool and seeded at first
        scan; a tag already has an element of its own.
        """
        match expression:
            case Ref(path=path) if isinstance(expression.type, StringType):
                return self.addresses[path]
            case Lit(value=text) if isinstance(text, str):
                return self.string_literal(text)
            case _:
                raise AssertionError(f"no STRING address for {expression!r}")

    def string_literal(self, text: str) -> str:
        """One ST element per distinct string literal, seeded once."""
        remembered = self._string_literals.get(text)
        if remembered is not None:
            return remembered
        address = self.book.string(f"__str_{len(self._string_literals)}")
        self._string_literals[text] = address
        self.seed_string(address, text)
        return address

    @property
    def empty_string(self) -> str:
        """An empty ST element, the second operand of a string copy's ACN."""
        if self._empty_string is None:
            self._empty_string = self.book.string("__empty")
            self.seed_string(self._empty_string, "")
        return self._empty_string

    def temp(self, label: str) -> str:
        self._temps += 1
        return self.book.bit(f"__{label}_{self._temps}")

    def temp_int(self) -> str:
        self._temps += 1
        return self.book.integer(f"__temp_{self._temps}")

    def value(self, expression: Expr) -> str:
        """An operand address, compiling nested arithmetic or functions into a temp."""
        match expression:
            case Binary(op=op, left=left, right=right) if op in MATH:
                left_value = self.value(left)
                right_value = self.value(right)
                temp = self.temp_int()
                if op is BinaryOp.DIV:
                    self.divide(left_value, right_value, temp)
                else:
                    self.rungs.append(rung(MATH[op](left_value, right_value, temp)))
                return temp
            case Binary(op=BinaryOp.MOD, left=left, right=right):
                left_value = self.value(left)
                right_value = self.value(right)
                temp = self.temp_int()
                self.modulo(left_value, right_value, temp)
                return temp
            case Binary(op=op, left=left, right=right) if (
                op in LOGIC and expression.type is IEC_INT
            ):
                left_value = self.value(left)
                right_value = self.value(right)
                temp = self.temp_int()
                self.rungs.append(
                    rung(f"{LOGIC[op]} {left_value} {right_value} {temp}")
                )
                return temp
            case Unary(op=UnaryOp.NOT, operand=operand) if expression.type is IEC_INT:
                source = self.value(operand)
                temp = self.temp_int()
                self.rungs.append(rung(f"NOT {source} {temp}"))
                return temp
            case Unary(op=UnaryOp.NEG, operand=operand):
                source = self.value(operand)
                temp = self.temp_int()
                self.rungs.append(rung(negate(source, temp)))
                return temp
            case Call(func="TO_INT", args=(Member(base=Ref(path=path), name="ET"),)):
                source = f"{self.addresses[path]}.ACC"
                temp = self.temp_int()
                # .ACC is in 10 ms ticks; TO_INT(time) is whole milliseconds.
                self.rungs.append(rung(mul(source, "10", temp)))
                return temp
            case Call(func="TO_INT", args=(Call(func="SQRT", args=(operand,)),)):
                source = self.value(operand)
                root = self.temp_int()
                square = self.temp_int()
                result = self.temp_int()
                self.rungs.append(rung(square_root(source, root)))
                self.rungs.append(rung(mul(root, root, square)))
                # SQR rounds to nearest; the DSL truncates, so a rounded-up
                # root loses one.
                self.rungs.append(
                    rung(f"GRT {square} {source}", sub(root, "1", result))
                )
                self.rungs.append(
                    rung(f"LEQ {square} {source}", mov(root, result))
                )
                return result
            case Call(func="TO_INT", args=(argument,)) if argument.type is IEC_INT:
                return self.value(argument)
            case Call(func=func, args=args) if func in DIRECT_FUNCTIONS:
                temp = self.temp_int()
                self.function(func, args, temp)
                return temp
            case _:
                return self.address(expression)

    @staticmethod
    def _literal_index(index: Expr) -> int:
        assert (
            isinstance(index, Lit)
            and isinstance(index.value, int)
            and not isinstance(index.value, bool)
        )
        return int(index.value)

    def array_base(self, expression: Expr) -> str:
        """The base address of an array operand, without the ``#`` file prefix."""
        assert isinstance(expression, Ref) and isinstance(expression.type, ArrayType)
        return self.arrays[expression.path][0]

    def array_path(self, expression: Expr) -> str:
        """The tag path of an array operand."""
        assert isinstance(expression, Ref) and isinstance(expression.type, ArrayType)
        return expression.path

    def bit_array_base(self, expression: Expr) -> str:
        """A bit array's word-level file address, e.g. ``B3:0``."""
        return self.array_base(expression).partition("/")[0]

    def indirect_element(self, base_address: str, index: Expr) -> str:
        """An SLC indirect address for a dynamic array index.

        The instruction set spells indirect addressing ``N7:[N7:0]``: the
        bracketed word holds the element number. A fresh temp captures the
        index expression and, when the array does not start at element 0, the
        array's base offset is added first.
        """
        file_name, _, element = base_address.partition(":")
        start = int(element)
        position = self.value(index)
        temp = self.temp_int()
        if start:
            self.rungs.append(rung(add(position, str(start), temp)))
        else:
            self.rungs.append(rung(mov(position, temp)))
        return f"{file_name}:[{temp}]"

    def target_address(self, target: Ref | Index) -> str:
        """The data-table address an assignment writes."""
        match target:
            case Ref(path=path):
                return self.addresses[path]
            case Index():
                return self.address(target)
            case _:
                assert_never(target)

    def destination(self, expression: Expr) -> str:
        """A validated writable operand's address, with the type narrowed."""
        if not isinstance(expression, (Ref, Index)):
            raise AssertionError(
                f"a validated destination is not writable: {expression!r}"
            )
        return self.target_address(expression)

    def address(self, expression: Expr) -> str:
        match expression:
            case Ref(path=path):
                return self.addresses[path]
            case Index(base=Ref(path=path), index=index):
                addresses = self.arrays[path]
                if (
                    isinstance(index, Lit)
                    and isinstance(index.value, int)
                    and not isinstance(index.value, bool)
                ):
                    return addresses[index.value]
                return self.indirect_element(addresses[0], index)
            case Lit(value=value):
                return str(value)
            case Member(base=Ref(path=path), name="CV"):
                count_up_down = self.ctuds.get(path)
                if count_up_down is not None:
                    return count_up_down.cv
                return f"{self.addresses[path]}.ACC"
            case Member(base=Ref(path=path), name="QU"):
                return self.ctuds[path].qu
            case Member(base=Ref(path=path), name="QD"):
                return self.ctuds[path].qd
            case Member(base=Ref(path=path), name="Q"):
                if path in self.triggers:
                    return self.triggers[path][1]
                if path in self.pulses:
                    return self.pulses[path][1]
                return f"{self.addresses[path]}/DN"
            case Member(base=Ref(path=path), name="ET"):
                return f"{self.addresses[path]}.ACC"
            case Member(base=Ref(path=path), name="Q1"):
                return self.bistables[path]
            case Member(base=Ref(path=path), name="OUT"):
                return self.pids[path].cv
            case _:
                raise AssertionError(f"no address for {expression!r}")

    def _or_terms(self, expression: Expr) -> list[Expr]:
        """The operands of a chain of ORs, for one BST/NXB/BND branch."""
        if isinstance(expression, Binary) and expression.op is BinaryOp.OR:
            return [
                *self._or_terms(expression.left),
                *self._or_terms(expression.right),
            ]
        return [expression]

    def _and_terms(self, expression: Expr) -> list[Expr]:
        """The operands of a chain of ANDs, for one negated branch."""
        if isinstance(expression, Binary) and expression.op is BinaryOp.AND:
            return [
                *self._and_terms(expression.left),
                *self._and_terms(expression.right),
            ]
        return [expression]

    def condition(self, expression: Expr) -> list[str]:
        match expression:
            case Ref():
                return [xic(self.address(expression))]
            case Member():
                return [xic(self.address(expression))]
            case Lit(value=True):
                return []
            case Lit(value=False):
                return [xic(self.never)]
            case Unary(op=UnaryOp.NOT, operand=operand):
                return self.condition_not(operand)
            case Binary(op=BinaryOp.AND, left=left, right=right):
                return self.condition(left) + self.condition(right)
            case Binary(op=BinaryOp.OR):
                parts: list[str] = ["BST"]
                for index, term in enumerate(self._or_terms(expression)):
                    if index:
                        parts.append("NXB")
                    parts.extend(self.condition(term))
                parts.append("BND")
                return parts
            case Binary(op=op, left=left, right=right) if isinstance(
                left.type, StringType
            ):
                comparison = (
                    f"ASR {self.string_address(left)} "
                    f"{self.string_address(right)}"
                )
                if op is BinaryOp.EQ:
                    return [comparison]
                if op is not BinaryOp.NE:
                    raise AssertionError(f"no string comparison for {op!r}")
                # The 1100 has no negated ASR, so latch the comparison into a
                # helper bit and examine it open. ASR is pure, so evaluating it
                # outside any enclosing guard is harmless.
                result = self.temp("asr")
                self.rungs.append(rung(comparison, ote(result)))
                return [xio(result)]
            case Binary(op=op, left=left, right=right):
                return [f"{COMPARE[op]} {self.value(left)} {self.value(right)}"]
            case Call(func="MEQ", args=args):
                return [
                    "MEQ "
                    + " ".join(self.value(argument) for argument in args)
                ]
            case Call(func="ASR", args=args):
                return [
                    f"ASR {self.string_address(args[0])} "
                    f"{self.string_address(args[1])}"
                ]
            case Index():
                return [xic(self.address(expression))]
            case _:
                raise AssertionError(f"no condition for {expression!r}")

    def condition_not(self, expression: Expr) -> list[str]:
        match expression:
            case Ref():
                return [xio(self.address(expression))]
            case Member():
                return [xio(self.address(expression))]
            case Lit(value=True):
                return [xic(self.never)]
            case Lit(value=False):
                return []
            case Unary(op=UnaryOp.NOT, operand=operand):
                return self.condition(operand)
            case Binary(op=BinaryOp.AND):
                # NOT(left AND right) is a branch of the two negations.
                parts: list[str] = ["BST"]
                for index, term in enumerate(self._and_terms(expression)):
                    if index:
                        parts.append("NXB")
                    parts.extend(self.condition_not(term))
                parts.append("BND")
                return parts
            case Binary(op=BinaryOp.OR, left=left, right=right):
                return self.condition_not(left) + self.condition_not(right)
            case Binary(op=op, left=left, right=right) if isinstance(
                left.type, StringType
            ):
                comparison = (
                    f"ASR {self.string_address(left)} "
                    f"{self.string_address(right)}"
                )
                if op is BinaryOp.NE:
                    return [comparison]
                if op is not BinaryOp.EQ:
                    raise AssertionError(f"no string comparison for {op!r}")
                result = self.temp("asr")
                self.rungs.append(rung(comparison, ote(result)))
                return [xio(result)]
            case Binary(op=op, left=left, right=right):
                mnemonic = COMPARE[NEGATED_COMPARE[op]]
                return [f"{mnemonic} {self.value(left)} {self.value(right)}"]
            case Call(func="ASR", args=args):
                # Like the negated MEQ, ASR has no negated contact; latch it.
                result = self.temp("asr")
                self.rungs.append(
                    rung(
                        f"ASR {self.string_address(args[0])} "
                        f"{self.string_address(args[1])}",
                        ote(result),
                    )
                )
                return [xio(result)]
            case Call(func="MEQ"):
                # The 1100 has MEQ but no negated form, so latch the comparison
                # into a helper bit and examine that bit open. The comparison is
                # pure, so evaluating it outside any enclosing guard is harmless.
                result = self.temp("meq")
                self.rungs.append(rung(*self.condition(expression), ote(result)))
                return [xio(result)]
            case Index():
                return [xio(self.address(expression))]
            case _:
                raise AssertionError(f"no negated condition for {expression!r}")

    def block(self, statements: tuple[Stmt, ...], guard: tuple[str, ...]) -> None:
        for statement in statements:
            effective = (*guard, *(xio(bit) for bit in self._returns))
            match statement:
                case If():
                    self.conditional(statement, effective)
                case For():
                    self.unroll(statement, effective)
                case Return():
                    self.return_(effective)
                case Assign() | FbInvoke() | Instruction():
                    self.statement(statement, effective)
                case _:
                    assert_never(statement)

    def unroll(self, node: For, guard: tuple[str, ...]) -> None:
        """A for loop over literal bounds, one copy of the body per value.

        Each copy starts by moving its value into the declared counter, so the
        tag matches the simulator whether the body reads it, writes it, or exits
        the routine early; later copies carry the masks of any return taken.
        """
        values = _for_values(node.start, node.stop, node.step)
        if values is None:
            raise AssertionError(f"validated but uncompiled for loop: {node!r}")
        destination = self.addresses[node.var.path]
        for value in values:
            effective = (*guard, *(xio(bit) for bit in self._returns))
            self.rungs.append(rung(*effective, mov(str(value), destination)))
            self.block(node.body, guard)

    def return_(self, guard: tuple[str, ...]) -> None:
        if not guard:
            raise _RoutineDoneError
        returned = self.temp("return")
        self.rungs.append(rung(*guard, ote(returned)))
        self._returns.append(returned)

    def conditional(self, node: If, guard: tuple[str, ...]) -> None:
        """An if/elif/else over assignments.

        Every branch's selection is latched into its own bit before any body
        runs, so a body that writes a tag named in a condition cannot change
        which branch is taken later in the same scan. The masks are the earlier
        selection bits, not a second evaluation of their conditions.
        """
        selections: list[str] = []
        for branch in node.branches:
            selected = self.temp("case")
            not_taken = [xio(previous) for previous in selections]
            self.rungs.append(
                rung(*guard, *not_taken, *self.condition(branch.condition), ote(selected))
            )
            selections.append(selected)
        for branch, selected in zip(node.branches, selections, strict=True):
            self.block(branch.body, (xic(selected),))
        if node.orelse:
            not_taken = [xio(previous) for previous in selections]
            self.block(node.orelse, (*guard, *not_taken))

    def assign_bit(self, value: Expr, destination: str, guard: tuple[str, ...]) -> None:
        """A conditional BOOL assignment, which holds when the branch is not taken.

        OTE would clear the bit on a false rung, but the simulator leaves the
        tag unchanged when the statement is not executed. The value goes into a
        helper first, so a value that reads ``destination`` sees its value from
        before either latch rung.
        """
        if isinstance(value, Lit) and value.value is True:
            self.rungs.append(rung(*guard, otl(destination)))
            return
        if isinstance(value, Lit) and value.value is False:
            self.rungs.append(rung(*guard, otu(destination)))
            return
        computed = self.temp("if")
        self.rungs.append(rung(*self.condition(value), ote(computed)))
        self.rungs.append(rung(*guard, xic(computed), otl(destination)))
        self.rungs.append(rung(*guard, xio(computed), otu(destination)))

    def statement(
        self, statement: Assign | FbInvoke | Instruction, guard: tuple[str, ...]
    ) -> None:
        if isinstance(statement, FbInvoke) and guard:
            raise AssertionError(f"a block call inside an if was validated: {statement!r}")
        match statement:
            case Assign(target=target, value=value):
                destination = self.target_address(target)
                if isinstance(target.type, StringType):
                    # ACN with an empty second source is the ladder's string
                    # copy: there is no MOV for an ST element. A self-assignment
                    # is a no-op, and ACN's overlapping-result behaviour is
                    # undocumented.
                    if (
                        isinstance(target, Ref)
                        and isinstance(value, Ref)
                        and value.path == target.path
                    ):
                        return
                    self.rungs.append(
                        rung(
                            *guard,
                            f"ACN {self.string_address(value)} "
                            f"{self.empty_string} {destination}",
                        )
                    )
                elif isinstance(target.type, BoolType):
                    if guard:
                        self.assign_bit(value, destination, guard)
                    else:
                        self.rungs.append(rung(*self.condition(value), ote(destination)))
                elif isinstance(value, Binary) and value.op is BinaryOp.MOD:
                    left_value = self.value(value.left)
                    right_value = self.value(value.right)
                    self.modulo(left_value, right_value, destination, guard)
                elif isinstance(value, Binary) and value.op in MATH:
                    left_value = self.value(value.left)
                    right_value = self.value(value.right)
                    if value.op is BinaryOp.DIV:
                        self.divide(left_value, right_value, destination, guard)
                    else:
                        self.rungs.append(
                            rung(
                                *guard,
                                MATH[value.op](left_value, right_value, destination),
                            )
                        )
                elif isinstance(value, Binary) and value.op in LOGIC:
                    left_value = self.value(value.left)
                    right_value = self.value(value.right)
                    self.rungs.append(
                        rung(
                            *guard,
                            f"{LOGIC[value.op]} {left_value} {right_value} {destination}",
                        )
                    )
                elif (
                    isinstance(value, Unary)
                    and value.op is UnaryOp.NOT
                    and target.type is IEC_INT
                ):
                    self.rungs.append(
                        rung(*guard, f"NOT {self.value(value.operand)} {destination}")
                    )
                elif isinstance(value, Call) and value.func in DIRECT_FUNCTIONS:
                    self.function(value.func, value.args, destination, guard)
                else:
                    self.rungs.append(rung(*guard, mov(self.value(value), destination)))
            case FbInvoke(fb_name="TON", instance=instance, args=args):
                address = self.addresses[instance.path]
                base, preset = self.preset(instance.path)
                passed = dict(args)
                self.rungs.append(rung(*self.condition(passed["IN"]), ton(address, base, preset)))
            case FbInvoke(fb_name="TOF", instance=instance, args=args):
                address = self.addresses[instance.path]
                base, preset = self.preset(instance.path)
                passed = dict(args)
                self.rungs.append(rung(*self.condition(passed["IN"]), tof(address, base, preset)))
            case FbInvoke(fb_name="RTO", instance=instance, args=args):
                address = self.addresses[instance.path]
                base, preset = self.preset(instance.path)
                passed = dict(args)
                self.rungs.append(
                    rung(*self.condition(passed["IN"]), rto(address, base, preset))
                )
                if "R" in passed:
                    self.rungs.append(rung(*self.condition(passed["R"]), res(address)))
            case FbInvoke(fb_name="TP", instance=instance, args=args):
                address = self.addresses[instance.path]
                base, preset = self.preset(instance.path)
                edge, run = self.pulses[instance.path]
                passed = dict(args)
                self.rungs.append(rung(*self.condition(passed["IN"]), ons(edge), otl(run)))
                self.rungs.append(rung(xic(run), ton(address, base, preset)))
                self.rungs.append(rung(xic(f"{address}/DN"), otu(run)))
            case FbInvoke(fb_name="CTU", instance=instance, args=args):
                address = self.addresses[instance.path]
                preset = self._counter_preset(instance.path)
                passed = dict(args)
                self.rungs.append(rung(*self.condition(passed["CU"]), ctu(address, preset)))
                if "R" in passed:
                    self.rungs.append(rung(*self.condition(passed["R"]), res(address)))
            case FbInvoke(fb_name="CTD", instance=instance, args=args):
                address = self.addresses[instance.path]
                preset = self._counter_preset(instance.path)
                passed = dict(args)
                self.rungs.append(
                    rung(
                        *self.condition(passed["CD"]),
                        *self.condition_not(passed["LD"]),
                        ctd(address, preset),
                    )
                )
                self.rungs.append(
                    rung(*self.condition(passed["LD"]), mov(str(preset), f"{address}.ACC"))
                )
            case FbInvoke(fb_name="CTUD", instance=instance, args=args):
                state = self.ctuds[instance.path]
                passed = dict(args)
                pv = self._counter_pv(instance.path, passed)
                reset = self.condition(passed["R"]) if "R" in passed else []
                load = self.condition(passed["LD"]) if "LD" in passed else []
                no_reset = self.condition_not(passed["R"]) if "R" in passed else []
                no_load = self.condition_not(passed["LD"]) if "LD" in passed else []
                self.rungs.append(
                    rung(
                        *self.condition(passed["CU"]),
                        ons(state.up_edge),
                        ote(self.discard),
                    )
                )
                self.rungs.append(
                    rung(
                        *self.condition(passed["CD"]),
                        ons(state.down_edge),
                        ote(self.discard),
                    )
                )
                self.rungs.append(
                    rung(
                        xic(state.up_edge),
                        xio(state.down_edge),
                        *no_reset,
                        *no_load,
                        f"LES {state.cv} 32767",
                        add(state.cv, "1", state.cv),
                    )
                )
                self.rungs.append(
                    rung(
                        xic(state.down_edge),
                        xio(state.up_edge),
                        *no_reset,
                        *no_load,
                        f"GRT {state.cv} -32768",
                        sub(state.cv, "1", state.cv),
                    )
                )
                if "LD" in passed:
                    self.rungs.append(rung(*load, *no_reset, mov(pv, state.cv)))
                if "R" in passed:
                    self.rungs.append(rung(*reset, mov("0", state.cv)))
                self.rungs.append(rung(f"GEQ {state.cv} {pv}", ote(state.qu)))
                self.rungs.append(rung(f"LEQ {state.cv} 0", ote(state.qd)))
            case FbInvoke(
                fb_name=name, instance=instance, args=args
            ) if name in ("R_TRIG", "F_TRIG"):
                storage, output, falling = self.triggers[instance.path]
                passed = dict(args)
                condition = (
                    self.condition_not(passed["CLK"])
                    if falling
                    else self.condition(passed["CLK"])
                )
                self.rungs.append(rung(*condition, ons(storage), ote(output)))
            case FbInvoke(fb_name="PID", instance=instance, args=args):
                loop = self.pids[instance.path]
                passed = dict(args)
                block = loop.block
                pv = self.value(passed["PV"])
                sp = _pid_literal(passed["SP"])
                kc = _pid_literal(passed["KC"])
                ti = _pid_literal(passed["TI"])
                td = _pid_literal(passed["TD"])
                update = _pid_literal(passed["UPDATE"])
                reverse_value = passed["REVERSE"]
                assert isinstance(reverse_value, Lit)
                reverse = reverse_value.value is True
                # The instruction owns its PD block; the help permits ladder
                # writes only to SP and the status flags, so the tuning is a
                # Setup Screen entry and is recorded in the artifact instead.
                self.notes.append(
                    f"{instance.path} ({block}): SP={sp}, KC={kc / 100:.2f}, "
                    f"TI={ti / 100:.2f}, TD={td / 100:.2f}, "
                    f"UPDATE={update / 100:.2f} s, REVERSE={reverse}"
                )
                self.rungs.append(rung(pid(block, pv, loop.cv)))
            case FbInvoke(fb_name="SR", instance=instance, args=args):
                bit = self.bistables[instance.path]
                passed = dict(args)
                self.rungs.append(rung(*self.condition(passed["S1"]), otl(bit)))
                self.rungs.append(
                    rung(
                        *self.condition(passed["R"]),
                        *self.condition_not(passed["S1"]),
                        otu(bit),
                    )
                )
            case FbInvoke(fb_name="RS", instance=instance, args=args):
                bit = self.bistables[instance.path]
                passed = dict(args)
                self.rungs.append(rung(*self.condition(passed["R1"]), otu(bit)))
                self.rungs.append(
                    rung(
                        *self.condition(passed["S"]),
                        *self.condition_not(passed["R1"]),
                        otl(bit),
                    )
                )
            case Instruction(name=name, args=args):
                match name:
                    case "COP" | "CPW":
                        source = self.array_base(args[0])
                        destination = self.array_base(args[1])
                        count = self._literal_index(args[2])
                        self.rungs.append(
                            rung(
                                *guard,
                                f"{name} #{source} #{destination} {count}",
                            )
                        )
                    case "FLL":
                        source = self.value(args[0])
                        destination = self.array_base(args[1])
                        count = self._literal_index(args[2])
                        self.rungs.append(
                            rung(*guard, f"FLL {source} #{destination} {count}")
                        )
                    case "SWP":
                        source = self.array_base(args[0])
                        count = self._literal_index(args[1])
                        self.rungs.append(rung(*guard, f"SWP #{source} {count}"))
                    case "FFL" | "LFL":
                        source = self.value(args[0])
                        stack = args[1]
                        count = self._literal_index(args[2])
                        spec = STD_STACKS[name]
                        path = self.array_path(stack)
                        control = self.book.control_block(
                            f"{path}:{spec.family}"
                        )
                        self.rungs.append(
                            rung(
                                *guard,
                                f"{name} {source} #{self.array_base(stack)} "
                                f"{control} {count} 0",
                            )
                        )
                    case "FFU" | "LFU":
                        stack = args[0]
                        destination_expression = args[1]
                        assert isinstance(destination_expression, Ref)
                        destination_address = self.target_address(
                            destination_expression
                        )
                        count = self._literal_index(args[2])
                        spec = STD_STACKS[name]
                        path = self.array_path(stack)
                        control = self.book.control_block(
                            f"{path}:{spec.family}"
                        )
                        self.rungs.append(
                            rung(
                                *guard,
                                f"{name} #{self.array_base(stack)} "
                                f"{destination_address} {control} {count} 0",
                            )
                        )
                    case "SQO":
                        file = args[0]
                        mask = self.value(args[1])
                        destination_expression = args[2]
                        assert isinstance(destination_expression, Ref)
                        destination = self.target_address(
                            destination_expression
                        )
                        count = self._literal_index(args[3])
                        control = self.book.control_block(
                            f"{self.array_path(file)}:{name}:"
                            f"{statement.span.file}:{statement.span.line}:"
                            f"{statement.span.col}"
                        )
                        self.rungs.append(
                            rung(
                                *guard,
                                f"SQO #{self.array_base(file)} {mask} "
                                f"{destination} {control} {count} 0",
                            )
                        )
                    case "SQC":
                        file = args[0]
                        mask = self.value(args[1])
                        source = self.value(args[2])
                        found_expression = args[3]
                        assert (
                            isinstance(found_expression, Ref)
                            and found_expression.type is IEC_BOOL
                        )
                        found = self.addresses[found_expression.path]
                        count = self._literal_index(args[4])
                        control = self.book.control_block(
                            f"{self.array_path(file)}:{name}:"
                            f"{statement.span.file}:{statement.span.line}:"
                            f"{statement.span.col}"
                        )
                        self.rungs.append(
                            rung(
                                *guard,
                                f"SQC #{self.array_base(file)} {mask} "
                                f"{source} {control} {count} 0",
                            )
                        )
                        self.rungs.append(rung(xic(f"{control}/8"), ote(found)))
                    case "SQL":
                        file = args[0]
                        source = self.value(args[1])
                        count = self._literal_index(args[2])
                        control = self.book.control_block(
                            f"{self.array_path(file)}:{name}:"
                            f"{statement.span.file}:{statement.span.line}:"
                            f"{statement.span.col}"
                        )
                        self.rungs.append(
                            rung(
                                *guard,
                                f"SQL #{self.array_base(file)} {source} "
                                f"{control} {count} 0",
                            )
                        )
                    case "BSL" | "BSR":
                        bits = args[0]
                        bit_input = args[1]
                        count = self._literal_index(args[2])
                        shift_control = self.book.control_block(
                            f"{self.array_path(bits)}:{name}:"
                            f"{statement.span.file}:{statement.span.line}:"
                            f"{statement.span.col}"
                        )
                        self.rungs.append(
                            rung(
                                *guard,
                                f"{name} #{self.bit_array_base(bits)} "
                                f"{shift_control} {self.address(bit_input)} "
                                f"{count}",
                            )
                        )
                    case "SUS":
                        suspend_id = self._literal_index(args[0])
                        self.rungs.append(
                            rung(*guard, f"SUS {suspend_id}")
                        )
                    case "TND" | "REF":
                        self.rungs.append(rung(*guard, name))
                    case "JMP":
                        label = self._literal_index(args[0])
                        self.rungs.append(rung(*guard, f"JMP {label}"))
                    case "LBL":
                        label = self._literal_index(args[0])
                        self.rungs.append(
                            rung(f"LBL {label}", ote(self.label_bit))
                        )
                    case "IIM" | "IOM":
                        mask = self.value(args[0])
                        slot = "I:0.0" if name == "IIM" else "O:0.0"
                        self.rungs.append(
                            rung(*guard, f"{name} {slot} {mask}")
                        )
                    case "UID" | "UIE" | "UIF":
                        interrupt_mask = self._literal_index(args[0])
                        self.rungs.append(
                            rung(*guard, f"{name} {interrupt_mask}")
                        )
                    case "SVC":
                        channels = self._literal_index(args[0])
                        self.rungs.append(rung(*guard, f"SVC {channels}"))
                    case "STS":
                        self.rungs.append(
                            rung(*guard, f"STS {self.value(args[0])}")
                        )
                    case "MCR":
                        if args:
                            self.rungs.append(
                                rung(*self.condition(args[0]), "MCR")
                            )
                        else:
                            self.rungs.append(rung("MCR"))
                    case "JSR":
                        subroutine_name = statement.target
                        assert subroutine_name is not None
                        self.rungs.append(
                            rung(
                                *guard,
                                f"JSR {self.subroutine_numbers[subroutine_name]}",
                            )
                        )
                    case "ACI":
                        self.rungs.append(
                            rung(
                                *guard,
                                f"ACI {self.string_address(args[0])} "
                                f"{self.destination(args[1])}",
                            )
                        )
                    case "AIC":
                        self.rungs.append(
                            rung(
                                *guard,
                                f"AIC {self.value(args[0])} "
                                f"{self.destination(args[1])}",
                            )
                        )
                    case "ACN":
                        self.rungs.append(
                            rung(
                                *guard,
                                f"ACN {self.string_address(args[0])} "
                                f"{self.string_address(args[1])} "
                                f"{self.destination(args[2])}",
                            )
                        )
                    case "AEX":
                        self.rungs.append(
                            rung(
                                *guard,
                                f"AEX {self.string_address(args[0])} "
                                f"{self._literal_index(args[1])} "
                                f"{self._literal_index(args[2])} "
                                f"{self.destination(args[3])}",
                            )
                        )
                    case "ASC":
                        self.rungs.append(
                            rung(
                                *guard,
                                f"ASC {self.string_address(args[0])} "
                                f"{self._literal_index(args[1])} "
                                f"{self.string_address(args[2])} "
                                f"{self.destination(args[3])}",
                            )
                        )
                    case _:
                        raise AssertionError(
                            f"validated but uncompiled instruction: {name!r}"
                        )
            case _:
                raise AssertionError(f"validated but uncompiled: {statement!r}")

    def divide(
        self,
        left: str,
        right: str,
        destination: str,
        guard: tuple[str, ...] = (),
    ) -> None:
        """IEC truncating division on an instruction that rounds.

        SLC integer DIV rounds the quotient to nearest in the destination and
        leaves the unrounded quotient in the math register's high word (S:14).
        A following rung copies S:14 over the destination, restoring the DSL's
        truncation toward zero; no math instruction runs between the two, so
        the register is intact. The two instructions cannot share a rung —
        Starter Lite rejects a second output instruction there. ``%`` uses this
        same quotient.
        """
        self.rungs.append(rung(*guard, div(left, right, destination)))
        self.rungs.append(rung(*guard, mov("S:14", destination)))

    def modulo(
        self,
        left: str,
        right: str,
        destination: str,
        guard: tuple[str, ...] = (),
    ) -> None:
        """IEC MOD as ``a - (a / b) * b``, using the truncated quotient."""
        quotient = self.temp_int()
        product = self.temp_int()
        self.divide(left, right, quotient)
        self.rungs.append(rung(mul(quotient, right, product)))
        self.rungs.append(rung(*guard, sub(left, product, destination)))

    def function(
        self,
        func: str,
        args: tuple[Expr, ...],
        destination: str,
        guard: tuple[str, ...] = (),
    ) -> None:
        """Compile a standard function into ``destination``.

        MIN and MAX are one comparison per outcome; SEL latches its selector
        first so a selector that reads the destination still sees the value
        from before either move. LIMIT composes the simulator's
        ``max(low, min(value, high))`` through one temporary, which also gives
        the simulator's answer when ``low > high``. ABS is the SLC instruction.
        """
        match func:
            case "ABS":
                self.rungs.append(rung(*guard, absolute(self.value(args[0]), destination)))
            case "MIN":
                left = self.value(args[0])
                right = self.value(args[1])
                self.rungs.append(
                    rung(*guard, f"LES {left} {right}", mov(left, destination))
                )
                self.rungs.append(
                    rung(*guard, f"GEQ {left} {right}", mov(right, destination))
                )
            case "MAX":
                left = self.value(args[0])
                right = self.value(args[1])
                self.rungs.append(
                    rung(*guard, f"GRT {left} {right}", mov(left, destination))
                )
                self.rungs.append(
                    rung(*guard, f"LEQ {left} {right}", mov(right, destination))
                )
            case "LIMIT":
                low = self.value(args[0])
                value = self.value(args[1])
                high = self.value(args[2])
                smallest = self.temp_int()
                self.rungs.append(rung(f"LES {value} {high}", mov(value, smallest)))
                self.rungs.append(rung(f"GEQ {value} {high}", mov(high, smallest)))
                self.rungs.append(
                    rung(*guard, f"LEQ {smallest} {low}", mov(low, destination))
                )
                self.rungs.append(
                    rung(*guard, f"GRT {smallest} {low}", mov(smallest, destination))
                )
            case "SEL":
                when_false = self.value(args[1])
                when_true = self.value(args[2])
                selector = self.temp("sel")
                self.rungs.append(rung(*self.condition(args[0]), ote(selector)))
                self.rungs.append(rung(*guard, xic(selector), mov(when_true, destination)))
                self.rungs.append(rung(*guard, xio(selector), mov(when_false, destination)))
            case "SCL":
                source = self.value(args[0])
                rate = self.value(args[1])
                offset = self.value(args[2])
                self.rungs.append(
                    rung(*guard, f"SCL {source} {rate} {offset} {destination}")
                )
            case "SCP":
                operands = " ".join(self.value(argument) for argument in args)
                self.rungs.append(rung(*guard, f"SCP {operands} {destination}"))
            case "MVM":
                source = self.value(args[0])
                mask = self.value(args[1])
                previous = self.value(args[2])
                # The instruction keeps the destination's unmasked bits, so the
                # destination must first hold the third argument's value. When
                # the assignment target is that value's own tag, it already does.
                if previous != destination:
                    self.rungs.append(rung(*guard, mov(previous, destination)))
                self.rungs.append(
                    rung(*guard, f"MVM {source} {mask} {destination}")
                )
            case "SWP":
                source = self.value(args[0])
                self.rungs.append(rung(*guard, mov(source, destination)))
                self.rungs.append(rung(*guard, f"SWP {destination} 1"))
            case "DCD" | "ENC" | "TOD" | "FRD" | "GCD":
                source = self.value(args[0])
                self.rungs.append(rung(*guard, f"{func} {source} {destination}"))
            case _:
                raise AssertionError(f"validated but uncompiled function: {func}")

    def preset(self, path: str) -> tuple[str, int]:
        tag = self.project.tag_index()[path]
        match tag.initial:
            case TimerPreset(ns=ns):
                return TIME_BASE_TEXT, quantize(ns, TIME_BASE_NS)
            case _:
                raise AssertionError(f"{path} has no timer preset")

    def _counter_preset(self, path: str) -> int:
        tag = self.project.tag_index()[path]
        match tag.initial:
            case CounterPreset(value=value):
                return value
            case _:
                raise AssertionError(f"{path} has no counter preset")

    def _counter_pv(self, path: str, passed: dict[str, Expr]) -> str:
        """The counter's effective preset: a call argument wins over the declaration."""
        if "PV" in passed:
            return self.value(passed["PV"])
        return str(self._counter_preset(path))

    def compile(self) -> Ladder:
        subroutine_routines = [
            routine
            for pou in self.project.pous
            for routine in pou.routines
            if routine.subroutine
        ]
        for index, routine in enumerate(subroutine_routines):
            self.subroutine_numbers[routine.name] = 3 + index

        for pou in self.project.pous:
            for routine in pou.routines:
                if routine.subroutine:
                    continue
                self._returns.clear()
                with contextlib.suppress(_RoutineDoneError):
                    self.block(routine.body, ())

        for routine in subroutine_routines:
            self._returns.clear()
            main_rungs = self.rungs
            # RSLogix 500 treats SBR as an input instruction, so a rung holding
            # only SBR fails Verify with "Output missing on rung!". A spare-bit
            # OTE is the conventional unconditional output on that first rung.
            sbr_bit = self.book.bit(f"__SBR_{routine.name}")
            self.rungs = [rung("SBR", ote(sbr_bit))]
            with contextlib.suppress(_RoutineDoneError):
                self.block(routine.body, ())
            self.rungs.append(rung("RET"))
            self.subroutines.append(
                SubroutineFile(
                    self.subroutine_numbers[routine.name],
                    routine.name,
                    tuple(self.rungs),
                )
            )
            self.rungs = main_rungs

        rungs = (*self.seeds, *self.rungs)
        return Ladder(
            rungs,
            tuple(self.symbols),
            self.book.data_files(),
            tuple(self.notes),
            subroutines=tuple(self.subroutines),
        )


def compile_project(project: Project) -> Ladder:
    """Compile a project that `validate_project` accepted."""
    return _Compiler(project).compile()
