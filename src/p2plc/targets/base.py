"""What a target is.

A target is one controller family: what it can express, how it spells what it can
express, and how it writes a file. `generators/` and `targets/` never import each
other — the one abstraction both sides name is `Dialect`, which lives beside the
traversal it parameterizes — so this module imports `generators/base.py` and
`generators/dialect.py` and nothing else from that package.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from ..diagnostics import DiagnosticSet
from ..generators.base import Artifact
from ..generators.dialect import Dialect
from ..ir.needs import LiteralKind
from ..ir.program import Language, Project
from ..ir.types import IecType


class IoModel(StrEnum):
    """How a target names its I/O, which is what decides whether a binding is derivable."""

    TAG_BASED = "TAG_BASED"
    DATA_TABLE = "DATA_TABLE"
    FIXED_CHANNEL = "FIXED_CHANNEL"


@dataclass(frozen=True, slots=True)
class Capabilities:
    """What one target can express.

    The first six fields are the design spec's §9 sketch verbatim. The rest were
    added by cycle 2 (§4): `blocks`, `functions` and `refusals` are what make a
    capability refusal a table a test can fail on *by name* rather than a
    sentence, `unspellable_literals` is the home for a divergence with no name to
    refuse against — a literal kind whose spelling the evidence leaves open — and
    `time_limit_ns` is the largest duration the target can represent (DINT
    milliseconds on Logix, a 16-bit preset on MicroLogix), which is what lets
    `E-CAP-003` refuse a preset past the range without the negotiation knowing
    any vendor's word width.

    `refusals` maps a name that appears in none of `blocks`, `functions` or
    `instructions` to the reason it is absent, so `E-CAP-003`'s help line comes
    from the pack rather than from the negotiation, which knows nothing of a
    vendor's instruction set.
    """

    languages: frozenset[Language]
    types: frozenset[IecType]
    time_base_ns: int
    io_model: IoModel
    supports_retain: bool
    vendor_packs: frozenset[str]
    blocks: frozenset[str]
    functions: frozenset[str]
    refusals: Mapping[str, str]
    unspellable_literals: frozenset[LiteralKind]
    time_limit_ns: int | None
    instructions: frozenset[str] = frozenset()


def quantize(ns: int, base_ns: int) -> int:
    """``ns`` rounded to the nearest multiple of ``base_ns``, ties away from zero.

    Ties away from zero rather than to even, because this number is a *preset*
    somebody chose: 2.5 ms on a 1 ms base becomes 3 ms, which is the value a PLC
    programmer expects and the value that keeps a timer's stated intent visible.

    A base of zero or one is the identity, and is how a target says "no rounding".
    """
    if base_ns <= 1:
        return ns
    magnitude = (abs(ns) + base_ns // 2) // base_ns
    return -magnitude if ns < 0 else magnitude


@dataclass(frozen=True, slots=True)
class ControllerFacts:
    """What only the user knows about the controller the file is for.

    Two facts, both of which the IR cannot derive and this project must not
    invent: the processor type (§6) and the chassis address each logical I/O
    channel lives at (§9). A target that needs neither ignores both.

    ``io_aliases`` is keyed by the DSL's logical channel — ``"DI0"``, ``"DO0"``,
    ``"AI0"``, ``"AO0"`` — and valued with the target's own address, for Logix a
    module tag such as ``"Local:1:I.Data.0"``. When a channel is present the writer
    emits an alias and the negotiation's ``W-CAP-013`` does not fire; when it is
    absent the tag is a plain base tag and the warning says so.
    """

    processor: str | None = None
    io_aliases: Mapping[str, str] | None = None


class Target(Protocol):
    """One controller family: what it can do, how it spells things, how it writes."""

    name: str
    capabilities: Capabilities
    dialect: Dialect
    # Whether `build_target` must render the ST routine bodies for this target.
    # A ladder target ignores them, and some statements have no ST spelling.
    uses_texts: bool

    def identifier(self, raw: str) -> str:
        """A declared name as this target requires it to be spelled.

        The same function `dialect.name` applies to a name in the routine text,
        read from a second place so a diagnostic can compare it with the name the
        author actually wrote.

        This is a *policy*, not a report. `W-CAP-014` and the collision error are
        raised by `negotiate` (Task 7), which reads `requirement.names` and calls
        this — spec §10 says one pure function produces every target diagnostic,
        and a second producer is a second thing a caller can forget to run.
        """
        ...

    def validate(self, project: Project) -> DiagnosticSet:
        """Target-specific checks a capability table cannot express.

        A capability table can say "no TON"; it cannot say "this routine's body
        is a `for` loop, and ladder has no rung for it". A target that emits a
        language with a different control-flow model uses this hook to refuse the
        construct *before* `write`, keeping `write` total. Most targets return an
        empty set.
        """
        ...

    def write(
        self,
        project: Project,
        texts: Mapping[tuple[str, str], str],
        facts: ControllerFacts,
    ) -> Artifact:
        """The whole document.

        **Total**: it cannot fail for a user's reason. Every user-facing failure
        was decided by `negotiate` before this was called, so a failure in here is
        an `E-IR` bug rather than a diagnostic about the user's program.

        `texts` is keyed by `(program name, routine name)` because a routine is
        what the document contains, and two programs may each have a `run`.
        """
        ...


# `Artifact` is here because `Target.write` returns one and a target's own test
# imports it from this module: `no_implicit_reexport` is on, so a name another
# module imports from here has to be listed rather than merely bound.
__all__ = ["Artifact", "Capabilities", "ControllerFacts", "IoModel", "Target", "quantize"]
