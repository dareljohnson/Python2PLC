"""The `.L5X` document, built as text and checked with `ElementTree`.

Hand-written XML rather than a library, for this cycle's reason: the escaping
rules this format actually needs are three, they are here in three functions, and
a serializer's defaults would have to be configured away one at a time —
`ExportDate` would appear, attributes would be sorted differently between
versions, and CDATA would be escaped rather than carried.

**Total.** Nothing here can fail for a user's reason: every user-facing failure
was `negotiate`'s, so a failure in here is an `E-IR` bug. The one exception is
deliberate and loud — the document is parsed by `ElementTree` before it is
returned, so a writer bug that produces malformed XML raises here rather than
producing a file that will not import.

**Deterministic.** No dates, no addresses, no set iteration. Two runs on two
machines produce the same bytes, which is what the corpus's goldens compare.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections.abc import Mapping, Sequence

from ...ir.program import (
    CounterPreset,
    Pou,
    Project,
    Routine,
    Tag,
    TagKind,
    TimerPreset,
)
from ...ir.types import (
    ArrayType,
    BoolType,
    FbInstanceType,
    IecType,
    NumType,
    StringType,
    TimeType,
)
from ..base import ControllerFacts
from .capabilities import identifier
from .dialect import duration_ticks

SCHEMA_REVISION = "1.0"
SOFTWARE_REVISION = "30.00"

# ── The structures a block instance becomes ──────────────────────────────────
#
# The structured-text instructions RM003K documents take a function-block
# instance, and the manual names its type in the operand table: a TONR is an
# `FBD_TIMER` (p.116), a CTUD an `FBD_COUNTER` (p.136), an OSRI an `FBD_ONESHOT`
# (p.96). Those are the tag's `DataType` here. They are not AOIs, so no
# `<AddOnInstructionDefinitions>` section is needed.
#
# `STRUCT_MEMBERS` is a structure's member set as the manual's own parameter
# table gives it (RM003K pp.116-117, 136-137, 96-97, 99-100), with each member's
# declared type. The dialect's `MEMBERS` maps the few members our IR reads onto
# these names (`Q` -> `DN`, `CV` -> `ACC`, an edge's `Q` -> `OutputBit`); the
# members it cannot map (`ET`, `QU`, `QD`) are refused by name in the pack's
# table instead.
#
# **Only `PRE` is written as an initial value.** `_timer_structure` and
# `_counter_structure` each emit one `DataValueMember`, because an initial value
# carries a preset and nothing else: `EN`, `TT`, `DN`, `ACC` and the counters'
# status bits are values the instruction computes. The preset is also assigned in
# the routine by the dialect's `prologue`; the two are the same count from
# `duration_ticks`, so they cannot disagree.
#
# The member *order* here is the manual's input-parameter order, not the order of
# its decorated example. Only one member is written, so no order reaches the
# document today; a future task that writes more takes the order from the table,
# not from this dict.

STRUCT_TYPES: Mapping[str, str] = {
    "TON": "FBD_TIMER",
    "TOF": "FBD_TIMER",
    "TP": "FBD_TIMER",
    "CTU": "FBD_COUNTER",
    "CTD": "FBD_COUNTER",
    "CTUD": "FBD_COUNTER",
    "R_TRIG": "FBD_ONESHOT",
    "F_TRIG": "FBD_ONESHOT",
}

STRUCT_MEMBERS: Mapping[str, Mapping[str, str]] = {
    # member name -> the Logix data type it holds. The FBD_TIMER and FBD_COUNTER
    # rows are RM003K's parameter tables (pp.116-117 and 136-137), the same tables
    # the dialect's `INVOCATIONS` settings and `MEMBERS` read. FBD_ONESHOT is
    # pp.96-97 and 99-100. Only `PRE` is written as an initial value; the rest
    # are status the instruction computes or defaults the controller supplies.
    "FBD_TIMER": {
        "EnableIn": "BOOL",
        "TimerEnable": "BOOL",
        "PRE": "DINT",
        "Reset": "BOOL",
        "EnableOut": "BOOL",
        "ACC": "DINT",
        "EN": "BOOL",
        "TT": "BOOL",
        "DN": "BOOL",
    },
    "FBD_COUNTER": {
        "EnableIn": "BOOL",
        "CUEnable": "BOOL",
        "CDEnable": "BOOL",
        "PRE": "DINT",
        "Reset": "BOOL",
        "EnableOut": "BOOL",
        "ACC": "DINT",
        "CU": "BOOL",
        "CD": "BOOL",
        "DN": "BOOL",
        "OV": "BOOL",
        "UN": "BOOL",
    },
    "FBD_ONESHOT": {
        "EnableIn": "BOOL",
        "InputBit": "BOOL",
        "EnableOut": "BOOL",
        "OutputBit": "BOOL",
    },
}


# ── Text ─────────────────────────────────────────────────────────────────────

_ATTRIBUTE_ESCAPES = {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}


def _escape(text: str) -> str:
    """A string as an XML attribute value.

    Single quotes are left alone: this writer only ever quotes with `"`, so
    escaping `'` would add noise to every diff for no reader's benefit.
    """
    return "".join(_ATTRIBUTE_ESCAPES.get(character, character) for character in text)


def _cdata(text: str) -> str:
    """Text as CDATA, split so a literal `]]>` cannot end the section early.

    The split inserts `]]]]><![CDATA[>`, which is the standard trick and the one
    the manual's own `$$` escape table (E1, p.40-41) is a different answer to.
    Both work; this one keeps the text byte-identical, which the goldens read.
    """
    return f"<![CDATA[{text.replace(']]>', ']]]]><![CDATA[>')}]]>"


def _attribute(name: str, value: object) -> str:
    """One `Name="value"`, or nothing at all for `None`.

    The omission is the point: §6 leaves `ProcessorType` out rather than filling
    it, and this is the function that decides that by never being called.
    """
    return "" if value is None else f' {name}="{_escape(str(value))}"'


def _data_type(iec: IecType) -> tuple[str, int | None]:
    """A tag's `DataType`, and its `Dimensions` when it is an array.

    §7's table, in one place. `TimeType` becomes `DINT` because Logix has no
    TIME tag; `negotiate` has already warned with `W-CAP-012`, so this is the
    spelling of a decision rather than the decision.
    """
    if isinstance(iec, ArrayType):
        inner, _ = _data_type(iec.element)
        return inner, iec.length
    if isinstance(iec, BoolType):
        return "BOOL", None
    if isinstance(iec, TimeType):
        return "DINT", None
    if isinstance(iec, StringType):
        return "STRING", None
    if isinstance(iec, NumType):
        return iec.type_name, None
    if isinstance(iec, FbInstanceType):
        return STRUCT_TYPES[iec.fb_name], None
    raise AssertionError(f"no L5X data type for {iec!r}")


def _value_element(iec: IecType, value: object, tag_name: str) -> str:
    """One `<DataValue>`, `<DataValueMember>`, `<Array>` or `<Structure>`.

    `Radix` is deliberately absent: §7 calls it a display preference. The
    manual's own examples carry `Radix="Decimal"`, so if a controller is ever
    found to require it, this is the one function that changes.

    `value` arrives as `object` because the IR holds an initial value as one,
    and each branch narrows it to the shape its type needs. The array branch's
    `isinstance` is not decoration: without it `enumerate` is handed an `object`
    and the check that would have caught a malformed IR is a `# type: ignore`
    instead.

    The last branch renders one leaf, and a `TIME`'s value does not go into it
    raw: `_value_text` sends it — a scalar's or an array element's, which is why
    the element loop below calls the same function rather than `_escape` directly
    — through `duration_ticks` first. §7's row writes a TIME tag as
    `DataType="DINT"` in whole milliseconds while the IR holds nanoseconds, so the
    raw value would be the wrong number in the file, by a factor of the target's
    time base. The *count* was never owed a spelling: `duration_ticks` reads
    `CAPABILITIES.time_base_ns` and answers in every world — the same reasoning
    that makes a TIMER's `PRE` a known fact rather than a refusal.
    """
    data_type, _ = _data_type(iec)
    if isinstance(value, TimerPreset):
        return _timer_structure(value)
    if isinstance(value, CounterPreset):
        return _counter_structure(value)
    if isinstance(iec, ArrayType):
        if not isinstance(value, Sequence):
            raise AssertionError(
                f"{tag_name} is an array of {iec.length} and its value is "
                f"{value!r}; an array's initial value is a sequence"
            )
        elements = "".join(
            f'<Element Index="[{index}]" Value="{_value_text(iec.element, item)}"/>'
            for index, item in enumerate(value)
        )
        return f'<Array DataType="{data_type}" Dimensions="{iec.length}">{elements}</Array>'
    return f'<DataValue DataType="{data_type}" Value="{_value_text(iec, value)}"/>'


def _value_text(iec: IecType, value: object) -> str:
    """One leaf value, escaped, in the units the target writes it in.

    `_data_type` decides the *type* a value is written as and this decides the
    *number*; they disagree for exactly one type, and this is the function that
    settles it. §7 retypes a TIME tag to `DINT` **milliseconds** while the IR
    holds a TIME in nanoseconds (`sim/memory.py`), so a TIME's value goes through
    `duration_ticks` — the plan's one rounding rule, and literally the call
    `negotiate` makes to compute the count `W-CAP-011` announces. Scalar and array
    element alike: every element of an `ARRAY[0..3] OF TIME` is a `DINT` count of
    milliseconds too, and `_data_type` already recurses to `DINT` for them.

    The narrowing is deliberate, and it is the whole of what this function
    decides: a TIME whose value **is** an integer of nanoseconds is converted, and
    nothing else is. It is not a guard on the shape of a value, and it cannot be,
    because this function is also reachable from a hand-built `Project` that no
    frontend checked. Through the compiler, the wrong shapes no longer arrive:
    `frontend/symbols.py` compares an initial literal against the declared type
    and refuses one that cannot be an initial for it (`E-TYP-041`), so a TIME tag
    carrying a string or a float is a diagnostic rather than a document. The
    writer still renders whatever it is handed rather than raising, because
    `write` is total by contract and a raise here would be this project's bug
    escaping `build_target`.
    """
    if isinstance(iec, TimeType) and isinstance(value, int) and not isinstance(value, bool):
        return _escape(_render(duration_ticks(value)))
    return _escape(_render(value))


def _render(value: object) -> str:
    """A leaf value as the manual writes it.

    Booleans are the reason this exists: p.41 records that L5X writes `true` and
    `false` where L5K writes `1` and `0`, and that difference would be silent if
    the two formats shared a serializer.
    """
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _timer_structure(preset: TimerPreset) -> str:
    """A TIMER's initial value: the preset in whole milliseconds, bits clear.

    `PRE` is milliseconds because the target's base is (§7), which is the same
    unit `duration_ticks` counts in — so the preset is converted by the pack's
    one rounding rule rather than by a division of this function's own. A floor
    here would put 1 in the file while `W-CAP-011` announced 2_000_000 ns for
    the same preset; `test_the_preset_is_written_where_the_warning_rounds` is
    what fails if this ever becomes a second decision.
    """
    member = "PRE"
    pre_type = STRUCT_MEMBERS["FBD_TIMER"][member]
    return (
        '<Structure DataType="FBD_TIMER">'
        f'<DataValueMember Name="{member}" DataType="{pre_type}" '
        f'Value="{duration_ticks(preset.ns)}"/>'
        "</Structure>"
    )


def _counter_structure(preset: CounterPreset) -> str:
    """A COUNTER's initial value: the preset, bits clear.

    `PRE` is a count rather than a duration: `CounterPreset.value` is already in
    the unit the controller counts in, and `negotiate` files a counter preset
    under no `TimeUse` at all, so this is the one preset `duration_ticks` must
    not round. The member's name is the table's key — a counter's `PRE` is
    inferred from the timer's shape rather than cited, and the table's comment
    above says which half of it is which — so the name written into `Name` and
    the name whose DataType is read beside it are one string, and a counter and a
    timer take their preset member from one table.
    """
    member = "PRE"
    pre_type = STRUCT_MEMBERS["FBD_COUNTER"][member]
    return (
        '<Structure DataType="FBD_COUNTER">'
        f'<DataValueMember Name="{member}" DataType="{pre_type}" '
        f'Value="{preset.value}"/>'
        "</Structure>"
    )


def _tag(tag: Tag, facts: ControllerFacts | None = None) -> str:
    """One `<Tag>` with its `<Description>` and its `<Data>`.

    A tag whose logical channel the user mapped to a chassis address is an
    **alias**: `TagType="Alias"` and `AliasFor="Local:1:I.Data.0"`. It has no
    `<Data>` of its own, because its value is the target tag's, and its
    description is just the author's doc rather than the unbound-tag note.
    """
    data_type, dimensions = _data_type(tag.type)
    alias = _alias_for(tag, facts)
    attributes = (
        _attribute("Name", identifier(tag.name))
        + _attribute("TagType", "Alias" if alias is not None else "Base")
        + _attribute("AliasFor", alias)
        + _attribute("DataType", data_type)
        + _attribute("Dimensions", dimensions)
        + _attribute("Radix", None)  # §7: a display preference, omitted
        + _attribute("Constant", "true" if tag.kind is TagKind.CONST else "false")
        + _attribute("ExternalAccess", "Read/Write")
    )
    body = _description(_described(tag, alias is not None))
    if alias is not None:
        return f"<Tag{attributes}>{body}</Tag>"
    if tag.initial is not None:
        body += f'<Data Format="Decorated">{_value_element(tag.type, tag.initial, tag.name)}</Data>'
    else:
        body += '<Data Format="Decorated"/>'
    return f"<Tag{attributes}>{body}</Tag>"


def _alias_for(tag: Tag, facts: ControllerFacts | None) -> str | None:
    """The chassis address the user supplied for this tag's logical channel."""
    if facts is None or facts.io_aliases is None or tag.io is None:
        return None
    return facts.io_aliases.get(f"{tag.io.kind.value}{tag.io.channel}")


