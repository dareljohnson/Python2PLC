"""Collect declarations into tags and POUs, enforcing the DSL's typing rules.

Two scopes, mirroring Logix exactly:

* module level -> CONTROLLER scope, visible from every program
* inside a ``@plc_program`` class -> PROGRAM scope, visible only there

A declaration's shape is fixed: ``name: TYPE = CONSTRUCTOR(...)``. The
annotation names an IEC elementary type or a standard function block; the
value names the constructor and its parameters. Nothing else is a declaration.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from ..diagnostics import CompileResult, Diagnostic, DiagnosticSet, Err, Ok, error
from ..dsl.stdlib import FB_PARAMS
from ..dsl.types import TYPE_BY_NAME
from ..ir.program import (
    CounterPreset,
    InitialValue,
    IoBinding,
    IoKind,
    Language,
    Scope,
    Tag,
    TagKind,
    TimerPreset,
)
from ..ir.types import ArrayType, BoolType, FbInstanceType, IecType, NumType
from .literal import (
    int_constant,
    keyword_map,
    literal_constant,
    literal_fits,
    parse_time_literal,
    str_constant,
)
from .loader import SpanFactory
from .validator import decorator_name, is_docstring

LANGUAGE_BY_NAME: dict[str, Language] = {
    "LD": Language.LD,
    "ST": Language.ST,
    "FBD": Language.FBD,
    "SFC": Language.SFC,
    "IL": Language.IL,
}

# IEC 61131-3 keywords. None of these may be a tag, POU or routine name,
# because the ST generator would emit text the target's parser reads as syntax.
IEC_RESERVED: frozenset[str] = frozenset(
    [
        "PROGRAM", "END_PROGRAM", "FUNCTION", "END_FUNCTION", "FUNCTION_BLOCK",
        "END_FUNCTION_BLOCK", "VAR", "END_VAR", "VAR_INPUT", "VAR_OUTPUT", "VAR_IN_OUT",
        "VAR_GLOBAL", "VAR_TEMP", "RETAIN", "NON_RETAIN", "CONSTANT", "AT", "TYPE",
        "END_TYPE", "STRUCT", "END_STRUCT", "IF", "THEN", "ELSIF", "ELSE", "END_IF",
        "CASE", "OF", "END_CASE", "FOR", "TO", "BY", "DO", "END_FOR", "WHILE",
        "END_WHILE", "REPEAT", "UNTIL", "END_REPEAT", "EXIT", "RETURN", "TRUE", "FALSE",
        "AND", "OR", "XOR", "NOT", "MOD", "ARRAY", "OF", "BOOL", "SINT", "INT", "DINT",
        "LINT", "USINT", "UINT", "UDINT", "ULINT", "REAL", "LREAL", "TIME", "STRING",
        "BYTE", "WORD", "DWORD", "LWORD", "TON", "TOF", "TP", "RTO", "CTU", "CTD", "CTUD",
        "R_TRIG", "F_TRIG", "SR", "RS", "PID",
    ]
)

_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

# Which constructor builds each function-block instance, and what its preset is.
# ("TIMER", "time") means the value must be TIMER(preset=TIME(...)).
FB_DECLARATION: dict[str, tuple[str, str]] = {
    "TON": ("TIMER", "time"),
    "TOF": ("TIMER", "time"),
    "TP": ("TIMER", "time"),
    "RTO": ("TIMER", "time"),
    "CTU": ("COUNTER", "int"),
    "CTD": ("COUNTER", "int"),
    "CTUD": ("COUNTER", "int"),
    "R_TRIG": ("INSTANCE", "none"),
    "F_TRIG": ("INSTANCE", "none"),
    "SR": ("INSTANCE", "none"),
    "RS": ("INSTANCE", "none"),
    "PID": ("INSTANCE", "none"),
}

_TAG_CONSTRUCTORS = frozenset({"INPUT", "OUTPUT", "INTERNAL", "RETAIN"})
_KIND_BY_CONSTRUCTOR: dict[str, TagKind] = {
    "INPUT": TagKind.INPUT,
    "OUTPUT": TagKind.OUTPUT,
    "INTERNAL": TagKind.INTERNAL,
    "RETAIN": TagKind.RETAIN,
}
_CHANNEL_KEYWORDS: dict[str, IoKind] = {
    "di": IoKind.DI,
    "ai": IoKind.AI,
    "do": IoKind.DO,
    "ao": IoKind.AO,
}


def is_iec_identifier(name: str) -> bool:
    """True when ``name`` is a legal IEC 61131-3 identifier."""
    return bool(_IDENTIFIER.match(name)) and name.upper() not in IEC_RESERVED


@dataclass(frozen=True, slots=True)
class PouDecl:
    name: str
    doc: str | None
    node: ast.ClassDef
    tags: tuple[Tag, ...]


@dataclass(frozen=True, slots=True)
class Declarations:
    controller_tags: tuple[Tag, ...]
    pous: tuple[PouDecl, ...]


@dataclass(frozen=True, slots=True)
class SymbolTable:
    """The two scopes a routine body can see into."""

    controller: Mapping[str, Tag]
    pou_name: str | None = None
    pou: Mapping[str, Tag] = field(default_factory=dict)

    def lookup_global(self, name: str) -> Tag | None:
        """A bare name is controller-scoped. There is no fallthrough."""
        return self.controller.get(name)

    def lookup_local(self, name: str) -> Tag | None:
        """``self.x`` is program-scoped. There is no fallthrough."""
        return self.pou.get(name)


def _call_name(node: ast.expr) -> str | None:
    if isinstance(node, ast.Call):
        return decorator_name(node.func)
    return None


def _decorator_call(node: ast.ClassDef | ast.FunctionDef, name: str) -> ast.Call | None:
    for decorator in node.decorator_list:
        if isinstance(decorator, ast.Call) and decorator_name(decorator.func) == name:
            return decorator
    return None


def _declared_name(
    call: ast.Call | None,
    node: ast.ClassDef | ast.FunctionDef,
    spans: SpanFactory,
    diags: list[Diagnostic],
) -> tuple[str, str | None]:
    """The name and doc from a decorator, falling back to the class/function name."""
    name = node.name
    doc: str | None = None
    if call is None:
        return name, doc
    keywords = keyword_map(call, spans)
    if isinstance(keywords, Err):
        diags.extend(keywords.diagnostics.items)
        return name, doc
    if "name" in keywords.value:
        found = str_constant(keywords.value["name"])
        if found is None:
            diags.append(
                error("E-TYP-022", "'name' must be a string", spans.span(keywords.value["name"]))
            )
        else:
            name = found
    if "doc" in keywords.value:
        found = str_constant(keywords.value["doc"])
        if found is None:
            diags.append(
                error("E-TYP-023", "'doc' must be a string", spans.span(keywords.value["doc"]))
            )
        else:
            doc = found
    if doc is None and node.body and is_docstring(node.body[0]):
        doc_node = node.body[0]
        assert isinstance(doc_node, ast.Expr)
        assert isinstance(doc_node.value, ast.Constant)
        doc = str(doc_node.value.value)
    return name, doc


def routine_header(
    node: ast.FunctionDef,
    spans: SpanFactory,
) -> CompileResult[tuple[str, Language, str | None, bool]]:
    """The name, authoring language, doc and subroutine flag of a routine."""
    call = _decorator_call(node, "routine")
    diags: list[Diagnostic] = []
    name, doc = _declared_name(call, node, spans, diags)
    language = Language.ST
    subroutine = False
    if call is not None and call.keywords:
        keywords = keyword_map(call, spans)
        if isinstance(keywords, Err):
            return keywords
        language_node = keywords.value.get("language")
        if language_node is not None:
            spelling = decorator_name(language_node)
            if spelling is None or spelling not in LANGUAGE_BY_NAME:
                return Err(
                    DiagnosticSet(
                        (
                            error(
                                "E-TYP-024",
                                f"unknown routine language '{spelling}'",
                                spans.span(language_node),
                                "use LD, ST, FBD, SFC or IL",
                            ),
                        )
                    )
                )
            language = LANGUAGE_BY_NAME[spelling]
        subroutine_node = keywords.value.get("subroutine")
        if subroutine_node is not None:
            if (
                isinstance(subroutine_node, ast.Constant)
                and isinstance(subroutine_node.value, bool)
            ):
                subroutine = subroutine_node.value
            else:
                diags.append(
                    error(
                        "E-TYP-099",
                        "routine subroutine= must be True or False",
                        spans.span(subroutine_node),
                    )
                )
    if diags:
        return Err(DiagnosticSet(tuple(diags)))
    return Ok((name, language, doc, subroutine))


def _io_binding(
    keywords: Mapping[str, ast.expr],
    spans: SpanFactory,
    diags: list[Diagnostic],
    node: ast.AST,
) -> IoBinding | None:
    """Exactly one channel keyword, named for the constructor's direction."""
    channels = {k: v for k, v in keywords.items() if k in _CHANNEL_KEYWORDS}
    if len(channels) != 1:
        diags.append(
            error(
                "E-TYP-034",
                "an I/O tag needs exactly one channel",
                spans.span(node),
                "write INPUT(di=0) or OUTPUT(do=1)",
            )
        )
        return None
    (word, value_node), = channels.items()
    channel = int_constant(value_node)
    if channel is None:
        diags.append(
            error(
                "E-TYP-038",
                f"channel '{word}' must be a whole number",
                spans.span(value_node),
            )
        )
        return None
    return IoBinding(kind=_CHANNEL_KEYWORDS[word], channel=channel)


