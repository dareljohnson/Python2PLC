"""The MicroLogix 1100/1400 target.

The controller is ladder-only, so this pack emits a rung listing and a symbol
CSV for RSLogix Micro's ASCII editor, not Structured Text. The 1100 can use the
free Starter Lite edition; the 1400 needs the paid full edition. The `.RSS`
automation helper is a separate step; this module's artifact is text a person
imports, which is the only route Starter Lite exposes.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from ...diagnostics import DiagnosticSet
from ...dsl.stdlib import FB_PARAMS, REFUSED_INSTRUCTIONS, STD_FUNCTIONS
from ...generators.base import Artifact
from ...generators.dialect import IEC, Dialect
from ...ir.needs import LiteralKind
from ...ir.program import Language, Project
from ...ir.types import IEC_BOOL, IEC_INT, IEC_STRING
from ..base import Capabilities, ControllerFacts, IoModel
from .compile import (
    SUPPORTED_BLOCKS,
    SUPPORTED_FUNCTIONS,
    SUPPORTED_INSTRUCTIONS,
    compile_project,
    validate_project,
)

IDENTIFIER_LIMIT = 20
_UNSAFE = re.compile(r"[^A-Za-z0-9_]")

# Every block and function the ladder backend does not emit. The reasons are
# user-facing: `negotiate` puts them in `E-CAP-003`'s help line.
_REFUSALS: dict[str, str] = {}
_REFUSALS.update(
    {
        name: "the MicroLogix ladder backend emits no standard function calls"
        for name in STD_FUNCTIONS
        if name not in SUPPORTED_FUNCTIONS
    }
)
# A block that is neither emitted nor named by a specific reason still needs a
# reason, or `E-CAP-003` would have no help line.
_REFUSALS.update(
    {
        name: "the MicroLogix ladder backend emits no such block"
        for name in FB_PARAMS
        if name not in SUPPORTED_BLOCKS and name not in _REFUSALS
    }
)
_REFUSALS.update(REFUSED_INSTRUCTIONS)

# Both processors implement PID with the same 23-word PD control block. The
# installed RSLogix Micro Starter Lite help page lists only the 1200/1400/1500;
# the MicroLogix 1100 reference manual (1763-RM001D-EN-P, ch. 19 and appendix A)
# lists PID for the 1100 with a PD9-PD255 file, so the manual wins. Keep the two
# names separate: the models already differ in I/O capacity, and a later slice
# may add another difference.
CAPABILITIES = Capabilities(
    languages=frozenset({Language.ST, Language.LD}),
    types=frozenset({IEC_BOOL, IEC_INT, IEC_STRING}),
    time_base_ns=10_000_000,
    io_model=IoModel.DATA_TABLE,
    supports_retain=True,
    vendor_packs=frozenset({"micrologix"}),
    blocks=SUPPORTED_BLOCKS,
    functions=SUPPORTED_FUNCTIONS,
    refusals=_REFUSALS,
    unspellable_literals=frozenset({LiteralKind.TIME, LiteralKind.REAL}),
    time_limit_ns=32_767 * 10_000_000,
    instructions=SUPPORTED_INSTRUCTIONS,
)

CAPABILITIES_1400 = CAPABILITIES


def identifier(raw: str) -> str:
    """A MicroLogix symbol: letters, digits and underscores, at most 20 characters."""
    text = _UNSAFE.sub("_", raw)
    if not text or text[0].isdigit():
        text = f"_{text}"
    return text[:IDENTIFIER_LIMIT]


class MicroLogixTarget:
    """The shared ladder backend for the 1100 and 1400.

    The two processors differ in I/O capacity, data files and tooling, not in the
    rung text this first slice emits, so one class carries both names. A later
    slice can split capabilities by model without moving the compiler.
    """

    dialect: Dialect = IEC
    uses_texts = False

    def __init__(self, name: str) -> None:
        self.name = name
        self.capabilities = CAPABILITIES if name == "ml1100" else CAPABILITIES_1400

    def identifier(self, raw: str) -> str:
        return identifier(raw)

    def validate(self, project: Project) -> DiagnosticSet:
        return validate_project(project)

    def write(
        self,
        project: Project,
        texts: Mapping[tuple[str, str], str],
        facts: ControllerFacts,
    ) -> Artifact:
        """The rung listing and symbol table, as one text artifact.

        ``texts`` is the ST rendering `build_target` always produces; a ladder
        target does not use it, and the parameter is part of the shared protocol.
        """
        del texts, facts
        ladder = compile_project(project)
        label = "MicroLogix 1100" if self.name == "ml1100" else "MicroLogix 1400"
        return Artifact(
            name=f"{identifier(project.name)}.LAD.txt",
            language=Language.LD,
            text=ladder.text(project.name, label),
        )


ML1100 = MicroLogixTarget("ml1100")
ML1400 = MicroLogixTarget("ml1400")

__all__ = [
    "CAPABILITIES",
    "CAPABILITIES_1400",
    "ML1100",
    "ML1400",
    "MicroLogixTarget",
    "identifier",
]