def _described(tag: Tag, aliased: bool = False) -> str | None:
    """A tag's description: its own doc, and the I/O note when it has one.

    Two sentences, the doc first: a maintenance engineer reads the description to
    learn what the tag is *for*, so the note about where it should have been bound
    belongs after that and not before it. An aliased tag needs no such note — the
    binding is in its `AliasFor` attribute.
    """
    note = None if aliased else _io_note(tag)
    if note is None:
        return tag.doc
    return f"{tag.doc}\n{note}" if tag.doc else note


def _io_note(tag: Tag) -> str | None:
    """The channel a tag is bound to, for its description.

    §9's other half. The module and slot cannot be derived from a logical
    channel, so the tag is a plain base tag and the *intent* is recorded here —
    `W-CAP-013` says the same thing at build time, and a build log is not
    shipped with a controller. Six months later, the file is what a person has.
    """
    if tag.io is None:
        return None
    return (
        f"Bound to channel {tag.io.kind.value} {tag.io.channel}; emitted unbound"
        " - alias it to a module tag in Logix Designer"
    )


def _description(doc: str | None) -> str:
    """A `<Description>` in CDATA, or nothing when there is no text.

    An element with an empty CDATA section would be a description that says
    nothing, which reads as a claim; leaving it out says the same thing honestly.
    """
    return "" if not doc else f"<Description>{_cdata(doc)}</Description>"


