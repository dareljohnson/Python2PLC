"""The Studio 5000 pack: Logix 5000, as this project understands it.

Nothing in this module registers anything. `targets/__init__.py` imports `L5X`
and registers it at the bottom of *that* file, which is where the pack becomes
reachable and which keeps the dependency one-way: a pack imports `targets.base`,
and only the registry imports the pack. The shape is `generators/__init__.py`'s,
for the reason recorded there.

The consequence worth stating, because it is what the last step of this task
exists for: importing this module is not what puts the pack in the registry, and
a test that imports it cannot tell you whether the production entry points can
see it. A missing registration line is invisible to any test file that imports
this one, and what a user gets instead is `E-CAP-004` naming a target that
exists.

The three files beside this one are the pack's three jobs — what it can do
(`capabilities`), how it spells things (`dialect`), and how it writes them
(`writer`). Nothing here decides anything: this module is assembly, so that a
bug in the pack is always a bug in one of the three.
"""

from __future__ import annotations

from collections.abc import Mapping

from ...diagnostics import DiagnosticSet, error
from ...generators.base import Artifact
from ...generators.dialect import Dialect
from ...ir.program import Language, Project
from ..base import Capabilities, ControllerFacts
from .capabilities import CAPABILITIES, identifier
from .dialect import LOGIX
from .writer import artifact_name, document


class L5xTarget:
    """A Logix 5000 controller, exported as `.L5X`."""

    name = "l5x"

    capabilities: Capabilities = CAPABILITIES
    dialect: Dialect = LOGIX
    uses_texts = True

    def identifier(self, raw: str) -> str:
        """The pack's identifier rule. The same function `LOGIX.name` is."""
        return identifier(raw)

    def validate(self, project: Project) -> DiagnosticSet:
        """A subroutine routine is a MicroLogix program-file construct."""
        problems = [
            error(
                "E-CAP-003",
                f"target 'l5x' cannot express subroutine routine "
                f"'{routine.name}'",
                routine.span,
                "subroutine program files are a MicroLogix ladder feature",
            )
            for pou in project.pous
            for routine in pou.routines
            if routine.subroutine
        ]
        return DiagnosticSet(tuple(problems))

    def write(
        self,
        project: Project,
        texts: Mapping[tuple[str, str], str],
        facts: ControllerFacts,
    ) -> Artifact:
        """The whole document, wrapped as an artifact.

        Total, and this is where that is worth restating: the caller is
        `build_target`, which has already run `negotiate`, so a project that
        reaches here has been checked. Anything that raises inside `document` is
        this project's bug and should be loud.
        """
        return Artifact(
            name=artifact_name(project),
            language=self._language(project),
            text=document(project, texts, facts),
        )

    @staticmethod
    def _language(project: Project) -> Language:
        """The language the artifact is *in*.

        §6: the container carries ST routines in cycle 2, so this is `ST` even
        though the project may hold a routine in another language — but a project
        whose routines are all in another language cannot get here, because
        `negotiate` refused the language first. Reading the first routine rather
        than hard-coding `ST` is what makes that statement checkable; when one
        document can carry several languages, cycle 3 changes this to a set
        rather than leaving a lie in place.
        """
        for pou in project.pous:
            for routine in pou.routines:
                return routine.language
        return Language.ST


L5X = L5xTarget()

__all__ = ["L5X", "L5xTarget"]