def _annotation_type(
    node: ast.expr,
    spans: SpanFactory,
    diags: list[Diagnostic],
) -> IecType | None:
    """The IEC type an annotation names, including one array type.

    The validator has already checked that a subscript has the
    ``ARRAY[NAME, LENGTH]`` shape; this checks the names and values against the
    type table.
    """
    if isinstance(node, ast.Subscript):
        return _array_type(node, spans, diags)
    name = decorator_name(node)
    iec_type = TYPE_BY_NAME.get(name or "")
    if iec_type is None:
        diags.append(
            error(
                "E-TYP-035",
                f"'{name}' is not an IEC 61131-3 type",
                spans.span(node),
                "use BOOL, SINT, INT, DINT, LINT, USINT, UINT, UDINT, ULINT, "
                "REAL, LREAL, TIME, STRING or ARRAY[INT, N]",
            )
        )
    return iec_type


def _array_type(
    node: ast.Subscript,
    spans: SpanFactory,
    diags: list[Diagnostic],
) -> ArrayType | None:
    """``ARRAY[ELEMENT, LENGTH]`` with an integer element and a sane length."""
    if not (isinstance(node.slice, ast.Tuple) and len(node.slice.elts) == 2):
        diags.append(
            error(
                "E-TYP-042",
                "an array type is ARRAY[ELEMENT, LENGTH]",
                spans.span(node),
                "write 'values: ARRAY[INT, 4] = INTERNAL(...)'",
            )
        )
        return None
    element_node, length_node = node.slice.elts
    element_name = decorator_name(element_node)
    element = TYPE_BY_NAME.get(element_name or "")
    if element is None or not (
        isinstance(element, BoolType)
        or (isinstance(element, NumType) and element.is_integer)
    ):
        diags.append(
            error(
                "E-TYP-042",
                "an array's element type must be BOOL or an integer IEC type",
                spans.span(element_node),
                "write ARRAY[INT, N] for a word array or ARRAY[BOOL, N] for "
                "a bit array",
            )
        )
        return None
    length = literal_constant(length_node)
    if not isinstance(length, int) or isinstance(length, bool) or length <= 0:
        diags.append(
            error(
                "E-TYP-042",
                "an array length must be a positive whole number",
                spans.span(length_node),
            )
        )
        return None
    limit = 4096 if isinstance(element, BoolType) else 256
    if length > limit:
        diags.append(
            error(
                "E-TYP-042",
                f"an array of {length} elements is too long",
                spans.span(length_node),
                "a BOOL array holds at most 4096 bits; an integer array at "
                "most 256 words",
            )
        )
        return None
    return ArrayType(element, length)


