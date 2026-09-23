"""The scan runtime: latch, execute, latch.

A program faults rather than raising. A division by zero is the user's program
doing something impossible, so `step` returns a `Fault` — the same rule as the
frontend, where user mistakes are values and exceptions are reserved for our
bugs.

A faulted controller stops executing, which is what a real one does. Outputs
hold their last latched values rather than dropping, so a fault is not silently
also a change of machine state.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass

from ..dsl.stdlib import FB_PARAM_TYPES
from ..ir.nodes import Assign, Expr, FbInvoke, For, If, Return, SourceSpan, Stmt
from ..ir.program import CounterPreset, Project, TimerPreset
from .evaluate import Evaluator, as_int
from .instructions import execute
from .memory import TagStore, zero_value

DEFAULT_SCAN_NS = 10_000_000


@dataclass(frozen=True, slots=True)
class Fault:
    """A program fault, attributed to a scan and a source position."""

    code: str
    message: str
    span: SourceSpan | None
    scan: int


class _Return(Exception):
    """Unwinds a routine when it hits `return`. Internal control flow only."""


class _Faulted(Exception):
    """Carries a fault out of the statement that caused it, to `step`."""

    def __init__(self, code: str, message: str, span: SourceSpan | None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.span = span


class ScanRuntime:
    """Runs one project, one scan at a time."""

    __slots__ = (
        "_evaluator",
        "_faulted",
        "_presets",
        "_project",
        "_scan",
        "_scan_ns",
        "_store",
    )

    def __init__(self, project: Project, scan_ns: int = DEFAULT_SCAN_NS) -> None:
        if scan_ns <= 0:
            raise ValueError(f"a scan takes positive time, got {scan_ns!r}")
        self._project = project
        self._scan_ns = scan_ns
        self._store = TagStore(project)
        self._evaluator = Evaluator(self._store)
        self._presets = _presets_of(project)
        self._scan = 0
        self._faulted: Fault | None = None

    # ── Inspection ──

    @property
    def store(self) -> TagStore:
        return self._store

    @property
    def scan_ns(self) -> int:
        return self._scan_ns

    @property
    def scan_count(self) -> int:
        return self._scan

    @property
    def faulted(self) -> Fault | None:
        return self._faulted

    # ── Running ──

    def reset(self) -> None:
        """Power-cycle the program: clear the fault, the state and the scan count."""
        self._store.reset()
        self._scan = 0
        self._faulted = None

    def step(self) -> Fault | None:
        """Run one scan. Returns the fault, or None if the scan completed."""
        if self._faulted is not None:
            return self._faulted
        self._store.latch_inputs()
        try:
            self._run_program()
        except _Faulted as fault:
            self._faulted = Fault(fault.code, fault.message, fault.span, self._scan)
        else:
            self._store.latch_outputs()
        self._scan += 1
        return self._faulted

    def run(self, scans: int) -> Fault | None:
        """Run up to ``scans`` scans, stopping early if the program faults."""
        for _ in range(scans):
            fault = self.step()
            if fault is not None:
                return fault
        return None

    # ── Execution ──

    def _run_program(self) -> None:
        for pou in self._project.pous:
            for routine in pou.routines:
                with contextlib.suppress(_Return):
                    self._body(routine.body)

    def _body(self, statements: tuple[Stmt, ...]) -> None:
        for statement in statements:
            try:
                self._statement(statement)
            except _Return:
                raise
            except ZeroDivisionError as exc:
                raise _Faulted("E-RUN-001", str(exc), statement.span) from None
            except ValueError as exc:
                raise _Faulted("E-RUN-002", str(exc), statement.span) from None

    def _statement(self, statement: Stmt) -> None:
        match statement:
            case Assign(target=target, value=value):
                self._store.set(target.path, self._value(value))
            case FbInvoke():
                self._invoke(statement)
            case If(branches=branches, orelse=orelse):
                for branch in branches:
                    if self._value(branch.condition):
                        self._body(branch.body)
                        return
                self._body(orelse)
            case For(var=var, start=start, stop=stop, step=step, body=body):
                self._loop(var.path, start, stop, step, body)
            case Return():
                raise _Return

    def _loop(
        self,
        path: str,
        start: Expr,
        stop: Expr,
        step: Expr,
        body: tuple[Stmt, ...],
    ) -> None:
        """Run a bounded loop.

        ``stop`` is exclusive, as Python's ``range`` is. The step is always a
        positive literal — the frontend rejects anything else at ``E-TYP-094``
        — so ``range`` is safe here and no sign check is needed.
        """
        for counter in range(
            as_int(self._value(start)),
            as_int(self._value(stop)),
            as_int(self._value(step)),
        ):
            self._store.set(path, counter)
            self._body(body)

    def _invoke(self, statement: FbInvoke) -> None:
        path = statement.instance.path
        inputs: dict[str, object] = {
            name: self._value(value) for name, value in statement.args
        }
        preset = self._presets.get(path, {})
        for name, iec in FB_PARAM_TYPES[statement.fb_name].items():
            if name not in inputs:
                inputs[name] = preset.get(name, zero_value(iec))
        outputs = execute(
            statement.fb_name,
            self._store.instance_state(path),
            inputs,
            self._scan_ns,
        )
        for name, value in outputs.items():
            self._store.set_member(path, name, value)

    def _value(self, expr: Expr) -> object:
        return self._evaluator.evaluate(expr)


def _presets_of(project: Project) -> dict[str, dict[str, object]]:
    """The parameter values a declaration supplies when a call omits them.

    `jam: TON = TIMER(preset=TIME(s=5))` means every `self.jam(IN=...)` without a
    `PT` runs on five seconds. Only `PT` and `PV` have a declaration form, so
    this covers the whole of what a preset can say. The frontend does not
    require one: a call has to pass at least one keyword and nothing more, so
    every other parameter a call omits — `R`, `LD`, a bistable's inputs — takes
    its type's zero in `_invoke`.
    """
    presets: dict[str, dict[str, object]] = {}
    for path, tag in project.tag_index().items():
        match tag.initial:
            case TimerPreset(ns=ns):
                presets[path] = {"PT": ns}
            case CounterPreset(value=value):
                presets[path] = {"PV": value}
    return presets
