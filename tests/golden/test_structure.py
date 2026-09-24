"""Claims that hold for every case at once, in the controller document.

A golden comparison answers "did this change". These answer "is this right" —
and they answer it for a case somebody adds next cycle, without that person
having to remember to write them. Every one of them walks the whole corpus.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections.abc import Mapping
from typing import cast

import pytest
from cases import CASES, Case
from harness import compiled_case

from p2plc.build import build_target
from p2plc.diagnostics import Err, Ok
from p2plc.ir.needs import requirement_of
from p2plc.targets.l5x.capabilities import CAPABILITIES, IDENTIFIER_LIMIT, REFUSALS, identifier


@pytest.fixture(params=CASES, ids=lambda case: case.name)
def case(request: pytest.FixtureRequest) -> Case:
    # `request.param` is `Any` to a type checker, and this is the one line that
    # knows it is a `Case` because `params=CASES` is three lines up. `cast` rather
    # than `type: ignore` so a later change to `params` is still checked here.
    return cast(Case, request.param)


def document_or_skip(case: Case) -> str:
    """A case's controller document as text, or a skip if the pack refuses it.

    Two thirds of this file is structural claims about a document, and five of
    the seven cases have no document at all — the count `PINNED` pins below, one
    row per case. Skipping is the honest answer rather than an empty pass: the
    refusal is `PINNED`'s subject, and a claim about a document that does not
    exist is not a claim that can hold.

    The direction matters. A case that *stops* being refused starts running every
    test below, so a pack that quietly widens its abilities cannot also quietly
    skip the checks on them; and a case that starts being refused fails the
    pinned test, so a pack that narrows cannot do it silently either.
    """
    built = build_target(compiled_case(case), "l5x")
    if isinstance(built, Err):
        codes = ", ".join(sorted({d.code for d in built.diagnostics.errors}))
        pytest.skip(f"{case.name} is refused by the pack ({codes}); see PINNED")
    return built.value.artifact.text


@pytest.fixture
def document(case: Case) -> ET.Element:
    """The case's controller document, parsed.

    Parsed rather than string-matched, so a test here states a structural claim
    and not a spelling one — the spelling is the golden's job.
    """
    return ET.fromstring(document_or_skip(case))


# ── What each case's build refuses ───────────────────────────────────────────
#
# One row per case, listing the *error* codes that case's `l5x` build produces.
# Warnings are not here: `W-CAP-013` fires for every case with an I/O tag and is
# a fact about the corpus, not about a case.
#
# The point of pinning per case rather than asserting "some cases refuse" is that
# a case which starts refusing, or stops refusing, changes this table — and the
# change is a line in a diff that a reviewer reads. A refusal silently approved
# into a golden is the failure this table exists to make visible.
#
# The three cells marked "Task 1" are filled from the research, which Task 15
# runs after. The rule for filling one is not "whatever the build said": it is
# that every `E-CAP-003` here must name a construct the pack lists in `REFUSALS`
# — or in `unspellable_literals`, which no case in this corpus reaches today —
# which `test_every_refused_construct_is_backed_by_the_pack_own_tables` checks. A
# code with no entry behind it is the pack being unable to do something it claims
# it can, and that is a bug to fix rather than a baseline to approve.
#
# That sentence used to say "which the second test below checks", and the second
# test below is `test_every_case_refuses_exactly_what_it_is_pinned_to`: it compares
# the codes against this table and never asks what they name, so the pointer named
# the wrong test. The count is gone; the test is named instead.
PINNED: Mapping[str, frozenset[str]] = {
    # `conveyor` carries a counter and an edge block of its own — `part_count :=
    # parts.CV;` and `sealed := (((edge.Q OR sealed) AND stop_btn) …` — so the
    # pack refuses `CTU` and `R_TRIG` on it. Measured, not reasoned from the
    # table: the two constructs the build prints are exactly those.
    "conveyor": frozenset({"E-CAP-003"}),
    # BOOL logic, arithmetic and control flow: the dialect spells all of it
    # directly, so a refusal here is a regression.
    "control_flow": frozenset(),
    "fault_divide": frozenset(),
    # R_TRIG and F_TRIG are refused by name in §10's table unconditionally: our
    # IR invokes them with a `CLK` operand and the manuals do not settle what
    # neutral text an edge block has. Derived from the spec, not measured.
    "edges": frozenset({"E-CAP-003"}),
    # Task 1's measurement. `timers` needs TON, `counters` needs CTU/CTD, and
    # `functions` needs the conversion functions — so each of these three is
    # exactly the enable question (Task 1 Step 3c) and the conversion-name row
    # (Step 3d). If both came back settled, all three are `frozenset()`; if the
    # enable question came back open, all three are `frozenset({"E-CAP-003"})`
    # and `CAPABILITIES.blocks` holds no timer at all.
    "timers": frozenset({"E-CAP-003"}),
    "counters": frozenset({"E-CAP-003"}),
    "functions": frozenset({"E-CAP-003"}),
}

# The *error* codes a build of this corpus may produce at all, which is what the
# two checks below walk (`diagnostics.errors`, never `diagnostics.items`). §10's
# table, named here so a task that invents a code fails rather than pinning it.
# `E-CAP-001` is not `negotiate`'s — cycle 1 raises it when there is no generator
# for a language — but it is a real code that predates this cycle, and membership
# is all this checks; `build_target` cannot reach it. A warning is not in this set
# and must not be: both building cases produce `W-CAP-013` legitimately, and a
# corpus case is free to warn.
DEFINED_CODES = frozenset({"E-CAP-001", "E-CAP-002", "E-CAP-003", "E-CAP-004"})


def names_construct(message: str, name: str) -> bool:
    """Whether a diagnostic's message names ``name`` as a whole token.

    Whole-token rather than substring, and that is the whole reason it exists:
    `RS` is a key of `REFUSALS` and also occurs inside `CHARACTERS`, so the
    substring rule this replaces — which compared against the message folded to
    upper case — counted the illegal-character refusal, "holds characters no
    document can carry", as naming a latch. It only appears to work without the
    folding: the real message is lower case throughout. The lookbehind rejects a
    match that continues a longer word; the lookahead rejects one that a longer
    word continues.

    The lookahead also excludes ``.``, so a message spelling a member — ``TON.Q``
    — does not count as naming the block ``TON``. That is defensive today, since
    no `E-CAP-003` message spells a member, and it is written down because
    `REFUSALS` keys a member apart from its block (`TON` and `TON.Q` are separate
    entries): the two are different constructs, and a matcher that conflated them
    would be wrong in the same silent way this one exists to fix.
    """
    return re.search(rf"(?<![A-Za-z0-9_]){re.escape(name)}(?![A-Za-z0-9_.])", message) is not None


def test_the_token_matcher_matches_a_whole_name_and_not_a_substring() -> None:
    """Both directions of `names_construct`, stated about names and not about the
    pack, because an unstated matcher is the defect this replaces.

    The first case is the false pass the rule before it had. That rule compared
    each table name against the message *upper-cased*, which is what let it match:
    `RS` is a `REFUSALS` key and, once the message is folded, a substring of
    `CHARACTERS` — so the message `negotiate.py:215` really produces, quoted here
    as measured, satisfied it while naming no construct at all. The rest are the
    direction that has to keep working: a name that is there is found; a name that
    is only part of a longer refused name, or of a member, is not.
    """
    characters = "the text at Probe holds characters no document can carry: U+0000"
    assert not names_construct(characters, "RS")
    assert names_construct("target 'l5x' cannot express CTU", "CTU")
    # a name that a longer refused name merely begins with is not a match
    assert not names_construct("target 'l5x' cannot express TONR", "TON")
    # and a member is a different construct from the block that owns it
    assert not names_construct("target 'l5x' cannot express TON.Q", "TON")


def test_a_case_that_is_not_pinned_cannot_be_built(case: Case) -> None:
    """The table is keyed by case name, so a case added without a row would
    raise a bare `KeyError` in the tests below. This one is defined first so that
    what a person sees is the message and not a traceback pointing into a test
    body — pytest runs a module's tests in definition order."""
    assert case.name in PINNED, (
        f"{case.name} has no PINNED row: add one, with the codes its `l5x` build "
        f"produces, and check each against §10's table"
    )


