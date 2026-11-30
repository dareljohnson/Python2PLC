"""How Logix spells the parts of Structured Text that differ from IEC 61131-3.

Every entry in every table below carries the publication and the printed page it
was read from, and the pack's tests fail on an entry that does not — or on one
whose source says the row is *open*. Those tests are the design spec's §8 rule
("mapping by inference is not permitted") with teeth: a spelling nobody measured
cannot reach a document, and a construct nobody could settle is in the pack's
`REFUSALS` instead.

One rule decides a duration's value and one function applies it:
`duration_ticks` below, which is `quantize` on the target's base — the same call
`negotiate` makes to compute the value `W-CAP-011` announces. Everything that
writes a duration, body literal and timer preset alike, goes through it, so the
warning and the document cannot state two different numbers.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, TypeVar

from ...ir.needs import LiteralKind
from ...ir.program import CounterPreset, InitialValue, TimerPreset
from ..base import quantize
from .capabilities import CAPABILITIES, identifier

# The three tables `_lookup` reads are keyed alike but valued differently —
# `INVOCATIONS` holds `Invocation`, the rest hold `Spelling` — so the returned
# rule's type is the caller's to fix, not this module's to widen to `object`.
_Rule = TypeVar("_Rule")


@dataclass(frozen=True, slots=True)
class Spelling:
    """One construct's Logix spelling, and where it was read.

    ``source`` is a citation — a publication and a printed page — or the word
    ``open``, which no table may contain: an open row belongs in `REFUSALS`.
    """

    text: str
    source: str


@dataclass(frozen=True, slots=True)
class Invocation:
    """How one block is called, and which of our parameters set which member.

    RM003K's structured-text instructions take the structure tag and nothing
    else: ``TONR(timer);`` after ``timer.TimerEnable := …;`` (p.119). ``call_name``
    is that instruction's name, which is not always ours — ``TON`` is ``TONR``,
    ``CTU`` is ``CTUD``, ``R_TRIG`` is ``OSRI``. ``settings`` joins the two
    vocabularies: our parameter name on the left, the target member assigned
    before the call on the right.
    """

    call_name: str
    settings: Mapping[str, str]
    source: str


@dataclass(frozen=True, slots=True)
class Duration:
    """How a duration is *spelled*: the text, and where it was read.

    ``unit_ns`` is the unit of the number ``template`` prints — a fact about the
    spelling and nothing more. The number itself is not this dataclass's business:
    `duration_ticks` computes every count a document carries from
    `CAPABILITIES.time_base_ns`, the unit the controller stores and the unit
    `W-CAP-011` announces, so the two are one number by construction.
    `test_the_duration_unit_is_the_capability_time_base` holds the equality that
    construction implies: on every target today the spelled unit *is* the time
    base, and a target where it were not would fail that test loudly rather than
    write two numbers silently.

    `DURATION` being ``None`` means the target has no spelling for a TIME
    *literal in an expression*. It does not mean a preset cannot be written:
    RM003K's preset is a DINT count in milliseconds (p.116), which
    `duration_ticks` computes and `prologue` assigns as ``PRE`` before the call.
    A TIME value written in a routine body is still refused, by
    `Capabilities.unspellable_literals`, because no page evidences a ``T#…``
    literal for this target.
    """

    unit_ns: int
    template: str
    source: str


# The one place a character becomes the two-character combination PM007 p.13
# gives it, applied by `literal` to a string's contents before the `STRING` row
# supplies the quotes around them. It is written here rather than shared with
# `generators/dialect.py`'s IEC `string_literal`, because the two manuals' rules
# are not one rule and a helper both dialects called would be a single place for
# one of them to be wrong.
_ESCAPES: Mapping[str, str] = {
    "$": "$$",  # row 1
    "'": "$'",  # row 2
    "\n": "$N",  # row 4
    "\f": "$P",  # row 5
    "\r": "$R",  # row 6
    "\t": "$T",  # row 7
}


def _escape(text: str) -> str:
    """A string's contents, escaped by PM007 p.13's two-character table.

    Every branch is one of that table's rows — "Two-character combinations in
    character strings" (1756-PM007L p.13) — and there is one branch per row this
    project can produce: a dollar sign (row 1, `$$`, escaped at all because it
    introduces every other combination), a single quote (row 2, `$'`, which the
    page notes is valid only inside single-quoted string literals: the form this
    row writes, and the manual's own example for a string holding one is
    `'$''`), a newline (row 4, `$N`), a form feed (row 5, `$P`), a carriage
    return (row 6, `$R`) and a tabulator (row 7, `$T`).

    Row 3 (`$L` or `$I`, "line feed") is the table's other end-of-line spelling
    and no branch uses it: U+000A is written as row 4's `$N`, the spelling the
    tip under the table calls the implementation-independent way to define the
    end of a line. That is a **documented limitation** rather than a settled
    mapping, and it is recorded here rather than left to be rediscovered: which
    of the two rows a controller resolves U+000A to is unmeasured, and the
    sources in hand cannot settle it. The real exported file (test.L5X, E2)
    carries no `$` escape sequence anywhere, no STRING-typed `DataValueMember`
    and no comment of either form; its routines are RLL and its `DataValueMember`
    types are BOOL, DINT, INT, REAL and SINT. `$L` is no better evidenced than
    `$N`, and it is the row the page names "line feed" rather than "newline",
    which is the character U+000A is; if a later artifact shows a Logix string
    holding a line ending, this is the one branch to revisit.

    Anything else below `0x20`, and `0x7F`, takes the page's other rule for "a
    character representation with '$' and two hexadecimal characters" (`'$0A'`,
    its own example), spelled with uppercase digits. The predicate is written as
    those code points rather than as `str.isprintable()`, which answers a Python
    and Unicode question rather than the manual's: it calls U+00A0 unprintable,
    and U+00A0 is an ordinary character in a Logix string with no row of its own,
    so escaping it would write a `$A0` the controller reads as something else. A
    printable non-ASCII character, U+00E9 say, has no row either and passes
    through as it stands.
    """
    escaped: list[str] = []
    for char in text:
        if char in _ESCAPES:
            escaped.append(_ESCAPES[char])
        elif ord(char) < 0x20 or ord(char) == 0x7F:
            escaped.append(f"${ord(char):02X}")
        else:
            escaped.append(char)
    return "".join(escaped)


# ── The tables ───────────────────────────────────────────────────────────────
#
# `INVOCATIONS` and `MEMBERS` are keyed by our block name — the name in
# `dsl/stdlib.py`'s `FB_PARAMS` — and their texts are the manual's.
#
# 1756-RM003K (July 2008) is the manual that settles the instruction shape.
# Each of our blocks is mapped to the structured-text instruction the manual
# gives, which is not always the block's own name:
#
#   our block   the manual's ST instruction   where
#   TON         TONR                          p.116 (TON's ST form, p.104)
#   TOF         TOFR                          p.120 (TOF's ST form, p.108)
#   CTU         CTUD                          p.136 (CTU's ST form, p.128)
#   R_TRIG      OSRI                          p.96
#   F_TRIG      OSFI                          p.99
#
# The ST instruction takes the structure tag and nothing else. The enable and
# the other inputs are members assigned before the call — the manual's own
# examples are ``TONR_01.TimerEnable := limit_switch1; TONR(TONR_01);`` (p.119),
# ``CTUD_01.CUEnable := limit_switch1; CTUD(CTUD_01);`` (p.139) and
# ``OSRI_01.InputBit := limit_switch1; OSRI(OSRI_01);`` (p.98). That is what
# ``settings`` records, and it is the answer to the enable question: the enable
# is a member, and the instruction is not conditioned.
#
# The preset is not in `settings` because it is not a call argument in the IR: it
# lives on the declaration, and `prologue` writes it as ``instance.PRE`` (the
# parameter table's spelling, pp.116 and 136; the examples write ``.Preset`` and
# the notes record that conflict). The timer and counter members our IR reads are
# mapped below; the ones it cannot spell (`ET`, `QU`, `QD`) stay in `REFUSALS`.

INVOCATIONS: Mapping[str, Invocation] = {
    "TON": Invocation(
        call_name="TONR",
        settings={"IN": "TimerEnable", "PT": "PRE"},
        source="RM003K p.116; p.119",
    ),
    "TOF": Invocation(
        call_name="TOFR",
        settings={"IN": "TimerEnable", "PT": "PRE"},
        source="RM003K p.120; p.123",
    ),
    "CTU": Invocation(
        call_name="CTUD",
        settings={"CU": "CUEnable", "R": "Reset", "PV": "PRE"},
        source="RM003K p.136; p.139",
    ),
    "R_TRIG": Invocation(
        call_name="OSRI",
        settings={"CLK": "InputBit"},
        source="RM003K p.96; p.98",
    ),
    "F_TRIG": Invocation(
        call_name="OSFI",
        settings={"CLK": "InputBit"},
        source="RM003K p.99; p.101",
    ),
}

MEMBERS: Mapping[str, Mapping[str, Spelling]] = {
    # RM003K p.104/p.116-117: the TIMER/FBD_TIMER done bit is set when
    # `.ACC >= .PRE`, which is what IEC's `Q` means. `.ACC` itself is a DINT in
    # milliseconds, not the IEC `TIME` our `ET` carries, so `ET` stays refused.
    "TON": {"Q": Spelling("DN", "RM003K p.104; p.116")},
    "TOF": {"Q": Spelling("DN", "RM003K p.108; p.120")},
    # p.136-137: the FBD_COUNTER's `ACC` is the accumulated count and `DN` is
    # set when it is greater than or equal to `PRE`; those are IEC `CV` and `Q`.
    # `QU`/`QD` are comparisons, not the FBD `CU`/`CD` pins, and stay refused.
    "CTU": {
        "Q": Spelling("DN", "RM003K p.136"),
        "CV": Spelling("ACC", "RM003K p.136"),
    },
    # p.96/p.98 and p.99/p.101: the one-shot's output bit is true for one scan on
    # the watched edge, which is what `Q` means on either trigger.
    "R_TRIG": {"Q": Spelling("OutputBit", "RM003K p.96")},
    "F_TRIG": {"Q": Spelling("OutputBit", "RM003K p.99")},
}

# `CONVERSIONS` is keyed by the name the IR carries — the DSL name, the one
# `ir/needs.py` adds to a `Requirement`'s `functions` and the traversal hands to
# `Dialect.function` — and each text is that name as the target spells it. Two
# tests hold the two files together, one in each direction: a row here that
# `CAPABILITIES.functions` does not claim would never be reached, because
# `negotiate` refuses the call first, and a name the table claims with no row
# here would raise inside `function` on a program the pack promised to express.
#
# Two rows, and the other ten names in `STD_FUNCTIONS` are refused by name rather
# than spelled here: the six `TO_*` conversions go on the notes' open conversion
# row ("no conversion function is documented" — `TO_INT`, `INT(` and `REAL(` are
# 0 despaced occurrences in PM007 and the word "convert" does not occur in it at
# all), and `MIN`, `MAX`, `LIMIT` and `SEL` are measured absent from ST
# (`MIN(`, `MAX(` and `LIMIT(` are 0 occurrences raw and despaced in both
# manuals, and `SEL(`'s single hit is inside `ESEL(ESEL_tag)`).
#
# Both surviving rows are read from two places, and the two agree. PM007 p.15's
# arithmetic function table is where the names are documented as functions with
# an operand (`ABS(numeric_expression)`, `SQRT(numeric_expression)`), and
# RM014D's own ST instruction table carries the same two names in an ST statement
# — `dest:=ABS(source);` on p.291, `dest:=SQRT(source);` on p.299. The
# `dest :=` in those rows is the assignment the statement wraps the call in, not
# part of the function's spelling: `function` returns the call and the traversal
# writes the assignment.
CONVERSIONS: Mapping[str, Spelling] = {
    "ABS": Spelling("ABS", "RM014D p.291; PM007 p.15"),
    "SQRT": Spelling("SQRT", "RM014D p.299; PM007 p.15"),
}

# Four rows, and the fifth kind is refused rather than spelled: `TIME` has no
# literal in this world, so `CAPABILITIES.unspellable_literals` holds it and
# `negotiate` refuses a duration written in an expression before the dialect is
# reached. That partition is asserted — `LITERALS` and `unspellable_literals`
# split the five kinds with nothing in both and nothing in neither — so a row
# added here for a refused kind, or a kind left in neither, fails by name.
#
# Each text is a `str.format` template and the rendered value is what `literal`
# passes in, so a row supplies the *shape* and never the value. `BOOL` is the
# clearest case: the notes' row is `1` / `0` (PM007 p.14, "an expression that
# produces the BOOL value of 1 (true) or 0 (false)", p.16 "True → 1", "False →
# 0"; RM014D p.298's ST table, `data_bit:=1;` and `data_bit:=0;`), and `literal`
# renders which of the two it is.
#
# `NUMBER` and `REAL` are the two numeric families, and the manual documents only
# the first one's grammar: PM007 p.13's "Integer literals" table gives the
# suffixes (`None` → DINT, `L` → LINT, `U` → UDINT, `UL` → ULINT) with each one's
# range, so a bare integer with no suffix is a DINT and is what `str(value)`
# renders.
#
# `REAL` is the one row in this file whose evidence is *thinner than the row
# looks*, and it is recorded here rather than left for a reader to assume: no
# page in either manual prints a floating-point *literal*. PM007's literal
# sections (pp.12-14) cover character strings and integer suffixes only — the
# same measurement that leaves `TIME` open — and RM014D's ST table (pp.291-300)
# shows `0` and `1` and no decimal point anywhere. What the sources do print is a
# REAL *value*, and all three agree on its shape: a decimal point with a digit
# either side. The real file a product exported carries
# `<DataValueMember Name="DayOW1" DataType="REAL" Radix="Float" Value="6.2"/>`
# (test.L5X, E2), RM014D's tag-initial-value example writes a REAL tag's value as
# `0.0` (p.176), and the radix table's Float display option is `15.0` (p.41).
# The row is kept because the alternative is worse rather than safer: `REAL` is in
# `CAPABILITIES.types` and not in `unspellable_literals`, so a program with
# `speed := 1.5` is one the pack claims to express, and an absent row would make
# `literal` raise a traceback inside a target that promised it. Two things that
# row does *not* settle, and neither is this task's to guess at: the exponential
# form (RM014D p.41 prints `1.5000000e+01`, which is not `repr`'s shape, so a
# magnitude Python renders exponentially is a form no page evidences), and
# whether ST accepts one at all.
#
# `STRING` is PM007's character string literal: "a sequence of zero or more
# characters that are prefixed and terminated by the single quote character (')."
# (pp.12-13), with its own example for a string holding a quote, `'$''`. The row
# supplies the two quotes and nothing else; what goes between them is `_escape`'s
# business, applied by `literal` before the value reaches this row, so the escape
# rule lives in one named place and the row stays the shape of a literal rather
# than an escape table in a format string. One branch of that table is a
# documented limitation rather than a settled mapping — U+000A to `$N` rather
# than row 3's `$L`/`$I` — and `_escape`'s docstring records the measurement it
# rests on, because it is the one row of PM007 p.13 this project cannot settle.
LITERALS: Mapping[LiteralKind, Spelling] = {
    LiteralKind.BOOL: Spelling("{value}", "PM007 pp.14,16; RM014D p.298"),
    LiteralKind.NUMBER: Spelling("{value}", "PM007 pp.13-14"),
    LiteralKind.REAL: Spelling(
        "{value}",
        "RM014D p.41 (Float 15.0), p.176 (REAL initial 0.0); test.L5X (REAL 6.2)",
    ),
    LiteralKind.STRING: Spelling(
        "'{value}'", "PM007 pp.12-13, p.13 (Two-character combinations in character strings)"
    ),
}

# Task 1's comment row, transcribed, and it settles both halves rather than one:
# `//` is available, and so are `(* … *)` and `/* … */`, "on a single line, at the
# end of a line of structured text, within a line of structured text, that spans
# more than one line" (PM007 p.33, whose examples show `//` both heading a line
# and trailing one; the components table's comment row on p.10 gives the three
# forms). Two of them are spelled here rather than one, because the choice is the
# *text's*: `//` is what this pack wants wherever it fits — a note at the end of a
# statement's own line — and p.33's table offers it for the single-line and
# end-of-line cases only, while the comment "that spans more than one line" is
# offered the two block forms and nothing else. The spanning text therefore takes
# `(* … *)`, the form p.33's own example prints across two lines ("Controls the
# speed of the recirculation pump. The speed / depends on the temperature in the
# tank."). `comment` chooses between the two, and its docstring is the one place
# that choice is explained.
#
# This note used to call the multi-line case a residue to record rather than fix,
# belonging to "(Task 13)". That pointer was wrong: Task 13 is the command line,
# and the `.L5X` writer's `<Description>` element carries routine docs as CDATA
# rather than through this method, so no later task was ever going to reach it. It
# was a defect of the same class as the string escape, and it is fixed here.
COMMENT = Spelling("// {text}", "PM007 p.10, p.33")

# The same row's other form, and the only one it offers for a text that spans
# more than one line. Exported beside `COMMENT` so a caller that already knows its
# text spans lines can ask for it by name; `comment` picks between the two by the
# text it is handed.
COMMENT_BLOCK = Spelling("(* {text} *)", "PM007 p.10, p.33")

# The blocks in `FB_PARAMS` that take a time preset. Written here rather than read
# from `dsl/stdlib.py`, because that table records each block's parameters but not
# which of them is a duration. It exists only to bind a duration's spellability to
# the blocks that need one, and the test that holds a duration and a preset
# together is what would catch it being wrong.
PRESET_BLOCKS = frozenset({"TON", "TOF", "TP"})

# `None` is a designed state: no page evidences a TIME *literal* for this target,
# so a TIME value in an expression is refused by `unspellable_literals`. A preset
# is a different thing and is not blocked by this: it is a DINT count in the
# target's own time base (`PRE`, RM003K p.116), which `duration_ticks` computes
# and `prologue` writes before the call. `time_literal` is the literal half and
# raises rather than guessing.
DURATION: Duration | None = None


def duration_ticks(ns: int) -> int:
    """A duration as a count in the target's time base — the one rounding rule.

    `quantize` *is* the rule, and this is *literally the same call* `negotiate`
    makes to compute the value `W-CAP-011` announces:
    `quantize(ns, capabilities.time_base_ns)`. The identity is the point, and it
    is an identity rather than a coincidence to keep in step: a second rounding
    here would be a second answer, and for every duration in the upper half of a
    tick the two answers differ — the warning would announce 2_000_000 ns about a
    document that holds 1_000_000 ns, which is a false statement in the one
    user-facing product of this cycle.

    Nothing here consults `DURATION`. `PRE` is a count in the target's time base
    (§7, and RM003K p.116: milliseconds, DINT) — a known fact about the controller
    rather than an owed measurement — so the count is available even though a TIME
    literal is not. What the pack cannot produce is a ``T#…`` *literal*:
    `time_literal` raises, and `unspellable_literals` is what keeps it from being
    reached.

    `writer._timer_structure` and `prologue` both call this rather than dividing by
    a millisecond of their own, because the preset, the body literal and the tag's
    own value must be one value.
    """
    return quantize(ns, CAPABILITIES.time_base_ns)


class LogixDialect:
    """`Dialect` for Logix 5000, read from 1756-RM014D, 1756-PM007 and 1756-RM003K (E1)."""

    def name(self, raw: str) -> str:
        """A declared name, spelled per the pack's identifier rule.

        Deliberately the same function `Target.identifier` exposes: `W-CAP-014`
        is raised by comparing the two, so they must not be two rules.
        """
        return identifier(raw)

    def literal(self, value: bool | int | float | str) -> str:
        """A literal in a routine body, by the kind of value it is.

        A `str` is escaped before it is spelled: the `STRING` row writes the two
        quotes, and `_escape` writes what belongs inside them.
        """
        match value:
            case bool():
                return self._literal(LiteralKind.BOOL, "1" if value else "0")
            case float():
                return self._literal(LiteralKind.REAL, repr(value))
            case str():
                return self._literal(LiteralKind.STRING, _escape(value))
            case int():
                return self._literal(LiteralKind.NUMBER, str(value))
        raise AssertionError(f"unhandled literal {value!r}")

    def time_literal(self, ns: int) -> str:
        """A TIME literal, as the target writes one.

        This target has none: RM003K writes timer presets as DINT counts, not as
        ``T#…`` literals, and `unspellable_literals` refuses a TIME value written
        in a routine before the dialect is reached. If this raises, that refusal
        is the piece that failed, not the manual.
        """
        if DURATION is None:
            raise AssertionError(
                "a TIME literal reached the dialect with no spelling; the "
                "negotiation should have refused it via unspellable_literals"
            )
        return DURATION.template.format(ticks=duration_ticks(ns))

    def function(self, iec_name: str, args: Sequence[str]) -> str:
        """A standard function or conversion, spelled the target's way.

        A name with no row is our bug: `negotiate` refuses a function the
        capabilities do not claim, so a fallback would quietly pass an IEC name
        through and the only thing that would notice is a controller.
        """
        return f"{self._spell(CONVERSIONS, iec_name)}({', '.join(args)})"

    def invoke(self, fb_name: str, instance: str, args: Sequence[tuple[str, str]]) -> str:
        """A call of one FB instance: its settings, then the instruction.

        RM003K's ST instructions take the structure tag alone. Each IR argument
        becomes a member assignment before the call, so ``jam(IN=x)`` becomes
        ``jam.TimerEnable := x; TONR(jam)`` — one line of ST, which the traversal
        terminates with its own semicolon. The semicolon between the two is
        written here because they are two statements on one source line.
        """
        rule = self._lookup(INVOCATIONS, fb_name)
        parts: list[str] = []
        for name, value in args:
            member = rule.settings.get(name)
            if member is None:
                raise AssertionError(
                    f"{fb_name} has no setting for {name!r}; the negotiation "
                    f"should have refused it, or the table needs a row"
                )
            parts.append(f"{instance}.{member} := {value}")
        parts.append(f"{rule.call_name}({instance})")
        return "; ".join(parts)

    def prologue(
        self, fb_name: str, instance: str, initial: InitialValue | None
    ) -> str | None:
        """The preset, as the member assignment these instructions read before they run.

        RM003K's function-block instructions take the preset from the instance's
        own structure, not from the call: its TONR example writes
        ``TONR_01.Preset := 500;`` before ``TONR(TONR_01);`` (p.119), and its
        CTUD example does the same (p.139). The parameter table calls that member
        ``PRE`` (pp.116, 136), and the *table* is what this pack follows — see
        the note in `docs/l5x-format-notes.md` for why the example's spelling is
        recorded but not copied. The value is the same count `duration_ticks`
        computes, so a preset's text and the `PRE` in the tag data cannot state
        two different numbers.
        """
        match initial:
            case TimerPreset(ns=ns) if fb_name in ("TON", "TOF"):
                return f"{instance}.PRE := {duration_ticks(ns)}"
            case CounterPreset(value=value) if fb_name == "CTU":
                return f"{instance}.PRE := {value}"
            case _:
                return None

    def member(self, fb_name: str, instance: str, member: str) -> str:
        """A member read.

        An empty `fb_name` is a member of something that is not a block — a
        nested structure, an array element — and is spelled as it stands. A
        block's member is looked up, because `Q` on a timer and `Q` on a counter
        are different bits and the block is the only thing that says which.
        """
        if not fb_name:
            return f"{instance}.{member}"
        return f"{instance}.{self._spell(self._lookup(MEMBERS, fb_name), member)}"

    def comment(self, text: str) -> str:
        """A note in a routine body, in a form that can carry the text.

        A text on one line keeps `//`, the form this pack wants wherever it fits:
        a note at the end of a statement's own line, which is what `st.py` hands
        over — a routine's heading and a tag's doc. A text that spans lines cannot
        use it, because `//` runs to the end of its line, so everything after the
        first newline would land in the routine body as *code*. That is silent, and
        it is the reason this is a choice rather than a lookup: PM007 p.33's table
        offers `//` for the single-line and end-of-line cases and, for a comment
        "that spans more than one line", offers only the block forms, so a
        multi-line text takes `(* … *)` — the form the same page prints across two
        lines in its own example.

        The block form has a hazard of its own: the text's own `(*` or `*)` would
        close the comment early and leave the rest of the text as code after it,
        so both are spaced apart (`( *`, `* )`). That is the rule the IEC dialect
        applies in `generators/dialect.py`, written here rather than imported
        because this pack has no import edge into the generator and must not grow
        one. A `//` in the text needs no escaping in either form: inside a line
        comment it is inert, and inside a block comment it is inert too.
        """
        if "\n" in text or "\r" in text:
            safe = text.replace("(*", "( *").replace("*)", "* )")
            return COMMENT_BLOCK.text.format(text=safe)
        return COMMENT.text.format(text=text)

    @staticmethod
    def _literal(kind: LiteralKind, rendered: str) -> str:
        return LogixDialect._spell(LITERALS, kind).format(value=rendered)

    @staticmethod
    def _spell(table: Mapping[Any, Spelling], key: object) -> str:
        return LogixDialect._lookup(table, key).text

    @staticmethod
    def _lookup(table: Mapping[Any, _Rule], key: object) -> _Rule:
        rule = table.get(key)
        if rule is None:
            raise AssertionError(
                f"{key!r} reached the dialect unspelled; the negotiation should "
                f"have refused it first"
            )
        return rule


LOGIX = LogixDialect()
