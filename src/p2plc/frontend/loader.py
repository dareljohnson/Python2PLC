"""Load DSL source text and map Python AST positions onto IR spans.

Nothing here interprets the program. ``ast.parse`` builds a syntax tree and
that is all: the source is never compiled or executed, so a malformed or
hostile file cannot run code during translation.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path

from ..diagnostics import CompileResult, DiagnosticSet, Err, Ok, error
from ..ir.nodes import SourceSpan


@dataclass(frozen=True, slots=True)
class LoadedSource:
    path: str
    text: str
    tree: ast.Module


class SpanFactory:
    """Turns an AST node's position into an IR ``SourceSpan``.

    ``ast`` reports 1-based lines but 0-based columns. ``SourceSpan`` is 1-based
    in both, because it is rendered straight into an editor's caret position and
    into ``file:line:col`` messages a human reads.
    """

    __slots__ = ("_path",)

    def __init__(self, path: str) -> None:
        self._path = path

    def span(self, node: ast.AST) -> SourceSpan:
        line = getattr(node, "lineno", None) or 1
        col = getattr(node, "col_offset", None) or 0
        end_line = getattr(node, "end_lineno", None) or line
        end_col = getattr(node, "end_col_offset", None) or col
        return SourceSpan(self._path, line, col + 1, end_line, end_col + 1)


def load_source_text(text: str, path: str = "<string>") -> CompileResult[LoadedSource]:
    """Parse ``text`` as Python. Never executes it."""
    try:
        tree = ast.parse(text, filename=path, mode="exec")
    except SyntaxError as exc:
        span = SourceSpan(
            path,
            exc.lineno or 1,
            (exc.offset or 1),
            getattr(exc, "end_lineno", None) or exc.lineno or 1,
            getattr(exc, "end_offset", None) or exc.offset or 1,
        )
        return Err(
            DiagnosticSet((error("E-SYN-001", f"invalid syntax: {exc.msg}", span),))
        )
    except ValueError as exc:
        # Raised for source containing null bytes, among other things.
        return Err(
            DiagnosticSet((error("E-SYN-002", f"cannot parse source: {exc}"),))
        )
    return Ok(LoadedSource(path=path, text=text, tree=tree))


def load_source(path: str | Path) -> CompileResult[LoadedSource]:
    """Read and parse a file. Every failure is a diagnostic, never an exception."""
    p = Path(path)
    try:
        text = p.read_text(encoding="utf-8")
    except FileNotFoundError:
        return Err(DiagnosticSet((error("E-SYN-003", f"no such file: {p}"),)))
    except UnicodeDecodeError:
        return Err(
            DiagnosticSet((error("E-SYN-004", f"{p} is not valid UTF-8 text"),))
        )
    except OSError as exc:
        reason = exc.strerror or str(exc)
        return Err(
            DiagnosticSet((error("E-SYN-005", f"cannot read {p}: {reason}"),))
        )
    return load_source_text(text, str(p))
