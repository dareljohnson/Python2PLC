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
from ...ir.nodes import (
    Assign,
    Binary,
    BinaryOp,
    Call,
    Expr,
    FbInvoke,
    For,
    If,
    Lit,
    Member,
    Ref,
    Return,
    SourceSpan,
    Stmt,
    TimeLit,
    Unary,
    UnaryOp,
)
from ...ir.program import CounterPreset, IoKind, Project, Tag, TagKind, TimerPreset
from ...ir.types import IEC_INT, BoolType, FbInstanceType, NumType, TimeType
from ..base import quantize
from .ladder import (
    AddressBook,
    DataFile,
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
    {"ABS", "MIN", "MAX", "LIMIT", "SEL", "SQRT", "TO_INT"}
)
DIRECT_FUNCTIONS = frozenset({"ABS", "MIN", "MAX", "LIMIT", "SEL"})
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
        return (
            f"{header}\n"
            f"ASCII Edit Mode (paste one line per rung):\n{manual}\n\n"
            f"Automation helper, InsertRungAsAscii (keep SOR/EOR):\n{wrapped}\n\n"
            f"{plan}"
            f"{notes}"
            f"{chr(10).join(rows)}\n"
        )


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
    return DiagnosticSet(tuple(problems))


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
    """The pack spells the INT functions, plus TO_INT(SQRT(x)) and TO_INT(ET).

    An unsupported function is `negotiate`'s error, with the pack's own reason,
    so it is not reported twice here.
    """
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
            "this pack spells ABS, MIN, MAX, LIMIT and SEL for INT values only",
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
        self.triggers: dict[str, tuple[str, str, bool]] = {}
        self.bistables: dict[str, str] = {}
        self.pulses: dict[str, tuple[str, str]] = {}
        self.ctuds: dict[str, _CountUpDown] = {}
        self.pids: dict[str, _Pid] = {}
        self._returns: list[str] = []
        self.seeds: list[str] = []
        self._discard: str | None = None
        self.notes: list[str] = []
        self.symbols: list[Symbol] = []
        self.rungs: list[str] = []
        self._temps = 0
        self._never: str | None = None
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
        if isinstance(tag.type, BoolType):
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
                self.rungs.append(rung(MATH[op](left_value, right_value, temp)))
                return temp
            case Binary(op=BinaryOp.MOD, left=left, right=right):
                left_value = self.value(left)
                right_value = self.value(right)
                temp = self.temp_int()
                self.modulo(left_value, right_value, temp)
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

    def address(self, expression: Expr) -> str:
        match expression:
            case Ref(path=path):
                return self.addresses[path]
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
            case Binary(op=op, left=left, right=right):
                return [f"{COMPARE[op]} {self.value(left)} {self.value(right)}"]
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
            case Binary(op=op, left=left, right=right):
                mnemonic = COMPARE[NEGATED_COMPARE[op]]
                return [f"{mnemonic} {self.value(left)} {self.value(right)}"]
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
                case Assign() | FbInvoke():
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

    def statement(self, statement: Assign | FbInvoke, guard: tuple[str, ...]) -> None:
        if isinstance(statement, FbInvoke) and guard:
            raise AssertionError(f"a block call inside an if was validated: {statement!r}")
        match statement:
            case Assign(target=target, value=value):
                destination = self.addresses[target.path]
                if isinstance(target.type, BoolType):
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
                    self.rungs.append(
                        rung(*guard, MATH[value.op](left_value, right_value, destination))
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
            case _:
                raise AssertionError(f"validated but uncompiled: {statement!r}")

    def modulo(
        self,
        left: str,
        right: str,
        destination: str,
        guard: tuple[str, ...] = (),
    ) -> None:
        """IEC MOD as ``a - (a / b) * b``; DIV truncating toward zero keeps the sign."""
        quotient = self.temp_int()
        product = self.temp_int()
        self.rungs.append(rung(div(left, right, quotient)))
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
        for pou in self.project.pous:
            for routine in pou.routines:
                self._returns.clear()
                with contextlib.suppress(_RoutineDoneError):
                    self.block(routine.body, ())
        rungs = (*self.seeds, *self.rungs)
        return Ladder(
            rungs,
            tuple(self.symbols),
            self.book.data_files(),
            tuple(self.notes),
        )


def compile_project(project: Project) -> Ladder:
    """Compile a project that `validate_project` accepted."""
    return _Compiler(project).compile()