def _tag_from_annotation(
    node: ast.AnnAssign,
    scope: Scope,
    spans: SpanFactory,
    diags: list[Diagnostic],
) -> Tag | None:
    if not isinstance(node.target, ast.Name):
        diags.append(
            error(
                "E-TYP-025",
                "a tag declaration must be a plain name",
                spans.span(node.target),
            )
        )
        return None
    name = node.target.id
    if not is_iec_identifier(name):
        diags.append(
            error(
                "E-TYP-020",
                f"'{name}' is not a legal IEC 61131-3 identifier",
                spans.span(node.target),
                "a name starts with a letter or underscore and is not a reserved word",
            )
        )
        return None
    if node.value is None:
        diags.append(
            error(
                "E-TYP-033",
                f"tag '{name}' has no declaration",
                spans.span(node),
                "every tag is declared with INPUT(), OUTPUT(), INTERNAL(), "
                "RETAIN(), TIMER(), COUNTER() or INSTANCE()",
            )
        )
        return None

    annotation = decorator_name(node.annotation)
    constructor = _call_name(node.value)
    if constructor is None:
        diags.append(
            error(
                "E-TYP-033",
                f"tag '{name}' has no declaration",
                spans.span(node.value),
                "declare it with INPUT(), OUTPUT(), INTERNAL() or RETAIN()",
            )
        )
        return None
    assert isinstance(node.value, ast.Call)
    value = node.value
    keywords = keyword_map(value, spans)
    if isinstance(keywords, Err):
        diags.extend(keywords.diagnostics.items)
        return None

    if annotation in FB_PARAMS:
        return _fb_instance_tag(node, value, name, annotation, keywords.value, scope, spans, diags)

    iec_type = _annotation_type(node.annotation, spans, diags)
    if iec_type is None:
        return None
    if constructor not in _TAG_CONSTRUCTORS:
        diags.append(
            error(
                "E-TYP-039",
                f"'{constructor}' cannot declare a {annotation} tag",
                spans.span(node.value),
                "use INPUT(), OUTPUT(), INTERNAL() or RETAIN()",
            )
        )
        return None

    kind = _KIND_BY_CONSTRUCTOR[constructor]
    if isinstance(iec_type, ArrayType) and kind in (TagKind.INPUT, TagKind.OUTPUT):
        diags.append(
            error(
                "E-TYP-043",
                "an array tag must be INTERNAL or RETAIN",
                spans.span(node.annotation),
                "an I/O channel is one scalar point; declare the array as "
                "INTERNAL and copy the input into an element",
            )
        )
        return None

    io: IoBinding | None = None
    if kind in (TagKind.INPUT, TagKind.OUTPUT):
        io = _io_binding(keywords.value, spans, diags, node.value)
    elif any(k in _CHANNEL_KEYWORDS for k in keywords.value):
        diags.append(
            error(
                "E-TYP-040",
                f"'{constructor}' takes no I/O channel",
                spans.span(node.value),
                "channels belong to INPUT and OUTPUT tags",
            )
        )
        return None

    initial = None
    if "initial" in keywords.value:
        initial_node = keywords.value["initial"]
        initial = _initial_value(initial_node, iec_type, spans, diags)

    doc = None
    if "doc" in keywords.value:
        doc = str_constant(keywords.value["doc"])

    return Tag(
        name=name,
        type=iec_type,
        kind=kind,
        scope=scope,
        io=io,
        initial=initial,
        doc=doc,
        span=spans.span(node),
    )