def _line(number: int, text: str) -> str:
    """One `<Line Number="N">`. 0-based and contiguous, one per line of the text.

    §6's own sentence says "one element per non-empty line", which is not the rule
    this code implements and is not one it can: the numbering rule for N > 1 is
    §15's open item, and §6's word "non-empty" was never measured. What is
    implemented is one element per line *of the routine's text* — an interior
    blank line is an empty element rather than an absent one, so the text
    round-trips through the numbers — and §2 records the difference.
    """
    return f'<Line Number="{number}">{_cdata(text)}</Line>'


def _routine(routine: Routine, text: str) -> str:
    """One `<Routine Type="ST">`, its description, and its lines.

    The split is on the one separator `generators/st.py` actually emits. The
    terminating newline comes off first, because it separates the last line from
    nothing rather than starting a new line, so `split("\\n")` would manufacture an
    element for the empty string after it — every routine carried a phantom last
    `<Line>` numbered past its own text. A blank line *inside* the text is still an
    empty `<Line>` rather than a skipped one: dropping it would renumber every line
    after it, and the numbers are the file's record of which line is which.

    `str.splitlines()` is deliberately not used: it also splits on `U+0085`,
    `U+2028` and `U+2029`, which are ordinary characters in a string literal no
    rule in this project refuses. A user whose literal held one would get the
    character deleted from the document, with no diagnostic — a silent
    modification of their program. Splitting on `"\\n"` preserves it. An empty
    text has no lines at all, which the guard states rather than leaving to be
    discovered from `"".split("\\n")`'s one empty element.
    """
    body = text.removesuffix("\n")
    elements = (
        [] if not body else [_line(number, line) for number, line in enumerate(body.split("\n"))]
    )
    lines = "".join(elements)
    return (
        f'<Routine Name="{_escape(identifier(routine.name))}" Type="{routine.language.value}">'
        f"{_description(routine.doc)}"
        f"<STContent>{lines}</STContent>"
        "</Routine>"
    )