def test_every_case_refuses_exactly_what_it_is_pinned_to(case: Case) -> None:
    built = build_target(compiled_case(case), "l5x")
    if isinstance(built, Ok):
        produced = frozenset(d.code for d in built.value.diagnostics.errors)
    else:
        produced = frozenset(d.code for d in built.diagnostics.errors)
    assert produced == PINNED[case.name], (
        f"{case.name} produced {sorted(produced)}; if that is the change Task 1 "
        f"measured, update PINNED — and if it is not, this is a regression the "
        f"goldens would otherwise absorb"
    )


def test_every_refused_construct_is_backed_by_the_pack_own_tables(case: Case) -> None:
    """A refusal must be backed by the pack's own tables.

    The property: a block or function this program needs, that `CAPABILITIES`
    does not offer, has to appear in `REFUSALS` by name — `REFUSALS` being the
    pack's own record of what it cannot spell and why (cycle-2 design §8). A name
    in neither table is the pack refusing something it claims it can do, which is
    a bug in one of the two tables and never a baseline to pin.

    Asking `requirement_of` is what makes that decidable. The test this replaces
    read `E-CAP-003`'s *prose*, requiring every such message to contain a name
    from the tables as a substring — and the pack does not hold that rule, in both
    directions. `negotiate` raises the code from eight sites and only two name
    anything in the tables; the others are a type with no counterpart, a program
    with no routine, a retained tag, a duration past the target's range, text with
    illegal characters, and a name collision. So the old rule blessed the
    illegal-character refusal, whose message says only "holds characters no
    document can carry" and which matched — once folded to upper case, the way
    that rule compared — on `RS` inside `CHARACTERS`, and it accused the collision
    refusal, printing "Either the capability table is wrong or the check is" at a
    maintainer whose only fix is a rename. R173 keeps the intent and replaces the
    mechanism.

    What this does *not* cover, so that silence is not read as approval: the other
    six raising sites, which refuse for reasons that are not constructs in a
    capability table and are pinned one test apiece in `tests/targets/test_negotiate.py`
    — the headless POU, a type with no counterpart, a duration past the target's
    range, a retained tag, text XML cannot carry, and two names that sanitize to
    one. This sentence used to send the reader to `tests/targets/l5x/`, which names
    `E-CAP-003` once and only in a docstring; the six are in the negotiate file.
    What it also does not cover: `CAPABILITIES.unspellable_literals`, the pack's
    *other* refusal table. The
    old rule read both tables, and this one reads `REFUSALS` alone: no case in the
    corpus refuses a literal today (`l5x` cannot spell `TIME`, and none of the
    seven writes one), so widening the loop to literals would add a branch nothing
    in the corpus can reach. A case that does refuse a literal is caught by the
    code check above and not by the token check below, and that is a gap to close
    when such a case exists rather than one to paper over with an assertion no
    case runs.

    What it keeps from the old rule is its positive half, in the only form that is
    actually checkable — a construct the requirement carries and the pack refuses
    must be *named*, as a whole token, by an `E-CAP-003` the build produced — which
    is what stops the structural assertion above from being merely self-consistent.
    """
    compiled = compiled_case(case)
    requirement = requirement_of(compiled.project)
    known = CAPABILITIES.blocks | CAPABILITIES.functions
    refused = (requirement.blocks | requirement.functions) - known
    assert refused <= set(REFUSALS), (
        f"{case.name} needs {sorted(refused - set(REFUSALS))}, which is in neither "
        f"`CAPABILITIES` nor `REFUSALS`: the pack is refusing something it claims it "
        f"can do. Name it in `REFUSALS` with the reason if it genuinely cannot spell "
        f"it; otherwise the capability table is wrong."
    )

    built = build_target(compiled, "l5x")
    if isinstance(built, Ok):
        diagnostics = built.value.diagnostics.errors
    else:
        diagnostics = built.diagnostics.errors
    for diagnostic in diagnostics:
        assert diagnostic.code in DEFINED_CODES, diagnostic.code
    messages = [d.message for d in diagnostics if d.code == "E-CAP-003"]
    for name in sorted(refused):
        assert any(names_construct(message, name) for message in messages), (
            f"{case.name}: {name!r} is refused by the pack but no E-CAP-003 message "
            f"names it as a whole token; the messages were {messages}"
        )


