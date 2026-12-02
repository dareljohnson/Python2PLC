"""The window's soft-PLC panel, with no widget in sight.

Compile the editor's source into a project, run the same `ScanRuntime` the
``p2plc sim`` command runs, and expose the input tags to drive and every tag to
watch. `app.py` only turns these values into controls.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from ..diagnostics import CompileResult, Err, Ok
from ..dsl.stdlib import FB_MEMBERS
from ..frontend.compiler import compile_source
from ..ir.program import IoKind, Project, Tag
from ..ir.types import BoolType, FbInstanceType
from ..sim import Fault, ScanRuntime, Trace, TraceRecorder

TRACE_LIMIT = 1000
"""Most frames a GUI simulation records before it stops appending."""

TRACE_DISPLAY = 100
"""Most frames rendered into the trace panel; older frames stay recorded."""


def format_value(value: object) -> str:
    """A tag value the way the panel shows it."""
    if isinstance(value, bool):
        return "True" if value else "False"
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)


def trace_text(
    trace: Trace,
    *,
    labels: Sequence[str] | None = None,
    limit: int = TRACE_DISPLAY,
    newest_first: bool = False,
) -> str:
    """The last ``limit`` frames as an aligned plain-text table.

    The trace keeps every recorded frame (up to the runtime's cap); the panel
    draws only the tail because a text field is not a waveform and a hundred
    scans is already more than a person reads at once. ``newest_first`` puts
    the scan that just ran at the top, where a live panel can see it without
    scrolling.
    """
    frames = trace.frames[-limit:] if limit > 0 else trace.frames
    if newest_first:
        frames = tuple(reversed(frames))
    if not frames:
        return ""
    names = tuple(labels) if labels is not None else trace.columns
    headers = ("scan", *names)
    rows = [
        (str(frame.scan), *(format_value(frame.values[path]) for path in trace.columns))
        for frame in frames
    ]
    widths = [
        max(len(row[index]) for row in (headers, *rows))
        for index in range(len(headers))
    ]

    def render(cells: Sequence[str]) -> str:
        return "  ".join(
            cell.ljust(width) for cell, width in zip(cells, widths, strict=True)
        ).rstrip()

    return "\n".join(render(row) for row in (headers, *rows))


@dataclass(frozen=True, slots=True)
class SimTag:
    """One tag the window shows or drives."""

    path: str
    name: str
    type_name: str
    doc: str | None
    is_input: bool
    is_output: bool
    is_bool: bool


@dataclass(slots=True)
class Simulation:
    """A compiled project, its runtime, and the tags the panel needs."""

    project: Project
    runtime: ScanRuntime
    inputs: tuple[SimTag, ...]
    outputs: tuple[SimTag, ...]
    watches: tuple[SimTag, ...]
    trace_paths: tuple[str, ...] = ()
    trace_labels: tuple[str, ...] = ()
    trace_limit: int = TRACE_LIMIT
    _recorder: TraceRecorder | None = None
    _recording: bool = False

    def drive(self, path: str, value: object) -> None:
        self.runtime.store.drive(path, value)

    def step(self) -> Fault | None:
        recorder = self._recorder
        if (
            self._recording
            and recorder is not None
            and len(recorder.trace) < self.trace_limit
        ):
            return recorder.step()
        return self.runtime.step()

    def reset(self) -> None:
        self.runtime.reset()
        self.clear_trace()

    def snapshot(self) -> dict[str, object]:
        return self.runtime.store.snapshot()

    @property
    def faulted(self) -> Fault | None:
        return self.runtime.faulted

    @property
    def recording(self) -> bool:
        return self._recording

    @property
    def trace(self) -> Trace:
        return self._recorder.trace if self._recorder is not None else Trace()

    @property
    def trace_full(self) -> bool:
        return (
            self._recorder is not None
            and len(self._recorder.trace) >= self.trace_limit
        )

    def set_trace(self, enabled: bool) -> None:
        """Record from now on; stopping keeps the frames already recorded."""
        if enabled and self._recorder is None:
            self._recorder = TraceRecorder(self.runtime, self.trace_paths)
        self._recording = enabled

    def clear_trace(self) -> None:
        if self._recorder is not None:
            self._recorder = TraceRecorder(self.runtime, self.trace_paths)


def _sim_tag(path: str, tag: Tag) -> SimTag:
    kind = tag.io.kind if tag.io is not None else None
    return SimTag(
        path=path,
        name=tag.name,
        type_name=tag.type.name,
        doc=tag.doc,
        is_input=kind in (IoKind.DI, IoKind.AI),
        is_output=kind in (IoKind.DO, IoKind.AO),
        is_bool=isinstance(tag.type, BoolType),
    )


def _tags_of(project: Project) -> tuple[SimTag, ...]:
    """Every scalar in the snapshot, including an instance's ``Q`` and ``CV``.

    The store flattens instance state as ``POU.instance.member``, so the panel
    watches the same paths: a timer's elapsed time and a counter's count are
    usually what the user opened the panel to see.
    """
    tags: list[SimTag] = []
    for path, tag in project.tag_index().items():
        if isinstance(tag.type, FbInstanceType):
            for member, iec in FB_MEMBERS[tag.type.fb_name].items():
                tags.append(
                    SimTag(
                        path=f"{path}.{member}",
                        name=f"{tag.name}.{member}",
                        type_name=iec.name,
                        doc=None,
                        is_input=False,
                        is_output=False,
                        is_bool=isinstance(iec, BoolType),
                    )
                )
        else:
            tags.append(_sim_tag(path, tag))
    return tuple(tags)


def start(
    source: str,
    *,
    project_name: str = "Program",
    scan_ms: int = 10,
    trace: bool = False,
    trace_limit: int = TRACE_LIMIT,
) -> CompileResult[Simulation]:
    """Compile ``source`` and build a runtime ready to step.

    With ``trace``, the recorder follows the machine interface: every INPUT and
    OUTPUT, in declaration order. A program with no I/O falls back to every
    watchable scalar so the trace is never empty by construction.
    """
    if scan_ms <= 0:
        raise ValueError(f"a scan takes positive time, got {scan_ms!r}")
    if trace_limit <= 0:
        raise ValueError(f"a trace holds at least one frame, got {trace_limit!r}")
    compiled = compile_source(source, path="editor.py", project_name=project_name)
    if isinstance(compiled, Err):
        return compiled
    project = compiled.value.project
    tags = _tags_of(project)
    inputs = tuple(tag for tag in tags if tag.is_input)
    outputs = tuple(tag for tag in tags if tag.is_output)
    traced = (*inputs, *outputs) or tags
    simulation = Simulation(
        project=project,
        runtime=ScanRuntime(project, scan_ns=scan_ms * 1_000_000),
        inputs=inputs,
        outputs=outputs,
        watches=tags,
        trace_paths=tuple(tag.path for tag in traced),
        trace_labels=tuple(tag.name for tag in traced),
        trace_limit=trace_limit,
    )
    if trace:
        simulation.set_trace(True)
    return Ok(simulation)
