"""Everything a target cannot express, decided before anything is written.

One pure function, so every failure is known before a byte of output exists —
which is the design spec's §10 requirement stated as a function rather than a
convention. It reads the `Requirement` and the target's `Capabilities` and
nothing else, so it is testable without a writer, a pack or a filesystem.

Names are read here too, and only here: §10's first sentence says *one* pure
function produces every target diagnostic, and a second producer is a second
thing a caller has to remember to run. `Target.identifier` supplies the policy;
this supplies the report — `W-CAP-014` when a name would be written differently
from how it was typed, and `E-CAP-003` when two names would be written the same.
"""

from __future__ import annotations

from ..diagnostics import Diagnostic, DiagnosticSet, error, warning
from ..ir.needs import Name, NameKind, Requirement, TimeUseKind
from ..ir.types import FbInstanceType, TimeType
from .base import IoModel, Target, quantize


def _illegal_characters(value: str) -> list[str]:
    """The characters in ``value`` that no XML 1.0 document can carry, sorted.

    XML 1.0's `Char` production is ``#x9 | #xA | #xD | [#x20-#xD7FF] |
    [#xE000-#xFFFD] | [#x10000-#x10FFFF]`` — tab, LF, CR, then the ranges either
    side of the surrogates, minus the two non-characters at the end of the BMP. A
    doc or a STRING holding anything else cannot be carried by any XML document,
    so it is a capability refusal rather than an escaping problem.

    Written as arithmetic rather than as the set of legal characters it is the
    complement of: that set was measured at 1,112,033 members, 67,109,080 bytes
    by `sys.getsizeof`, and 1.018 s plus 140.9 MB of retained memory at import —
    paid by every run for a comparison that costs nothing. **The two ranges are
    asymmetric on purpose:** ``FFFE`` and ``FFFF`` are excluded at the end of the
    BMP while ``10FFFE`` and ``10FFFF`` are legal, so a predicate ending
    ``<= 0x10FFFF`` for both would swallow the two BMP non-characters.
    """
    return sorted(
        {
            character
            for character in value
            if not (
                character in "\t\n\r"
                or 0x20 <= ord(character) <= 0xD7FF
                or 0xE000 <= ord(character) <= 0xFFFD
                or 0x10000 <= ord(character) <= 0x10FFFF
            )
        }
    )