def _initial_value(
    node: ast.expr,
    iec_type: IecType,
    spans: SpanFactory,
    diags: list[Diagnostic],
) -> InitialValue | None:
    """A literal initial value, checked against the type it initialises.

    Both halves matter. The first refuses a value that is not a literal at all: a
    PLC's initial values are fixed at download time. The second refuses a literal
    the declared type cannot hold — `BOOL(initial=3)`, `INT(initial='x')`,
    `TIME(initial=250.5)` and `INT(initial=40000)` are all type errors that used
    to compile and then reach a generator as text no controller can accept. The
    check uses `literal_fits`, the same rule the assignment path applies to a
    literal, so a value accepted here is one the type can represent.

    An array's initial value is a tuple or list with exactly one literal per
    element; each element is checked against the element type by the same rule.
    """
    if isinstance(iec_type, ArrayType):
        return _array_initial_value(node, iec_type, spans, diags)
    value = literal_constant(node)
    if value is not None:
        if not literal_fits(value, iec_type):
            diags.append(
                error(
                    "E-TYP-041",
                    f"{value!r} is not a valid initial value for a tag of type "
                    f"{iec_type.name}",
                    spans.span(node),
                    "give a literal this type can hold, or drop the initial",
                )
            )
            return None
        return value
    diags.append(
        error(
            "E-TYP-041",
            f"initial value for a {iec_type.name} tag must be a literal",
            spans.span(node),
            "a PLC's initial values are fixed at download time",
        )
    )
    return None


