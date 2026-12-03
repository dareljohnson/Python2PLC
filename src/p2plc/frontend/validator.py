"""Reject everything outside the PLC-Python DSL subset, loudly.

This is the security boundary and the usability boundary at once. It runs on
the syntax tree alone, before any name or type is known, so every message can
name the exact construct rather than what a later pass tripped over.

The rules exist because a PLC scan is not a Python process:

* ``and``/``or``/``not`` short-circuit; ladder logic evaluates every rung
  unconditionally, so the words are rejected in favour of ``&``/``|``/``~``.
* There are no exceptions in a scan, so ``try``/``raise``/``assert`` are gone.
* Memory is fixed at download time, so no allocation, no comprehension, no
  lambda, no generator.
* Every scan must complete in bounded time, so every loop needs a literal bound.
"""

from __future__ import annotations

import ast

from ..diagnostics import Diagnostic, DiagnosticSet, error
from .loader import SpanFactory

# Rejected AST node type -> (code, message, help). The visitor refuses to
# descend into a rejected subtree, so one construct yields one diagnostic.
NODE_RULES: dict[type[ast.AST], tuple[str, str, str]] = {
    ast.Lambda: (
        "E-SYN-020",
        "lambda is not a PLC construct",
        "declare a @routine instead",
    ),
    ast.ListComp: (
        "E-SYN-021",
        "list comprehensions allocate at run time",
        "use a bounded 'for' loop over a declared counter tag",
    ),
    ast.SetComp: (
        "E-SYN-021",
        "set comprehensions are not PLC constructs",
        "use a bounded 'for' loop over a declared counter tag",
    ),
    ast.DictComp: (
        "E-SYN-021",
        "dict comprehensions are not PLC constructs",
        "use a bounded 'for' loop over a declared counter tag",
    ),
    ast.GeneratorExp: (
        "E-SYN-021",
        "generator expressions are not PLC constructs",
        "use a bounded 'for' loop over a declared counter tag",
    ),
    ast.Await: (
        "E-SYN-022",
        "await is not a PLC construct",
        "a scan cycle is synchronous",
    ),
    ast.AsyncFunctionDef: (
        "E-SYN-022",
        "async def is not a PLC construct",
        "use @routine on a plain def",
    ),
    ast.AsyncFor: (
        "E-SYN-022",
        "async for is not a PLC construct",
        "use a bounded 'for' loop over a declared counter tag",
    ),
    ast.AsyncWith: (
        "E-SYN-022",
        "async with is not a PLC construct",
        "remove it",
    ),
    ast.With: (
        "E-SYN-023",
        "with is not a PLC construct",
        "a PLC allocates nothing at run time",
    ),
    ast.Try: (
        "E-SYN-024",
        "a PLC scan cannot raise, so try has no meaning",
        "model the fault explicitly with a BOOL fault tag",
    ),
    ast.TryStar: (
        "E-SYN-024",
        "a PLC scan cannot raise, so try has no meaning",
        "model the fault explicitly with a BOOL fault tag",
    ),
    ast.Raise: (
        "E-SYN-024",
        "a PLC scan cannot raise",
        "set a fault flag tag instead",
    ),
    ast.Assert: (
        "E-SYN-024",
        "assert has no PLC equivalent",
        "set a fault flag tag instead",
    ),
    ast.Global: (
        "E-SYN-025",
        "'global' is redundant and misleading here",
        "module-level declarations are already controller-scoped",
    ),
    ast.Nonlocal: (
        "E-SYN-025",
        "'nonlocal' is not a PLC construct",
        "declare a program-scoped tag on the @plc_program class",
    ),
    ast.While: (
        "E-SYN-026",
        "'while' has no provable bound, so worst-case scan time is unbounded",
        "use 'for i in range(lo, hi)' with literal bounds",
    ),
    ast.Match: (
        "E-SYN-027",
        "'match' is outside this DSL profile",
        "use if/elif",
    ),
    ast.Delete: (
        "E-SYN-028",
        "'del' has no PLC equivalent",
        "remove the declaration instead",
    ),
    ast.Yield: (
        "E-SYN-029",
        "generators are not PLC constructs",
        "use a bounded 'for' loop over a declared counter tag",
    ),
    ast.YieldFrom: (
        "E-SYN-029",
        "generators are not PLC constructs",
        "use a bounded 'for' loop over a declared counter tag",
    ),
    ast.Starred: (
        "E-SYN-030",
        "argument unpacking is not a PLC construct",
        "pass each argument by name",
    ),
    ast.Slice: (
        "E-SYN-031",
        "slicing is not supported",
        "index a single element",
    ),
    ast.NamedExpr: (
        "E-SYN-032",
        "assignment expressions are not PLC constructs",
        "use a separate assignment",
    ),
    ast.List: (
        "E-SYN-033",
        "list literals allocate at run time",
        "declare one tag per value",
    ),
    ast.Dict: (
        "E-SYN-033",
        "dict literals are not PLC constructs",
        "declare one tag per value",
    ),
    ast.Set: (
        "E-SYN-033",
        "set literals are not PLC constructs",
        "declare one tag per value",
    ),
    ast.Pass: (
        "E-SYN-034",
        "'pass' has no PLC equivalent",
        "remove it; a routine's body is its statements",
    ),
    ast.Import: (
        "E-SYN-012",
        "only 'p2plc' may be imported",
        "remove the import; a PLC program has no library scope",
    ),
}

