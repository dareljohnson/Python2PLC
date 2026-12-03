"""The compilation pipeline: source text in, validated IR out.

This is the one entry point the CLI, the GUI and the tests share. The passes run
in a fixed order and the first failure returns immediately, so a user never sees
a cascade of follow-on diagnostics derived from a mistake they already know
about.

Pass 5 calls ``validate_project``, which *raises*. That asymmetry is the point:
the frontend turns user mistakes into diagnostics, and anything still malformed
after that is our bug, so it must be loud rather than reported as though the
user caused it.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path

from ..diagnostics import CompileResult, DiagnosticSet, Err, Ok, error
from ..ir.program import Pou, PouKind, Project, Routine
from ..ir.validate import validate_project
from .builder import build_routine_body
from .loader import SpanFactory, load_source, load_source_text
from .symbols import Declarations, SymbolTable, collect_declarations, routine_header
from .validator import validate_subset


def _build_pous(decls: Declarations, spans: SpanFactory) -> CompileResult[tuple[Pou, ...]]:
    controller = {tag.name: tag for tag in decls.controller_tags}
    pous: list[Pou] = []
    for decl in decls.pous:
        symbols = SymbolTable(
            controller=controller,
            pou_name=decl.name,
            pou={tag.name: tag for tag in decl.tags},
        )
        routines: list[Routine] = []
        seen_routines: set[str] = set()
        for statement in decl.node.body:
            if not isinstance(statement, ast.FunctionDef):
                continue
            header = routine_header(statement, spans)
            if isinstance(header, Err):
                return header
            name, language, doc, subroutine = header.value
            if name in seen_routines:
                return Err(
                    DiagnosticSet(
                        (
                            error(
                                "E-TYP-097",
                                f"routine '{decl.name}.{name}' is declared twice",
                                spans.span(statement),
                                "give each routine a distinct name",
                            ),
                        )
                    )
                )
            seen_routines.add(name)
            body = build_routine_body(statement, symbols, spans)
            if isinstance(body, Err):
                return body
            if not body.value:
                return Err(
                    DiagnosticSet(
                        (
                            error(
                                "E-SYN-049",
                                f"routine '{decl.name}.{name}' has no statements",
                                spans.span(statement),
                                "a routine must do something; remove it or write "
                                "its logic",
                            ),
                        )
                    )
                )
            routines.append(
                Routine(
                    name=name,
                    language=language,
                    body=body.value,
                    doc=doc,
                    span=spans.span(statement),
                    subroutine=subroutine,
                )
            )
        pous.append(
            Pou(
                name=decl.name,
                kind=PouKind.PROGRAM,
                tags=decl.tags,
                routines=tuple(routines),
                doc=decl.doc,
                span=spans.span(decl.node),
            )
        )
    return Ok(tuple(pous))


@dataclass(frozen=True, slots=True)
class Compiled:
    """A project that compiled, and everything the frontend wants to say about it.

    Warnings are part of a *successful* result. Before this existed, a pass whose
    diagnostics were all warnings returned ``Ok(project)`` and the set was
    dropped, so the only way to see a warning was to make the compile fail.
    """

    project: Project
    diagnostics: DiagnosticSet


def compile_source(
    text: str,
    path: str = "<string>",
    project_name: str | None = None,
) -> CompileResult[Compiled]:
    """Compile DSL source text into a validated project and its diagnostics."""
    loaded = load_source_text(text, path)
    if isinstance(loaded, Err):
        return loaded
    source = loaded.value
    spans = SpanFactory(source.path)

    subset = validate_subset(source.tree, spans)
    if subset.has_errors():
        return Err(subset)

    decls = collect_declarations(source.tree, spans)
    if isinstance(decls, Err):
        return decls

    pous = _build_pous(decls.value, spans)
    if isinstance(pous, Err):
        return pous

    project = Project(
        name=project_name or Path(source.path).stem or "project",
        tags=decls.value.controller_tags,
        pous=pous.value,
    )
    validate_project(project)
    return Ok(Compiled(project=project, diagnostics=subset))


def compile_file(path: str | Path, project_name: str | None = None) -> CompileResult[Compiled]:
    """Read, parse and compile a file. Every failure is a diagnostic."""
    loaded = load_source(path)
    if isinstance(loaded, Err):
        return loaded
    return compile_source(loaded.value.text, loaded.value.path, project_name)
