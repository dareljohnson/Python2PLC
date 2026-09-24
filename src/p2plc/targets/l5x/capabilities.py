"""What a Logix controller, as this project understands it, can express.

The pack's policy lives in two places and no more: the capability table the
negotiation reads, and the identifier rule the document applies to every name it
declares. Every entry comes from `docs/l5x-format-notes.md`, which records the
publication and the printed page each one was read from.

Where the notes say *open*, the row is absent from the capability sets and
present in `REFUSALS` with the reason — a construct this project cannot spell is
refused by name, never guessed at (cycle-2 design §8).
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from ...ir.needs import LiteralKind
from ...ir.program import Language
from ...ir.types import IEC_BOOL, IEC_DINT, IEC_INT, IEC_LINT, IEC_REAL, IEC_SINT, IEC_STRING
from ..base import Capabilities, IoModel

# ── Identifiers ──────────────────────────────────────────────────────────────
#
# Which parts of this rule are documented and which parts are ours, because the
# notes' identifier row records the row as **open with no refusal**: neither
# manual states a general identifier rule, so the pack applies a conservative
# rule of this project's own choosing and says so here.
#
# *Documented:* one number, and only one. 40 characters is the stated maximum for
# a program's `MainRoutineName` and `Fault` routine names (RM014D p.196), and it
# is the only documented length of a name a controller must accept. It is an
# anchor for `IDENTIFIER_LIMIT`, not a general maximum length the manual states.
#
# *Ours, by choice:* everything else. That the anchor applies to every identifier
# rather than only to those two routine names; the character set `[A-Za-z0-9_]`;
# the no-leading-digit step; truncation in preference to a refusal; and the
# reserved list. No character set and no first-character rule appears in either
# manual, and there is no reserved-word list for identifiers at all — PM007
# p.20's `GOTO`/`REPEAT` list is of language *constructs*, not of names a user
# may not use.
#
# Two things are worth knowing about how much work this rule actually does: the
# frontend already refuses a name that is not a legal IEC 61131-3 identifier —
# measured, `café` and `FOR` both come back as `E-TYP-020` — so the characters
# half of this rule is a backstop for a name that arrives from somewhere other
# than a Python `def`; the length half is the half that fires on real programs,
# because a 51-character tag name compiles.
#
# The reserved list is this project's own. The frontend's reserved words are
# Python's and IEC's, so `FOR`, `AND`, `TRUE`, `DO` and their neighbours are
# legal Python names today; they are not legal Logix identifiers, and they are
# the words this pack itself emits.

IDENTIFIER_LIMIT = 40

_RESERVED = frozenset(
    {
        "AND", "OR", "NOT", "XOR", "MOD", "IF", "THEN", "ELSE", "ELSIF", "END_IF",
        "FOR", "TO", "BY", "DO", "END_FOR", "WHILE", "END_WHILE", "CASE", "OF",
        "REPEAT", "UNTIL", "END_CASE", "TRUE", "FALSE", "RETURN", "EXIT", "CONTINUE",
    }
)

_UNSAFE = re.compile(r"[^A-Za-z0-9_]")


def identifier(raw: str) -> str:
    """A declared name, spelled the way a Logix document must spell it.

    The rule, in order: every character outside ``[A-Za-z0-9_]`` becomes an
    underscore; a leading digit gains a leading underscore (the digit is the
    name's — dropping it would rename ``1st_scan`` to ``st_scan``, a different
    name and a worse one); the result is truncated to ``IDENTIFIER_LIMIT``; and a
    reserved word gains a trailing underscore.

    **Which of those steps is documented, and which is ours.** Neither manual
    states a general identifier rule, so only the length rests on anything
    published: 40 characters is the stated maximum for a program's
    ``MainRoutineName`` and ``Fault`` routine names (RM014D p.196), and it is the
    one documented length of a name a controller must accept. Applying that
    number to every identifier is this project's generalization of it; the
    character set, the no-leading-digit step, truncation rather than a refusal,
    and the reserved list are this project's own conservative choices, and the
    notes record the row as *open* with no refusal because of them.

    It is **idempotent by construction**, and that is load-bearing rather than
    tidy: the document spells one name as an attribute and again inside the
    routine text, ``Dialect.name`` reaches this same function, and ``negotiate``
    compares its answer with the raw name to raise ``W-CAP-014``. A rule that
    changed its mind on a second pass could put one spelling in the ``Name``
    attribute and another in the routine text — a document that imports, whose
    routine reads a tag that does not exist.

    The rule is case-sensitive, so ``for`` and ``FOR`` stay two names: the
    reserved comparison upper-cases only for the lookup, and the trailing
    underscore it adds is what makes the second pass a no-op.
    """
    text = _UNSAFE.sub("_", raw)
    if not text or text[0].isdigit():
        text = f"_{text}"
    text = text[:IDENTIFIER_LIMIT]
    if text.upper() in _RESERVED:
        text = text[: IDENTIFIER_LIMIT - 1] + "_"
    return text


# ── What the pack refuses, by name ───────────────────────────────────────────
#
# A name in neither `CAPABILITIES.blocks` nor `CAPABILITIES.functions` has to
# appear here, and every reason is the notes' own words for the row that sent the
# name here — the section "What the open rows force the pack to refuse (Task 8)"
# is the list, and the row it points at is the measurement. Two tests hold the
# completeness: the local one in `tests/targets/l5x/test_capabilities.py` fails
# on a name that is in neither table, and Task 15's fails on a name in neither
# table across the whole DSL vocabulary.
#
# Each reason is also a user-facing help line: `negotiate` passes
# `capabilities.refusals.get(name)` straight into `E-CAP-003`'s help, so the
# reason is written about the name it is filed under rather than about the row in
# general.
#
# Names the notes name beyond the two vocabularies are here as well — `TONR`, and
# the timer, counter and CTUD members — because a construct the pack has no
# spelling for is refused whether or not our IR can build it today. A member is
# keyed `<block>.<member>`, the way `FB_MEMBERS` keys it, so the entry says which
# block owns the member it refuses.

REFUSALS: Mapping[str, str] = {
    # ── Blocks ──
    #
    # The whole of `FB_PARAMS`, refused. The enable-bearing blocks go on the open
    # FB-enable row; `TP` goes on that row *and* has no Logix instruction at all;
    # the four edge and latch blocks are measured absent from both manuals.
    # `blocks` is therefore empty, and that is the procedure's answer rather than
    # an omission: the plan's `PINNED` table (Task 15) already pins `timers`,
    # `counters` and `edges` to `E-CAP-003` for exactly this reason.
    "TON": (
        "The notes' FB-enable row is open: no source in hand says what a Logix "
        "timer's enable is, or that a skipped TON resets a timer the way IEC's "
        "`IN := FALSE` does. RM014D's operand list (`TON(timer,preset,accum);`, "
        "p.221) carries no enable to inspect, and PM007 pp.19-20 give the "
        "mechanism for conditioning a statement, not an instruction's own "
        "EnableIn. Nothing is guessed at here."
    ),
    "TOF": (
        "The notes' FB-enable row is open: no source in hand says what a Logix "
        "timer's enable is, or that a skipped TOF holds or clears its state the "
        "way IEC's `IN := FALSE` does. Its operands are a timer, a preset and an "
        "accumulator (`TON(timer,preset,accum);`, RM014D p.221) — there is no "
        "enable among them to inspect."
    ),
    "TP": (
        "§10 refuses TP by name: what a pulse timer does depends on the scan its "
        "call lands in, and the IR does not record that. The notes refuse it a "
        "second time, and more strongly: `TP(` has no real occurrence in RM014D "
        "— the three despaced hits are inside `MCTP(` and `SRTP(` — so no manual "
        "in hand gives a form this project could emit."
    ),
    "CTU": (
        "The notes' FB-enable row is open: no source in hand says what a Logix "
        "counter's enable is, or what a skipped CTU does to its accumulator. "
        "RM014D p.213's ladder row gives only an operand list "
        "(`CTU(counter,preset,accum);`), and the ST table (pp.291-300) has no "
        "CTU row at all."
    ),
    "CTD": (
        "The notes' FB-enable row is open: no source in hand says what a Logix "
        "counter's enable is, or what a skipped CTD does to its accumulator. "
        "RM014D p.213's ladder row gives only an operand list "
        "(`CTD(counter,preset,accum);`), and the ST table (pp.291-300) has no "
        "CTD row at all."
    ),
    "CTUD": (
        "The notes' FB-enable row is open: no source in hand says what a Logix "
        "counter's enable is, so a skipped CTUD's effect on its accumulator is "
        "unknown. RM014D p.293 spells it `CTUD(CTUD_tag);` on the ST table, which "
        "carries no member names and no enable."
    ),
    "R_TRIG": (
        "The notes measured R_TRIG as absent from both manuals: Logix's edge "
        "detection is an instruction that takes the bit to watch as an operand "
        "— `ONS(storage_bit);`, `OSR(storage_bit,output_bit);` and "
        "`OSF(storage_bit,output_bit);` (RM014D p.219), `OSRI(OSRI_tag);` "
        "(p.297) — not a block with a `CLK` input and a `Q` member."
    ),
    "F_TRIG": (
        "The notes measured F_TRIG as absent from both manuals: Logix's edge "
        "detection is an instruction that takes the bit to watch as an operand "
        "— `ONS(storage_bit);`, `OSR(storage_bit,output_bit);` and "
        "`OSF(storage_bit,output_bit);` (RM014D p.219) — not a block with a "
        "`CLK` input and a `Q` member, and no falling-edge equivalent is named."
    ),
    "SR": (
        "The notes measured SR as absent from both manuals: it appears in neither "
        "PM007's nor RM014D's tables, so no page gives a Logix spelling for a "
        "set-dominant latch with an `S1` input, an `R` input and a `Q1` member, "
        "and nothing may be inferred in its place."
    ),
    "RS": (
        "The notes measured RS as absent from both manuals: it appears in neither "
        "PM007's nor RM014D's tables, so no page gives a Logix spelling for a "
        "reset-dominant latch with an `S` input, an `R1` input and a `Q1` member, "
        "and nothing may be inferred in its place."
    ),
    # ── Functions ──
    #
    # Two of the twelve survive: `ABS` and `SQRT` are rows of PM007 p.15's
    # arithmetic function table. The six conversions go on the open conversion
    # row, and the four remaining standard functions are measured absent from ST.
    "TO_INT": (
        "The notes' conversion row is open: no conversion function is documented "
        "anywhere. PM007's function table (p.15) is arithmetic only, `TO_INT` is "
        "0 despaced occurrences in the whole manual, and the word 'convert' does "
        "not occur in PM007 at all."
    ),
    "TO_DINT": (
        "The notes' conversion row is open: no conversion function is documented "
        "anywhere. PM007's function table (p.15) is arithmetic only, `TO_DINT` is "
        "0 despaced occurrences in the whole manual, and the word 'convert' does "
        "not occur in PM007 at all."
    ),
    "TO_LINT": (
        "The notes' conversion row is open: no conversion function is documented "
        "anywhere. PM007's function table (p.15) is arithmetic only, `TO_LINT` is "
        "0 despaced occurrences in the whole manual, and the word 'convert' does "
        "not occur in PM007 at all."
    ),
    "TO_SINT": (
        "The notes' conversion row is open: no conversion function is documented "
        "anywhere. PM007's function table (p.15) is arithmetic only, `TO_SINT` is "
        "0 despaced occurrences in the whole manual, and the word 'convert' does "
        "not occur in PM007 at all."
    ),
    "TO_REAL": (
        "The notes' conversion row is open: no conversion function is documented "
        "anywhere. PM007's function table (p.15) is arithmetic only, `TO_REAL` is "
        "0 despaced occurrences in the whole manual, and `REAL(` — the other "
        "spelling a conversion might take — is 0 despaced occurrences too."
    ),
    "TO_LREAL": (
        "The notes' conversion row is open: no conversion function is documented "
        "anywhere. PM007's function table (p.15) is arithmetic only, `TO_LREAL` "
        "is 0 despaced occurrences in the whole manual, and the word 'convert' "
        "does not occur in PM007 at all."
    ),
    "MIN": (
        "The notes measured MIN's ST spelling as absent: `MIN(` is 0 occurrences "
        "raw and despaced in both manuals, and RM014D's ST table (pp.291-300) has "
        "no MIN row — p.297 jumps `MID` to `MINC` where MIN would fall. Emitting "
        "it inside an ST body would be a spelling no page evidences."
    ),
    "MAX": (
        "The notes measured MAX's ST spelling as absent: `MAX(` is 0 occurrences "
        "raw and despaced in both manuals, and RM014D's ST table (pp.291-300) has "
        "no MAX row. `MAXC` (pp.252 and 295) is a different instruction, so "
        "emitting MAX inside an ST body would be a spelling no page evidences."
    ),
    "LIMIT": (
        "The notes measured LIMIT's ST spelling as absent: `LIMIT(` is 0 "
        "occurrences raw and despaced in both manuals, and RM014D's ST table "
        "(pp.291-300) has no LIMIT row — p.294 jumps `LES` to `LN` where LIMIT "
        "would fall. `LIM(low_limit,test,high_limit);` is a real ladder row "
        "(p.216), but no page evidences an ST spelling."
    ),
    "SEL": (
        "The notes measured SEL's ST spelling as absent: `SEL(`'s single despaced "
        "hit is inside `ESEL(ESEL_tag)` (RM014D p.293), a different instruction, "
        "and the `SEL` that is documented is an FBD block (p.254) rather than an "
        "ST function with a return value. Emitting it would be a spelling no page "
        "evidences."
    ),
    # ── Names the notes name beyond the two vocabularies ──
    #
    # `TONR` is not an instance our IR can build, but the notes name it as a
    # refusal the ruling requires, and the members below are the ones the notes
    # list under "Members". `negotiate` reaches the block and function names
    # above; these are the pack's record of what it cannot spell, which is the
    # same fact written where a reader looks for it.
    "TONR": (
        "Not an instance our IR can build, but RM014D p.299 documents "
        "`TONR(TONR_tag);` and a retentive timer's enable is as unsettled as a "
        "TON's — the notes name it on the open FB-enable row, so it is refused "
        "with the same reasoning rather than left out for being unreachable."
    ),
    "TON.Q": (
        "The notes' timer-members row is open: the documented `TIMER` members are "
        "`PRE`, `ACC`, `EN`, `TT` and `DN` (RM014D pp.44-46) — there is no `Q`, "
        "and no sentence anywhere says `DN` is what IEC's `Q` means, so the pack "
        "cannot read `TON.Q` without inventing the mapping."
    ),
    "TON.ET": (
        "The notes' timer-members row is open: there is no `ET` member. `.ACC` is "
        "a `DINT` whose unit no source states while our `ET` is an IEC `TIME` "
        "(RM014D pp.44-46), so mapping the two would change a value's unit "
        "silently."
    ),
    "TOF.Q": (
        "The notes' timer-members row is open: the documented `TIMER` members are "
        "`PRE`, `ACC`, `EN`, `TT` and `DN` (RM014D pp.44-46) — there is no `Q`, "
        "and no sentence anywhere says `DN` is what IEC's `Q` means."
    ),
    "TOF.ET": (
        "The notes' timer-members row is open: there is no `ET` member. `.ACC` is "
        "a `DINT` whose unit no source states while our `ET` is an IEC `TIME` "
        "(RM014D pp.44-46), so mapping the two would change a value's unit "
        "silently."
    ),
    "TP.Q": (
        "The notes' timer-members row is open, and TP has no Logix instruction to "
        "take a member from at all: `TP(` has no real occurrence in RM014D, and "
        "the documented `TIMER` members are `PRE`, `ACC`, `EN`, `TT` and `DN`, "
        "with no `Q` among them (pp.44-46)."
    ),
    "TP.ET": (
        "The notes' timer-members row is open, and TP has no Logix instruction to "
        "take a member from at all: `TP(` has no real occurrence in RM014D, and "
        "there is no `ET` member — `.ACC` is a `DINT` whose unit no source states "
        "while our `ET` is an IEC `TIME` (pp.44-46)."
    ),
    "CTU.Q": (
        "The notes' counter-members row is open: `COUNTER` occurs twice in the "
        "whole manual and neither is a member list — p.73 names it only as an "
        "example of a 'non-bit member' datatype — so there is no member list, "
        "decorated example or L5K form to read `CTU.Q` from."
    ),
    "CTU.CV": (
        "The notes' counter-members row is open: `COUNTER` occurs twice in the "
        "whole manual and neither is a member list — p.73 names it only as an "
        "example of a 'non-bit member' datatype — so there is no member list, "
        "decorated example or L5K form to read `CTU.CV` from."
    ),
    "CTD.Q": (
        "The notes' counter-members row is open: `COUNTER` occurs twice in the "
        "whole manual and neither is a member list — p.73 names it only as an "
        "example of a 'non-bit member' datatype — so there is no member list, "
        "decorated example or L5K form to read `CTD.Q` from."
    ),
    "CTD.CV": (
        "The notes' counter-members row is open: `COUNTER` occurs twice in the "
        "whole manual and neither is a member list — p.73 names it only as an "
        "example of a 'non-bit member' datatype — so there is no member list, "
        "decorated example or L5K form to read `CTD.CV` from."
    ),
    "CTUD.QU": (
        "The notes' counter-members row is open, and it names this member itself: "
        "`ctud.QU` is refused because the `COUNTER` structure has no documented "
        "member list — p.73 names it only as an example of a 'non-bit member' "
        "datatype, and p.250's `VisiblePins` are pins, not members."
    ),
    "CTUD.QD": (
        "The notes' counter-members row is open, and it names this member itself: "
        "`ctud.QD` is refused because the `COUNTER` structure has no documented "
        "member list — p.73 names it only as an example of a 'non-bit member' "
        "datatype, and p.250's `VisiblePins` are pins, not members."
    ),
    "CTUD.CV": (
        "The notes' counter-members row is open, and it names this member itself: "
        "`ctud.CV` is refused because the `COUNTER` structure has no documented "
        "member list — p.73 names it only as an example of a 'non-bit member' "
        "datatype, and p.250's `VisiblePins` are pins, not members."
    ),
}

CAPABILITIES = Capabilities(
    languages=frozenset({Language.ST}),
    types=frozenset({IEC_BOOL, IEC_SINT, IEC_INT, IEC_DINT, IEC_LINT, IEC_REAL, IEC_STRING}),
    time_base_ns=1_000_000,
    io_model=IoModel.TAG_BASED,
    supports_retain=True,
    vendor_packs=frozenset(),
    # Empty, and correctly so: every name in `FB_PARAMS` is refused above, because
    # every one of them either takes an enable whose meaning no source in hand
    # settles or is missing from both manuals outright. The plan's `PINNED` table
    # (Task 15) pins `timers`, `counters` and `edges` to `E-CAP-003` for exactly
    # this reason, so an empty `blocks` is the procedure's answer rather than a
    # gap in it.
    blocks=frozenset(),
    # `ABS` and `SQRT` are rows of PM007 p.15's arithmetic function table, the
    # manual's only function table; the other ten names are refused above.
    functions=frozenset({"ABS", "SQRT"}),
    refusals=REFUSALS,
    # A TIME *value* has no spelling in this world: the notes' duration row is
    # open, so Task 9's `DURATION` is `None` and its `LITERALS` has no `TIME` row,
    # and `test_a_duration_and_a_preset_stand_or_fall_together` holds the two
    # together as an iff. A TIME *tag* is not what this entry refuses: §7 retypes
    # it to `DINT` milliseconds and `W-CAP-012` is that record, and the tag's
    # declared value is retyped with it. What this entry refuses is the literal
    # *family* — Task 9's `LITERALS` has no row for it — which is why `negotiate`
    # reads it for a routine's duration literal and why `LiteralKind` grows the
    # member rather than the field growing a second shape.
    unspellable_literals=frozenset({LiteralKind.TIME}),
    time_limit_ns=2_147_483_647 * 1_000_000,
)
