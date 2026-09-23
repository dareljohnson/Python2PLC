"""The generator registry.

A missing generator is a capability diagnostic, not `None` and not an exception.
Asking this build for SFC is a user asking for something the tool cannot do,
which is the same category as a type error rather than a bug in the tool.
"""

from __future__ import annotations

from ..diagnostics import CompileResult, DiagnosticSet, Err, Ok, error
from ..ir.program import Language, Project
from .base import Artifact, Generator
from .st import StGenerator

GENERATORS: dict[Language, Generator] = {}


def register(generator: Generator) -> None:
    """Add a generator, replacing any earlier one for the same language.

    Replacing rather than rejecting lets a later cycle's better generator win
    without a migration step.
    """
    GENERATORS[generator.language] = generator


def available_languages() -> tuple[Language, ...]:
    """The languages this build can emit, in a stable order."""
    return tuple(sorted(GENERATORS, key=lambda language: language.value))


def generator_for(language: Language) -> CompileResult[Generator]:
    """The generator for a language, or a capability diagnostic."""
    try:
        return Ok(GENERATORS[language])
    except KeyError:
        available = ", ".join(language.value for language in available_languages())
        return Err(
            DiagnosticSet(
                (
                    error(
                        "E-CAP-001",
                        f"this build cannot emit {language.value}",
                        None,
                        f"it emits: {available}" if available else "it emits nothing yet",
                    ),
                )
            )
        )


def emit_project(
    project: Project, language: Language
) -> CompileResult[tuple[Artifact, ...]]:
    """Emit every POU in a project, in declaration order.

    Stops at the first POU that will not fit and returns nothing, because a
    partial build is worse than a refused one: half a controller program looks
    like a whole one until it runs.
    """
    found = generator_for(language)
    if isinstance(found, Err):
        return found
    generator = found.value
    artifacts: list[Artifact] = []
    for pou in project.pous:
        emitted = generator.emit(project, pou)
        if isinstance(emitted, Err):
            return emitted
        artifacts.append(emitted.value)
    return Ok(tuple(artifacts))


__all__ = [
    "GENERATORS",
    "Artifact",
    "Generator",
    "available_languages",
    "emit_project",
    "generator_for",
    "register",
]

# The registry is a mechanism until something is in it. Registering here, after
# `register` exists, keeps the dependency one-way: a generator module imports
# `base`, and only the package imports the generator.
register(StGenerator())
