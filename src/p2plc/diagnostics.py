"""Diagnostics: user-facing problems as values, never as exceptions."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class Severity(StrEnum):
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


@dataclass(frozen=True, slots=True)
class Diagnostic:
    code: str
    severity: Severity
    message: str
    span: object | None = None
    help: str | None = None


@dataclass(frozen=True, slots=True)
class DiagnosticSet:
    items: tuple[Diagnostic, ...] = ()

    @property
    def errors(self) -> tuple[Diagnostic, ...]:
        return tuple(d for d in self.items if d.severity is Severity.ERROR)

    @property
    def warnings(self) -> tuple[Diagnostic, ...]:
        return tuple(d for d in self.items if d.severity is Severity.WARNING)

    def has_errors(self) -> bool:
        return any(d.severity is Severity.ERROR for d in self.items)

    def __bool__(self) -> bool:
        """Truthy when compilation failed, so ``if diagnostics:`` reads correctly."""
        return self.has_errors()

    def __len__(self) -> int:
        return len(self.items)

    def __add__(self, other: DiagnosticSet) -> DiagnosticSet:
        return DiagnosticSet(self.items + other.items)


@dataclass(frozen=True, slots=True)
class Ok[T]:
    value: T


@dataclass(frozen=True, slots=True)
class Err:
    diagnostics: DiagnosticSet


type CompileResult[T] = Ok[T] | Err
