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
from ..dsl.stdlib import (
    FB_PARAM_TYPES,
    REFUSED_INSTRUCTIONS,
    STD_CONTROLS,
    STD_INSTRUCTIONS,
    STD_INTERRUPTS,
    STD_IO,
    STD_JSR,
    STD_JUMPS,
    STD_MCR,
    STD_SEQUENCERS,
    STD_SERVICE,
    STD_SHIFTS,
    STD_STACKS,
    STD_STI,
    STD_STRINGS,
    ControlSpec,
    InstructionSpec,
    SequencerSpec,
    StackSpec,
    StringSpec,
)
from ..ir.nodes import (
    Assign,
    Branch,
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
)
from ..ir.program import Tag, TagKind
from ..ir.types import (
    IEC_BOOL,
    IEC_INT,
    IEC_STRING,
    ArrayType,
    FbInstanceType,
    NumType,
    StringType,
    can_widen,
)
from .literal import (
    int_constant,
    integer_type,
    keyword_map,
    literal_constant,
    str_constant,
)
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

    def _writable_target(self, node: ast.expr) -> Ref | Index | None:
        """A tag or array element that may appear on the left of an assignment."""
        if isinstance(node, ast.Subscript):
            return self._writable_index(node)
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

    def _writable_index(self, node: ast.Subscript) -> Index | None:
        """One element of an array tag on the left of an assignment."""
        tag: Tag | None = None
        path = ""
        if isinstance(node.value, ast.Name):
            tag = self._symbols.lookup_global(node.value.id)
            path = node.value.id
        elif (
            isinstance(node.value, ast.Attribute)
            and isinstance(node.value.value, ast.Name)
            and node.value.value.id == "self"
        ):
            tag = self._symbols.lookup_local(node.value.attr)
            path = f"{self._symbols.pou_name}.{node.value.attr}"
        else:
            self._fail(
                "E-TYP-086",
                "only a declared array element can be assigned",
                node,
                "write 'self.values[0] = ...' for a program array tag",
            )
            return None
        if tag is None:
            self._fail(
                "E-TYP-052",
                f"unknown tag '{path}'",
                node,
                "declare it before assigning to an element",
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
        if not isinstance(tag.type, ArrayType):
            self._fail(
                "E-TYP-072",
                f"'{path}' is a {tag.type.name}, not an array",
                node,
                "only an ARRAY tag can be indexed",
            )
            return None
        index = self._value(node.slice)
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
        if position is not None and not 0 <= position < tag.type.length:
            self._fail(
                "E-TYP-073",
                f"array index {position} is outside 0..{tag.type.length - 1}",
                node.slice,
                "a controller's indirect address has no bounds check; a "
                "literal is checked here",
            )
            return None
        base = Ref(path, tag.type, self._spans.span(node.value))
        return Index(base, index, tag.type.element, self._spans.span(node))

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
        if isinstance(call.func, ast.Name) and call.func.id in STD_JSR:
            return self._jsr_instruction(call, node)
        if isinstance(call.func, ast.Name) and call.func.id in STD_MCR:
            return self._mcr_instruction(call, node)
        if isinstance(call.func, ast.Name) and call.func.id in STD_IO:
            return self._io_instruction(call, call.func.id, node)
        if isinstance(call.func, ast.Name) and call.func.id in STD_INTERRUPTS:
            return self._interrupt_instruction(call, call.func.id, node)
        if isinstance(call.func, ast.Name) and call.func.id in STD_SERVICE:
            return self._service_instruction(call, call.func.id, node)
        if isinstance(call.func, ast.Name) and call.func.id in STD_STI:
            return self._sts_instruction(call, call.func.id, node)
        if isinstance(call.func, ast.Name) and call.func.id in REFUSED_INSTRUCTIONS:
            self._fail(
                "E-CAP-003",
                f"{call.func.id} is not expressible in this DSL yet",
                node,
                REFUSED_INSTRUCTIONS[call.func.id],
            )
            return None
        if isinstance(call.func, ast.Name) and call.func.id == "INT":
            self._fail(
                "E-CAP-003",
                "the interrupt INT instruction shares the INT type's name and "
                "has no DSL form",
                node,
                "interrupt configuration is not in this DSL",
            )
            return None
        if isinstance(call.func, ast.Name) and call.func.id in STD_JUMPS:
            return self._jump_instruction(call, call.func.id, node)
        if isinstance(call.func, ast.Name) and call.func.id in STD_CONTROLS:
            return self._control_instruction(
                call, call.func.id, STD_CONTROLS[call.func.id], node
            )
        if isinstance(call.func, ast.Name) and call.func.id in STD_SHIFTS:
            return self._shift_instruction(call, call.func.id, node)
        if isinstance(call.func, ast.Name) and call.func.id in STD_SEQUENCERS:
            return self._sequencer_instruction(
                call, call.func.id, STD_SEQUENCERS[call.func.id], node
            )
        if isinstance(call.func, ast.Name) and call.func.id in STD_STACKS:
            return self._stack_instruction(
                call, call.func.id, STD_STACKS[call.func.id], node
            )
        if isinstance(call.func, ast.Name) and call.func.id in STD_STRINGS:
            return self._string_instruction(
                call, call.func.id, STD_STRINGS[call.func.id], node
            )
        if isinstance(call.func, ast.Name) and call.func.id in STD_INSTRUCTIONS:
            return self._instruction(
                call, call.func.id, STD_INSTRUCTIONS[call.func.id], node
            )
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

    def _read_array_operand(
        self, node: ast.expr
    ) -> tuple[Ref, ArrayType] | None:
        """A whole array tag, as a file instruction's operand."""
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
                "E-TYP-072",
                f"'{ast.unparse(node)}' is not an array tag",
                node,
                "a file instruction takes a declared array tag",
            )
            return None
        if tag is None:
            self._fail(
                "E-TYP-052",
                f"unknown tag '{path}'",
                node,
                "declare it before using it in an instruction",
            )
            return None
        if not isinstance(tag.type, ArrayType):
            self._fail(
                "E-TYP-072",
                f"'{path}' is a {tag.type.name}, not an array",
                node,
                "a file instruction takes an ARRAY tag",
            )
            return None
        return Ref(path, tag.type, self._spans.span(node)), tag.type

    def _string_instruction(
        self,
        call: ast.Call,
        name: str,
        spec: StringSpec,
        node: ast.Expr,
    ) -> Instruction | None:
        """A statement-level ASCII string instruction, e.g. ``ACI(text, value)``.

        The destination parameters are lvalues the instruction writes; their
        source counterparts are expressions. Index and number parameters are
        literals because the ladder instruction fixes them at translation time.
        """
        if call.keywords:
            self._fail("E-TYP-089", f"{name} takes positional arguments", node)
            return None
        if len(call.args) != len(spec.params):
            self._fail(
                "E-TYP-068",
                f"{name} takes {len(spec.params)} argument(s), got {len(call.args)}",
                node,
            )
            return None

        args: list[Expr] = []
        for (parameter, kind), argument in zip(spec.params, call.args, strict=True):
            if kind == "string":
                value = self._value(argument)
                if value is None:
                    return None
                if not isinstance(value.type, StringType):
                    self._fail(
                        "E-TYP-101",
                        f"{name}'s {parameter} is a {value.type.name}, not a STRING",
                        argument,
                        "pass a STRING tag or literal",
                    )
                    return None
                args.append(value)
            elif kind == "int":
                value = self._value(argument)
                if value is None:
                    return None
                if value.type is not IEC_INT:
                    self._fail(
                        "E-TYP-101",
                        f"{name}'s {parameter} is a {value.type.name}, not an INT",
                        argument,
                        "pass an INT tag or literal",
                    )
                    return None
                args.append(value)
            elif kind == "literal":
                count = int_constant(argument)
                if count is None or not 1 <= count <= 82:
                    self._fail(
                        "E-TYP-102",
                        f"{name}'s {parameter} must be a whole number from 1 to 82",
                        argument,
                        "a string element holds at most 82 characters",
                    )
                    return None
                args.append(Lit(count, IEC_INT, self._spans.span(argument)))
            else:
                target = self._writable_target(argument)
                if target is None:
                    return None
                expected = (
                    IEC_STRING if kind == "string_destination" else IEC_INT
                )
                if target.type is not expected:
                    self._fail(
                        "E-TYP-103",
                        f"{name}'s {parameter} is a {target.type.name}, "
                        f"not a writable {expected.name}",
                        argument,
                        "pass an INTERNAL or RETAIN tag the instruction may write",
                    )
                    return None
                if kind == "string_destination" and not isinstance(target, Ref):
                    self._fail(
                        "E-TYP-103",
                        f"{name}'s {parameter} must be a whole STRING tag",
                        argument,
                        "a string is one ST element, not an array element",
                    )
                    return None
                args.append(target)

        return Instruction(name, tuple(args), self._spans.span(node))

    def _instruction(
        self,
        call: ast.Call,
        name: str,
        spec: InstructionSpec,
        node: ast.Expr,
    ) -> Instruction | None:
        """A statement-level file instruction, e.g. ``COP(source, dest, 4)``."""
        if call.keywords:
            self._fail(
                "E-TYP-089",
                f"{name} takes positional arguments",
                node,
            )
            return None
        if len(call.args) != len(spec.params):
            self._fail(
                "E-TYP-068",
                f"{name} takes {len(spec.params)} argument(s), got {len(call.args)}",
                node,
            )
            return None
        args: list[Expr] = []
        arrays: dict[str, ArrayType] = {}
        lengths: dict[str, int] = {}
        for parameter, argument in zip(spec.params, call.args, strict=True):
            if parameter in spec.arrays:
                resolved = self._read_array_operand(argument)
                if resolved is None:
                    return None
                base, array_type = resolved
                args.append(base)
                arrays[parameter] = array_type
            elif parameter in spec.literals:
                value = int_constant(argument)
                if value is None or value <= 0:
                    self._fail(
                        "E-TYP-098",
                        f"{name}'s {parameter} must be a positive whole number",
                        argument,
                        "a file instruction's length is fixed when the program "
                        "is translated",
                    )
                    return None
                args.append(Lit(value, IEC_INT, self._spans.span(argument)))
                lengths[parameter] = value
            else:
                scalar = self._value(argument)
                if scalar is None:
                    return None
                args.append(scalar)

        for parameter, count in lengths.items():
            for array_parameter, array_type in arrays.items():
                if count > array_type.length:
                    self._fail(
                        "E-TYP-099",
                        f"{name}'s {parameter} {count} exceeds the "
                        f"{array_type.length}-element {array_parameter}",
                        node,
                        "the length cannot exceed the array it addresses",
                    )
                    return None

        if name in ("COP", "CPW"):
            source = args[0]
            destination = args[1]
            assert isinstance(source, Ref) and isinstance(destination, Ref)
            source_type = arrays["source"]
            destination_type = arrays["destination"]
            if source_type.element != destination_type.element:
                self._fail(
                    "E-TYP-085",
                    f"{name} cannot copy {source_type.element.name} elements "
                    f"into a {destination_type.element.name} array",
                    node,
                    "a copy keeps the element type",
                )
                return None
            if source.path == destination.path:
                self._fail(
                    "E-TYP-100",
                    f"{name}'s source and destination must be different arrays",
                    node,
                    "an overlapping copy has no documented result",
                )
                return None
        elif name == "FLL":
            destination_type = arrays["destination"]
            if not assignment_ok(args[0], destination_type.element):
                self._fail(
                    "E-TYP-085",
                    f"cannot fill a {destination_type.element.name} array with "
                    f"{args[0].type.name}",
                    node,
                    "convert the value explicitly",
                )
                return None

        return Instruction(name, tuple(args), self._spans.span(node))

    def _stack_instruction(
        self,
        call: ast.Call,
        name: str,
        spec: StackSpec,
        node: ast.Expr,
    ) -> Instruction | None:
        """A FIFO/LIFO load or unload; the control block is implicit."""
        if call.keywords:
            self._fail("E-TYP-089", f"{name} takes positional arguments", node)
            return None
        if len(call.args) not in (2, 3):
            self._fail(
                "E-TYP-068",
                f"{name} takes 2 or 3 arguments, got {len(call.args)}",
                node,
                f"write {name}(source, stack) or {name}(source, stack, length)",
            )
            return None
        length_node = call.args[2] if len(call.args) == 3 else None
        prefix: list[Expr]
        if spec.source:
            source = self._value(call.args[0])
            if source is None:
                return None
            resolved = self._read_array_operand(call.args[1])
            if resolved is None:
                return None
            stack, stack_type = resolved
            if not assignment_ok(source, stack_type.element):
                self._fail(
                    "E-TYP-085",
                    f"cannot load {source.type.name} into a "
                    f"{stack_type.element.name} stack",
                    node,
                    "convert the value explicitly",
                )
                return None
            prefix = [source, stack]
        else:
            resolved = self._read_array_operand(call.args[0])
            if resolved is None:
                return None
            stack, stack_type = resolved
            target = self._writable_target(call.args[1])
            if target is None:
                return None
            if isinstance(target, Index) or target.type is not stack_type.element:
                self._fail(
                    "E-TYP-085",
                    f"a {stack_type.element.name} stack needs a scalar "
                    f"{stack_type.element.name} destination",
                    node,
                    "write the unloaded value to an INTERNAL or RETAIN tag",
                )
                return None
            prefix = [stack, target]

        if length_node is None:
            length = stack_type.length
            length_span = self._spans.span(node)
        else:
            value = int_constant(length_node)
            if value is None or value <= 0:
                self._fail(
                    "E-TYP-098",
                    f"{name}'s length must be a positive whole number",
                    length_node,
                    "a stack's length is fixed when the program is translated",
                )
                return None
            if value > stack_type.length:
                self._fail(
                    "E-TYP-099",
                    f"{name}'s length {value} exceeds the "
                    f"{stack_type.length}-element stack",
                    length_node,
                    "the length cannot exceed the array it addresses",
                )
                return None
            length = value
            length_span = self._spans.span(length_node)
        if length > 128:
            self._fail(
                "E-TYP-099",
                f"{name}'s length {length} is past the 128-word stack limit",
                node,
                "use an array of 128 elements or fewer",
            )
            return None
        return Instruction(
            name,
            (*prefix, Lit(length, IEC_INT, length_span)),
            self._spans.span(node),
        )

    def _mask_operand(self, node: ast.expr) -> Expr | None:
        """A sequencer mask: a 16-bit literal or an INT word address."""
        literal = literal_constant(node)
        if isinstance(literal, int) and not isinstance(literal, bool):
            if -32768 <= literal <= 65535:
                iec = integer_type(literal) or IEC_INT
                return Lit(literal, iec, self._spans.span(node))
            self._fail(
                "E-TYP-085",
                f"mask {literal} does not fit a 16-bit word",
                node,
                "write a value from -32768 to 65535",
            )
            return None
        value = self._value(node)
        if value is None:
            return None
        if value.type is not IEC_INT:
            self._fail(
                "E-TYP-085",
                f"a mask must be an INT or a 16-bit literal, not {value.type.name}",
                node,
            )
            return None
        return value

    def _sequencer_instruction(
        self,
        call: ast.Call,
        name: str,
        spec: SequencerSpec,
        node: ast.Expr,
    ) -> Instruction | None:
        """SQO, SQC or SQL; the R6 control block is implicit."""
        if call.keywords:
            self._fail("E-TYP-089", f"{name} takes positional arguments", node)
            return None
        required = {"SQO": 3, "SQC": 4, "SQL": 2}[name]
        if len(call.args) not in (required, required + 1):
            self._fail(
                "E-TYP-068",
                f"{name} takes {required} or {required + 1} arguments, "
                f"got {len(call.args)}",
                node,
            )
            return None
        resolved = self._read_array_operand(call.args[0])
        if resolved is None:
            return None
        file_ref, file_type = resolved
        if file_type.element is not IEC_INT:
            self._fail(
                "E-TYP-085",
                f"a sequencer file must be an INT array, "
                f"not {file_type.element.name}",
                node,
                "declare the sequencer file as ARRAY[INT, n]",
            )
            return None
        if file_type.length < 2:
            self._fail(
                "E-TYP-099",
                "a sequencer file needs position 0 and at least one step",
                node,
                "declare at least two elements",
            )
            return None

        args: list[Expr] = [file_ref]
        if name == "SQO":
            mask = self._mask_operand(call.args[1])
            if mask is None:
                return None
            destination = self._writable_target(call.args[2])
            if destination is None:
                return None
            if (
                isinstance(destination, Index)
                or destination.type is not IEC_INT
            ):
                self._fail(
                    "E-TYP-085",
                    "an SQO destination must be a scalar INT tag",
                    node,
                )
                return None
            args.extend([mask, destination])
        elif name == "SQC":
            mask = self._mask_operand(call.args[1])
            if mask is None:
                return None
            source = self._value(call.args[2])
            if source is None:
                return None
            if source.type is not IEC_INT:
                self._fail(
                    "E-TYP-085",
                    f"an SQC source must be INT, not {source.type.name}",
                    node,
                )
                return None
            found = self._writable_target(call.args[3])
            if found is None:
                return None
            if isinstance(found, Index) or found.type is not IEC_BOOL:
                self._fail(
                    "E-TYP-085",
                    "an SQC found tag must be a scalar BOOL tag",
                    node,
                )
                return None
            args.extend([mask, source, found])
        else:  # SQL
            source = self._value(call.args[1])
            if source is None:
                return None
            if source.type is not IEC_INT:
                self._fail(
                    "E-TYP-085",
                    f"an SQL source must be INT, not {source.type.name}",
                    node,
                )
                return None
            args.append(source)

        length_node = call.args[required] if len(call.args) == required + 1 else None
        if length_node is None:
            length = file_type.length - 1
            length_span = self._spans.span(node)
        else:
            value = int_constant(length_node)
            if value is None or value <= 0:
                self._fail(
                    "E-TYP-098",
                    f"{name}'s length must be a positive whole number",
                    length_node,
                    "a sequencer's length is fixed when the program is translated",
                )
                return None
            if value + 1 > file_type.length:
                self._fail(
                    "E-TYP-099",
                    f"{name}'s length {value} exceeds the "
                    f"{file_type.length - 1}-step sequencer file",
                    length_node,
                    "position 0 is the startup element; the length counts the "
                    "steps after it",
                )
                return None
            length = value
            length_span = self._spans.span(length_node)
        if length > spec.length_limit:
            self._fail(
                "E-TYP-099",
                f"{name}'s length {length} is past the "
                f"{spec.length_limit}-step limit",
                node,
            )
            return None
        return Instruction(
            name,
            (*args, Lit(length, IEC_INT, length_span)),
            self._spans.span(node),
        )

    def _shift_instruction(
        self,
        call: ast.Call,
        name: str,
        node: ast.Expr,
    ) -> Instruction | None:
        """BSL/BSR over a BOOL array; the R6 control block is implicit."""
        if call.keywords:
            self._fail("E-TYP-089", f"{name} takes positional arguments", node)
            return None
        if len(call.args) not in (2, 3):
            self._fail(
                "E-TYP-068",
                f"{name} takes 2 or 3 arguments, got {len(call.args)}",
                node,
            )
            return None
        resolved = self._read_array_operand(call.args[0])
        if resolved is None:
            return None
        bits, bits_type = resolved
        if bits_type.element is not IEC_BOOL:
            self._fail(
                "E-TYP-085",
                f"a bit-shift file must be a BOOL array, "
                f"not {bits_type.element.name}",
                node,
                "declare the bit array as ARRAY[BOOL, n]",
            )
            return None
        bit_input = self._value(call.args[1])
        if bit_input is None:
            return None
        if bit_input.type is not IEC_BOOL:
            self._fail(
                "E-TYP-085",
                f"a bit-shift input must be BOOL, not {bit_input.type.name}",
                node,
            )
            return None
        if not isinstance(bit_input, (Ref, Member)):
            self._fail(
                "E-TYP-085",
                "a bit-shift input must be a BOOL tag or member",
                node,
                "assign the expression to a BOOL tag first",
            )
            return None
        length_node = call.args[2] if len(call.args) == 3 else None
        if length_node is None:
            length = bits_type.length
            length_span = self._spans.span(node)
        else:
            value = int_constant(length_node)
            if value is None or value <= 0:
                self._fail(
                    "E-TYP-098",
                    f"{name}'s length must be a positive whole number",
                    length_node,
                    "a shift's length is fixed when the program is translated",
                )
                return None
            if value > bits_type.length:
                self._fail(
                    "E-TYP-099",
                    f"{name}'s length {value} exceeds the "
                    f"{bits_type.length}-bit array",
                    length_node,
                    "the length cannot exceed the array it shifts",
                )
                return None
            length = value
            length_span = self._spans.span(length_node)
        return Instruction(
            name,
            (bits, bit_input, Lit(length, IEC_INT, length_span)),
            self._spans.span(node),
        )

    def _control_instruction(
        self,
        call: ast.Call,
        name: str,
        spec: ControlSpec,
        node: ast.Expr,
    ) -> Instruction | None:
        """SUS or TND; both are plain output instructions."""
        if call.keywords:
            self._fail("E-TYP-089", f"{name} takes positional arguments", node)
            return None
        if spec.parameter is None:
            if call.args:
                self._fail(
                    "E-TYP-068",
                    f"{name} takes no arguments, got {len(call.args)}",
                    node,
                )
                return None
            return Instruction(name, (), self._spans.span(node))
        if len(call.args) != 1:
            self._fail(
                "E-TYP-068",
                f"{name} takes 1 argument, got {len(call.args)}",
                node,
            )
            return None
        value = literal_constant(call.args[0])
        if (
            not isinstance(value, int)
            or isinstance(value, bool)
            or not -32768 <= value <= 32767
        ):
            self._fail(
                "E-TYP-085",
                f"{name}'s {spec.parameter} must be a whole number from "
                f"-32768 to 32767",
                call.args[0],
            )
            return None
        return Instruction(
            name,
            (Lit(value, integer_type(value) or IEC_INT, self._spans.span(node)),),
            self._spans.span(node),
        )

    def _jsr_instruction(
        self, call: ast.Call, node: ast.Expr
    ) -> Instruction | None:
        """JSR("subroutine") calls a routine marked as a subroutine."""
        if call.keywords:
            self._fail("E-TYP-089", "JSR takes positional arguments", node)
            return None
        if len(call.args) != 1:
            self._fail(
                "E-TYP-068",
                f"JSR takes 1 argument, got {len(call.args)}",
                node,
                'write JSR("subroutine")',
            )
            return None
        name = str_constant(call.args[0])
        if not name:
            self._fail(
                "E-TYP-085",
                "JSR takes a routine name string",
                call.args[0],
                "write JSR(\"subroutine\") with the routine name",
            )
            return None
        return Instruction(
            "JSR", (), self._spans.span(node), target=name
        )

    def _mcr_instruction(
        self, call: ast.Call, node: ast.Expr
    ) -> Instruction | None:
        """MCR(enable) starts a zone; MCR() ends it."""
        if call.keywords:
            self._fail("E-TYP-089", "MCR takes positional arguments", node)
            return None
        if not call.args:
            return Instruction("MCR", (), self._spans.span(node))
        if len(call.args) != 1:
            self._fail(
                "E-TYP-068",
                f"MCR takes 0 or 1 arguments, got {len(call.args)}",
                node,
                "write MCR(enable) to start a zone and MCR() to end it",
            )
            return None
        enable = self._value(call.args[0])
        if enable is None:
            return None
        if enable.type is not IEC_BOOL:
            self._fail(
                "E-TYP-085",
                f"MCR's enable must be BOOL, not {enable.type.name}",
                node,
            )
            return None
        return Instruction("MCR", (enable,), self._spans.span(node))

    def _io_instruction(
        self, call: ast.Call, name: str, node: ast.Expr
    ) -> Instruction | None:
        """IIM/IOM on the embedded I/O word, with a 16-bit mask."""
        if call.keywords:
            self._fail("E-TYP-089", f"{name} takes positional arguments", node)
            return None
        if len(call.args) != 1:
            self._fail(
                "E-TYP-068",
                f"{name} takes 1 argument, got {len(call.args)}",
                node,
                f"write {name}(mask)",
            )
            return None
        mask = self._mask_operand(call.args[0])
        if mask is None:
            return None
        return Instruction(name, (mask,), self._spans.span(node))

    def _interrupt_instruction(
        self, call: ast.Call, name: str, node: ast.Expr
    ) -> Instruction | None:
        """UID/UIE/UIF with a literal interrupt-type mask."""
        if call.keywords:
            self._fail("E-TYP-089", f"{name} takes positional arguments", node)
            return None
        if len(call.args) != 1:
            self._fail(
                "E-TYP-068",
                f"{name} takes 1 argument, got {len(call.args)}",
                node,
                f"write {name}(mask)",
            )
            return None
        mask = int_constant(call.args[0])
        if mask is None or not 0 <= mask <= 127:
            self._fail(
                "E-TYP-104",
                f"{name}'s interrupt mask must be a whole number from 0 to 127",
                call.args[0],
                "bits 7-15 are reserved; sum the interrupt types to select",
            )
            return None
        return Instruction(
            name, (Lit(mask, IEC_INT, self._spans.span(call.args[0])),),
            self._spans.span(node),
        )

    def _service_instruction(
        self, call: ast.Call, name: str, node: ast.Expr
    ) -> Instruction | None:
        """SVC with a literal channel-select mask."""
        if call.keywords:
            self._fail("E-TYP-089", f"{name} takes positional arguments", node)
            return None
        if len(call.args) != 1:
            self._fail(
                "E-TYP-068",
                f"{name} takes 1 argument, got {len(call.args)}",
                node,
                f"write {name}(channels)",
            )
            return None
        channels = int_constant(call.args[0])
        if channels is None or not 1 <= channels <= 3:
            self._fail(
                "E-TYP-105",
                f"{name}'s channel select must be 1, 2 or 3",
                call.args[0],
                "1 services RS-232 channel 0, 2 services Ethernet channel 1, "
                "3 services both",
            )
            return None
        return Instruction(
            name, (Lit(channels, IEC_INT, self._spans.span(call.args[0])),),
            self._spans.span(node),
        )

    def _sts_instruction(
        self, call: ast.Call, name: str, node: ast.Expr
    ) -> Instruction | None:
        """STS sets the STI setpoint from an immediate or a word."""
        if call.keywords:
            self._fail("E-TYP-089", f"{name} takes positional arguments", node)
            return None
        if len(call.args) != 1:
            self._fail(
                "E-TYP-068",
                f"{name} takes 1 argument, got {len(call.args)}",
                node,
                f"write {name}(milliseconds)",
            )
            return None
        milliseconds = int_constant(call.args[0])
        if milliseconds is not None:
            if not 0 <= milliseconds <= 65535:
                self._fail(
                    "E-TYP-106",
                    f"{name}'s time must be from 0 to 65535 milliseconds",
                    call.args[0],
                    "0 disables the selectable timed interrupt",
                )
                return None
            iec = integer_type(milliseconds)
            assert iec is not None
            return Instruction(
                name,
                (Lit(milliseconds, iec, self._spans.span(call.args[0])),),
                self._spans.span(node),
            )
        value = self._value(call.args[0])
        if value is None:
            return None
        if value.type is not IEC_INT or not isinstance(value, (Ref, Index)):
            self._fail(
                "E-TYP-106",
                f"{name}'s time is a {value.type.name}, not an INT word",
                call.args[0],
                "pass an INT tag or a literal from 0 to 65535 milliseconds",
            )
            return None
        return Instruction(name, (value,), self._spans.span(node))

    def _jump_instruction(
        self, call: ast.Call, name: str, node: ast.Expr
    ) -> Instruction | None:
        """JMP/LBL with a literal label from 0 to 999."""
        if call.keywords:
            self._fail("E-TYP-089", f"{name} takes positional arguments", node)
            return None
        if len(call.args) != 1:
            self._fail(
                "E-TYP-068",
                f"{name} takes 1 argument, got {len(call.args)}",
                node,
            )
            return None
        value = literal_constant(call.args[0])
        if (
            not isinstance(value, int)
            or isinstance(value, bool)
            or not 0 <= value <= 999
        ):
            self._fail(
                "E-TYP-085",
                f"{name}'s label must be a whole number from 0 to 999",
                call.args[0],
            )
            return None
        return Instruction(
            name,
            (Lit(value, IEC_INT, self._spans.span(node)),),
            self._spans.span(node),
        )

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
        if isinstance(variable, Index):
            self._fail(
                "E-TYP-093",
                "a for-loop counter must be a scalar tag",
                node.target,
                "declare an INT tag and use it as the counter",
            )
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