def test_every_program_names_a_routine_it_contains(case: Case, document: ET.Element) -> None:
    """`MainRoutineName` pointing at a routine the program does not have is a
    program whose task runs nothing, and the file imports without complaint.
    The manual's reason for the attribute is exactly this."""
    for program in document.findall("./Controller/Programs/Program"):
        name = program.get("MainRoutineName")
        assert name is not None, program.get("Name")
        routines = {routine.get("Name") for routine in program.findall("./Routines/Routine")}
        assert name in routines, (program.get("Name"), name, routines)


def test_every_scheduled_program_exists(case: Case, document: ET.Element) -> None:
    """The other half: a task scheduling a program that is not there would leave
    the program unscheduled in fact and scheduled on paper."""
    declared = {
        program.get("Name") for program in document.findall("./Controller/Programs/Program")
    }
    scheduled = {
        program.get("Name")
        for program in document.findall(
            "./Controller/Tasks/Task/ScheduledPrograms/ScheduledProgram"
        )
    }
    assert scheduled
    assert scheduled <= declared, scheduled - declared


def test_every_declared_program_is_scheduled(case: Case, document: ET.Element) -> None:
    """And the third direction, which is the one that silently loses work: a
    program present and unreferenced is a program that never runs."""
    declared = {
        program.get("Name") for program in document.findall("./Controller/Programs/Program")
    }
    scheduled = {
        program.get("Name")
        for program in document.findall(
            "./Controller/Tasks/Task/ScheduledPrograms/ScheduledProgram"
        )
    }
    assert declared == scheduled, declared - scheduled


