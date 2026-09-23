"""Immutable IR nodes: source positions, expressions and statements.

Immutability is load-bearing. Round-trip verification compares IR with ``==``,
the simulator cannot corrupt the model it interprets, and generators cannot
mutate shared state behind each other's backs.
"""

from __future__ import annotations

from collections.abc import Iterable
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


type Expr = Ref | Lit | TimeLit | Unary | Binary | Member | Call


# ── Statements ──


@dataclass(frozen=True, slots=True)
class Assign:
    target: Ref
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


type Stmt = Assign | FbInvoke | If | For | Return


def referenced_paths(statements: Iterable[Stmt]) -> frozenset[str]:
    """Every tag path mentioned by these statements, at any nesting depth.

    Every generator needs this and none of them owns it: the ST generator
    declares the controller tags a POU uses, and the L5X generator builds the
    controller tag database from the same answer. It lives with the nodes
    because that is what it walks.

    The walk names each node type rather than walking dataclass fields
    generically, so that a node gaining a field cannot silently change what
    every generator sees.
    """
    found: set[str] = set()

    def visit(node: object) -> None:
        match node:
            case Ref(path=path):
                found.add(path)
            case Member(base=base):
                visit(base)
            case Unary(operand=operand):
                visit(operand)
            case Binary(left=left, right=right):
                visit(left)
                visit(right)
            case Call(args=args):
                for arg in args:
                    visit(arg)
            case Assign(target=target, value=value):
                visit(target)
                visit(value)
            case FbInvoke(instance=instance, args=args):
                visit(instance)
                for _, arg in args:
                    visit(arg)
            case Branch(condition=condition, body=body):
                visit(condition)
                for statement in body:
                    visit(statement)
            case If(branches=branches, orelse=orelse):
                for branch in branches:
                    visit(branch)
                for statement in orelse:
                    visit(statement)
            case For(var=var, start=start, stop=stop, step=step, body=body):
                visit(var)
                visit(start)
                visit(stop)
                visit(step)
                for statement in body:
                    visit(statement)
            case Return() | Lit() | TimeLit():
                pass
            case _:
                raise AssertionError(f"unhandled node {node!r}")

    for statement in statements:
        visit(statement)
    return frozenset(found)
