"""Elaborate expressions into fully-typed IR nodes, enforcing the IEC type rules.

Every node this module returns carries a resolved ``type``. There is no
separate type-checking pass, because the pass that decides a type is the pass
that records it, and two passes can disagree.

Three rules are where PLC typing differs from Python:

* No truthiness. A condition is a BOOL, never an integer that happens to be
  non-zero, because a mistyped comparison is otherwise silently accepted.
* No implicit narrowing. INT widens to DINT for free; DINT to INT needs an
  explicit ``TO_INT(...)``, so a loss of range is always visible in the source.
* Function-block instances are not values. ``self.jam`` has no value;
  ``self.jam.Q`` and ``self.jam.ET`` do.
"""

from __future__ import annotations

import ast
from collections.abc import Callable
from typing import Any

from ..diagnostics import CompileResult, Diagnostic, DiagnosticSet, Err, Ok, error
from ..dsl.stdlib import FB_MEMBERS, FB_PARAMS, STD_FUNCTION_RESULTS, STD_FUNCTIONS
from ..ir.nodes import (
    Binary,
    BinaryOp,
    Call,
    Expr,
    Index,
    Lit,
    Member,
    Ref,
    SourceSpan,
    TimeLit,
    Unary,
    UnaryOp,
)
from ..ir.program import Tag
from ..ir.types import (
    IEC_BOOL,
    IEC_INT,
    IEC_LREAL,
    IEC_REAL,
    IEC_STRING,
    IEC_TIME,
    ArrayType,
    FbInstanceType,
    IecType,
    NumType,
    StringType,
    common_type,
)
from .literal import integer_fits, integer_type, parse_time_literal
from .loader import SpanFactory
from .symbols import SymbolTable
from .validator import decorator_name

_BINOP: dict[type[ast.operator] | type[ast.cmpop], BinaryOp] = {
    ast.BitAnd: BinaryOp.AND,
    ast.BitOr: BinaryOp.OR,
    ast.BitXor: BinaryOp.XOR,
    ast.Add: BinaryOp.ADD,
    ast.Sub: BinaryOp.SUB,
    ast.Mult: BinaryOp.MUL,
    ast.Div: BinaryOp.DIV,
    ast.Mod: BinaryOp.MOD,
    ast.Eq: BinaryOp.EQ,
    ast.NotEq: BinaryOp.NE,
    ast.Lt: BinaryOp.LT,
    ast.LtE: BinaryOp.LE,
    ast.Gt: BinaryOp.GT,
    ast.GtE: BinaryOp.GE,
}

# Python operators with no IEC Structured Text spelling. Named individually so
# the message can say what to write instead of just refusing.
REJECTED_BINOPS: dict[type[ast.operator], tuple[str, str, str]] = {
    ast.FloorDiv: (
        "E-SYN-045",
        "'//' is not IEC Structured Text",
        "use '/' and convert the result, or call TO_INT()",
    ),
    ast.Pow: (
        "E-SYN-046",
        "'**' is not IEC Structured Text",
        "there is no IEC power operator; write the multiplication out",
    ),
    ast.LShift: (
        "E-SYN-047",
        "'<<' is not IEC Structured Text",
        "use SHL() where the target provides it",
    ),
    ast.RShift: (
        "E-SYN-047",
        "'>>' is not IEC Structured Text",
        "use SHR() where the target provides it",
    ),
    ast.MatMult: (
        "E-SYN-048",
        "'@' has no PLC meaning",
        "remove it",
    ),
}

_LOGIC = frozenset({BinaryOp.AND, BinaryOp.OR, BinaryOp.XOR})
_ARITH = frozenset({BinaryOp.ADD, BinaryOp.SUB, BinaryOp.MUL, BinaryOp.DIV, BinaryOp.MOD})


def assignment_ok(value: Expr, target_type: IecType) -> bool:
    """True when ``value`` may be assigned to a tag of ``target_type``.

    An integer literal is checked by its *value* rather than by the type the
    expression path gave it, and that is the one place this differs from
    ``common_type``. A literal is not a stored value with a width: ``1`` fits a
    `SINT` as readily as an `INT`, and ``40000`` does not fit an `INT` at all, so
    answering with `INT`'s widening rules would either refuse the first or accept
    the second. Every other expression keeps the no-implicit-narrowing rule.
    """
    literal = _integer_literal(value)
    if literal is not None and isinstance(target_type, NumType) and target_type.is_integer:
        return integer_fits(literal, target_type)
    return common_type(value.type, target_type) == target_type