def _array_initial_value(
    node: ast.expr,
    iec_type: ArrayType,
    spans: SpanFactory,
    diags: list[Diagnostic],
) -> tuple[bool | int | float | str, ...] | None:
    """One literal per array element, in the array's element type."""
    if not isinstance(node, (ast.Tuple, ast.List)):
        diags.append(
            error(
                "E-TYP-041",
                f"initial value for an array tag must be a tuple or list of "
                f"{iec_type.length} values",
                spans.span(node),
                "write initial=(0, 0, 0, 0), or drop the initial",
            )
        )
        return None
    if len(node.elts) != iec_type.length:
        diags.append(
            error(
                "E-TYP-041",
                f"an array of {iec_type.length} needs {iec_type.length} initial "
                f"values, got {len(node.elts)}",
                spans.span(node),
                "give exactly one value per element",
            )
        )
        return None
    values: list[bool | int | float | str] = []
    for element in node.elts:
        value = literal_constant(element)
        if value is None or not literal_fits(value, iec_type.element):
            shown = value if value is not None else ast.unparse(element)
            diags.append(
                error(
                    "E-TYP-041",
                    f"{shown!r} is not a valid initial value for an element of "
                    f"{iec_type.name}",
                    spans.span(element),
                    "give a literal this element type can hold",
                )
            )
            return None
        values.append(value)
    return tuple(values)


def _fb_instance_tag(
    node: ast.AnnAssign,
    value: ast.Call,
    name: str,
    fb_name: str,
    keywords: Mapping[str, ast.expr],
    scope: Scope,
    spans: SpanFactory,
    diags: list[Diagnostic],
) -> Tag | None:
    if scope is not Scope.PROGRAM:
        diags.append(
            error(
                "E-SYN-044",
                f"function-block instance '{name}' must live inside a @plc_program class",
                spans.span(node),
                "IEC scopes an instance to its POU; move the declaration into the class body",
            )
        )
        return None

    constructor, preset_kind = FB_DECLARATION[fb_name]
    if _call_name(value) != constructor:
        diags.append(
            error(
                "E-TYP-042",
                f"a {fb_name} instance is declared with {constructor}()",
                spans.span(value),
                f"write {name}: {fb_name} = {constructor}(...)",
            )
        )
        return None

    initial: InitialValue | None = None
    if preset_kind == "none":
        if keywords:
            diags.append(
                error(
                    "E-TYP-037",
                    f"INSTANCE() takes no arguments (found '{next(iter(keywords))}')",
                    spans.span(value),
                )
            )
            return None
    else:
        preset_node = keywords.get("preset")
        if preset_node is None:
            diags.append(
                error(
                    "E-TYP-036",
                    f"a {fb_name} instance needs a preset",
                    spans.span(value),
                    f"write {constructor}(preset=...)",
                )
            )
            return None
        if preset_kind == "time":
            if not isinstance(preset_node, ast.Call) or _call_name(preset_node) != "TIME":
                diags.append(
                    error(
                        "E-TYP-043",
                        f"a {fb_name} preset is a TIME",
                        spans.span(preset_node),
                        "write TIMER(preset=TIME(s=5))",
                    )
                )
                return None
            parsed = parse_time_literal(preset_node, spans)
            if isinstance(parsed, Err):
                diags.extend(parsed.diagnostics.items)
                return None
            initial = TimerPreset(ns=parsed.value)
        else:
            amount = int_constant(preset_node)
            if amount is None:
                diags.append(
                    error(
                        "E-TYP-036",
                        f"a {fb_name} preset is a whole number",
                        spans.span(preset_node),
                        f"write {constructor}(preset=100)",
                    )
                )
                return None
            initial = CounterPreset(value=amount)

    return Tag(
        name=name,
        type=FbInstanceType(fb_name, params=FB_PARAMS[fb_name]),
        kind=TagKind.INTERNAL,
        scope=scope,
        io=None,
        initial=initial,
        doc=str_constant(keywords["doc"]) if "doc" in keywords else None,
        span=spans.span(node),
    )