# Rejected identifier -> (code, message, help). Covers the builtins that would
# tempt a Python programmer into allocating or introspecting at run time.
BANNED_NAMES: dict[str, tuple[str, str, str]] = {
    "print": (
        "E-SYN-036",
        "print is not a PLC construct",
        "drive a lamp or a diagnostic tag instead",
    ),
    "input": (
        "E-SYN-036",
        "input is not a PLC construct",
        "read an INPUT tag instead",
    ),
    "open": (
        "E-SYN-036",
        "file access is not available in a scan",
        "a PLC has no file system",
    ),
    "len": (
        "E-SYN-036",
        "len is not a PLC construct",
        "compare against a count tag instead",
    ),
    "range": (
        "E-SYN-037",
        "range is only valid as the iterable of a 'for' loop",
        "write 'for i in range(lo, hi)' directly",
    ),
    "__import__": (
        "E-SYN-038",
        "dynamic import is not a PLC construct",
        "remove it",
    ),
    "eval": ("E-SYN-038", "eval is not a PLC construct", "remove it"),
    "exec": ("E-SYN-038", "exec is not a PLC construct", "remove it"),
    "globals": ("E-SYN-038", "globals is not a PLC construct", "remove it"),
    "locals": ("E-SYN-038", "locals is not a PLC construct", "remove it"),
    "getattr": ("E-SYN-038", "getattr is not a PLC construct", "name the member directly"),
    "setattr": ("E-SYN-038", "setattr is not a PLC construct", "assign the member directly"),
}

_PLACEHOLDER_CONSTANTS = (str, type(Ellipsis))


def module_root(name: str) -> str:
    """``"p2plc.dsl"`` -> ``"p2plc"``."""
    return name.split(".", 1)[0]


def decorator_name(node: ast.expr) -> str | None:
    """The bare name of a decorator, whether or not it is called."""
    if isinstance(node, ast.Call):
        return decorator_name(node.func)
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _is_array_annotation(node: ast.Subscript) -> bool:
    """Whether an annotation has the ``ARRAY[NAME, LENGTH]`` shape.

    This is the syntactic half only: the element name and the length's value are
    checked by the declaration pass, which has the type table.
    """
    return (
        decorator_name(node.value) == "ARRAY"
        and isinstance(node.slice, ast.Tuple)
        and len(node.slice.elts) == 2
        and isinstance(node.slice.elts[0], ast.Name)
        and isinstance(node.slice.elts[1], ast.Constant)
        and isinstance(node.slice.elts[1].value, int)
        and not isinstance(node.slice.elts[1].value, bool)
    )


def is_docstring(node: ast.stmt) -> bool:
    return (
        isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
    )