def negotiate(
    requirement: Requirement,
    target: Target,
    *,
    aliased: frozenset[str] = frozenset(),
) -> DiagnosticSet:
    """What this target cannot express about this program. Pure.

    ``aliased`` is the set of logical channels the user has supplied a chassis
    address for (``"DI0"``, ``"DO0"``, …). Those tags are bound by the writer, so
    ``W-CAP-013`` — "emitted as an unbound tag" — would be false about them.
    Everything else about the function remains a comparison of the requirement
    with the target's capabilities.
    """
    capabilities = target.capabilities
    problems: list[Diagnostic] = []

    for language in sorted(requirement.languages, key=lambda item: item.value):
        if language not in capabilities.languages:
            problems.append(
                error(
                    "E-CAP-002",
                    f"target {target.name!r} does not support {language.value}",
                    None,
                    f"rewrite as one of: "
                    f"{', '.join(sorted(spoken.value for spoken in capabilities.languages))}"
                    if capabilities.languages
                    else "this target accepts no language this build emits",
                )
            )

    for iec in sorted(requirement.types, key=lambda item: item.name):
        if isinstance(iec, FbInstanceType):
            # A declared FB instance appears in `types` only because the instance
            # *is* the structure the document declares. It is not a type a pack can
            # claim: `FbInstanceType`'s generated equality includes `params`, so a
            # matching one cannot be written into `Capabilities.types` without
            # knowing every tag's declared parameters. The fact is the *block*; the
            # blocks loop below owns it and is the only loop that can carry the
            # pack's reason. One fact, one diagnostic.
            continue
        if isinstance(iec, TimeType):
            # §7's mapping table retypes a TIME tag rather than refusing it:
            # `| TimeType tag | DataType="DINT", milliseconds, with W-CAP-012 |`.
            # §10's `E-CAP-003` row is "a type with no counterpart", and §7 gives
            # TIME one — so refusing it here would contradict the very warning the
            # `W-CAP-012` loop below raises about the same tag, and would make
            # `_data_type`'s "the spelling of a decision rather than the decision"
            # false. `Capabilities.types` keeps its meaning (the types the target
            # can *hold*), so that warning's condition is untouched. One fact, one
            # diagnostic — and this fact's diagnostic is the warning.
            continue
        if iec not in capabilities.types:
            problems.append(
                error(
                    "E-CAP-003",
                    f"target {target.name!r} has no {iec.name}",
                    None,
                    "use a type this controller has, or select another target",
                )
            )

    for name in sorted(
        requirement.blocks | requirement.functions | requirement.instructions
    ):
        known = capabilities.blocks | capabilities.functions | capabilities.instructions
        if name in known:
            continue
        problems.append(
            error(
                "E-CAP-003",
                f"target {target.name!r} cannot express {name}",
                None,
                capabilities.refusals.get(name, "this target has no such instruction"),
            )
        )

    # A block can be expressible while one of its members is not. That refusal is
    # per construct, keyed ``<block>.<member>`` exactly as the pack's table spells
    # it, and only for a block the table already claims: a refused block's
    # members are not a second finding, they are the same one.
    seen_members: set[str] = set()
    for member_use in requirement.members:
        if member_use.block not in capabilities.blocks:
            continue
        key = f"{member_use.block}.{member_use.member}"
        if key in seen_members:
            continue
        seen_members.add(key)
        reason = capabilities.refusals.get(key)
        if reason is not None:
            problems.append(
                error(
                    "E-CAP-003",
                    f"target {target.name!r} cannot express {key}",
                    member_use.span,
                    reason,
                )
            )

    for pou in requirement.headless_pous:
        problems.append(
            error(
                "E-CAP-003",
                f"program {pou.name!r} has no routine, so there is nothing to export",
                pou.span,
                "give it a @routine, or remove it",
            )
        )

    for tag in requirement.retains:
        if not capabilities.supports_retain:
            problems.append(
                error(
                    "E-CAP-003",
                    f"target {target.name!r} cannot mark {tag.name!r} as retained",
                    tag.span,
                    "drop the retain, or select a target that has retentive tags",
                )
            )

    if TimeType() not in capabilities.types:
        for use in requirement.time_uses:
            if use.kind is TimeUseKind.TAG:
                problems.append(
                    warning(
                        "W-CAP-012",
                        f"{use.where} is a TIME tag retyped to DINT on target "
                        f"{target.name!r}: it is written as whole milliseconds",
                        use.span,
                        "the type is the target's now, and the value is a count in "
                        "the target's own time base: milliseconds, not nanoseconds",
                    )
                )

    for use in requirement.time_uses:
        # `quantize` answers in ticks, not nanoseconds — its own test pins
        # `quantize(5_000_000_000, 1_000_000) == 5000` — so the comparison is
        # made in nanoseconds, on the value the controller will hold. Comparing
        # the tick count with `use.ns` would fire on every exact duration, and
        # the message below would report a value that never changed.
        #
        # `quantize` is also the identity for a base of zero or one, which is how
        # a target says "no rounding" (`base.py`), so for those bases the value
        # the controller holds is `use.ns` itself. Multiplying by a zero base
        # instead reports 0 ns for every duration: `W-CAP-011` fires on every
        # use, and the range check below compares 0 against the limit and so can
        # never refuse anything.
        base_ns = capabilities.time_base_ns
        rounded = quantize(use.ns, base_ns)
        effective_ns = rounded * base_ns if base_ns > 1 else use.ns
        if effective_ns != use.ns:
            problems.append(
                warning(
                    "W-CAP-011",
                    f"{use.ns} ns lost precision on a {base_ns} ns base; "
                    f"the nearest representable value is {effective_ns} ns",
                    use.span,
                    "use a duration the target can represent exactly, or accept the rounding",
                )
            )
        if (
            capabilities.time_limit_ns is not None
            and abs(effective_ns) > capabilities.time_limit_ns
        ):
            problems.append(
                error(
                    "E-CAP-003",
                    f"{use.where} is {effective_ns} ns, past what "
                    f"{target.name!r} can represent",
                    use.span,
                    f"the largest value this target holds is "
                    f"{capabilities.time_limit_ns} ns",
                )
            )

    # Not `use`: that name is the `time_uses` loop variable above, and reusing it
    # makes `mypy` read this loop's uses as `TimeUse`s (assignment and
    # comparison-overlap), which is a true statement about the name and a false
    # one about the code.
    for literal in requirement.literals:
        if literal.kind in capabilities.unspellable_literals:
            problems.append(
                error(
                    "E-CAP-003",
                    f"target {target.name!r} cannot spell a {literal.kind.value} literal",
                    literal.span,
                    "the vendor manual this pack was written from does not document "
                    "this spelling, so the pack refuses rather than guesses",
                )
            )

    for text in requirement.texts:
        illegal = _illegal_characters(text.value)
        if illegal:
            rendered = ", ".join(f"U+{ord(character):04X}" for character in illegal)
            problems.append(
                error(
                    "E-CAP-003",
                    f"the text at {text.where} holds characters no document can carry: {rendered}",
                    text.span,
                    "remove them, or split the text",
                )
            )

    if capabilities.io_model is IoModel.TAG_BASED:
        for tag in requirement.io_tags:
            if tag.io is None:
                # Not an I/O-bound tag. The writer's `_io_note` reads the same
                # fact behind the same guard; a warning here would name a channel
                # that does not exist.
                continue
            if f"{tag.io.kind.value}{tag.io.channel}" in aliased:
                # The user supplied the chassis address; the writer emits an alias
                # and this warning would be false.
                continue
            problems.append(
                warning(
                    "W-CAP-013",
                    f"{tag.name} is bound to channel "
                    f"{tag.io.kind.value} {tag.io.channel}, emitted as an unbound tag",
                    tag.span,
                    "alias it to a module tag in Logix Designer",
                )
            )

    problems.extend(_naming(requirement, target))

    return DiagnosticSet(tuple(problems))


