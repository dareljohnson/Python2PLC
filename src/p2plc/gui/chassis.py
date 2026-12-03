"""An isometric I/O chassis for the soft PLC.

Flet has no 3D engine, so the chassis is drawn as an isometric projection: a
base box, two raised module strips, and one pad per declared I/O tag. BOOL
inputs are interactive through transparent hit areas over their pads; outputs
are read-only and light up on a scan. The geometry is computed independently of
the widgets, which keeps the layout testable without a window.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from math import hypot

import flet as ft
import flet.canvas as cv

from .simulator import SimTag, format_value


@dataclass(frozen=True, slots=True)
class ChassisTerminal:
    """One I/O pad, its value, and the screen box that can receive a click."""

    path: str
    label: str
    name: str
    is_input: bool
    is_bool: bool
    channel: int | None
    value: object
    x: float
    y: float
    pad: float
    hit_left: float
    hit_top: float
    hit_width: float
    hit_height: float


@dataclass(frozen=True, slots=True)
class _Geometry:
    top: tuple[tuple[float, float], ...]
    front: tuple[tuple[float, float], ...]
    side: tuple[tuple[float, float], ...]
    depth: float
    width: float
    height: float


def _geometry(width: float, height: float) -> _Geometry:
    depth = min(72.0, height * 0.2)
    usable = height - depth - 40.0
    half_w = min(width * 0.42, height * 0.95)
    half_h = min(usable / 2.0, half_w * 0.34)
    cx = width / 2.0
    cy = 20.0 + usable / 2.0
    top = (
        (cx, cy - half_h),
        (cx + half_w, cy),
        (cx, cy + half_h),
        (cx - half_w, cy),
    )
    d, c, b = top[3], top[2], top[1]
    front = (d, c, (c[0], c[1] + depth), (d[0], d[1] + depth))
    side = (c, b, (b[0], b[1] + depth), (c[0], c[1] + depth))
    return _Geometry(top, front, side, depth, width, height)


def _plane_point(
    top: tuple[tuple[float, float], ...], u: float, v: float
) -> tuple[float, float]:
    """A point on the isometric top face: ``u`` along A→B, ``v`` along A→D."""
    a, b, _c, d = top
    return (
        a[0] + u * (b[0] - a[0]) + v * (d[0] - a[0]),
        a[1] + u * (b[1] - a[1]) + v * (d[1] - a[1]),
    )


def _ordered(tags: Sequence[SimTag]) -> tuple[SimTag, ...]:
    return tuple(
        sorted(
            tags,
            key=lambda tag: (
                tag.channel is None,
                tag.channel if tag.channel is not None else 0,
                tag.name,
            ),
        )
    )


def chassis_terminals(
    inputs: Sequence[SimTag],
    outputs: Sequence[SimTag],
    values: Mapping[str, object],
    *,
    width: float,
    height: float,
) -> tuple[ChassisTerminal, ...]:
    """The pads in screen coordinates, inputs on the near row and outputs on the far."""
    if width < 320 or height < 180:
        return ()
    geometry = _geometry(width, height)
    terminals: list[ChassisTerminal] = []
    for row, tags in ((0.32, _ordered(inputs)), (0.68, _ordered(outputs))):
        count = len(tags)
        if not count:
            continue
        span = 0.82 * hypot(
            geometry.top[1][0] - geometry.top[0][0],
            geometry.top[1][1] - geometry.top[0][1],
        )
        step = span / max(1, count - 1) if count > 1 else span
        pad = min(16.0, max(6.0, step * 0.3))
        for index, tag in enumerate(tags):
            u = 0.5 if count == 1 else 0.09 + 0.82 * index / (count - 1)
            x, y = _plane_point(geometry.top, u, row)
            value = values.get(tag.path)
            label = (
                f"{tag.io_kind} {tag.channel}"
                if tag.channel is not None and tag.io_kind is not None
                else tag.name
            )
            hit = pad + 7.0
            terminals.append(
                ChassisTerminal(
                    path=tag.path,
                    label=label,
                    name=tag.name,
                    is_input=tag.is_input,
                    is_bool=tag.is_bool,
                    channel=tag.channel,
                    value=value,
                    x=x,
                    y=y,
                    pad=pad,
                    hit_left=x - hit,
                    hit_top=y - hit,
                    hit_width=hit * 2,
                    hit_height=hit * 2,
                )
            )
    return tuple(terminals)


def _polygon(points: Sequence[tuple[float, float]], colour: str) -> cv.Path:
    elements: list[cv.Path.PathElement] = [cv.Path.MoveTo(*points[0])]
    elements.extend(cv.Path.LineTo(*point) for point in points[1:])
    elements.append(cv.Path.Close())
    return cv.Path(
        elements=elements,
        paint=ft.Paint(color=colour, style=ft.PaintingStyle.FILL),
    )


def draw_chassis(
    canvas: cv.Canvas,
    terminals: Sequence[ChassisTerminal],
    *,
    width: float,
    height: float,
) -> None:
    """Draw the base and every pad; the overlay in ``app.py`` provides clicks."""
    if width < 320 or height < 180:
        canvas.shapes = []
        return
    geometry = _geometry(width, height)
    shapes: list[cv.Shape] = []
    edges = ft.Paint(
        color=ft.Colors.with_opacity(0.35, ft.Colors.GREY_400),
        stroke_width=1,
    )
    shapes.append(_polygon(geometry.side, ft.Colors.GREY_800))
    shapes.append(_polygon(geometry.front, ft.Colors.GREY_900))
    shapes.append(_polygon(geometry.top, ft.Colors.GREY_700))
    for polygon in (geometry.top, geometry.front, geometry.side):
        elements: list[cv.Path.PathElement] = [
            cv.Path.MoveTo(*polygon[0])
        ]
        elements.extend(cv.Path.LineTo(*point) for point in polygon[1:])
        elements.append(cv.Path.Close())
        shapes.append(cv.Path(elements=elements, paint=edges))

    for v in (0.32, 0.68):
        strip = [
            _plane_point(geometry.top, 0.04, v - 0.09),
            _plane_point(geometry.top, 0.96, v - 0.09),
            _plane_point(geometry.top, 0.96, v + 0.09),
            _plane_point(geometry.top, 0.04, v + 0.09),
        ]
        shapes.append(_polygon(strip, ft.Colors.GREY_800))

    name_x = (geometry.front[3][0] + geometry.front[2][0]) / 2.0
    name_y = (geometry.front[3][1] + geometry.front[2][1]) / 2.0 - 7.0
    shapes.append(
        cv.Text(
            x=name_x - 90,
            y=name_y,
            value="Python2PLC  ·  I/O CHASSIS",
            style=ft.TextStyle(
                size=12,
                color=ft.Colors.GREY_400,
                font_family="Consolas",
            ),
        )
    )
    led_x = geometry.front[0][0] + 14
    led_y = geometry.front[0][1] + geometry.depth / 2.0
    shapes.append(
        cv.Circle(
            x=led_x,
            y=led_y,
            radius=3.5,
            paint=ft.Paint(color=ft.Colors.GREEN_400, style=ft.PaintingStyle.FILL),
        )
    )

    for terminal in terminals:
        s = terminal.pad
        top = [
            (terminal.x, terminal.y - s * 0.55),
            (terminal.x + s, terminal.y),
            (terminal.x, terminal.y + s * 0.55),
            (terminal.x - s, terminal.y),
        ]
        left = [
            (terminal.x - s, terminal.y),
            (terminal.x, terminal.y + s * 0.55),
            (terminal.x, terminal.y + s * 0.9),
            (terminal.x - s, terminal.y + s * 0.35),
        ]
        right = [
            (terminal.x, terminal.y + s * 0.55),
            (terminal.x + s, terminal.y),
            (terminal.x + s, terminal.y + s * 0.35),
            (terminal.x, terminal.y + s * 0.9),
        ]
        on = bool(terminal.value) if terminal.is_bool else False
        if terminal.is_input:
            face = ft.Colors.BLUE_600 if on else ft.Colors.GREY_600
            lamp = ft.Colors.BLUE_300 if on else ft.Colors.GREY_800
        else:
            face = ft.Colors.GREEN_700 if on else ft.Colors.GREY_600
            lamp = ft.Colors.GREEN_300 if on else ft.Colors.GREY_800
        if not terminal.is_bool:
            face = ft.Colors.AMBER_700
            lamp = ft.Colors.AMBER_300
        shapes.append(_polygon(left, ft.Colors.GREY_800))
        shapes.append(_polygon(right, ft.Colors.GREY_800))
        shapes.append(_polygon(top, face))
        shapes.append(
            cv.Circle(
                x=terminal.x,
                y=terminal.y,
                radius=max(1.8, s * 0.22),
                paint=ft.Paint(color=lamp, style=ft.PaintingStyle.FILL),
            )
        )
        reading = (
            format_value(terminal.value)
            if terminal.value is not None
            else "?"
        )
        caption = terminal.label
        if not terminal.is_bool:
            caption = f"{caption} {reading}"
        shapes.append(
            cv.Text(
                x=terminal.x - max(28.0, s),
                y=terminal.y + s * 2.05,
                value=caption,
                style=ft.TextStyle(
                    size=10,
                    color=ft.Colors.GREY_400,
                    font_family="Consolas",
                ),
                max_lines=1,
                max_width=max(56.0, s * 3),
                ellipsis="…",
            )
        )
    canvas.shapes = shapes