def _program(
    pou: Pou,
    texts: Mapping[tuple[str, str], str],
    facts: ControllerFacts | None = None,
) -> str:
    """One `<Program>`, its tags, its routines, and its main routine.

    `MainRoutineName` is the *first* routine in declaration order (§6): a
    program's task runs its main routine, and a program without the attribute
    imports and executes nothing. Declaration order is also the order the
    simulator runs routines in, so the two agree by construction.
    """
    attributes = (
        _attribute("Name", identifier(pou.name))
        + _attribute("MainRoutineName", identifier(pou.routines[0].name) if pou.routines else None)
    )
    tags = "".join(_tag(tag, facts) for tag in pou.tags)
    routines = "".join(
        _routine(routine, texts.get((pou.name, routine.name), "")) for routine in pou.routines
    )
    return (
        f"<Program{attributes}>"
        f"<Tags>{tags}</Tags>"
        f"<Routines>{routines}</Routines>"
        "</Program>"
    )


def _task(project: Project) -> str:
    """The one continuous task, scheduling every program in declaration order.

    §6: a program no task schedules does not run. `CONTINUOUS` is uppercase
    because the real exported file spells it that way (E2) where the manual's
    prose writes "Continuous" (E1) — the file is the artifact a product wrote.
    The manual allows one continuous task, so there is one, and it needs no
    `Rate`: that would force microseconds nothing in the IR knows.
    """
    scheduled = "".join(
        f'<ScheduledProgram Name="{_escape(identifier(pou.name))}"/>' for pou in project.pous
    )
    return (
        '<Task Name="MainTask" Type="CONTINUOUS" Priority="10">'
        f"<ScheduledPrograms>{scheduled}</ScheduledPrograms>"
        "</Task>"
    )


