"""The Structured Text generator.

ST is the IR's canonical imperative view, so this generator derives nothing: it
walks the statements the simulator executes and writes each one out. The work is
entirely in the spelling — IEC's operators, its literal forms, its declaration
blocks — and in the two places where the IR's Python-shaped semantics have to be
translated into IEC's: the inclusive `FOR` bound, and the conversion call whose
spelling needs both of its types.
"""

from __future__ import annotations

from typing import ClassVar

from ..diagnostics import CompileResult, Ok
from ..dsl.stdlib import STD_FUNCTION_RESULTS
from ..ir.nodes import (
    Assign,
    Binary,
    BinaryOp,
    Branch,
    Call,
    Expr,
    FbInvoke,
    For,
    If,
    Lit,
    Member,
    Ref,
    Return,
    Stmt,
    TimeLit,
    Unary,
    UnaryOp,
    referenced_paths,
)
from ..ir.program import (
    CounterPreset,
    Language,
    Pou,
    PouKind,
    Project,
    Routine,
    Tag,
    TagKind,
    TimerPreset,
)
from ..ir.types import NumType
from .base import Artifact

BINARY_OPERATORS: dict[BinaryOp, str] = {
    BinaryOp.AND: "AND",
    BinaryOp.OR: "OR",
    BinaryOp.XOR: "XOR",
    BinaryOp.ADD: "+",
    BinaryOp.SUB: "-",
    BinaryOp.MUL: "*",
    BinaryOp.DIV: "/",
    BinaryOp.MOD: "MOD",
    BinaryOp.EQ: "=",
    BinaryOp.NE: "<>",
    BinaryOp.LT: "<",
    BinaryOp.LE: "<=",
    BinaryOp.GT: ">",
    BinaryOp.GE: ">=",
}

POU_KEYWORDS: dict[PouKind, str] = {
    PouKind.PROGRAM: "PROGRAM",
    PouKind.FUNCTION_BLOCK: "FUNCTION_BLOCK",
    PouKind.FUNCTION: "FUNCTION",
}

# The VAR block each kind of tag belongs in. IEC's plain VAR covers inputs,
# outputs and internals alike, so only retained and constant tags move.
DECLARATION_GROUPS: tuple[tuple[str, tuple[TagKind, ...]], ...] = (
    ("VAR", (TagKind.INPUT, TagKind.OUTPUT, TagKind.INTERNAL)),
    ("VAR RETAIN", (TagKind.RETAIN,)),
    ("VAR CONSTANT", (TagKind.CONST,)),
)

UNITS: tuple[tuple[str, int], ...] = (
    ("d", 86_400_000_000_000),
    ("h", 3_600_000_000_000),
    ("m", 60_000_000_000),
    ("s", 1_000_000_000),
    ("ms", 1_000_000),
    ("us", 1_000),
    ("ns", 1),
)


def format_time(ns: int) -> str:
    """An IEC TIME literal, in the largest units that divide evenly.

    ``T#5s`` and ``T#1s500ms`` rather than ``T#1.5s``: the decimal form is legal
    IEC but not universally parsed, and the compound form always is.
    """
    if ns == 0:
        return "T#0s"
    sign = "-" if ns < 0 else ""
    remaining = abs(ns)
    parts: list[str] = []
    for suffix, size in UNITS:
        if remaining >= size:
            count, remaining = divmod(remaining, size)
            parts.append(f"{count}{suffix}")
    return f"{sign}T#{''.join(parts)}"


def comment(text: str) -> str:
    """An IEC comment.

    IEC comments do not nest, so an embedded ``(*`` or ``*)`` would end the
    comment early and leave a broken file behind it. A space goes into each, so
    the text survives intact and the comment cannot be escaped out of.
    """
    safe = text.replace("(*", "( *").replace("*)", "* )")
    return f"(* {safe} *)"


def string_literal(value: str) -> str:
    """An IEC STRING literal.

    IEC escapes with ``$`` rather than a backslash, so a backslash in the source
    stays a backslash and a quote becomes ``$'``.
    """
    return "'" + value.replace("$", "$$").replace("'", "$'") + "'"


def literal(value: bool | int | float | str) -> str:
    """A literal in IEC spelling.

    ``repr`` for floats, so 1.0 stays ``1.0``: an IEC parser reads a bare ``1``
    as an integer literal and would narrow or reject it.
    """
    match value:
        case bool():
            return "TRUE" if value else "FALSE"
        case str():
            return string_literal(value)
        case float():
            return repr(value)
        case int():
            return str(value)
    raise AssertionError(f"unhandled literal {value!r}")


def groups(tags: tuple[Tag, ...]) -> tuple[tuple[str, tuple[Tag, ...]], ...]:
    """Split a POU's tags into the VAR block each one belongs in.

    An empty group is dropped rather than emitted, because an empty VAR block is
    noise in a file a person has to read.
    """
    found: list[tuple[str, tuple[Tag, ...]]] = []
    for keyword, kinds in DECLARATION_GROUPS:
        members = tuple(tag for tag in tags if tag.kind in kinds)
        if members:
            found.append((keyword, members))
    return tuple(found)


