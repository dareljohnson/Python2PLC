"""The waveform renderer, shared by the embedded panel and the detached window.

The drawing is a pure function of a frozen ``Trace``: the canvas, the pane's
viewport, the lane labels and colours, and an optional playhead. The embedded
panel and the separate OS window therefore cannot drift apart.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import flet as ft
import flet.canvas as cv

from ..sim import Frame, Trace
from .simulator import Playback, format_value, waveform_lanes

WAVE_LABEL_WIDTH = 170.0
WAVE_AXIS_HEIGHT = 18.0
WAVE_TOP_PAD = 8.0
WAVE_MIN_LANE_HEIGHT = 28.0


@dataclass
class WavePane:
    """One scrollable waveform surface."""

    canvas: cv.Canvas
    width: float = 900.0
    viewport_height: float = 240.0
    controls: dict[str, Any] | None = None


def draw_waveform(
    pane: WavePane,
    trace: Trace,
    *,
    labels: Sequence[str],
    inputs: Collection[str],
    outputs: Collection[str],
    playback: Playback | None = None,
) -> None:
    """Draw every traced lane, scrolling the pane when the lanes do not fit."""
    canvas = pane.canvas
    lanes = waveform_lanes(trace, labels=labels)
    width = pane.width
    height = max(
        pane.viewport_height,
        WAVE_TOP_PAD + len(lanes) * WAVE_MIN_LANE_HEIGHT + WAVE_AXIS_HEIGHT,
    )
    if canvas.height != height:
        canvas.height = height
    if not lanes or width < WAVE_LABEL_WIDTH + 40 or height < 60:
        canvas.shapes = []
        return

    input_paths = set(inputs)
    output_paths = set(outputs)
    frame = playback.frame if playback is not None else (
        trace.frames[-1] if trace.frames else None
    )
    label_style = ft.TextStyle(
        size=11, color=ft.Colors.GREY_400, font_family="Consolas"
    )
    axis_style = ft.TextStyle(
        size=10, color=ft.Colors.GREY_500, font_family="Consolas"
    )
    grid_paint = ft.Paint(
        color=ft.Colors.with_opacity(0.18, ft.Colors.GREY_500),
        stroke_width=1,
    )
    lane_height = (height - WAVE_AXIS_HEIGHT - WAVE_TOP_PAD) / len(lanes)
    wave_x = WAVE_LABEL_WIDTH
    wave_width = width - wave_x - 14
    shapes: list[cv.Shape] = []
    for index, lane in enumerate(lanes):
        top = WAVE_TOP_PAD + index * lane_height
        middle = top + lane_height / 2
        if lane.path in output_paths:
            colour = ft.Colors.GREEN_400
        elif lane.path in input_paths:
            colour = ft.Colors.BLUE_300
        else:
            colour = ft.Colors.AMBER_300
        shown = (
            format_value(frame.values.get(lane.path, lane.last))
            if frame is not None
            else lane.last
        )
        shapes.append(
            cv.Line(
                x1=0,
                y1=top + lane_height,
                x2=width,
                y2=top + lane_height,
                paint=grid_paint,
            )
        )
        shapes.append(
            cv.Text(
                x=6,
                y=middle - 9,
                value=f"{lane.label} = {shown}",
                style=label_style,
                max_lines=1,
                max_width=WAVE_LABEL_WIDTH - 12,
                ellipsis="…",
            )
        )
        paint = ft.Paint(
            color=colour,
            stroke_width=1.6,
            style=ft.PaintingStyle.STROKE,
        )
        pad = min(max(lane_height * 0.18, 2.0), 6.0)
        low = top + lane_height - pad
        high = top + pad
        points = [
            (wave_x + x * wave_width, low + (high - low) * y)
            for x, y in lane.points
        ]
        if len(points) == 1:
            shapes.append(
                cv.Circle(
                    x=points[0][0],
                    y=points[0][1],
                    radius=2.2,
                    paint=ft.Paint(color=colour, style=ft.PaintingStyle.FILL),
                )
            )
        else:
            elements: list[cv.Path.PathElement] = [
                cv.Path.MoveTo(points[0][0], points[0][1])
            ]
            elements.extend(cv.Path.LineTo(x, y) for x, y in points[1:])
            shapes.append(cv.Path(elements=elements, paint=paint))

    if playback is not None and frame is not None and trace.frames:
        count = len(trace.frames)
        ratio = 0.5 if count == 1 else playback.index / (count - 1)
        play_x = wave_x + ratio * wave_width
        shapes.append(
            cv.Line(
                x1=play_x,
                y1=WAVE_TOP_PAD,
                x2=play_x,
                y2=height - WAVE_AXIS_HEIGHT,
                paint=ft.Paint(
                    color=ft.Colors.ORANGE_400, stroke_width=1.4
                ),
            )
        )
        shapes.append(
            cv.Text(
                x=min(max(play_x + 4, wave_x), width - 70),
                y=WAVE_TOP_PAD,
                value=f"scan {frame.scan}",
                style=axis_style,
            )
        )

    if trace.frames:
        shapes.append(
            cv.Text(
                x=wave_x,
                y=height - 15,
                value=str(trace.frames[0].scan),
                style=axis_style,
            )
        )
        shapes.append(
            cv.Text(
                x=width - 60,
                y=height - 15,
                value=str(trace.frames[-1].scan),
                style=axis_style,
            )
        )
    canvas.shapes = shapes


def snapshot_payload(
    trace: Trace,
    *,
    labels: Sequence[str],
    inputs: Collection[str],
    outputs: Collection[str],
    speed: float = 1.0,
    title: str = "Waveform",
) -> dict[str, object]:
    """A JSON-safe snapshot of the frames a detached window draws."""
    return {
        "title": title,
        "columns": list(trace.columns),
        "labels": list(labels),
        "inputs": sorted(inputs),
        "outputs": sorted(outputs),
        "speed": speed,
        "frames": [
            {"scan": frame.scan, "values": dict(frame.values)}
            for frame in trace.frames
        ],
    }


def snapshot_from_payload(
    payload: Mapping[str, object],
) -> tuple[
    Trace, tuple[str, ...], frozenset[str], frozenset[str], float
]:
    """The trace parts of a snapshot payload, in ``draw_waveform``'s shape."""
    raw_frames = payload.get("frames", [])
    frames: list[Frame] = []
    if isinstance(raw_frames, list):
        for raw in raw_frames:
            if not isinstance(raw, dict):
                continue
            scan = raw.get("scan", 0)
            values = raw.get("values", {})
            if not isinstance(scan, int) or not isinstance(values, dict):
                continue
            frames.append(Frame(scan, dict(values)))
    def strings(value: object) -> tuple[str, ...]:
        if not isinstance(value, list):
            return ()
        return tuple(str(item) for item in value)

    columns = strings(payload.get("columns"))
    labels = strings(payload.get("labels"))
    inputs = frozenset(strings(payload.get("inputs")))
    outputs = frozenset(strings(payload.get("outputs")))
    raw_speed = payload.get("speed", 1.0)
    speed = (
        float(raw_speed)
        if isinstance(raw_speed, (int, float)) and not isinstance(raw_speed, bool)
        else 1.0
    )
    return Trace(tuple(frames), columns), labels, inputs, outputs, speed