def test_every_emitted_name_is_a_legal_logix_identifier(case: Case, document: ET.Element) -> None:
    """`identifier` is idempotent, so anything this program wrote is already what
    `identifier` would make of it. A name that is not is a name that reached the
    document by some path other than the pack's one policy — which is the whole
    reason §10 says one policy read from two places."""
    checked = 0
    for element in document.iter():
        name = element.get("Name")
        if name is None:
            continue
        checked += 1
        assert identifier(name) == name, (element.tag, name)
        assert len(name) <= IDENTIFIER_LIMIT, (element.tag, name)
    assert checked, "the document declared no names at all"


def test_the_line_numbers_are_contiguous_from_zero(case: Case, document: ET.Element) -> None:
    """§6's assumption, stated as an assertion over the whole corpus: whichever
    way the product reads them, a gap or a repeated number is a claim about which
    line is which that neither reading can rescue."""
    for routine in document.iter("Routine"):
        numbers = [int(line.get("Number", "-1")) for line in routine.findall("./STContent/Line")]
        assert numbers == list(range(len(numbers))), routine.get("Name")


def test_no_routine_has_an_empty_line_number_list(case: Case, document: ET.Element) -> None:
    """A `<Routine>` with no `<Line>` imports as a routine that does nothing —
    which, for a case whose routine does something, is the failure this corpus
    exists to prevent."""
    for routine in document.iter("Routine"):
        assert routine.findall("./STContent/Line"), routine.get("Name")


# E1 p.37-38's component order, restricted to the components this pack emits, and
# §7's tag attributes. Both live here rather than inline so the assertions below
# can print the set a tag departed *from*, which is what a reader needs.
CONTROLLER_COMPONENTS = ("Tags", "Programs", "Tasks")
PROGRAM_COMPONENTS = ("Tags", "Routines")
TAG_ATTRIBUTES = ("Name", "TagType", "DataType", "Constant", "ExternalAccess")


def test_the_components_are_in_the_manual_s_order(case: Case, document: ET.Element) -> None:
    """E1 p.37-38 lists the file's components in order, and `<Tags>` precedes
    `<Programs>` precedes `<Tasks>`.

    The writer's own test pins this for one hand-built project; this is the same
    claim over the corpus, where the documents were built from real programs by
    the whole pipeline. The manual's full list holds components nothing here
    emits (`<DataTypes>`, `<Modules>`, `<AddOnInstructionDefinitions>`, the
    parameter connections, the watch lists), so the claim is its order restricted
    to the components that *are* emitted — asserted as equality, because the pack
    emits a fixed set and a fourth component appearing at either level would be a
    change to the file's shape that only a diff of an approved golden would show.
    """
    controller = document.find("./Controller")
    assert controller is not None
    assert [child.tag for child in controller] == list(CONTROLLER_COMPONENTS), (
        f"{case.name}: the controller's components are {[child.tag for child in controller]}, "
        f"not the manual's order {list(CONTROLLER_COMPONENTS)}"
    )
    for program in controller.findall("./Programs/Program"):
        assert [child.tag for child in program] == list(PROGRAM_COMPONENTS), (
            f"{case.name}/{program.get('Name')}: the program's components are "
            f"{[child.tag for child in program]}, not {list(PROGRAM_COMPONENTS)}"
        )