class StGenerator:
    """Emits one POU as IEC 61131-3 Structured Text.

    Stateless: `emit` builds an `_Emitter` for the POU it was handed, so one
    instance emits every POU in a project in any order. This generator cannot
    fail — ST expresses everything the IR can hold — but it returns a
    `CompileResult` like every other generator, so the registry, the CLI and the
    GUI do not have to treat it as a special case.
    """

    language: ClassVar[Language] = Language.ST

    def emit(self, project: Project, pou: Pou) -> CompileResult[Artifact]:
        return Ok(_Emitter(project, pou).artifact())


class _Emitter:
    """Renders one POU.

    Holds the project and the POU because every nested renderer needs both: the
    project to find controller-scoped tags, and the POU to know which name
    prefix to strip.
    """

    def __init__(self, project: Project, pou: Pou) -> None:
        self.project = project
        self.pou = pou

    def artifact(self) -> Artifact:
        """The whole file: header, declarations, routines, terminator."""
        blocks: list[list[str]] = [self._header()]
        externals = self._externals()
        if externals:
            blocks.append(self._block("VAR_EXTERNAL", externals))
        for keyword, tags in groups(self.pou.tags):
            blocks.append(self._block(keyword, tags))
        blocks.extend(self._routine(routine) for routine in self.pou.routines)
        blocks.append([f"END_{POU_KEYWORDS[self.pou.kind]}"])
        text = "\n\n".join("\n".join(block) for block in blocks) + "\n"
        return Artifact(f"{self.pou.name}.st", Language.ST, text)

    def _header(self) -> list[str]:
        lines = [comment(self.pou.doc)] if self.pou.doc else []
        lines.append(f"{POU_KEYWORDS[self.pou.kind]} {self.pou.name}")
        return lines

    def _externals(self) -> tuple[Tag, ...]:
        """The controller tags this POU reads or writes, in declaration order.

        Logix keeps controller-scoped tags in the controller rather than in the
        program, and VAR_EXTERNAL is IEC's spelling of that same arrangement.
        Declaring them also lets each artifact stand on its own: every name a body
        mentions is declared somewhere in the same file.
        """
        used: set[str] = set()
        for routine in self.pou.routines:
            used |= referenced_paths(routine.body)
        return tuple(tag for tag in self.project.tags if tag.name in used)

    def _block(self, keyword: str, tags: tuple[Tag, ...]) -> list[str]:
        lines = [keyword]
        lines.extend(self._declare(tag) for tag in tags)
        lines.append("END_VAR")
        return lines

    def _declare(self, tag: Tag) -> str:
        """One declaration, plus the notes a declaration cannot hold.

        A preset is not a declaration initialiser: it is a value written into the
        instance's parameter on the first call, and every IEC vendor spells that
        in configuration rather than in ST. It is carried as a comment so the
        number is not lost between here and the L5X tag database.
        """
        line = f"    {tag.name} : {tag.type.name}"
        presets: list[str] = []
        match tag.initial:
            case TimerPreset(ns=ns):
                presets.append(f"PT := {format_time(ns)}")
            case CounterPreset(value=value):
                presets.append(f"PV := {value}")
            case bool() | int() | float() | str() as value:
                line += f" := {literal(value)}"
            case None:
                pass
        notes: list[str] = [tag.doc] if tag.doc else []
        notes.extend(presets)
        if tag.io is not None:
            notes.append(f"{tag.io.kind.value} channel {tag.io.channel}")
        line += ";"
        return f"{line} {comment(' | '.join(notes))}" if notes else line

    def _routine(self, routine: Routine) -> list[str]:
        """One routine's body, headed by what a reader cannot recover from it.

        The authoring language is part of that. A ladder routine translated to ST
        is still a ladder routine to the person who maintains it, and the rungs
        it came from are gone from this file.
        """
        lines = [comment(f"{routine.name} [{routine.language.value}]")]
        if routine.doc:
            lines.append(comment(routine.doc))
        for statement in routine.body:
            lines.extend(self._statement(statement))
        return lines

    # ── Statements ──

    def _statement(self, statement: Stmt, depth: int = 0) -> list[str]:
        pad = "    " * depth
        match statement:
            case Assign(target=target, value=value):
                return [
                    f"{pad}{self._local(target.path)} := {self._assigned(target, value)};"
                ]
            case FbInvoke(instance=instance, args=args):
                passed = ", ".join(
                    f"{name} := {self._expression(value)}" for name, value in args
                )
                return [f"{pad}{self._local(instance.path)}({passed});"]
            case If(branches=branches, orelse=orelse):
                return self._if(branches, orelse, depth)
            case For(var=var, start=start, stop=stop, step=step, body=body):
                return self._for(var.path, start, stop, step, body, depth)
            case Return():
                return [f"{pad}RETURN;"]
        raise AssertionError(f"unhandled statement {statement!r}")

    def _if(
        self,
        branches: tuple[Branch, ...],
        orelse: tuple[Stmt, ...],
        depth: int,
    ) -> list[str]:
        pad = "    " * depth
        lines: list[str] = []
        for index, branch in enumerate(branches):
            keyword = "IF" if index == 0 else "ELSIF"
            lines.append(f"{pad}{keyword} {self._expression(branch.condition)} THEN")
            for statement in branch.body:
                lines.extend(self._statement(statement, depth + 1))
        if orelse:
            lines.append(f"{pad}ELSE")
            for statement in orelse:
                lines.extend(self._statement(statement, depth + 1))
        lines.append(f"{pad}END_IF;")
        return lines

    def _for(
        self,
        path: str,
        start: Expr,
        stop: Expr,
        step: Expr,
        body: tuple[Stmt, ...],
        depth: int,
    ) -> list[str]:
        """A counted loop, with the bound adjusted for IEC's inclusive ``TO``.

        IEC runs ``FOR i := a TO b BY s`` while ``i <= b``, and the IR holds
        Python's exclusive bound, so the emitted limit is ``b - 1``. That is only
        always right because the frontend requires a positive literal step at
        ``E-TYP-094``: a step this generator cannot see would decide the sign, and
        with it which way the bound has to move.
        """
        pad = "    " * depth
        lines = [
            f"{pad}FOR {self._local(path)} := {self._expression(start)} "
            f"TO {self._limit(stop)} BY {self._expression(step)} DO"
        ]
        for statement in body:
            lines.extend(self._statement(statement, depth + 1))
        lines.append(f"{pad}END_FOR;")
        return lines

    def _limit(self, stop: Expr) -> str:
        """The inclusive bound: ``b - 1``, folded when ``b`` is a literal."""
        value = stop.value if isinstance(stop, Lit) else None
        if isinstance(value, int) and not isinstance(value, bool):
            return str(value - 1)
        return f"({self._expression(stop)} - 1)"

    # ── Expressions ──

    def _assigned(self, target: Ref, value: Expr) -> str:
        """A right-hand side, spelled for the variable it is written into.

        An integer literal widens to a real implicitly in the IR, so the literal
        keeps its own INT type and `_expression` alone cannot see the target.
        IEC has no implicit widening at the literal, so `ratio := 2` would be an
        integer literal in a REAL variable, and the point has to be written.

        The `isinstance` guard is required rather than defensive: only `NumType`
        carries `is_real`, so asking `target.type.is_real` directly would raise
        `AttributeError` on a `BOOL` target.
        """
        if (
            isinstance(value, Lit)
            and isinstance(target.type, NumType)
            and target.type.is_real
            and isinstance(value.value, int)
            and not isinstance(value.value, bool)
        ):
            return f"{value.value}.0"
        return self._expression(value)

    def _expression(self, expr: Expr) -> str:
        """Render an expression, fully parenthesised.

        Every binary result carries its own brackets, so the emitted code cannot
        depend on IEC's operator precedence table agreeing with Python's. The
        tree the frontend built is the tree the controller sees.
        """
        match expr:
            case Ref(path=path):
                return self._local(path)
            case Lit(value=value):
                return literal(value)
            case TimeLit(ns=ns):
                return format_time(ns)
            case Member(base=base, name=name):
                return f"{self._expression(base)}.{name}"
            case Unary(op=UnaryOp.NOT, operand=operand):
                return f"NOT {self._expression(operand)}"
            case Unary(op=UnaryOp.NEG, operand=operand):
                return f"-{self._expression(operand)}"
            case Call(func=func, args=args):
                return self._call(func, args)
            case Binary(op=op, left=left, right=right):
                # A BinaryOp with no spelling here is a bug in this module, not a
                # user error: the lookup raises KeyError, which names the operator,
                # so the table is exhaustive by review rather than by assertion.
                operator = BINARY_OPERATORS[op]
                return f"({self._expression(left)} {operator} {self._expression(right)})"
        raise AssertionError(f"unhandled expression {expr!r}")

    def _call(self, func: str, args: tuple[Expr, ...]) -> str:
        """A standard function call.

        A conversion names its source type, because IEC has no ``INT_TO_INT``: the
        result type alone does not determine the spelling, so both ends must be
        written. ``STD_FUNCTION_RESULTS`` lists exactly the conversions — they are
        the standard functions whose result type is not a function of their
        argument — so it is the table to ask, rather than a second list of names
        that could drift away from it.
        """
        if func in STD_FUNCTION_RESULTS and len(args) == 1:
            source = args[0].type.name
            target = STD_FUNCTION_RESULTS[func].name
            if source == target:
                return self._expression(args[0])
            return f"{source}_TO_{target}({self._expression(args[0])})"
        passed = ", ".join(self._expression(argument) for argument in args)
        return f"{func}({passed})"

    def _local(self, path: str) -> str:
        """A qualified path as it is spelled inside this POU.

        The IR qualifies a program tag as ``P.sealed``, so that two programs can
        each own a ``sealed``. Inside ``P`` the tag is declared bare, and so it
        must be used bare: an IEC program does not prefix its own variables.
        """
        prefix = f"{self.pou.name}."
        return path[len(prefix) :] if path.startswith(prefix) else path