def _naming(requirement: Requirement, target: Target) -> tuple[Diagnostic, ...]:
    """§10's naming rows: what the target would write, against what was written.

    Two diagnostics, from one pass, because they are two answers to one question.
    ``W-CAP-014`` fires when `identifier` changes a name at all — the document
    will say something the author did not type, and they are entitled to know
    before they import it. ``E-CAP-003`` fires when two names *converge*, which
    no rename can fix: one of the two would have to be invented, and inventing a
    name is the one thing this cycle forbids.

    The order visited is ``requirement.names``'s own, which is declaration order
    out of the file and therefore the same on every machine. Nothing here sorts,
    and nothing needs to: a ``Name`` is frozen, so sorting these would mean
    inventing a key as well.
    """
    found: list[Diagnostic] = []
    seen: dict[tuple[str, str, str], str] = {}
    for name in requirement.names:
        spelled = target.identifier(name.raw)
        if spelled != name.raw:
            found.append(
                warning(
                    "W-CAP-014",
                    f"{name.raw!r} is written as {spelled!r} in a "
                    f"{target.name} document",
                    name.span,
                    "the controller will not show the name you typed",
                )
            )
        key = (*_namespace(name), spelled)
        previous = seen.get(key)
        if previous is not None and previous != name.raw:
            found.append(
                error(
                    "E-CAP-003",
                    f"{name.raw!r} and {previous!r} both become {spelled!r} on "
                    f"{target.name!r}, which cannot hold both",
                    name.span,
                    "rename one of them; the collision cannot be resolved for you",
                )
            )
        else:
            seen[key] = name.raw
    return tuple(found)


def _namespace(name: Name) -> tuple[str, str]:
    """Where a declared name lives, for deciding whether two of them collide.

    Two names collide when they would be written the same *and* something would
    have to tell them apart:

    * controller tags are written bare in some routine, so they are one
      namespace;
    * a program's own tags and its routines are both inside that program's
      element, so they are one namespace per program;
    * the controller's name and each program's name are each written once, on
      their own element, so a name of that kind shares a namespace only with
      other names of that same kind — all program names together, the controller
      name alone.

    This is the conservative reading, and the conservative direction is the one
    §8 asks for: Logix may well accept a controller tag and a program of the
    same name, but a document that does is at best confusing, and a false refusal
    costs the author a rename while a false acceptance costs them an import that
    will not load.
    """
    match name.kind:
        case NameKind.CONTROLLER:
            return ("controller", "")
        case NameKind.PROGRAM:
            return ("program", "")
        case NameKind.TAG | NameKind.ROUTINE:
            return ("members", name.scope)
    raise AssertionError(f"unhandled name kind {name.kind!r}")
