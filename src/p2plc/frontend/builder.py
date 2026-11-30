"""Build routine bodies into IR statements.

The builder is where the DSL's *statements* are decided, and where the rules
that only apply in statement position are enforced:

* ``INPUT`` tags are read-only. Hardware inputs are refreshed by the scan, so a
  program that writes one is describing something that cannot happen.
* A ``for`` counter must be a declared integer tag, because IEC requires loop
  counters to be declared variables rather than Python's implicit loop-local.
* A ``for`` bound must be a literal or a declared integer tag, so worst-case
  scan time stays provable.
* A condition is a BOOL. There is no truthiness.
"""

from __future__ import annotations

import ast
from collections.abc import Callable
from typing import Any

from ..diagnostics import CompileResult, Diagnostic, DiagnosticSet, Err, Ok, error
from ..dsl.stdlib import FB_PARAM_TYPES
from ..ir.nodes import (
    Assign,
    Branch,
    Expr,
    FbInvoke,
    For,
    If,
    Lit,
    Ref,
    Return,
    Stmt,
)
from ..ir.program import Tag, TagKind
from ..ir.types import (
    IEC_BOOL,
    IEC_INT,
    FbInstanceType,
    NumType,
    can_widen,
)
from .literal import int_constant, integer_type, keyword_map
from .loader import SpanFactory
from .symbols import SymbolTable
from .typecheck import Elaborator, assignment_ok
from .validator import decorator_name, is_docstring, is_placeholder

_RANGE_ARITIES = (2, 3)