def _integer_literal(value: Expr) -> int | None:
    """The value of an integer-literal expression, or None for anything else.

    The negation case is kept even though the elaborator folds a negated literal
    today, because `assignment_ok` is a public rule and a hand-built IR is not
    required to have gone through that fold.
    """
    if (
        isinstance(value, Lit)
        and isinstance(value.value, int)
        and not isinstance(value.value, bool)
    ):
        return value.value
    if (
        isinstance(value, Unary)
        and value.op is UnaryOp.NEG
        and isinstance(value.operand, Lit)
        and isinstance(value.operand.value, int)
        and not isinstance(value.operand.value, bool)
    ):
        return -value.operand.value
    return None


def _dotted(node: ast.expr) -> str:
    """Render a name or attribute chain the way the user wrote it."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return f"{_dotted(node.value)}.{node.attr}"
    return ast.unparse(node)


def _members_of(fb_name: str) -> str:
    return ", ".join(sorted(FB_MEMBERS.get(fb_name, {})))


class Elaborator:
    """Turns expression AST into typed IR, accumulating diagnostics as it goes."""

    __slots__ = ("_diags", "_spans", "_symbols")

    def __init__(self, symbols: SymbolTable, spans: SpanFactory) -> None:
        self._symbols = symbols
        self._spans = spans
        self._diags: list[Diagnostic] = []

    @property
    def diagnostics(self) -> DiagnosticSet:
        return DiagnosticSet(tuple(self._diags))

    def _fail(
        self,
        code: str,
        message: str,
        node: ast.AST,
        help_text: str | None = None,
    ) -> None:
        self._diags.append(error(code, message, self._spans.span(node), help_text))

    def elaborate(self, node: ast.expr) -> Expr | None:
        """Return a typed expression, or None after recording why."""
        handler = _DISPATCH.get(type(node))
        if handler is None:
            self._fail(
                "E-TYP-057",
                f"{type(node).__name__} is not a valid expression",
                node,
                "use tags, literals, operators and standard function calls",
            )
            return None
        return handler(self, node)

    # ── Leaves ──

    def _constant(self, node: ast.Constant) -> Expr | None:
        span = self._spans.span(node)
        match node.value:
            case bool() as flag:
                return Lit(flag, IEC_BOOL, span)
            case int() as number:
                iec_type = integer_type(number)
                if iec_type is None:
                    self._fail(
                        "E-TYP-050",
                        f"{number} is too large for any IEC integer type",
                        node,
                        "a controller integer holds at most 64 bits",
                    )
                    return None
                return Lit(number, iec_type, span)
            case float() as number:
                return Lit(number, IEC_REAL, span)
            case str() as text:
                return Lit(text, IEC_STRING, span)
            case _:
                self._fail(
                    "E-TYP-050",
                    f"{node.value!r} is not an IEC 61131-3 literal",
                    node,
                    "use a number, a string, True or False",
                )
                return None

    def _reference(self, tag: Tag, path: str, node: ast.expr) -> Expr | None:
        """A tag used as a value. An instance and an array are not scalars."""
        if isinstance(tag.type, FbInstanceType):
            self._fail(
                "E-TYP-051",
                f"'{path}' is a {tag.type.fb_name} instance, not a value",
                node,
                f"read one of its outputs: {_members_of(tag.type.fb_name)}",
            )
            return None
        if isinstance(tag.type, ArrayType):
            self._fail(
                "E-TYP-074",
                f"'{path}' is an array, not a scalar value",
                node,
                f"index one of its elements, e.g. '{path}[0]'",
            )
            return None
        return Ref(path, tag.type, self._spans.span(node))

    def _name(self, node: ast.Name) -> Expr | None:
        tag = self._symbols.lookup_global(node.id)
        if tag is None:
            self._fail(
                "E-TYP-052",
                f"unknown tag '{node.id}'",
                node,
                "declare it at module level to make it controller-scoped",
            )
            return None
        return self._reference(tag, node.id, node)

    def _attribute(self, node: ast.Attribute) -> Expr | None:
        if isinstance(node.value, ast.Name) and node.value.id == "self":
            tag = self._symbols.lookup_local(node.attr)
            if tag is None:
                self._fail(
                    "E-TYP-052",
                    f"unknown tag 'self.{node.attr}'",
                    node,
                    "declare it in the @plc_program class body",
                )
                return None
            return self._reference(tag, f"{self._symbols.pou_name}.{node.attr}", node)

        if isinstance(node.value, ast.Attribute):
            inner = node.value
            if isinstance(inner.value, ast.Name) and inner.value.id == "self":
                instance = self._symbols.lookup_local(inner.attr)
                if instance is None:
                    self._fail(
                        "E-TYP-052",
                        f"unknown tag 'self.{inner.attr}'",
                        node,
                        "declare it in the @plc_program class body",
                    )
                    return None
                if not isinstance(instance.type, FbInstanceType):
                    self._fail(
                        "E-TYP-054",
                        f"'{_dotted(node)}' is not a readable value",
                        node,
                        f"'{_dotted(inner)}' is a {instance.type.name}, which has no members",
                    )
                    return None
                fb_name = instance.type.fb_name
                member_type = FB_MEMBERS.get(fb_name, {}).get(node.attr)
                if member_type is None:
                    self._fail(
                        "E-TYP-058",
                        f"{fb_name} has no output named '{node.attr}'",
                        node,
                        f"its outputs are: {_members_of(fb_name)}",
                    )
                    return None
                base = Ref(
                    f"{self._symbols.pou_name}.{inner.attr}",
                    instance.type,
                    self._spans.span(inner),
                )
                return Member(base, node.attr, member_type, self._spans.span(node))

        self._fail(
            "E-TYP-054",
            f"'{_dotted(node)}' is not a readable value",
            node,
            "only 'self.tag' and 'self.instance.Member' are readable",
        )
        return None

    def _subscript(self, node: ast.Subscript) -> Expr | None:
        """One array element, indexed by an INT expression."""
        resolved = self._array_operand(node.value)
        if resolved is None:
            return None
        base, array_type = resolved
        index = self.elaborate(node.slice)
        if index is None:
            return None
        if index.type is not IEC_INT:
            self._fail(
                "E-TYP-072",
                f"an array index must be an INT, not {index.type.name}",
                node.slice,
                "declare the index tag as INT",
            )
            return None
        position = (
            index.value
            if isinstance(index, Lit) and isinstance(index.value, int)
            else None
        )
        if position is not None and not 0 <= position < array_type.length:
            self._fail(
                "E-TYP-073",
                f"array index {position} is outside 0..{array_type.length - 1}",
                node.slice,
                "a controller's indirect address has no bounds check; a "
                "literal is checked here",
            )
            return None
        return Index(base, index, array_type.element, self._spans.span(node))

    def _array_operand(self, node: ast.expr) -> tuple[Ref, ArrayType] | None:
        """The array tag a subscript reads, without treating it as a scalar."""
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
                "E-TYP-072",
                f"'{_dotted(node)}' is not an array tag",
                node,
                "index a declared array tag",
            )
            return None
        if tag is None:
            self._fail(
                "E-TYP-052",
                f"unknown tag '{path}'",
                node,
                "declare it before reading an element",
            )
            return None
        if not isinstance(tag.type, ArrayType):
            self._fail(
                "E-TYP-072",
                f"'{path}' is a {tag.type.name}, not an array",
                node,
                "only an ARRAY tag can be indexed",
            )
            return None
        return Ref(path, tag.type, self._spans.span(node)), tag.type

    # ── Operators ──

    def _binop(self, node: ast.BinOp) -> Expr | None:
        rejected = REJECTED_BINOPS.get(type(node.op))
        if rejected is not None:
            code, message, help_text = rejected
            self._fail(code, message, node, help_text)
            return None
        op = _BINOP[type(node.op)]
        left = self.elaborate(node.left)
        right = self.elaborate(node.right)
        if left is None or right is None:
            return None
        span = self._spans.span(node)
        if op in _LOGIC:
            return self._logic(op, left, right, node, span)
        if op in _ARITH:
            return self._arith(op, left, right, node, span)
        return self._compare(op, left, right, node, span)

    def _logic(
        self,
        op: BinaryOp,
        left: Expr,
        right: Expr,
        node: ast.AST,
        span: SourceSpan,
    ) -> Expr | None:
        if left.type is IEC_BOOL and right.type is IEC_BOOL:
            return Binary(op, left, right, IEC_BOOL, span)
        if _is_integer(left.type) and _is_integer(right.type):
            widened = common_type(left.type, right.type)
            if widened is not None:
                return Binary(op, left, right, widened, span)
        self._fail(
            "E-TYP-055",
            f"'{op}' needs two BOOLs or two integers, "
            f"not {left.type.name} and {right.type.name}",
            node,
        )
        return None

    def _arith(
        self,
        op: BinaryOp,
        left: Expr,
        right: Expr,
        node: ast.AST,
        span: SourceSpan,
    ) -> Expr | None:
        if op is BinaryOp.MOD and not (_is_integer(left.type) and _is_integer(right.type)):
            self._fail(
                "E-TYP-056",
                f"'MOD' needs two integers, "
                f"not {left.type.name} and {right.type.name}",
                node,
            )
            return None
        if left.type is IEC_TIME or right.type is IEC_TIME:
            return self._time_arith(op, left, right, node, span)
        if isinstance(left.type, NumType) and isinstance(right.type, NumType):
            widened = common_type(left.type, right.type)
            if widened is not None:
                return Binary(op, left, right, widened, span)
        if op is BinaryOp.MOD:
            self._fail(
                "E-TYP-056",
                f"'MOD' needs two integers of one signedness, "
                f"not {left.type.name} and {right.type.name}",
                node,
            )
            return None
        self._fail(
            "E-TYP-056",
            f"'{op}' needs two numbers, not {left.type.name} and {right.type.name}",
            node,
        )
        return None

    def _time_arith(
        self,
        op: BinaryOp,
        left: Expr,
        right: Expr,
        node: ast.AST,
        span: SourceSpan,
    ) -> Expr | None:
        """IEC time arithmetic: TIME ± TIME, and TIME scaled by an integer."""
        same_times = left.type is IEC_TIME and right.type is IEC_TIME
        if same_times and op in (BinaryOp.ADD, BinaryOp.SUB):
            return Binary(op, left, right, IEC_TIME, span)
        scaled = (
            left.type is IEC_TIME
            and _is_integer(right.type)
            and op in (BinaryOp.MUL, BinaryOp.DIV)
        )
        if scaled:
            return Binary(op, left, right, IEC_TIME, span)
        self._fail(
            "E-TYP-059",
            f"'{op}' is not defined between {left.type.name} and {right.type.name}",
            node,
            "TIME supports + and - between TIMEs, and * or / by an integer",
        )
        return None

    def _comparison(self, node: ast.Compare) -> Expr | None:
        """A single comparison. IEC has no chained comparison, so ``a < b < c`` is refused."""
        if len(node.ops) != 1:
            self._fail(
                "E-TYP-057",
                f"{type(node).__name__} is not a valid expression",
                node,
                "write each comparison separately and combine them with 'and'",
            )
            return None
        left = self.elaborate(node.left)
        if left is None:
            return None
        right = self.elaborate(node.comparators[0])
        if right is None:
            return None
        return self._compare(
            _BINOP[type(node.ops[0])],
            left,
            right,
            node,
            self._spans.span(node),
        )

    def _compare(
        self,
        op: BinaryOp,
        left: Expr,
        right: Expr,
        node: ast.AST,
        span: SourceSpan,
    ) -> Expr | None:
        widened = common_type(left.type, right.type)
        if widened is None:
            self._fail(
                "E-TYP-060",
                f"cannot compare {left.type.name} with {right.type.name}",
                node,
                "convert one side explicitly, e.g. TO_DINT(x)",
            )
            return None
        if isinstance(widened, StringType) and op not in (BinaryOp.EQ, BinaryOp.NE):
            self._fail(
                "E-TYP-061",
                "strings support only '=' and '<>'",
                node,
                "compare strings for equality, not order",
            )
            return None
        return Binary(op, left, right, IEC_BOOL, span)

    def _unary(self, node: ast.UnaryOp) -> Expr | None:
        operand = self.elaborate(node.operand)
        if operand is None:
            return None
        span = self._spans.span(node)
        if isinstance(node.op, ast.Invert):
            if operand.type is IEC_BOOL or _is_integer(operand.type):
                return Unary(UnaryOp.NOT, operand, operand.type, span)
            self._fail(
                "E-TYP-062",
                f"'~' needs a BOOL or an integer, not {operand.type.name}",
                node,
            )
            return None
        if isinstance(node.op, ast.USub):
            if (
                isinstance(operand, Lit)
                and isinstance(operand.value, int)
                and not isinstance(operand.value, bool)
            ):
                # A negated literal is still a literal, and folding it here is
                # what gives `-32768` the type that holds it: the magnitude 32768
                # is a DINT, while the value -32768 is an INT. Leaving it as a
                # `Unary` would keep the magnitude's type and make the one valid
                # INT literal on the boundary unusable.
                value = -operand.value
                iec_type = integer_type(value)
                if iec_type is None:
                    self._fail(
                        "E-TYP-050",
                        f"{value} is too large for any IEC integer type",
                        node,
                        "a controller integer holds at most 64 bits",
                    )
                    return None
                return Lit(value, iec_type, span)
            if isinstance(operand.type, NumType):
                return Unary(UnaryOp.NEG, operand, operand.type, span)
            self._fail(
                "E-TYP-063",
                f"unary '-' needs a number, not {operand.type.name}",
                node,
            )
            return None
        # ast.UAdd: '+x' is the identity. Accepted so that arithmetic a user
        # wrote with a leading '+' still translates instead of being refused.
        return operand

    # ── Standard functions ──

    def _call(self, node: ast.Call) -> Expr | None:
        if isinstance(node.func, ast.Attribute):
            self._fail(
                "E-TYP-064",
                "a function-block invocation is a statement, not an expression",
                node,
                "write it on its own line",
            )
            return None
        name = decorator_name(node.func)
        if name == "TIME":
            parsed = parse_time_literal(node, self._spans)
            if isinstance(parsed, Err):
                self._diags.extend(parsed.diagnostics.items)
                return None
            return TimeLit(parsed.value, IEC_TIME, self._spans.span(node))
        if name in FB_PARAMS:
            self._fail(
                "E-TYP-065",
                f"'{name}' is a function block, not a function",
                node,
                f"declare an instance and call it: 'x: {name} = TIMER(...)' "
                f"then 'self.x(...)'",
            )
            return None
        arities = STD_FUNCTIONS.get(name or "")
        if arities is None:
            self._fail(
                "E-TYP-066",
                f"unknown function '{name}'",
                node,
                f"the standard functions are {', '.join(sorted(STD_FUNCTIONS))}",
            )
            return None
        if node.keywords:
            self._fail(
                "E-TYP-067",
                f"'{name}' takes positional arguments",
                node,
            )
            return None
        args: list[Expr] = []
        for argument in node.args:
            elaborated = self.elaborate(argument)
            if elaborated is None:
                return None
            args.append(elaborated)
        if len(args) not in arities:
            expected = " or ".join(str(count) for count in arities)
            self._fail(
                "E-TYP-068",
                f"'{name}' takes {expected} argument(s), got {len(args)}",
                node,
            )
            return None
        span = self._spans.span(node)
        result = STD_FUNCTION_RESULTS.get(name or "")
        if result is None:
            result = self._infer_result(name or "", args, node)
            if result is None:
                return None
        return Call(name or "", tuple(args), result, span)

    def _infer_result(
        self,
        name: str,
        args: list[Expr],
        node: ast.AST,
    ) -> IecType | None:
        """Result type of the standard functions that take it from an argument."""
        first = args[0].type
        if name in ("ABS", "SQRT"):
            if not isinstance(first, NumType):
                self._fail(
                    "E-TYP-069",
                    f"{name} needs a number, not {first.name}",
                    node,
                )
                return None
            if name == "SQRT":
                return IEC_REAL if first.bits <= 32 else IEC_LREAL
            return first
        if name == "SEL":
            if first is not IEC_BOOL:
                self._fail(
                    "E-TYP-070",
                    f"SEL's first argument is the BOOL selector, not {first.name}",
                    node,
                    "write SEL(selector, when_false, when_true)",
                )
                return None
            return self._widen_all(name, args[1:], node)
        # MIN, MAX and LIMIT all take values of one type and return that type.
        return self._widen_all(name, args, node)

    def _widen_all(
        self,
        name: str,
        args: list[Expr],
        node: ast.AST,
    ) -> IecType | None:
        """The type every argument widens to, or a diagnostic."""
        widened = args[0].type
        for argument in args[1:]:
            merged = common_type(widened, argument.type)
            if merged is None:
                self._fail(
                    "E-TYP-071",
                    f"{name} needs arguments of one type, "
                    f"not {widened.name} and {argument.type.name}",
                    node,
                    "convert one argument explicitly, e.g. TO_DINT(x)",
                )
                return None
            widened = merged
        return widened


def _is_integer(iec_type: IecType) -> bool:
    return isinstance(iec_type, NumType) and iec_type.is_integer


_DISPATCH: dict[type[ast.expr], Callable[[Elaborator, Any], Expr | None]] = {
    ast.Constant: Elaborator._constant,
    ast.Name: Elaborator._name,
    ast.Attribute: Elaborator._attribute,
    ast.Subscript: Elaborator._subscript,
    ast.BinOp: Elaborator._binop,
    ast.Compare: Elaborator._comparison,
    ast.UnaryOp: Elaborator._unary,
    ast.Call: Elaborator._call,
}


def elaborate_expression(
    node: ast.expr,
    symbols: SymbolTable,
    spans: SpanFactory,
) -> CompileResult[Expr]:
    """Elaborate one expression into typed IR, or return every reason it failed."""
    elaborator = Elaborator(symbols, spans)
    result = elaborator.elaborate(node)
    if result is None or elaborator.diagnostics:
        return Err(elaborator.diagnostics)
    return Ok(result)
