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

from ..diagnostics import CompileResult, DiagnosticSet, Err, Ok, error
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
    Index,
    Instruction,
    Lit,
    Member,
    Ref,
    Return,
    Stmt,
    TimeLit,
    Unary,
    UnaryOp,
    referenced_paths,
    walk,
)
from ..ir.program import (
    CounterPreset,
    InitialValue,
    Language,
    Pou,
    PouKind,
    Project,
    Routine,
    Tag,
    TagKind,
    TimerPreset,
)
from ..ir.types import ArrayType, FbInstanceType, IecType, NumType, TimeType
from .base import Artifact
from .dialect import IEC, Dialect, comment, format_time, literal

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
    instance emits every POU in a project in any order. It returns a
    `CompileResult` because one IR statement has no IEC spelling: a vendor file
    instruction such as `COP`, which only a ladder target can express.
    """

    language: ClassVar[Language] = Language.ST

    def emit(self, project: Project, pou: Pou) -> CompileResult[Artifact]:
        for routine in pou.routines:
            if routine.subroutine:
                return Err(
                    DiagnosticSet(
                        (
                            error(
                                "E-CAP-003",
                                f"subroutine routine '{routine.name}' has no "
                                f"IEC Structured Text spelling",
                                routine.span,
                                "build for the MicroLogix ladder target instead",
                            ),
                        )
                    )
                )
            for node in walk(routine.body):
                if isinstance(node, Instruction):
                    return Err(
                        DiagnosticSet(
                            (
                                error(
                                    "E-CAP-003",
                                    f"{node.name} is a MicroLogix file instruction "
                                    f"with no IEC Structured Text spelling",
                                    node.span,
                                    "build for the MicroLogix ladder target instead",
                                ),
                            )
                        )
                    )
        return Ok(_Emitter(project, pou, IEC).artifact())

    def emit_routine(
        self, project: Project, pou: Pou, routine: Routine, dialect: Dialect
    ) -> str:
        """One routine's body in a target's spelling, as text.

        The L5X document carries a routine's *logic* in CDATA and its tags in its
        XML, so this is the routine without the file around it: no POU keyword, no
        VAR blocks, no terminator. The heading comment stays — whoever reads the
        CDATA should still see which routine it is — and the dialect spells it.
        """
        return "\n".join(_Emitter(project, pou, dialect).routine(routine)) + "\n"


class _Emitter:
    """Renders one POU.

    Holds the project and the POU because every nested renderer needs both: the
    project to find controller-scoped tags, and the POU to know which name
    prefix to strip.
    """

    def __init__(self, project: Project, pou: Pou, dialect: Dialect) -> None:
        self.project = project
        self.pou = pou
        self.dialect = dialect

    def artifact(self) -> Artifact:
        """The whole file: header, declarations, routines, terminator."""
        blocks: list[list[str]] = [self._header()]
        externals = self._externals()
        if externals:
            blocks.append(self._block("VAR_EXTERNAL", externals))
        for keyword, tags in groups(self.pou.tags):
            blocks.append(self._block(keyword, tags))
        blocks.extend(self.routine(routine) for routine in self.pou.routines)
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

        A preset is not a declaration initialiser: it is written into the
        instance's parameter before the call that uses it, which `_statement`
        emits through the dialect's `prologue`. The declaration still carries the
        same number as a comment, so a reader of the `VAR` block can see what the
        instance is for without scrolling to its call.
        """
        line = f"    {tag.name} : {tag.type.name}"
        presets: list[str] = []
        match tag.initial:
            case TimerPreset(ns=ns):
                presets.append(f"PT := {format_time(ns)}")
            case CounterPreset(value=value):
                presets.append(f"PV := {value}")
            case tuple() as values if isinstance(tag.type, ArrayType):
                elements = ", ".join(
                    self._element_literal(tag.type.element, value) for value in values
                )
                line += f" := [{elements}]"
            case list() as values if isinstance(tag.type, ArrayType):
                # A hand-built IR may carry a list; the DSL's declaration pass
                # produces a tuple.
                elements = ", ".join(
                    self._element_literal(tag.type.element, value) for value in values
                )
                line += f" := [{elements}]"
            case int() as ns if isinstance(tag.type, TimeType):
                # The IR holds a TIME as nanoseconds, and a bare integer is not a
                # TIME literal: `t : TIME := 250000000;` declares a value no IEC
                # parser reads as 250 ms. The initialiser goes through the same
                # spelling the body's TIME literals use.
                line += f" := {format_time(ns)}"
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

    def routine(self, routine: Routine) -> list[str]:
        """One routine's body, headed by what a reader cannot recover from it.

        The authoring language is part of that. A ladder routine translated to ST
        is still a ladder routine to the person who maintains it, and the rungs
        it came from are gone from this file.
        """
        lines = [self.dialect.comment(f"{routine.name} [{routine.language.value}]")]
        if routine.doc:
            lines.append(self.dialect.comment(routine.doc))
        for statement in routine.body:
            lines.extend(self._statement(statement))
        return lines

    # ── Statements ──

    def _statement(self, statement: Stmt, depth: int = 0) -> list[str]:
        pad = "    " * depth
        match statement:
            case Assign(target=target, value=value):
                destination = (
                    self._expression(target)
                    if isinstance(target, Index)
                    else self._local(target.path)
                )
                return [f"{pad}{destination} := {self._assigned(target, value)};"]
            case FbInvoke(instance=instance, fb_name=fb_name, args=args):
                passed = tuple((name, self._expression(value)) for name, value in args)
                local = self._local(instance.path)
                lines: list[str] = []
                initial = self._initial_of(instance.path)
                # A call that supplies the preset itself overrides the declaration;
                # emitting the declaration's value first would be a second
                # assignment to the same input on the same scan, and the reader
                # would have to know which one wins.
                if isinstance(initial, TimerPreset) and any(name == "PT" for name, _ in args):
                    initial = None
                if isinstance(initial, CounterPreset) and any(name == "PV" for name, _ in args):
                    initial = None
                prologue = self.dialect.prologue(fb_name, local, initial)
                if prologue is not None:
                    lines.append(f"{pad}{prologue};")
                lines.append(f"{pad}{self.dialect.invoke(fb_name, local, passed)};")
                return lines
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

    def _element_literal(self, iec: IecType, value: object) -> str:
        """One element of an array's initial value."""
        if isinstance(iec, TimeType) and isinstance(value, int) and not isinstance(value, bool):
            return format_time(value)
        if isinstance(value, (bool, int, float, str)):
            return literal(value)
        raise AssertionError(f"unhandled array element {value!r}")

    def _assigned(self, target: Ref | Index, value: Expr) -> str:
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
                return self.dialect.literal(value)
            case TimeLit(ns=ns):
                return self.dialect.time_literal(ns)
            case Member(base=base, name=name):
                return self._member(base, name)
            case Index(base=base, index=index):
                return f"{self._expression(base)}[{self._expression(index)}]"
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

    def _member(self, base: Expr, name: str) -> str:
        """A member read, through the dialect, with the FB it belongs to if any.

        The FB's name is what tells a target whether ``Q`` is a timer's output or
        something else's; a member of anything that is not an FB instance — a
        nested structure — arrives with an empty name and is spelled as it is.
        """
        fb_name = ""
        if isinstance(base, Ref) and isinstance(base.type, FbInstanceType):
            fb_name = base.type.fb_name
        return self.dialect.member(fb_name, self._expression(base), name)

    def _call(self, func: str, args: tuple[Expr, ...]) -> str:
        """A standard function call.

        A conversion names its source type, because IEC has no ``INT_TO_INT``: the
        result type alone does not determine the spelling, so both ends must be
        written. ``STD_FUNCTION_RESULTS`` lists exactly the conversions — they are
        the standard functions whose result type is not a function of their
        argument — so it is the table to ask, rather than a second list of names
        that could drift away from it.

        The IEC name is worked out here, where the argument types are; the dialect
        only re-spells it.
        """
        if func in STD_FUNCTION_RESULTS and len(args) == 1:
            source = args[0].type.name
            target = STD_FUNCTION_RESULTS[func].name
            if source == target:
                return self._expression(args[0])
            return self.dialect.function(
                f"{source}_TO_{target}", (self._expression(args[0]),)
            )
        return self.dialect.function(
            func, tuple(self._expression(argument) for argument in args)
        )

    def _local(self, path: str) -> str:
        """A qualified path as it is spelled inside this POU.

        The IR qualifies a program tag as ``P.sealed``, so that two programs can
        each own a ``sealed``. Inside ``P`` the tag is declared bare, and so it
        must be used bare: an IEC program does not prefix its own variables. The
        bare name then goes through the dialect, because a target may not accept
        it as it stands.
        """
        prefix = f"{self.pou.name}."
        bare = path[len(prefix) :] if path.startswith(prefix) else path
        return self.dialect.name(bare)

    def _initial_of(self, path: str) -> InitialValue | None:
        """The initial value declared on the tag at ``path``, if there is one.

        A preset lives on the declaration, not on the call, so a target that
        writes it as part of the routine needs the declaration's value at the
        call site. The lookup is by qualified path because that is what an
        `FbInvoke` carries, and it is the one place the traversal reads a tag's
        initial for a reason other than rendering its declaration.
        """
        tag = self.project.tag_index().get(path)
        return tag.initial if tag is not None else None
