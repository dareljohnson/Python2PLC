"""What a generator is.

Languages and targets are orthogonal in this design: five languages and three
targets, not fifteen traversals. A generator declares the one language it
produces and nothing else, which is what lets the LD/FBD/SFC generators arrive
in a later cycle as a new module and a `register()` call.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar, Protocol

from ..diagnostics import CompileResult
from ..ir.program import Language, Pou, Project


@dataclass(frozen=True, slots=True)
class Artifact:
    """One emitted file: the name to write it under, its language, and its text.

    Text rather than a path, so a caller decides where it lands. The GUI shows
    an artifact in a preview pane and the CLI writes it to a directory, and
    neither should have to own the other's I/O.
    """

    name: str
    language: Language
    text: str


class Generator(Protocol):
    """Turns one POU into text in one IEC 61131-3 language."""

    language: ClassVar[Language]

    def emit(self, project: Project, pou: Pou) -> CompileResult[Artifact]:
        """Emit one POU.

        The whole project is passed because a POU refers to controller-scoped
        tags by bare name, and a generator that cannot resolve those cannot
        declare them either.
        """
        ...
