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
from ...dsl.stdlib import FB_PARAMS, STD_FUNCTIONS
from ...generators.base import Artifact
from ...generators.dialect import IEC, Dialect
from ...ir.needs import LiteralKind
from ...ir.program import Language, Project
from ...ir.types import IEC_BOOL, IEC_INT
from ..base import Capabilities, ControllerFacts, IoModel
from .compile import compile_project, validate_project

IDENTIFIER_LIMIT = 20
_UNSAFE = re.compile(r"[^A-Za-z0-9_]")

# Every block and function the ladder backend does not emit. The reasons are
# user-facing: `negotiate` puts them in `E-CAP-003`'s help line.
_REFUSALS: dict[str, str] = {
    "TP": "the MicroLogix ladder backend emits no pulse timer",
    "CTD": "the ladder backend emits no count-down block",
    "CTUD": "the ladder backend emits no count-up/down block",
    "F_TRIG": "the ladder backend emits no falling-edge block",
    "SR": "the ladder backend emits no set-dominant bistable",
    "RS": "the ladder backend emits no reset-dominant bistable",
    "TON.ET": "a timer's elapsed value is read as `.ACC` in milliseconds, not an IEC TIME",
    "TOF.ET": "a timer's elapsed value is read as `.ACC` in milliseconds, not an IEC TIME",
}
_REFUSALS.update(
    {
        name: "the MicroLogix ladder backend emits no standard function calls"
        for name in STD_FUNCTIONS
    }
)
# A block that is neither emitted nor named by a specific reason still needs a
# reason, or `E-CAP-003` would have no help line.
_REFUSALS.update(
    {
        name: "the MicroLogix ladder backend emits no such block"
        for name in FB_PARAMS
        if name not in {"TON", "TOF", "CTU", "R_TRIG"}
        and name not in _REFUSALS
    }
)

CAPABILITIES = Capabilities(
    languages=frozenset({Language.ST, Language.LD}),
    types=frozenset({IEC_BOOL, IEC_INT}),
    time_base_ns=10_000_000,
    io_model=IoModel.DATA_TABLE,
    supports_retain=True,
    vendor_packs=frozenset({"micrologix"}),
    blocks=frozenset({"TON", "TOF", "CTU", "R_TRIG"}),
    functions=frozenset(),
    refusals=_REFUSALS,
    unspellable_literals=frozenset({LiteralKind.TIME, LiteralKind.STRING, LiteralKind.REAL}),
    time_limit_ns=32_767 * 10_000_000,
)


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

    capabilities: Capabilities = CAPABILITIES
    dialect: Dialect = IEC

    def __init__(self, name: str) -> None:
        self.name = name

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

__all__ = ["CAPABILITIES", "ML1100", "ML1400", "MicroLogixTarget", "identifier"]
