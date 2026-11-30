"""The trace's own definitions, over frame sequences no runtime produced.

`changed` skips the first frame by design: it reports transitions, which is what
a waveform view draws. Its definition is recomputed here from `frames` directly,
so the recorder that fills a trace is not also the only source of its meaning.
"""

from __future__ import annotations

from collections.abc import Mapping

import pytest
from hypothesis import given
from hypothesis.strategies import fixed_dictionaries, lists, sampled_from
from strategies import PROPERTIES

from p2plc.sim import Frame, Trace

PATHS = ("a", "b", "c")
VALUES = sampled_from([True, False, 0, 1, 7, -3])
ROW = fixed_dictionaries({path: VALUES for path in PATHS})
ROWS = lists(ROW, min_size=0, max_size=12)


def trace_of(rows: list[Mapping[str, object]]) -> Trace:
    frames = tuple(Frame(scan=scan, values=row) for scan, row in enumerate(rows))
    return Trace(frames, PATHS)


@PROPERTIES
@given(ROWS)
def test_a_column_is_every_frames_value_for_that_path(
    rows: list[Mapping[str, object]],
) -> None:
    trace = trace_of(rows)
    for path in PATHS:
        assert trace.column(path) == tuple(row[path] for row in rows)


@PROPERTIES
@given(ROWS)
def test_changed_reports_the_scans_where_a_value_moved(
    rows: list[Mapping[str, object]],
) -> None:
    trace = trace_of(rows)
    for path in PATHS:
        moved = tuple(
            scan for scan in range(1, len(rows)) if rows[scan][path] != rows[scan - 1][path]
        )
        assert trace.changed(path) == moved


@PROPERTIES
@given(ROWS, VALUES)
def test_a_column_that_never_moves_never_changes(
    rows: list[Mapping[str, object]], value: object
) -> None:
    """Whatever a tag holds, a tag that holds it forever has no transitions."""
    constant: list[Mapping[str, object]] = [dict(row, a=value) for row in rows]
    trace = trace_of(constant)
    assert trace.changed("a") == ()
    assert trace.column("a") == (value,) * len(constant)


@PROPERTIES
@given(ROWS)
def test_a_frame_is_addressable_by_its_scan_number(
    rows: list[Mapping[str, object]],
) -> None:
    """Frames are contiguous from the first, and ``at`` hands back the frame."""
    trace = trace_of(rows)
    for scan in range(len(rows)):
        assert trace.at(scan) is trace.frames[scan]
        assert trace.at(scan).scan == scan


@PROPERTIES
@given(ROWS)
def test_the_trace_is_exactly_the_frames_it_was_given(
    rows: list[Mapping[str, object]],
) -> None:
    trace = trace_of(rows)
    assert len(trace) == len(rows)
    assert bool(trace) == bool(rows)
    if rows:
        assert trace.last == trace.frames[-1]
    else:
        with pytest.raises(IndexError):
            _ = trace.last
    assert trace.fault is None