class BodyBuilder:
    """Builds a routine's statements, accumulating diagnostics as it goes."""

    __slots__ = ("_diags", "_elaborator", "_spans", "_symbols")

    def __init__(self, symbols: SymbolTable, spans: SpanFactory) -> None:
        self._symbols = symbols
        self._spans = spans
        self._diags: list[Diagnostic] = []
        self._elaborator = Elaborator(symbols, spans)

    @property
    def diagnostics(self) -> DiagnosticSet:
        return DiagnosticSet(tuple(self._diags)) + self._elaborator.diagnostics

    def _fail(
        self,
        code: str,
        message: str,
        node: ast.AST,
        help_text: str | None = None,
    ) -> None:
        self._diags.append(error(code, message, self._spans.span(node), help_text))

    def _value(self, node: ast.expr) -> Expr | None:
        return self._elaborator.elaborate(node)

    def body(self, statements: list[ast.stmt]) -> tuple[Stmt, ...] | None:
        """Build a statement list. Docstrings and placeholders produce nothing."""
        out: list[Stmt] = []
        for statement in statements:
            if is_docstring(statement) or is_placeholder(statement):
                continue
            built = self.statement(statement)
            if built is None:
                return None
            out.append(built)
        return tuple(out)

    def statement(self, node: ast.stmt) -> Stmt | None:
        handler = _DISPATCH.get(type(node))
        if handler is None:
            self._fail(
                "E-SYN-050",
                f"{type(node).__name__} is not a supported statement",
                node,
                "use assignment, a function-block call, if/elif/else, "
                "a bounded for loop, or return",
            )
            return None
        return handler(self, node)

    # ── Targets ──

    def _writable_target(self, node: ast.expr) -> Ref | None:
        """A tag that may appear on the left of an assignment."""
        tag: Tag | None = None
        path = ""
        if isinstance(node, ast.Name):
            tag = self._symbols.lookup_global(node.id)
            path = node.id
        elif (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == "self"
        ):
            tag = self._symbols.lookup_local(node.attr)
            path = f"{self._symbols.pou_name}.{node.attr}"
        else:
            self._fail(
                "E-TYP-086",
                "only a declared tag can be assigned",
                node,
                "write 'name = ...' for a controller tag or "
                "'self.name = ...' for a program tag",
            )
            return None
        if tag is None:
            self._fail(
                "E-TYP-052",
                f"unknown tag '{path}'",
                node,
                "declare it before assigning to it",
            )
            return None
        if tag.kind is TagKind.INPUT:
            self._fail(
                "E-TYP-080",
                f"'{path}' is an INPUT tag and is read-only",
                node,
                "the scan refreshes inputs; write to an INTERNAL or OUTPUT tag",
            )
            return None
        if isinstance(tag.type, FbInstanceType):
            self._fail(
                "E-TYP-083",
                f"'{path}' is a {tag.type.fb_name} instance and cannot be assigned",
                node,
                "invoke it, or read one of its outputs",
            )
            return None
        return Ref(path, tag.type, self._spans.span(node))

    # ── Statements ──

    def _assign(self, node: ast.Assign) -> Stmt | None:
        if len(node.targets) != 1:
            self._fail(
                "E-TYP-084",
                "one tag per assignment",
                node,
                "split 'a = b = c' into two statements",
            )
            return None
        target = self._writable_target(node.targets[0])
        if target is None:
            return None
        value = self._value(node.value)
        if value is None:
            return None
        if not assignment_ok(value, target.type):
            self._fail(
                "E-TYP-085",
                f"cannot assign {value.type.name} to a tag of type {target.type.name}",
                node,
                "widen the value, or convert it explicitly",
            )
            return None
        return Assign(target, value, self._spans.span(node))

    def _invoke(self, node: ast.Expr) -> Stmt | None:
        assert isinstance(node.value, ast.Call)
        call = node.value
        if not isinstance(call.func, ast.Attribute) or not (
            isinstance(call.func.value, ast.Name) and call.func.value.id == "self"
        ):
            self._fail(
                "E-TYP-087",
                "only a function-block instance may be invoked as a statement",
                node,
                "assign a function's result to a tag instead",
            )
            return None
        name = call.func.attr
        tag = self._symbols.lookup_local(name)
        if tag is None:
            self._fail(
                "E-TYP-052",
                f"unknown tag 'self.{name}'",
                node,
                "declare it in the @plc_program class body",
            )
            return None
        if not isinstance(tag.type, FbInstanceType):
            self._fail(
                "E-TYP-088",
                f"'self.{name}' is a {tag.type.name}, not a function block",
                node,
                "only TIMER, COUNTER, edge and bistable instances can be invoked",
            )
            return None
        fb_name = tag.type.fb_name
        expected = FB_PARAM_TYPES[fb_name]
        if call.args:
            self._fail(
                "E-TYP-089",
                f"{fb_name} parameters are passed by name",
                node,
                f"write self.{name}({', '.join(f'{p}=...' for p in expected)})",
            )
            return None
        keywords = keyword_map(call, self._spans)
        if isinstance(keywords, Err):
            self._diags.extend(keywords.diagnostics.items)
            return None
        if not keywords.value:
            self._fail(
                "E-TYP-092",
                f"{fb_name} was invoked with no parameters",
                node,
                f"pass at least one of: {', '.join(expected)}",
            )
            return None
        args: list[tuple[str, Expr]] = []
        for parameter, value_node in keywords.value.items():
            if parameter not in expected:
                self._fail(
                    "E-TYP-090",
                    f"{fb_name} has no input named '{parameter}'",
                    value_node,
                    f"its inputs are: {', '.join(expected)}",
                )
                return None
            value = self._value(value_node)
            if value is None:
                return None
            if not can_widen(value.type, expected[parameter]):
                self._fail(
                    "E-TYP-091",
                    f"{fb_name}.{parameter} takes a "
                    f"{expected[parameter].name}, not a {value.type.name}",
                    value_node,
                )
                return None
            args.append((parameter, value))
        instance = Ref(
            f"{self._symbols.pou_name}.{name}", tag.type, self._spans.span(call.func)
        )
        return FbInvoke(instance, fb_name, tuple(args), self._spans.span(node))

    def _if(self, node: ast.If) -> Stmt | None:
        branches: list[Branch] = []
        current: ast.If | None = node
        orelse: tuple[Stmt, ...] = ()
        while current is not None:
            condition = self._value(current.test)
            if condition is None:
                return None
            if condition.type is not IEC_BOOL:
                self._fail(
                    "E-TYP-081",
                    f"a condition is a BOOL, not a {condition.type.name}",
                    current.test,
                    "compare explicitly, e.g. 'if count > 0:'",
                )
                return None
            body = self.body(current.body)
            if body is None:
                return None
            if not body:
                self._fail(
                    "E-SYN-051",
                    "this branch has no statements",
                    current,
                    "a branch that does nothing is not a rung",
                )
                return None
            branches.append(Branch(condition, body))
            if len(current.orelse) == 1 and isinstance(current.orelse[0], ast.If):
                current = current.orelse[0]
                continue
            if current.orelse:
                tail = self.body(current.orelse)
                if tail is None:
                    return None
                orelse = tail
            current = None
        return If(tuple(branches), orelse, self._spans.span(node))

    def _for(self, node: ast.For) -> Stmt | None:
        variable = self._writable_target(node.target)
        if variable is None:
            return None
        if not (isinstance(variable.type, NumType) and variable.type.is_integer):
            self._fail(
                "E-TYP-093",
                f"a for-loop counter must be an integer tag, not {variable.type.name}",
                node.target,
                "declare an INT tag and use it as the counter",
            )
            return None
        if not isinstance(node.iter, ast.Call) or decorator_name(node.iter.func) != "range":
            self._fail(
                "E-TYP-082",
                "a for loop must iterate over range() with a known bound",
                node.iter,
                "write 'for self.i in range(0, 10):' so worst-case scan time is provable",
            )
            return None
        if len(node.iter.args) not in _RANGE_ARITIES or node.iter.keywords:
            self._fail(
                "E-TYP-082",
                "range() takes a start and a stop, and an optional step",
                node.iter,
            )
            return None
        span = self._spans.span(node)
        start = self._value(node.iter.args[0])
        stop = self._value(node.iter.args[1])
        if start is None or stop is None:
            return None
        if len(node.iter.args) == 3:
            step_node = node.iter.args[2]
            step_value = int_constant(step_node)
            if step_value is None or step_value <= 0:
                self._fail(
                    "E-TYP-094",
                    "a for-loop step must be a positive whole number",
                    step_node,
                    "a literal step is what makes the loop's worst-case run time "
                    "provable; IEC's FOR also counts to a limit that depends on "
                    "the step's sign, so a step not known here cannot be "
                    "translated faithfully",
                )
                return None
            step_iec = integer_type(step_value)
            if step_iec is None:
                self._fail(
                    "E-TYP-094",
                    f"a for-loop step of {step_value} is too large for any IEC integer",
                    step_node,
                    "a controller integer holds at most 64 bits",
                )
                return None
            step = Lit(step_value, step_iec, span)
        else:
            step = Lit(1, IEC_INT, span)
        for label, bound in (("start", start), ("stop", stop)):
            if not isinstance(bound, (Lit, Ref)):
                self._fail(
                    "E-TYP-082",
                    f"a range {label} must be a literal or a declared integer tag",
                    node.iter,
                    "this is what makes the loop's worst-case run time provable",
                )
                return None
            if not assignment_ok(bound, IEC_INT):
                # The counter is an INT (checked above), so a bound the counter
                # cannot hold would emit a loop the controller cannot run: a
                # `40000` stop emits `FOR i := 0 TO 39999` with an INT `i`.
                self._fail(
                    "E-TYP-082",
                    f"the range {label} does not fit the INT loop counter",
                    node.iter,
                    "use a bound an INT can hold, or count with a DINT tag another way",
                )
                return None
        body = self.body(node.body)
        if body is None:
            return None
        if not body:
            self._fail("E-SYN-051", "this loop has no statements", node)
            return None
        return For(variable, start, stop, step, body, span)

    def _return(self, node: ast.Return) -> Stmt | None:
        if node.value is not None:
            self._fail(
                "E-TYP-095",
                "a routine returns no value",
                node.value,
                "a program's routines communicate through tags",
            )
            return None
        return Return(self._spans.span(node))


_DISPATCH: dict[type[ast.stmt], Callable[[BodyBuilder, Any], Stmt | None]] = {
    ast.Assign: BodyBuilder._assign,
    ast.Expr: BodyBuilder._invoke,
    ast.If: BodyBuilder._if,
    ast.For: BodyBuilder._for,
    ast.Return: BodyBuilder._return,
}


def build_routine_body(
    fn: ast.FunctionDef,
    symbols: SymbolTable,
    spans: SpanFactory,
) -> CompileResult[tuple[Stmt, ...]]:
    """Build one routine's statements, or return every reason they failed."""
    builder = BodyBuilder(symbols, spans)
    body = builder.body(fn.body)
    if body is None or builder.diagnostics:
        return Err(builder.diagnostics)
    return Ok(body)