def test_every_tag_carries_the_manual_s_attributes(case: Case, document: ET.Element) -> None:
    """§7's tag attributes, for every tag in the document and at both scopes.

    `TagType="Base"` is what makes a tag a tag rather than an alias; `DataType`
    is the type a controller sizes the tag by; `ExternalAccess="Read/Write"` is
    the access an outside client gets, and a tag emitted without it is a tag a
    panel cannot write; `Constant` is `true` or `false` and nothing else, because
    the product reads it as a boolean.

    §7 also says `Radix` is a display preference and is omitted, and that
    `Dimensions` appears on an array — the one attribute allowed to join the set,
    which is why the check is "nothing beyond these" rather than "exactly these".
    """
    checked = 0
    for tag in document.iter("Tag"):
        checked += 1
        name = tag.get("Name")
        assert name, f"{case.name}: a <Tag> has no Name: {tag.attrib}"
        assert tag.get("TagType") == "Base", (name, tag.attrib)
        assert tag.get("DataType"), (name, tag.attrib)
        assert tag.get("ExternalAccess") == "Read/Write", (name, tag.attrib)
        assert tag.get("Constant") in ("true", "false"), (name, tag.attrib)
        assert tag.get("Radix") is None, (name, tag.attrib)
        unknown = set(tag.attrib) - set(TAG_ATTRIBUTES) - {"Dimensions"}
        assert not unknown, (
            f"{case.name}: the tag {name!r} carries {sorted(unknown)}, which §7 does "
            f"not list: {tag.attrib}"
        )
    assert checked, f"{case.name}: the document declared no <Tag> at all"


def test_every_ir_tag_is_declared_by_the_document(case: Case, document: ET.Element) -> None:
    """Every tag the IR carries, in the `<Tags>` the document declares for it.

    The routine text names its symbols, and a symbol the document never declares
    is one the controller has nothing behind: the routine imports and every
    reference to it is unresolved — the failure mode where the file looks right
    and the program does not run.

    Scope is part of the claim, so both ends are checked: a controller-scope tag
    must be under `<Controller><Tags>` and a program's under that program's own
    `<Tags>`, which is also what catches a tag emitted at the wrong scope. Names
    are compared through `identifier` because that is the spelling the document
    holds, and the assertion in this file above already pins that it is what the
    document *should* hold.
    """
    project = compiled_case(case).project
    controller = document.find("./Controller")
    assert controller is not None

    # Keyed dictionaries rather than sets, and the `Name` filter is not defensive
    # filler: `get` returns `str | None`, and three messages below print these
    # sorted, which needs a key type `sorted` can order. A `<Tag>` or `<Program>`
    # with no `Name` is already a failure of the attribute test above.
    declared = {
        name: tag
        for tag in controller.findall("./Tags/Tag")
        if (name := tag.get("Name")) is not None
    }
    checked = 0
    for tag in project.tags:
        checked += 1
        assert identifier(tag.name) in declared, (
            f"{case.name}: the controller-scope tag {tag.name!r} is in the IR and not "
            f"in <Controller><Tags>, which declares {sorted(declared)}"
        )

    programs = {
        name: program
        for program in controller.findall("./Programs/Program")
        if (name := program.get("Name")) is not None
    }
    assert programs, f"{case.name}: the document declares no program"
    for pou in project.pous:
        program = programs.get(identifier(pou.name))
        assert program is not None, (
            f"{case.name}: the POU {pou.name!r} is in the IR and not among the "
            f"document's programs {sorted(programs)}"
        )
        declared = {
            name: tag
            for tag in program.findall("./Tags/Tag")
            if (name := tag.get("Name")) is not None
        }
        for tag in pou.tags:
            checked += 1
            assert identifier(tag.name) in declared, (
                f"{case.name}/{pou.name}: the program tag {tag.name!r} is in the IR and "
                f"not in the program's <Tags>, which declares {sorted(declared)}"
            )
    assert checked, f"{case.name}: no program tag was reachable at all"


def test_the_document_parses_for_every_case(case: Case) -> None:
    """Redundant with the `document` fixture on purpose: this one fails with the
    case named and nothing else in the way, so a parse failure is read as a parse
    failure rather than as a broken assertion in a structural test."""
    ET.fromstring(document_or_skip(case))


def test_the_same_case_renders_the_same_bytes_twice(case: Case) -> None:
    """Determinism, per case. The goldens depend on it and a diff review of a
    golden that changed for no reason depends on it more.

    Two separate builds rather than two calls to the fixture: a fixture is
    evaluated once per test, so comparing it to itself would assert nothing.
    """
    first = build_target(compiled_case(case), "l5x")
    if isinstance(first, Err):
        pytest.skip(f"{case.name} is refused by the pack; see PINNED")
    second = build_target(compiled_case(case), "l5x")
    assert isinstance(second, Ok)
    assert first.value.artifact.text == second.value.artifact.text
