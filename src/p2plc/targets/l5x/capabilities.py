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

from ...dsl.stdlib import REFUSED_INSTRUCTIONS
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
    # The blocks the pack cannot spell. `TP` has no Logix instruction at all;
    # `CTD` and `CTUD` are available in ST only as the `CTUD` function block,
    # whose `LD`-load and `QU`/`QD` semantics do not match IEC's; and the two
    # bistables have no block in either manual. `TON`, `TOF`, `CTU`, `R_TRIG` and
    # `F_TRIG` are *not* here: RM003K gives each an ST form (`TONR`, `TOFR`,
    # `CTUD`, `OSRI`, `OSFI`), and the dialect's `INVOCATIONS` table spells them.
    "TP": (
        "§10 refuses TP by name: what a pulse timer does depends on the scan its "
        "call lands in, and the IR does not record that. The notes refuse it a "
        "second time, and more strongly: `TP(` has no real occurrence in RM014D "
        "— the three despaced hits are inside `MCTP(` and `SRTP(` — and RM003K's "
        "timer chapter has TON, TOF, RTO, TONR, TOFR and RTOR but no TP, so no "
        "manual in hand gives a form this project could emit."
    ),
    "CTD": (
        "RM003K p.132 says the ladder CTD is available in structured text as "
        "CTUD (p.136), whose inputs are `CUEnable`, `CDEnable`, `PRE` and `Reset`. "
        "IEC's CTD has a `LD` input that loads the preset into the accumulator, "
        "and the FBD_COUNTER has no equivalent, so mapping the two would silently "
        "drop the load. The IR cannot express that difference and the pack refuses "
        "rather than guess."
    ),
    "CTUD": (
        "RM003K pp.136-137 document the CTUD function block, but its outputs are "
        "`CU` and `CD` (counting enabled) where IEC's are `QU` and `QD` "
        "(comparisons against the preset and zero), and its inputs have no `LD`. "
        "A CTUD call that uses any of those would change meaning; the pack refuses "
        "the whole block rather than emit a routine that counts differently."
    ),
    "SR": (
        "The notes measured SR as absent from both RM014D and RM003K: it appears "
        "in neither manual's instruction tables, so no page gives a Logix spelling "
        "for a set-dominant latch with an `S1` input, an `R` input and a `Q1` "
        "member, and nothing may be inferred in its place."
    ),
    "RS": (
        "The notes measured RS as absent from both RM014D and RM003K: it appears "
        "in neither manual's instruction tables, so no page gives a Logix spelling "
        "for a reset-dominant latch with an `S` input, an `R1` input and a `Q1` "
        "member, and nothing may be inferred in its place."
    ),
    "RTO": (
        "The L5X pack has no retentive-timer mapping; the MicroLogix target "
        "emits the RTO instruction directly. A Logix translation would need a "
        "RTO/RES pair and is not settled by the manuals in hand."
    ),
    "PID": (
        "The L5X pack has no PID mapping yet. The installed RSLogix Micro help "
        "documents the integer 23-word PID control block, which the MicroLogix "
        "target owns; this pack refuses the block rather than invent a PIDE/FBD "
        "translation whose gains and modes would differ."
    ),
    # ── Members ──
    #
    # A block can be expressible while one of its members is not. `ET` is the
    # timer's elapsed time as an IEC TIME; Logix's `ACC` is a DINT count of
    # milliseconds (RM003K p.104), and mapping the two would change the value's
    # unit and type. `QU`/`QD` are the CTUD comparisons, not the FBD_COUNTER's
    # `CU`/`CD` output-pin names (pp.136-137). `TP`'s members are refused with the
    # block. The blocks that *are* mapped have their `Q`, `CV` and edge output
    # rows in `targets/l5x/dialect.py`'s `MEMBERS`.
    "TON.ET": (
        "RM003K p.104 documents `.ACC` as a DINT in milliseconds; our `ET` is an "
        "IEC TIME in nanoseconds, so mapping the two would change both the unit "
        "and the type. The notes' timer-members row is settled for `PRE`, `ACC`, "
        "`EN`, `TT` and `DN`; `ET` is the one member this pack cannot spell."
    ),
    "TOF.ET": (
        "RM003K p.108 documents `.ACC` as a DINT in milliseconds; our `ET` is an "
        "IEC TIME in nanoseconds, so mapping the two would change both the unit "
        "and the type."
    ),
    "TP.ET": (
        "TP is refused as a block, so its members are refused with it. The "
        "documented TIMER members (`PRE`, `ACC`, `EN`, `TT`, `DN`) carry no `ET` "
        "of our kind in any case."
    ),
    "TP.Q": (
        "TP is refused as a block, so its members are refused with it. The "
        "documented TIMER members carry no `Q`."
    ),
    "CTD.Q": (
        "CTD is refused as a block: RM003K pp.132-134 documents it as a ladder "
        "instruction whose ST form is CTUD, and the CTUD output named `DN` is not "
        "IEC's `Q` on a down counter."
    ),
    "CTD.CV": (
        "CTD is refused as a block: its ST form is CTUD, and the FBD_COUNTER "
        "accumulator `ACC` is not the same as IEC's `CV` in the presence of the "
        "missing `LD` load."
    ),
    "CTUD.QU": (
        "RM003K p.137 documents the FBD_COUNTER outputs as `CU` and `CD`, which "
        "say the count input is enabled; IEC's `QU` is a comparison against the "
        "preset. The two are not one value, so `QU` is refused by name."
    ),
    "CTUD.QD": (
        "RM003K p.137 documents the FBD_COUNTER outputs as `CU` and `CD`, which "
        "say the count input is enabled; IEC's `QD` is a comparison against zero. "
        "The two are not one value, so `QD` is refused by name."
    ),
    "CTUD.CV": (
        "CTUD is refused as a block: its `LD` load and `QU`/`QD` outputs have no "
        "FBD_COUNTER equivalent, so the accumulator is not the IEC `CV` this "
        "program reads."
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
    "DCD": (
        "The MicroLogix word conversion instructions have no L5X mapping; they "
        "are vendor instructions, not IEC functions."
    ),
    "ENC": (
        "The MicroLogix word conversion instructions have no L5X mapping; they "
        "are vendor instructions, not IEC functions."
    ),
    "TOD": (
        "The MicroLogix word conversion instructions have no L5X mapping; they "
        "are vendor instructions, not IEC functions."
    ),
    "FRD": (
        "The MicroLogix word conversion instructions have no L5X mapping; they "
        "are vendor instructions, not IEC functions."
    ),
    "GCD": (
        "The MicroLogix word conversion instructions have no L5X mapping; they "
        "are vendor instructions, not IEC functions."
    ),
    "MEQ": (
        "The MicroLogix masked-equality instruction has no L5X mapping; it is a "
        "vendor input instruction, not an IEC function."
    ),
    "SCL": (
        "The MicroLogix scale instruction has no L5X mapping; it is a vendor "
        "output instruction, not an IEC function."
    ),
    "SCP": (
        "The MicroLogix scale-with-parameters instruction has no L5X mapping; "
        "it is a vendor output instruction, not an IEC function."
    ),
    "MVM": (
        "The MicroLogix masked-move instruction has no L5X mapping; it is a "
        "vendor output instruction, not an IEC function."
    ),
    "SWP": (
        "The MicroLogix swap-bytes instruction has no L5X mapping; it is a vendor "
        "output instruction, not an IEC function."
    ),
    "COP": (
        "The MicroLogix copy-file instruction has no L5X mapping; it is a vendor "
        "statement, not an IEC function."
    ),
    "CPW": (
        "The MicroLogix copy-word instruction has no L5X mapping; it is a vendor "
        "statement, not an IEC function."
    ),
    "FLL": (
        "The MicroLogix fill-file instruction has no L5X mapping; it is a vendor "
        "statement, not an IEC function."
    ),
    "FFL": (
        "The MicroLogix FIFO load instruction has no L5X mapping; it is a vendor "
        "statement, not an IEC function."
    ),
    "FFU": (
        "The MicroLogix FIFO unload instruction has no L5X mapping; it is a vendor "
        "statement, not an IEC function."
    ),
    "LFL": (
        "The MicroLogix LIFO load instruction has no L5X mapping; it is a vendor "
        "statement, not an IEC function."
    ),
    "LFU": (
        "The MicroLogix LIFO unload instruction has no L5X mapping; it is a vendor "
        "statement, not an IEC function."
    ),
    "IIM": (
        "The MicroLogix immediate-input instruction has no L5X mapping; it is a "
        "vendor statement, not an IEC function."
    ),
    "IOM": (
        "The MicroLogix immediate-output instruction has no L5X mapping; it is a "
        "vendor statement, not an IEC function."
    ),
    "REF": (
        "The MicroLogix I/O refresh instruction has no L5X mapping; it is a "
        "vendor statement, not an IEC function."
    ),
    "JMP": (
        "The MicroLogix jump instruction has no L5X mapping; it is a vendor "
        "statement, not an IEC function."
    ),
    "LBL": (
        "The MicroLogix label instruction has no L5X mapping; it is a vendor "
        "statement, not an IEC function."
    ),
    "JSR": (
        "The MicroLogix subroutine call has no L5X mapping; it is a vendor "
        "statement, not an IEC function."
    ),
    "MCR": (
        "The MicroLogix master-control-reset zone has no L5X mapping; it is a "
        "vendor statement, not an IEC function."
    ),
    "SUS": (
        "The MicroLogix suspend instruction has no L5X mapping; it is a vendor "
        "statement, not an IEC function."
    ),
    "TND": (
        "The MicroLogix temporary-end instruction has no L5X mapping; it is a "
        "vendor statement, not an IEC function."
    ),
    "BSL": (
        "The MicroLogix bit-shift-left instruction has no L5X mapping; it is a "
        "vendor statement, not an IEC function."
    ),
    "BSR": (
        "The MicroLogix bit-shift-right instruction has no L5X mapping; it is a "
        "vendor statement, not an IEC function."
    ),
    "SQC": (
        "The MicroLogix sequencer compare instruction has no L5X mapping; it is a "
        "vendor statement, not an IEC function."
    ),
    "SQO": (
        "The MicroLogix sequencer output instruction has no L5X mapping; it is a "
        "vendor statement, not an IEC function."
    ),
    "SQL": (
        "The MicroLogix sequencer load instruction has no L5X mapping; it is a "
        "vendor statement, not an IEC function."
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
    # ── MicroLogix service-communications instruction ──
    #
    # SVC services the SLC communication channels; Logix has no equivalent
    # instruction and services communications through its task model.
    "SVC": (
        "The MicroLogix SVC instruction has no L5X spelling; Logix services "
        "communications through its task and connection model."
    ),
    # ── MicroLogix interrupt-control instructions ──
    #
    # Logix has no STS/UID/UIE/UIF spelling; its interrupts are configured and
    # controlled through the task/event model, which the L5X pack does not emit.
    "STS": (
        "The MicroLogix selectable-timed-start instruction has no L5X "
        "spelling; Logix configures periodic tasks instead."
    ),
    **{
        name: (
            "The MicroLogix interrupt-control instruction has no L5X spelling; "
            "Logix configures interrupts through tasks and events."
        )
        for name in ("UID", "UIE", "UIF")
    },
    # ── MicroLogix ASCII string instructions ──
    #
    # The SLC-era string instructions are ladder statements with ST data files.
    # The L5X pack writes ST for Logix, where no page evidences these names.
    **{
        name: (
            "The MicroLogix ASCII string instruction has no L5X spelling; it "
            "is a ladder statement over ST data files."
        )
        for name in ("ACI", "AIC", "ACN", "AEX", "ASC", "ASR")
    },
    # ── Names the notes name beyond the two vocabularies ──
    #
    # None today: every name the pack cannot spell is a key above, and the
    # instruction our TON maps to (TONR) is a spelling, not a refusal.
}

REFUSALS = {**REFUSED_INSTRUCTIONS, **REFUSALS}

CAPABILITIES = Capabilities(
    languages=frozenset({Language.ST}),
    types=frozenset({IEC_BOOL, IEC_SINT, IEC_INT, IEC_DINT, IEC_LINT, IEC_REAL, IEC_STRING}),
    time_base_ns=1_000_000,
    io_model=IoModel.TAG_BASED,
    supports_retain=True,
    vendor_packs=frozenset(),
    # The five blocks RM003K gives a structured-text form. TON, TOF and CTU are
    # mapped to TONR, TOFR and CTUD (its own instruction names); R_TRIG and
    # F_TRIG to OSRI and OSFI. TP, CTD, CTUD, SR and RS are refused above: each
    # has either no ST instruction or inputs/outputs whose semantics differ from
    # the IEC block. `INVOCATIONS` in the dialect is the other half of this table,
    # and the two are compared by name in `tests/targets/l5x`.
    blocks=frozenset({"TON", "TOF", "CTU", "R_TRIG", "F_TRIG"}),
    # `ABS` and `SQRT` are rows of PM007 p.15's arithmetic function table, the
    # manual's only function table; every other function name, and every file
    # instruction, is refused above.
    functions=frozenset({"ABS", "SQRT"}),
    refusals=REFUSALS,
    # A TIME *value* has no spelling in this world: no page evidences a `T#…`
    # literal, so `DURATION` is `None` and `LITERALS` has no `TIME` row. A TIME
    # *tag* is not what this entry refuses: §7 retypes it to `DINT` milliseconds
    # and `W-CAP-012` is that record. A timer *preset* is not this either: it is a
    # `DINT` count (`PRE`, RM003K p.116) and the dialect's `prologue` writes it.
    # What this entry refuses is the literal family — a TIME written in a routine
    # body — which is why `negotiate` reads it for a routine's duration literal
    # and why `LiteralKind` grows the member rather than the field growing a
    # second shape.
    unspellable_literals=frozenset({LiteralKind.TIME}),
    time_limit_ns=2_147_483_647 * 1_000_000,
)
