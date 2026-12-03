"""The composition root: a compiled program and a target name, or every reason not.

Spec §4.3 splits the graph in two — `generators/` renders without knowing what a
target is, `targets/` writes documents without knowing how Structured Text is
produced — and this module is the only place the two halves meet. That is why it
exists rather than the work happening in the CLI: a caller that wanted a document
should not have to know the order of three steps, and a test should not have to
drive a command line to check one.

**The order is the point.** Everything the frontend had to say, then everything
the target cannot do, then — only if there is nothing fatal — the text. Nothing
is rendered before `negotiate` has decided, so a refusal never costs the work of
producing a document nobody will keep.
"""

from __future__ import annotations

from dataclasses import dataclass

from .diagnostics import CompileResult, DiagnosticSet, Err, Ok
from .frontend.compiler import Compiled
from .generators.base import Artifact
from .generators.st import StGenerator
from .ir.needs import requirement_of
from .ir.program import Project
from .targets import target_for
from .targets.base import ControllerFacts, Target
from .targets.negotiate import negotiate


@dataclass(frozen=True, slots=True)
class BuildResult:
    """A document, and everything either half wanted to say about it.

    The diagnostics are here rather than reported and forgotten because a build
    that only warned is a *success*, and its warnings are the user's only notice
    that the controller will show them something other than what they wrote.
    """

    artifact: Artifact
    diagnostics: DiagnosticSet


def routine_texts(project: Project, target: Target) -> dict[tuple[str, str], str]:
    """Every routine's body, rendered through the target's dialect.

    Keyed by `(program name, routine name)` because a routine is what the
    document holds and two programs may each have a `run`. Rendering is the
    generator's job and the dialect's spelling is the target's, so this function
    supplies neither: it hands the generator the dialect and collects the result.
    """
    generator = StGenerator()
    return {
        (pou.name, routine.name): generator.emit_routine(project, pou, routine, target.dialect)
        for pou in project.pous
        for routine in pou.routines
    }


def build_target(
    compiled: Compiled,
    target_name: str,
    *,
    facts: ControllerFacts | None = None,
    target: Target | None = None,
) -> CompileResult[BuildResult]:
    """One document for one program, or every reason there is not one.

    The three steps, in order:

    1. resolve the target by name (`E-CAP-004` if there is no such target);
    2. `negotiate` the program's requirement against its capabilities, and stop
       if there is anything fatal;
    3. render the routines, when the target uses them, and let it write the
       document.

    A pass returns the frontend's diagnostics *and* the target's, in that order,
    because that is the order the user would meet them in: their own program's
    warnings, then what the controller will do differently.
    """
    if target is not None:
        # A caller who already holds a target passes it here, and it is a `Target`
        # rather than a `CompileResult`: there is nothing to resolve and nothing to
        # refuse. Reading `.value` off it — as the branch below does, where it is a
        # `CompileResult[Target]` — raises `AttributeError` for exactly the caller
        # this parameter exists for.
        selected = target
    else:
        chosen = target_for(target_name)
        if isinstance(chosen, Err):
            return chosen
        selected = chosen.value

    selected_facts = facts if facts is not None else ControllerFacts()
    aliased = frozenset(selected_facts.io_aliases or {})
    # The target's own check first: a capability table can say "no TON", but only
    # the target can say "this body is a loop and ladder has no rung for it".
    checks = selected.validate(compiled.project)
    problems = negotiate(requirement_of(compiled.project), selected, aliased=aliased)
    diagnostics = checks + problems
    if diagnostics.has_errors():
        return Err(compiled.diagnostics + diagnostics)

    texts = (
        routine_texts(compiled.project, selected) if selected.uses_texts else {}
    )
    artifact = selected.write(compiled.project, texts, selected_facts)
    return Ok(
        BuildResult(
            artifact=artifact,
            diagnostics=compiled.diagnostics + diagnostics,
        )
    )
