"""The window's soft-PLC panel, with no widget in sight.

Compile the editor's source into a project, run the same `ScanRuntime` the
``p2plc sim`` command runs, and expose the input tags to drive and every tag to
watch. `app.py` only turns these values into controls.
"""

from __future__ import annotations

import contextlib
import csv
import io
import os
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from ..diagnostics import CompileResult, Err, Ok
from ..dsl.stdlib import FB_MEMBERS
from ..frontend.compiler import compile_source
from ..ir.program import IoKind, Project, Tag
from ..ir.types import ArrayType, BoolType, FbInstanceType
from ..sim import Fault, Frame, ScanRuntime, Trace, TraceRecorder

TRACE_LIMIT = 1000
"""Most frames a GUI simulation records before it stops appending."""

TRACE_DISPLAY = 100
"""Most frames rendered into the trace panel; older frames stay recorded."""

WAVE_FRAMES = 100
"""Most frames drawn in the waveform view."""

PLAYBACK_BASE_SECONDS = 0.12
"""Seconds per frame at 1x playback."""

PLAYBACK_SPEEDS = (0.25, 0.5, 1.0, 2.0, 4.0)
"""The speeds the playback control offers."""


@dataclass(frozen=True, slots=True)
class WaveLane:
    """One tag's waveform, in normalized coordinates.

    ``points`` are ``(x, y)`` in 0..1: x runs oldest to newest and y runs low
    to high. The canvas maps them into pixels. A BOOL lane only has points at
    its transitions, so a quiet signal is two or four points, not one per scan.
    """

    path: str
    label: str
    is_bool: bool
    points: tuple[tuple[float, float], ...]
    last: str


def waveform_lanes(
    trace: Trace,
    *,
    labels: Sequence[str] | None = None,
    limit: int = WAVE_FRAMES,
    max_lanes: int | None = None,
) -> tuple[WaveLane, ...]:
    """Normalized step or line points for the traced tags, one lane each.

    Every traced column becomes a lane by default. ``max_lanes`` caps the list
    for a caller that wants a shorter chart; ``limit`` caps the frame window.
    The window scrolls vertically when there are more lanes than fit.

    Numeric lanes are scaled to their own min..max over the window, so a
    counter and a 0..16383 analog value are both readable in the same chart
    without one flattening the other.
    """
    frames = trace.frames[-limit:] if limit > 0 else trace.frames
    if not frames:
        return ()
    names = tuple(labels) if labels is not None else trace.columns
    count = len(trace.columns) if max_lanes is None else max(0, max_lanes)
    lanes: list[WaveLane] = []
    for path, name in zip(
        trace.columns[:count], names[:count], strict=False
    ):
        values = [frame.values[path] for frame in frames]
        last = format_value(values[-1])
        if all(isinstance(value, bool) for value in values):
            levels = [1.0 if value else 0.0 for value in values]
            lanes.append(
                WaveLane(path, name, True, _step_points(levels), last)
            )
            continue
        numbers = [
            float(value) if isinstance(value, (int, float)) else 0.0
            for value in values
        ]
        low, high = min(numbers), max(numbers)
        span = high - low
        levels = [0.5 if span == 0 else (value - low) / span for value in numbers]
        lanes.append(WaveLane(path, name, False, _line_points(levels), last))
    return tuple(lanes)


@dataclass(slots=True)
class Playback:
    """A frozen trace window and the playhead moving through it.

    Playback does not re-run the controller: it moves a cursor over frames that
    were already recorded, so the machine state is untouched. The speed is a
    multiplier on ``PLAYBACK_BASE_SECONDS`` per frame.
    """

    trace: Trace
    index: int = 0
    speed: float = 1.0
    playing: bool = False

    @property
    def frames(self) -> tuple[Frame, ...]:
        return self.trace.frames

    @property
    def frame(self) -> Frame | None:
        if not self.frames:
            return None
        return self.frames[self.index]

    @property
    def delay_seconds(self) -> float:
        """How long a frame stays on screen at the current speed."""
        speed = self.speed if self.speed > 0 else 1.0
        return max(0.02, PLAYBACK_BASE_SECONDS / speed)

    def start(self) -> bool:
        """Start or resume; restart from the beginning when at the end."""
        if not self.frames:
            self.playing = False
            return False
        if self.index >= len(self.frames) - 1:
            self.index = 0
        self.playing = True
        return True

    def stop(self) -> None:
        self.playing = False

    def seek(self, index: int) -> None:
        if not self.frames:
            self.index = 0
            return
        self.index = max(0, min(int(index), len(self.frames) - 1))

    def advance(self) -> bool:
        """Move one frame; return whether the playhead moved."""
        if self.index >= len(self.frames) - 1:
            self.playing = False
            return False
        self.index += 1
        return True


def trace_csv(trace: Trace) -> str:
    """The whole recorded run as CSV, one row per scan.

    Headers are qualified tag paths, not the panel's short labels, so two POUs
    with a tag called ``run`` stay distinguishable in a spreadsheet. The export
    is the full recording, not the last 100 frames the panel draws.
    """
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(("scan", *trace.columns))
    for frame in trace.frames:
        writer.writerow(
            (
                frame.scan,
                *(format_value(frame.values[path]) for path in trace.columns),
            )
        )
    return buffer.getvalue()


def write_trace(path: Path, trace: Trace) -> Path:
    """Write the full trace as CSV atomically, UTF-8 and LF, and return the path."""
    target = path if path.suffix.lower() == ".csv" else path.with_suffix(".csv")
    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(
        dir=target.parent, prefix=f".{target.stem}.", suffix=".tmp"
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(trace_csv(trace))
        os.replace(temporary, target)
    except OSError:
        with contextlib.suppress(OSError):
            Path(temporary).unlink(missing_ok=True)
        raise
    return target


def _line_points(levels: list[float]) -> tuple[tuple[float, float], ...]:
    if len(levels) == 1:
        return ((0.5, levels[0]),)
    last = len(levels) - 1
    return tuple((index / last, level) for index, level in enumerate(levels))


def _step_points(levels: list[float]) -> tuple[tuple[float, float], ...]:
    if len(levels) == 1:
        return ((0.5, levels[0]),)
    points: list[tuple[float, float]] = [(0.0, levels[0])]
    last = len(levels) - 1
    for index in range(1, len(levels)):
        if levels[index] != levels[index - 1]:
            x = index / last
            points.append((x, levels[index - 1]))
            points.append((x, levels[index]))
    points.append((1.0, levels[-1]))
    return tuple(points)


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
    channel: int | None = None
    io_kind: str | None = None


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
        if self.runtime.suspended:
            # A suspended controller is not scanning; recording repeated
            # no-op frames would fill the trace without showing anything new.
            return self.runtime.step()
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
        channel=tag.io.channel if tag.io is not None else None,
        io_kind=kind.value if kind is not None else None,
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
        elif isinstance(tag.type, ArrayType):
            # The store flattens an array to one snapshot entry per element, so
            # the panel watches those paths rather than the array tag itself.
            for index in range(tag.type.length):
                tags.append(
                    SimTag(
                        path=f"{path}[{index}]",
                        name=f"{tag.name}[{index}]",
                        type_name=tag.type.element.name,
                        doc=None,
                        is_input=False,
                        is_output=False,
                        is_bool=isinstance(tag.type.element, BoolType),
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