def _collect_tags(
    body: list[ast.stmt],
    scope: Scope,
    spans: SpanFactory,
    diags: list[Diagnostic],
) -> tuple[Tag, ...]:
    tags: list[Tag] = []
    seen: set[str] = set()
    for stmt in body:
        if not isinstance(stmt, ast.AnnAssign):
            continue
        tag = _tag_from_annotation(stmt, scope, spans, diags)
        if tag is None:
            continue
        if tag.name in seen:
            diags.append(
                error(
                    "E-TYP-021",
                    f"'{tag.name}' is declared twice in the same scope",
                    spans.span(stmt),
                )
            )
            continue
        seen.add(tag.name)
        tags.append(tag)
    return tuple(tags)


def _report_channel_clashes(
    tags: Iterable[tuple[str, Tag]], diags: list[Diagnostic]
) -> None:
    """Two tags may not claim one controller channel.

    The IR asserts this too, but the user wrote it, so it is a diagnostic — the
    same boundary the collector already draws for a duplicate tag or POU name.
    Tags arrive as ``(qualified path, tag)`` pairs rather than bare tags: two
    tags in different POUs may share a short name, and a clash between them must
    not read as one tag claiming a channel twice.
    """
    claimed: dict[tuple[IoKind, int], str] = {}
    for path, tag in tags:
        if tag.io is None:
            continue
        key = (tag.io.kind, tag.io.channel)
        first = claimed.setdefault(key, path)
        if first != path:
            diags.append(
                error(
                    "E-TYP-096",
                    f"{tag.io.kind} channel {tag.io.channel} is claimed by both "
                    f"'{first}' and '{path}'",
                    tag.span,
                    "give each tag its own channel",
                )
            )


def collect_declarations(
    tree: ast.Module,
    spans: SpanFactory,
) -> CompileResult[Declarations]:
    """Walk a parsed DSL module and build its tags and POUs."""
    diags: list[Diagnostic] = []
    controller_tags = _collect_tags(tree.body, Scope.CONTROLLER, spans, diags)

    pous: list[PouDecl] = []
    pou_names: set[str] = set()
    for stmt in tree.body:
        if not isinstance(stmt, ast.ClassDef):
            continue
        # Accept both `@plc_program` and `@plc_program(name=..., doc=...)`.
        if not any(decorator_name(d) == "plc_program" for d in stmt.decorator_list):
            # Undecorated classes already produced E-SYN-013 in the validator.
            continue
        call = _decorator_call(stmt, "plc_program")
        name, doc = _declared_name(call, stmt, spans, diags)
        if not is_iec_identifier(name):
            diags.append(
                error(
                    "E-TYP-020",
                    f"'{name}' is not a legal IEC 61131-3 identifier",
                    spans.span(stmt),
                    "a name starts with a letter or underscore and is not a reserved word",
                )
            )
            continue
        if name in pou_names:
            diags.append(
                error("E-TYP-026", f"POU '{name}' is declared twice", spans.span(stmt))
            )
            continue
        pou_names.add(name)
        if not any(_is_routine(s) for s in stmt.body):
            diags.append(
                error(
                    "E-TYP-027",
                    f"program '{name}' has no routines",
                    spans.span(stmt),
                    "add at least one '@routine'-decorated method",
                )
            )
        pous.append(
            PouDecl(
                name=name,
                doc=doc,
                node=stmt,
                tags=_collect_tags(stmt.body, Scope.PROGRAM, spans, diags),
            )
        )

    # One pass over every tag in the project, exactly as ``Project.all_tags``
    # walks them: a channel is a controller resource, so a clash between a
    # module-level tag and a program-level one is the same defect as two
    # module-level tags colliding.
    every_tag: list[tuple[str, Tag]] = [(tag.name, tag) for tag in controller_tags]
    every_tag += [
        (f"{decl.name}.{tag.name}", tag) for decl in pous for tag in decl.tags
    ]
    _report_channel_clashes(every_tag, diags)

    if diags:
        return Err(DiagnosticSet(tuple(diags)))
    return Ok(Declarations(controller_tags=controller_tags, pous=tuple(pous)))


def _is_routine(stmt: ast.stmt) -> bool:
    return isinstance(stmt, ast.FunctionDef) and any(
        decorator_name(d) == "routine" for d in stmt.decorator_list
    )