def is_placeholder(node: ast.stmt) -> bool:
    """``...`` — how a user sketches a routine body before writing it."""
    return (
        isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, type(Ellipsis))
    )


def _has_decorator(node: ast.ClassDef | ast.FunctionDef, name: str) -> bool:
    return any(decorator_name(d) == name for d in node.decorator_list)


class _SubsetValidator(ast.NodeVisitor):
    def __init__(self, spans: SpanFactory) -> None:
        self._spans = spans
        self._diags: list[Diagnostic] = []

    def validate(self, tree: ast.Module) -> DiagnosticSet:
        self.visit(tree)
        return DiagnosticSet(tuple(self._diags))

    def visit(self, node: ast.AST) -> None:
        rule = NODE_RULES.get(type(node))
        if rule is not None:
            code, message, help_text = rule
            self._diags.append(error(code, message, self._spans.span(node), help_text))
            return
        super().visit(node)

    # ── Short-circuiting operators ──

    def visit_BoolOp(self, node: ast.BoolOp) -> None:
        word = "and" if isinstance(node.op, ast.And) else "or"
        symbol = "&" if isinstance(node.op, ast.And) else "|"
        self._diags.append(
            error(
                "E-SYN-010",
                f"'{word}' short-circuits; use '{symbol}'",
                self._spans.span(node),
                "PLC logic is evaluated unconditionally",
            )
        )
        self.generic_visit(node)

    def visit_UnaryOp(self, node: ast.UnaryOp) -> None:
        if isinstance(node.op, ast.Not):
            self._diags.append(
                error(
                    "E-SYN-011",
                    "'not' short-circuits; PLC logic is evaluated unconditionally",
                    self._spans.span(node),
                    "use '~'",
                )
            )
        self.generic_visit(node)

    def visit_For(self, node: ast.For) -> None:
        # `range` is a banned name (E-SYN-037) everywhere except the one place it
        # means something: the iterable of a for loop, which the builder turns into
        # a bounded FOR. The arguments are still visited, so a banned name used as
        # a bound is still reported.
        self.visit(node.target)
        if isinstance(node.iter, ast.Call) and decorator_name(node.iter.func) == "range":
            for arg in node.iter.args:
                self.visit(arg)
            for keyword in node.iter.keywords:
                self.visit(keyword.value)
        else:
            self.visit(node.iter)
        for stmt in node.body:
            self.visit(stmt)
        for stmt in node.orelse:
            self.visit(stmt)

    # ── Names ──

    def visit_Name(self, node: ast.Name) -> None:
        rule = BANNED_NAMES.get(node.id)
        if rule is not None:
            code, message, help_text = rule
            self._diags.append(error(code, message, self._spans.span(node), help_text))
        self.generic_visit(node)

    # ── Imports ──

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.level or node.module is None or module_root(node.module) != "p2plc":
            offender = "." * node.level + (node.module or "")
            self._diags.append(
                error(
                    "E-SYN-012",
                    f"only 'p2plc' may be imported (found '{offender}')",
                    self._spans.span(node),
                    "remove the import; a PLC program has no library scope",
                )
            )

    # ── Declarations ──

    def visit_Module(self, node: ast.Module) -> None:
        # Descend first, so a rejected construct inside a statement is reported
        # before the statement's own placement: the specific syntax is what the
        # user must fix first.
        self.generic_visit(node)
        for stmt in node.body:
            if isinstance(stmt, (ast.AnnAssign, ast.ClassDef, ast.Import, ast.ImportFrom)):
                continue
            if is_docstring(stmt) or is_placeholder(stmt):
                continue
            self._diags.append(
                error(
                    "E-SYN-039",
                    f"{_describe(stmt)} is not allowed at module level",
                    self._spans.span(stmt),
                    "module level holds controller-scoped tag declarations "
                    "and @plc_program classes only",
                )
            )

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        if not _has_decorator(node, "plc_program"):
            self._diags.append(
                error(
                    "E-SYN-013",
                    f"class '{node.name}' is not a POU",
                    self._spans.span(node),
                    "decorate it with @plc_program, or remove it",
                )
            )
            return
        for stmt in node.body:
            if isinstance(stmt, (ast.AnnAssign, ast.FunctionDef)):
                continue
            if is_docstring(stmt) or is_placeholder(stmt):
                continue
            self._diags.append(
                error(
                    "E-SYN-014",
                    f"{_describe(stmt)} is not allowed in a @plc_program body",
                    self._spans.span(stmt),
                    "a program body holds tag declarations and @routine "
                    "methods only",
                )
            )
        self.generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        if not _has_decorator(node, "routine"):
            self._diags.append(
                error(
                    "E-SYN-015",
                    f"function '{node.name}' is not a routine",
                    self._spans.span(node),
                    "decorate it with @routine",
                )
            )
        elif not node.args.args or node.args.args[0].arg != "self":
            self._diags.append(
                error(
                    "E-SYN-016",
                    f"routine '{node.name}' must take 'self' as its parameter",
                    self._spans.span(node),
                    "declare it as 'def run(self):'",
                )
            )
        self.generic_visit(node)

    # ── Statements ──

    def visit_Expr(self, node: ast.Expr) -> None:
        """Only a docstring, a placeholder, or a function-block call may stand alone."""
        if is_docstring(node) or is_placeholder(node):
            return
        if isinstance(node.value, ast.Call):
            self.generic_visit(node)
            return
        self._diags.append(
            error(
                "E-SYN-035",
                "a bare expression has no PLC equivalent",
                self._spans.span(node),
                "assign it to a tag or invoke a function block",
            )
        )
        self.generic_visit(node)

    def visit_AugAssign(self, node: ast.AugAssign) -> None:
        self._diags.append(
            error(
                "E-SYN-018",
                f"'{_augmented_symbol(node.op)}=' is not IEC Structured Text",
                self._spans.span(node),
                "write it out: 'x = x + 1'",
            )
        )
        self.generic_visit(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        if isinstance(node.annotation, ast.Subscript) and not _is_array_annotation(
            node.annotation
        ):
            self._diags.append(
                error(
                    "E-SYN-017",
                    "an array annotation is ARRAY[ELEMENT, LENGTH]",
                    self._spans.span(node.annotation),
                    "write 'values: ARRAY[INT, 4] = INTERNAL(...)', or use a "
                    "scalar IEC type",
                )
            )
            return
        self.generic_visit(node)

    def visit_Constant(self, node: ast.Constant) -> None:
        if isinstance(node.value, complex):
            self._diags.append(
                error(
                    "E-SYN-040",
                    "complex numbers are not IEC 61131-3 data types",
                    self._spans.span(node),
                    "use REAL or LREAL",
                )
            )


_AUGMENTED_SYMBOLS: dict[type[ast.operator], str] = {
    ast.Add: "+",
    ast.Sub: "-",
    ast.Mult: "*",
    ast.Div: "/",
    ast.FloorDiv: "//",
    ast.Mod: "%",
    ast.Pow: "**",
    ast.LShift: "<<",
    ast.RShift: ">>",
    ast.BitOr: "|",
    ast.BitAnd: "&",
    ast.BitXor: "^",
    ast.MatMult: "@",
}

_NODE_LABELS: dict[type[ast.AST], str] = {
    ast.Assign: "an assignment without a type annotation",
    ast.If: "an 'if' statement",
    ast.For: "a 'for' loop",
    ast.Return: "a 'return' statement",
    ast.Expr: "a bare expression",
    ast.Import: "an import",
    ast.ImportFrom: "an import",
}


def _augmented_symbol(op: ast.operator) -> str:
    return _AUGMENTED_SYMBOLS.get(type(op), "?")


def _describe(node: ast.AST) -> str:
    for node_type, label in _NODE_LABELS.items():
        if isinstance(node, node_type):
            return label
    return f"a {type(node).__name__}"


def validate_subset(tree: ast.Module, spans: SpanFactory) -> DiagnosticSet:
    """Return every way ``tree`` leaves the DSL subset. Empty means it conforms."""
    return _SubsetValidator(spans).validate(tree)
