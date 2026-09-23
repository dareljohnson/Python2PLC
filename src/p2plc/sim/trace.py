"""Recording what a program did, scan by scan.

A trace is the evidence that a generator produces what the simulator ran. A
conformance test that only compares final states cannot tell a correct seal-in
latch from one that oscillates and happens to settle; a column of per-scan
values can.

The recorder wraps a runtime rather than the runtime growing a hook, so tracing
is something you add to a scan rather than something every scan pays for.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from .runtime import Fault, ScanRuntime

_UNSET = object()


@dataclass(frozen=True, slots=True)
class Frame:
    """One scan's worth of recorded values, taken after the scan completed."""

    scan: int
    values: Mapping[str, object] = field(default_factory=dict)
    fault: Fault | None = None

    def __getitem__(self, path: str) -> object:
        return self.values[path]


@dataclass(frozen=True, slots=True)
class Trace:
    """A run's frames, plus the column names they carry."""

    frames: tuple[Frame, ...] = ()
    columns: tuple[str, ...] = ()

    def __len__(self) -> int:
        return len(self.frames)

    def __bool__(self) -> bool:
        return bool(self.frames)

    def at(self, scan: int) -> Frame:
        """The frame for a scan number. Frames are contiguous from the first."""
        offset = scan - self.frames[0].scan
        if offset < 0 or offset >= len(self.frames):
            raise IndexError(f"no frame for scan {scan}")
        return self.frames[offset]

    @property
    def last(self) -> Frame:
        """The most recent frame. A trace with no frames has no last one."""
        if not self.frames:
            raise IndexError("no frames recorded")
        return self.frames[-1]

    @property
    def fault(self) -> Fault | None:
        return self.frames[-1].fault if self.frames else None

    def column(self, path: str) -> tuple[object, ...]:
        """One tag's value in every frame, in scan order."""
        return tuple(frame.values[path] for frame in self.frames)

    def changed(self, path: str) -> tuple[int, ...]:
        """The scan numbers where a tag's value differs from the scan before.

        This is what a waveform view draws: transitions, not samples. A tag that
        never moves returns nothing.
        """
        transitions: list[int] = []
        previous: object = _UNSET
        for frame in self.frames:
            value = frame.values[path]
            if previous is _UNSET:
                previous = value
                continue
            if value != previous:
                transitions.append(frame.scan)
                previous = value
        return tuple(transitions)


class TraceRecorder:
    """Runs a runtime and records a frame after every scan."""

    __slots__ = ("_columns", "_frames", "_runtime", "_watch")

    def __init__(
        self,
        runtime: ScanRuntime,
        watch: Iterable[str] | None = None,
    ) -> None:
        self._runtime = runtime
        self._watch = None if watch is None else tuple(watch)
        self._columns = () if self._watch is None else self._watch
        self._frames: list[Frame] = []

    @property
    def runtime(self) -> ScanRuntime:
        return self._runtime

    @property
    def trace(self) -> Trace:
        return Trace(tuple(self._frames), self._columns)

    def step(self) -> Fault | None:
        """Run one scan and record it."""
        fault = self._runtime.step()
        self._record(fault)
        return fault

    def run(self, scans: int) -> Fault | None:
        """Run up to ``scans`` scans, stopping at the first fault.

        Stopping matters: every frame after a fault would be an identical copy
        of the faulted state, which makes a trace longer without saying more.
        """
        for _ in range(scans):
            fault = self.step()
            if fault is not None:
                return fault
        return None

    def _record(self, fault: Fault | None) -> None:
        values = self._runtime.store.snapshot()
        if self._watch is not None:
            values = {path: values[path] for path in self._watch}
        elif not self._columns:
            self._columns = tuple(values)
        self._frames.append(Frame(self._runtime.scan_count - 1, values, fault))
