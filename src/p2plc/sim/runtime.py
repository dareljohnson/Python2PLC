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
from ..ir.nodes import (
    Assign,
    Expr,
    FbInvoke,
    For,
    If,
    Index,
    Instruction,
    Lit,
    Ref,
    Return,
    SourceSpan,
    Stmt,
)
from ..ir.program import CounterPreset, Project, TimerPreset
from ..ir.types import ArrayType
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


class _Tnd(Exception):
    """A temporary end: stop this scan's remaining program files."""


class _Suspend(Exception):
    """A suspend: stop and keep the controller idle until a reset."""


class _Jump(Exception):
    """A forward jump to a label in the same routine."""

    def __init__(self, label: int) -> None:
        super().__init__(label)
        self.label = label


@dataclass(slots=True)
class _Stack:
    """The part of a FIFO/LIFO control block the simulator needs."""

    length: int
    position: int = 0
    last_scan: int = -2


@dataclass(slots=True)
class _Sequencer:
    """The part of a sequencer control block the simulator needs."""

    length: int
    position: int = 0
    last_scan: int = -2


@dataclass(slots=True)
class _Shift:
    """The edge state of one bit-shift instruction."""

    last_scan: int = -2


class ScanRuntime:
    """Runs one project, one scan at a time."""

    __slots__ = (
        "_comms_service_calls",
        "_evaluator",
        "_faulted",
        "_interrupts_enabled",
        "_presets",
        "_project",
        "_scan",
        "_scan_ns",
        "_sequencers",
        "_shifts",
        "_stacks",
        "_sti_setpoint",
        "_store",
        "_subroutines",
        "_suspended",
    )

    def __init__(self, project: Project, scan_ns: int = DEFAULT_SCAN_NS) -> None:
        if scan_ns <= 0:
            raise ValueError(f"a scan takes positive time, got {scan_ns!r}")
        self._project = project
        self._scan_ns = scan_ns
        self._store = TagStore(project)
        self._evaluator = Evaluator(self._store)
        self._presets = _presets_of(project)
        self._stacks: dict[tuple[str, str], _Stack] = {}
        self._sequencers: dict[tuple[str, str, int, int], _Sequencer] = {}
        self._shifts: dict[tuple[str, str, int, int], _Shift] = {}
        self._subroutines = {
            routine.name: routine
            for pou in project.pous
            for routine in pou.routines
            if routine.subroutine
        }
        self._interrupts_enabled = 0
        self._comms_service_calls = 0
        self._sti_setpoint = 0
        self._suspended = False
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

    @property
    def suspended(self) -> bool:
        return self._suspended

    @property
    def interrupts_enabled(self) -> int:
        """The interrupt-type mask UIE/UID have set, as the instruction holds it.

        No interrupt source or service routine is modeled, so this is the whole
        observable effect of the three interrupt-control instructions.
        """
        return self._interrupts_enabled

    @property
    def comms_service_calls(self) -> int:
        """How many times SVC has executed. No channel or message is modeled."""
        return self._comms_service_calls

    @property
    def sti_setpoint(self) -> int:
        """The STI setpoint STS wrote, in milliseconds; 0 means disabled."""
        return self._sti_setpoint

    # ── Running ──

    def reset(self) -> None:
        """Power-cycle the program: clear the fault, the state and the scan count."""
        self._store.reset()
        self._stacks.clear()
        self._sequencers.clear()
        self._shifts.clear()
        self._interrupts_enabled = 0
        self._comms_service_calls = 0
        self._sti_setpoint = 0
        self._suspended = False
        self._scan = 0
        self._faulted = None

    def step(self) -> Fault | None:
        """Run one scan. Returns the fault, or None if the scan completed."""
        if self._suspended:
            return None
        if self._faulted is not None:
            return self._faulted
        self._store.latch_inputs()
        try:
            self._run_program()
        except _Tnd:
            # A temporary end completes the scan: outputs update and the next
            # call starts again from the main program.
            self._store.latch_outputs()
        except _Suspend:
            self._suspended = True
            self._store.deenergize_outputs()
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
                if routine.subroutine:
                    continue
                with contextlib.suppress(_Return):
                    self._body(routine.body, top=True)

    def _body(self, statements: tuple[Stmt, ...], *, top: bool = False) -> None:
        index = 0
        while index < len(statements):
            statement = statements[index]
            if (
                top
                and isinstance(statement, Instruction)
                and statement.name == "MCR"
                and statement.args
                and not bool(self._value(statement.args[0]))
            ):
                end = self._mcr_end(statements, index)
                self._store.deenergize_paths(
                    self._zone_outputs(statements[index + 1 : end])
                )
                index = end + 1
                continue
            try:
                if isinstance(statement, Instruction) and statement.name == "JSR":
                    self._subroutine(statement)
                else:
                    self._statement(statement)
            except _Jump as jump:
                if not top:
                    raise
                index = self._label_index(statements, jump.label)
                continue
            except _Return:
                raise
            except ZeroDivisionError as exc:
                raise _Faulted("E-RUN-001", str(exc), statement.span) from None
            except ValueError as exc:
                raise _Faulted("E-RUN-002", str(exc), statement.span) from None
            index += 1

    def _subroutine(self, statement: Instruction) -> None:
        target = statement.target
        if target is None or target not in self._subroutines:
            raise AssertionError(f"JSR to missing subroutine {target!r}")
        with contextlib.suppress(_Return):
            self._body(self._subroutines[target].body, top=True)

    @staticmethod
    def _mcr_end(statements: tuple[Stmt, ...], start: int) -> int:
        for index in range(start + 1, len(statements)):
            statement = statements[index]
            if (
                isinstance(statement, Instruction)
                and statement.name == "MCR"
                and not statement.args
            ):
                return index
        raise AssertionError("MCR start without an end")

    @staticmethod
    def _zone_outputs(statements: tuple[Stmt, ...]) -> set[str]:
        paths: set[str] = set()

        def scan(statement: Stmt) -> None:
            match statement:
                case Assign(target=target):
                    if isinstance(target, Ref):
                        paths.add(target.path)
                    elif isinstance(target, Index):
                        paths.add(target.base.path)
                case If(branches=branches, orelse=orelse):
                    for branch in branches:
                        for nested in branch.body:
                            scan(nested)
                    for nested in orelse:
                        scan(nested)
                case For(body=body):
                    for nested in body:
                        scan(nested)

        for statement in statements:
            scan(statement)
        return paths

    @staticmethod
    def _label_index(statements: tuple[Stmt, ...], label: int) -> int:
        for index, statement in enumerate(statements):
            if (
                isinstance(statement, Instruction)
                and statement.name == "LBL"
                and statement.args
                and isinstance(statement.args[0], Lit)
                and statement.args[0].value == label
            ):
                return index
        raise AssertionError(f"jump to missing label {label}")

    def _statement(self, statement: Stmt) -> None:
        match statement:
            case Assign(target=target, value=value):
                if isinstance(target, Index):
                    self._store.set_element(
                        target.base.path,
                        as_int(self._value(target.index)),
                        self._value(value),
                    )
                else:
                    self._store.set(target.path, self._value(value))
            case FbInvoke():
                self._invoke(statement)
            case Instruction(name=name, args=args):
                self._instruction(name, args, statement.span)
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

    @staticmethod
    def _array_path(expression: Expr) -> str:
        if not isinstance(expression, Ref) or not isinstance(
            expression.type, ArrayType
        ):
            raise AssertionError(f"expected an array operand, got {expression!r}")
        return expression.path

    def _array_values(self, path: str) -> list[object]:
        values = self._store.value(path)
        if not isinstance(values, list):
            raise AssertionError(f"{path} is not stored as an array")
        return values

    @staticmethod
    def _scalar_path(expression: Expr) -> str:
        if not isinstance(expression, Ref) or isinstance(expression.type, ArrayType):
            raise AssertionError(f"expected a scalar operand, got {expression!r}")
        return expression.path

    def _sequencer(
        self, name: str, span: SourceSpan, length: int
    ) -> _Sequencer:
        key = (name, span.file, span.line, span.col)
        state = self._sequencers.get(key)
        if state is None:
            state = _Sequencer(length)
            self._sequencers[key] = state
        elif state.length != length:
            raise AssertionError(
                f"sequencer {name} was declared with length {state.length}, "
                f"not {length}"
            )
        return state

    def _shift(self, name: str, span: SourceSpan) -> _Shift:
        key = (name, span.file, span.line, span.col)
        state = self._shifts.get(key)
        if state is None:
            state = _Shift()
            self._shifts[key] = state
        return state

    def _stack(self, path: str, family: str, length: int) -> _Stack:
        key = (path, family)
        state = self._stacks.get(key)
        if state is None:
            state = _Stack(length)
            self._stacks[key] = state
        elif state.length != length:
            raise AssertionError(
                f"stack {path} was declared with length {state.length}, "
                f"not {length}"
            )
        return state

    def _instruction(
        self, name: str, args: tuple[Expr, ...], span: SourceSpan
    ) -> None:
        """Run one file instruction over the array image."""
        match name:
            case "COP" | "CPW":
                source_path = self._array_path(args[0])
                destination_path = self._array_path(args[1])
                count = as_int(self._value(args[2]))
                # Snapshot the source first: even though the frontend refuses a
                # self-copy, a hand-built IR must not observe a half-written
                # destination while reading the source.
                values = list(self._array_values(source_path)[:count])
                for index, value in enumerate(values):
                    self._store.set_element(destination_path, index, value)
            case "FLL":
                destination_path = self._array_path(args[1])
                count = as_int(self._value(args[2]))
                value = self._value(args[0])
                for index in range(count):
                    self._store.set_element(destination_path, index, value)
            case "SWP":
                path = self._array_path(args[0])
                count = as_int(self._value(args[1]))
                for index in range(count):
                    value = as_int(self._array_values(path)[index]) & 0xFFFF
                    self._store.set_element(
                        path, index, ((value << 8) & 0xFF00) | (value >> 8)
                    )
            case "FFL" | "LFL":
                source = self._value(args[0])
                stack_path = self._array_path(args[1])
                length = as_int(self._value(args[2]))
                state = self._stack(
                    stack_path, "FIFO" if name == "FFL" else "LIFO", length
                )
                if (
                    state.last_scan != self._scan - 1
                    and state.position < state.length
                ):
                    self._store.set_element(stack_path, state.position, source)
                    state.position += 1
                state.last_scan = self._scan
            case "FFU" | "LFU":
                stack_path = self._array_path(args[0])
                destination_path = self._scalar_path(args[1])
                length = as_int(self._value(args[2]))
                state = self._stack(
                    stack_path, "FIFO" if name == "FFU" else "LIFO", length
                )
                if state.last_scan != self._scan - 1 and state.position > 0:
                    if name == "FFU":
                        values = list(self._array_values(stack_path))
                        value = values[0]
                        for index in range(state.position - 1):
                            self._store.set_element(
                                stack_path, index, values[index + 1]
                            )
                        self._store.set_element(
                            stack_path, state.position - 1, 0
                        )
                        state.position -= 1
                    else:
                        state.position -= 1
                        value = self._array_values(stack_path)[state.position]
                    self._store.set(destination_path, value)
                state.last_scan = self._scan
            case "SQO":
                file_path = self._array_path(args[0])
                mask = as_int(self._value(args[1])) & 0xFFFF
                destination_path = self._scalar_path(args[2])
                length = as_int(self._value(args[3]))
                sequence = self._sequencer(name, span, length)
                if sequence.last_scan != self._scan - 1:
                    sequence.position = sequence.position % sequence.length + 1
                    step = self._array_values(file_path)[sequence.position]
                    value = as_int(step) & mask
                    current = as_int(self._store.value(destination_path))
                    self._store.set(
                        destination_path, (current & ~mask) | value
                    )
                sequence.last_scan = self._scan
            case "SQC":
                file_path = self._array_path(args[0])
                mask = as_int(self._value(args[1])) & 0xFFFF
                source = as_int(self._value(args[2]))
                found_path = self._scalar_path(args[3])
                length = as_int(self._value(args[4]))
                sequence = self._sequencer(name, span, length)
                if sequence.last_scan != self._scan - 1:
                    sequence.position = sequence.position % sequence.length + 1
                    step = self._array_values(file_path)[sequence.position]
                    self._store.set(
                        found_path,
                        (as_int(step) & mask) == (source & mask),
                    )
                sequence.last_scan = self._scan
            case "SQL":
                file_path = self._array_path(args[0])
                source = self._value(args[1])
                length = as_int(self._value(args[2]))
                sequence = self._sequencer(name, span, length)
                if sequence.last_scan != self._scan - 1:
                    sequence.position = sequence.position % sequence.length + 1
                    self._store.set_element(
                        file_path, sequence.position, source
                    )
                sequence.last_scan = self._scan
            case "BSL" | "BSR":
                bits_path = self._array_path(args[0])
                bit_input = bool(self._value(args[1]))
                length = as_int(self._value(args[2]))
                shift = self._shift(name, span)
                if shift.last_scan != self._scan - 1:
                    values = list(self._array_values(bits_path))
                    if name == "BSL":
                        for index in range(length - 1, 0, -1):
                            self._store.set_element(
                                bits_path, index, values[index - 1]
                            )
                        self._store.set_element(bits_path, 0, bit_input)
                    else:
                        for index in range(length - 1):
                            self._store.set_element(
                                bits_path, index, values[index + 1]
                            )
                        self._store.set_element(
                            bits_path, length - 1, bit_input
                        )
                shift.last_scan = self._scan
            case "UID":
                self._interrupts_enabled &= ~as_int(self._value(args[0])) & 0x7F
            case "UIE":
                self._interrupts_enabled |= as_int(self._value(args[0])) & 0x7F
            case "UIF":
                # No interrupt is ever pending because no source is modeled.
                return
            case "SVC":
                # No channel queue is modeled; the service opportunity is counted.
                self._comms_service_calls += 1
            case "STS":
                self._sti_setpoint = as_int(self._value(args[0])) & 0xFFFF
            case "SUS":
                raise _Suspend
            case "TND":
                raise _Tnd
            case "REF":
                self._store.refresh()
                return
            case "IIM":
                self._store.refresh_inputs(as_int(self._value(args[0])))
                return
            case "IOM":
                self._store.refresh_outputs(as_int(self._value(args[0])))
                return
            case "MCR":
                return
            case "JMP":
                raise _Jump(as_int(self._value(args[0])))
            case "LBL":
                return
            case "ACI":
                parsed = _ascii_to_int(str(self._value(args[0])))
                if parsed is not None:
                    self._store.set(self._scalar_path(args[1]), parsed)
            case "AIC":
                self._store.set(
                    self._scalar_path(args[1]),
                    str(as_int(self._value(args[0]))),
                )
            case "ACN":
                joined = str(self._value(args[0])) + str(self._value(args[1]))
                self._store.set(self._scalar_path(args[2]), joined[:82])
            case "AEX":
                source = str(self._value(args[0]))
                index = as_int(self._value(args[1]))
                number = as_int(self._value(args[2]))
                # SLC leaves the destination unchanged on an invalid index;
                # an index plus number past the end takes the tail.
                if 1 <= index <= len(source) and number >= 1:
                    self._store.set(
                        self._scalar_path(args[3]),
                        source[index - 1 : index - 1 + number][:82],
                    )
            case "ASC":
                source = str(self._value(args[0]))
                index = as_int(self._value(args[1]))
                search = str(self._value(args[2]))
                if 1 <= index <= len(search):
                    found = search.find(source, index - 1)
                    self._store.set(
                        self._scalar_path(args[3]), 0 if found < 0 else found + 1
                    )
            case _:
                raise AssertionError(f"no execution rule for instruction {name!r}")

    def _value(self, expr: Expr) -> object:
        return self._evaluator.evaluate(expr)


def _ascii_to_int(text: str) -> int | None:
    """The SLC ACI parse: the first number in a string, or None if there is none.

    ACI finds the first digit, takes a sign immediately before it, and reads
    digits and commas until anything else. A string with no digit leaves the
    destination unchanged, which is what the controller does. A value outside
    INT saturates, rather than wrapping like the arithmetic instructions.
    """
    def is_digit(character: str) -> bool:
        return "0" <= character <= "9"

    start = next(
        (index for index, character in enumerate(text) if is_digit(character)),
        None,
    )
    if start is None:
        return None
    sign = 1
    if start and text[start - 1] in "+-":
        sign = -1 if text[start - 1] == "-" else 1
    end = start
    while end < len(text) and (is_digit(text[end]) or text[end] == ","):
        end += 1
    digits = text[start:end].replace(",", "")
    if not digits:
        return None
    return max(-32768, min(32767, sign * int(digits)))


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