def document(
    project: Project,
    texts: Mapping[tuple[str, str], str],
    facts: ControllerFacts,
) -> str:
    """The whole document, as text. Total, pure, deterministic.

    `texts` is keyed by `(program name, routine name)` because a routine is what
    the document contains and two programs may each have a `latch`.

    `ProcessorType` appears only when `facts.processor` is set. §6: when it is
    absent the attribute is left out rather than filled with a plausible-looking
    controller the user may not own.

    The result is handed to `ElementTree.fromstring` before it is returned. That
    is not validation — there is no schema to validate against, per the notes —
    it is a bug catcher: a writer that emits malformed XML has produced a file
    that will not import, and it should fail here, in the pack's own test run,
    rather than in a controller.

    `ElementTree` rather than `defusedxml`, and the reason is narrow enough to
    write down: the only string this ever parses is the one this function built
    three lines earlier, out of values that went through `_escape` and `_cdata`.
    There is no untrusted input on this path, so there is no entity-expansion
    surface to defend. **That stops being true the moment a reader exists** —
    cycle 3's `.L5X` reader parses a file the user supplies, and it must use
    `defusedxml.ElementTree` from its first line. The stdlib restriction here is
    a fact about this call site, not a decision about the project.
    """
    controller_attributes = (
        _attribute("Use", "Target")
        + _attribute("Name", identifier(project.name))
        + _attribute("ProcessorType", facts.processor or None)
    )
    tags = "".join(_tag(tag, facts) for tag in project.tags)
    programs = "".join(_program(pou, texts, facts) for pou in project.pous)
    text = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f"<RSLogix5000Content"
        f"{_attribute('SchemaRevision', SCHEMA_REVISION)}"
        f"{_attribute('SoftwareRevision', SOFTWARE_REVISION)}"
        f"{_attribute('TargetName', identifier(project.name))}"
        f"{_attribute('TargetType', 'Controller')}"
        f"{_attribute('ContainsContext', 'false')}>"
        f"<Controller{controller_attributes}>"
        f"<Tags>{tags}</Tags>"
        f"<Programs>{programs}</Programs>"
        f"<Tasks>{_task(project)}</Tasks>"
        "</Controller>"
        "</RSLogix5000Content>"
    )
    ET.fromstring(text)
    return text


def artifact_name(project: Project) -> str:
    """`<ControllerName>.L5X`, uppercase extension, as a Logix export is (§6).

    Sanitized, because the name inside the document is: a file whose name and
    whose `Name` attribute disagreed would be a file nobody can find by the name
    the controller calls it.
    """
    return f"{identifier(project.name)}.L5X"
