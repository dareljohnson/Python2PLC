"""The target registry.

A missing target is a capability diagnostic, not `None` and not an exception —
the same shape as the generator registry, for the same reason: asking this build
for MicroLogix is a user asking for something the tool cannot do, not a bug in
the tool.

`targets/l5x/` is imported at the bottom of this module and registered there, so
a pack is reachable as soon as one exists and nothing has to be added to a list
anywhere else. A pack imports `targets.base`, never this module, so the import
runs one way — the registry knows the pack, and the pack does not know the
registry.
"""

from __future__ import annotations

from ..diagnostics import CompileResult, DiagnosticSet, Err, Ok, error
from .base import Capabilities, ControllerFacts, IoModel, Target
from .l5x import L5X
from .micrologix import ML1100, ML1400

TARGETS: dict[str, Target] = {}


def register(target: Target) -> None:
    """Add a target, replacing any earlier one under the same name."""
    TARGETS[target.name] = target


def available_targets() -> tuple[str, ...]:
    """The targets this build can write for, in a stable order."""
    return tuple(sorted(TARGETS))


def target_for(name: str) -> CompileResult[Target]:
    """The target of that name, or a capability diagnostic listing the others."""
    try:
        return Ok(TARGETS[name])
    except KeyError:
        available = ", ".join(available_targets())
        return Err(
            DiagnosticSet(
                (
                    error(
                        "E-CAP-004",
                        f"this build has no target named {name!r}",
                        None,
                        f"it writes: {available}" if available else "it writes nothing yet",
                    ),
                )
            )
        )


__all__ = [
    "L5X",
    "ML1100",
    "ML1400",
    "TARGETS",
    "Capabilities",
    "ControllerFacts",
    "IoModel",
    "Target",
    "available_targets",
    "register",
    "target_for",
]

# The registry is a mechanism until something is in it. Registering here, after
# `register` exists, keeps the dependency one-way: a pack imports `base`, and
# only the package imports the pack.
register(L5X)
register(ML1100)
register(ML1400)
