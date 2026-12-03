"""Immutable IR nodes: source positions, expressions and statements.

Immutability is load-bearing. Round-trip verification compares IR with ``==``,
the simulator cannot corrupt the model it interprets, and generators cannot
mutate shared state behind each other's backs.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum

from .types import IecType


@dataclass(frozen=True, slots=True)
class SourceSpan:
    """A half-open position range in a source file."""

    file: str
    line: int
    col: int
    end_line: int
    end_col: int

    def __str__(self) -> str:
        return f"{self.file}:{self.line}:{self.col}"


class UnaryOp(StrEnum):
    NOT = "NOT"
    NEG = "NEG"


class BinaryOp(StrEnum):
    AND = "AND"
    OR = "OR"
    XOR = "XOR"
    ADD = "ADD"
    SUB = "SUB"
    MUL = "MUL"
    DIV = "DIV"
    MOD = "MOD"
    EQ = "EQ"
    NE = "NE"
    LT = "LT"
    LE = "LE"
    GT = "GT"
    GE = "GE"


# ── Expressions ──


@dataclass(frozen=True, slots=True)
class Ref:
    """A reference to a declared tag, addressed by its fully-qualified path."""

    path: str
    type: IecType
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class Index:
    """One element of an array tag, e.g. ``self.words[0]``.

    The base is always a tag, never an arbitrary expression: a PLC addresses an
    array element from its own storage, and the index is a scalar expression.
    """

    base: Ref
    index: Expr
    type: IecType
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class Lit:
    value: bool | int | float | str
    type: IecType
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class TimeLit:
    """An IEC TIME value, stored as nanoseconds."""

    ns: int
    type: IecType
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class Unary:
    op: UnaryOp
    operand: Expr
    type: IecType
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class Binary:
    op: BinaryOp
    left: Expr
    right: Expr
    type: IecType
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class Member:
    """Access to a member of a function-block instance, e.g. ``jam.Q``."""

    base: Expr
    name: str
    type: IecType
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class Call:
    """A call to a standard function, e.g. ``TO_INT(x)`` or ``ABS(x)``."""

    func: str
    args: tuple[Expr, ...]
    type: IecType
    span: SourceSpan


type Expr = Ref | Index | Lit | TimeLit | Unary | Binary | Member | Call


# ── Statements ──


@dataclass(frozen=True, slots=True)
class Assign:
    target: Ref | Index
    value: Expr
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class FbInvoke:
    """Invocation of a function-block instance with named parameters."""

    instance: Ref
    fb_name: str
    args: tuple[tuple[str, Expr], ...]
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class Instruction:
    """A vendor instruction used as a statement, e.g. ``COP(...)``.

    Its arguments follow the instruction's own order. An argument may be a
    ``Ref`` whose type is an ``ArrayType``: a file instruction takes a whole
    array, which is not a scalar value anywhere else in the language.
    """

    name: str
    args: tuple[Expr, ...]
    span: SourceSpan
    # A routine name for JSR, kept out of `args` so it is not mistaken for a
    # STRING literal the target would have to spell.
    target: str | None = None


@dataclass(frozen=True, slots=True)
class Branch:
    condition: Expr
    body: tuple[Stmt, ...]


@dataclass(frozen=True, slots=True)
class If:
    branches: tuple[Branch, ...]
    orelse: tuple[Stmt, ...]
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class For:
    """A bounded loop.

    ``var`` must reference a declared integer tag: IEC requires loop counters to
    be declared variables, unlike Python's implicit loop-local binding.
    """

    var: Ref
    start: Expr
    stop: Expr
    step: Expr
    body: tuple[Stmt, ...]
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class Return:
    span: SourceSpan


type Stmt = Assign | FbInvoke | Instruction | If | For | Return


def walk(statements: Sequence[Stmt]) -> tuple[Stmt | Expr, ...]:
    """Every statement and expression in a body, in a fixed depth-first order.

    Every operand of every node is reached, an assignment's target and an
    invocation's instance included. Those two are the ones a shallow walk drops,
    and dropping them is silent: `referenced_paths` would return a set that is
    short by exactly the tag an assignment writes to and the instance a block is
    invoked on, and every caller would believe it.

    One traversal, so that the several questions asked of a routine body — which
    tags does it reference, what types does it touch, does it contain this
    construct — cannot answer differently from one another. The order is
    deterministic because a diagnostic's position in a report must not depend on
    dict iteration order.

    A node this walk does not know raises: a silently skipped node would make
    every question asked of the walk quietly wrong, which is worse than loud.
    """
    found: list[Stmt | Expr] = []

    def visit_expr(expr: Expr) -> None:
        found.append(expr)
        match expr:
            case Index(base=base, index=index):
                visit_expr(base)
                visit_expr(index)
            case Unary(operand=operand):
                visit_expr(operand)
            case Binary(left=left, right=right):
                visit_expr(left)
                visit_expr(right)
            case Member(base=base):
                visit_expr(base)
            case Call(args=args):
                for argument in args:
                    visit_expr(argument)
            case Ref() | Lit() | TimeLit():
                pass
            case _:
                raise AssertionError(f"unhandled expression {expr!r}")

    def visit_stmt(statement: Stmt) -> None:
        found.append(statement)
        match statement:
            case Assign(target=target, value=value):
                visit_expr(target)
                visit_expr(value)
            case FbInvoke(instance=instance, args=args):
                visit_expr(instance)
                for _, value in args:
                    visit_expr(value)
            case Instruction(args=args):
                for value in args:
                    visit_expr(value)
            case If(branches=branches, orelse=orelse):
                for branch in branches:
                    visit_expr(branch.condition)
                    for nested in branch.body:
                        visit_stmt(nested)
                for nested in orelse:
                    visit_stmt(nested)
            case For(var=var, start=start, stop=stop, step=step, body=body):
                visit_expr(var)
                visit_expr(start)
                visit_expr(stop)
                visit_expr(step)
                for nested in body:
                    visit_stmt(nested)
            case Return():
                pass
            case _:
                raise AssertionError(f"unhandled statement {statement!r}")

    for statement in statements:
        visit_stmt(statement)
    return tuple(found)


def referenced_paths(statements: Iterable[Stmt]) -> frozenset[str]:
    """Every ``Ref`` path a body mentions, and nothing else.

    Built on ``walk`` so the project has one traversal rather than two. The net
    for this refactor is ``tests/ir/test_nodes.py``'s five cases over this
    function: three of them name an assignment's target in their expected set
    (``…finds_every_tag_a_statement_mentions``, ``…descends_into_nested_bodies``,
    ``…finds_a_tag_passed_to_a_standard_function``), so a walk that stopped
    reaching ``Assign.target`` fails them by name. The corpus's ``.st`` goldens
    are **not** the net: measured, they pass with either traversal, because in
    the corpus every tag an assignment writes to is also reached from a position
    the walk does visit, so dropping the two fields changes no ``VAR_EXTERNAL``
    block.

    The signature is the one this function already had, and an iterable is not a
    sequence, so it is materialised for ``walk`` — its only caller
    (`st.py:219`) passes a tuple, so nothing pays for that today.
    """
    return frozenset(node.path for node in walk(tuple(statements)) if isinstance(node, Ref))
