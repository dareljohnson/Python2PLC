"""RSLogix-style ladder rendering for the generated MicroLogix rungs.

The renderer draws the symbols a Starter Lite ladder view uses: power rails,
open/closed contacts, coils, instruction boxes with their operands, and real
branch rails from the BST/NXB/BND token stream.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import flet as ft
import flet.canvas as cv

from .ladder_editor import BRANCHES, COILS, CONTACTS, Instruction, Rung

ELEMENT_HEIGHT = 62.0
BRANCH_INDENT = 26.0
MARGIN_X = 26.0
MARGIN_Y = 26.0
GAP = 16.0


@dataclass(frozen=True, slots=True)
class Atom:
    instruction: Instruction
    index: int


@dataclass(frozen=True, slots=True)
class BranchNode:
    branches: tuple[tuple[Node, ...], ...]


Node = Atom | BranchNode


@dataclass
class PlacedInstruction:
    instruction: Instruction
    index: int
    x: float
    y: float
    width: float
    height: float

    @property
    def center(self) -> float:
        return self.y + self.height / 2.0


@dataclass
class PlacedBranch:
    left: float
    right: float
    top: float
    bottom: float
    centers: tuple[float, ...]
    widths: tuple[float, ...]


@dataclass
class LadderLayout:
    width: float
    height: float
    center: float
    placed: tuple[PlacedInstruction, ...] = field(default_factory=tuple)
    branches: tuple[PlacedBranch, ...] = field(default_factory=tuple)


def _parse_nodes(
    instructions: list[Instruction],
    start: int,
    stops: frozenset[str],
) -> tuple[tuple[Node, ...], int]:
    nodes: list[Node] = []
    index = start
    while index < len(instructions):
        instruction = instructions[index]
        if instruction.mnemonic in stops:
            return tuple(nodes), index
        if instruction.mnemonic == "BST":
            branches: list[tuple[Node, ...]] = []
            index += 1
            while True:
                branch, index = _parse_nodes(
                    instructions, index, frozenset({"NXB", "BND"})
                )
                branches.append(branch)
                if index < len(instructions) and instructions[index].mnemonic == "NXB":
                    index += 1
                    continue
                if index < len(instructions) and instructions[index].mnemonic == "BND":
                    index += 1
                break
            nodes.append(BranchNode(tuple(branches)))
            continue
        nodes.append(Atom(instruction, index))
        index += 1
    return tuple(nodes), index


def _instruction_width(instruction: Instruction) -> float:
    if instruction.mnemonic in CONTACTS or instruction.mnemonic in COILS:
        return 84.0
    text = " ".join(instruction.operands)
    return max(112.0, min(250.0, 26.0 + max(len(instruction.mnemonic), len(text)) * 6.4))


def _instruction_height(instruction: Instruction) -> float:
    """Instruction boxes grow with their operand count; symbols do not."""
    if instruction.mnemonic in CONTACTS or instruction.mnemonic in COILS:
        return ELEMENT_HEIGHT
    return max(ELEMENT_HEIGHT, 22.0 + 12.0 * len(instruction.operands))


def _place_series(
    nodes: tuple[Node, ...],
    x: float,
    center: float,
    placed: list[PlacedInstruction],
    branches: list[PlacedBranch],
) -> tuple[float, float]:
    start = x
    bottom = center + ELEMENT_HEIGHT / 2.0
    for node in nodes:
        if isinstance(node, Atom):
            width = _instruction_width(node.instruction)
            height = _instruction_height(node.instruction)
            placed.append(
                PlacedInstruction(
                    node.instruction,
                    node.index,
                    x,
                    center - height / 2.0,
                    width,
                    height,
                )
            )
            x += width
            bottom = max(bottom, center + height / 2.0)
            continue

        group_left = x
        centers: list[float] = []
        widths: list[float] = []
        max_width = 0.0
        branch_bottom = center - ELEMENT_HEIGHT / 2.0
        for branch_index, branch in enumerate(node.branches):
            branch_center = (
                center
                if branch_index == 0
                else branch_bottom + GAP + ELEMENT_HEIGHT / 2.0
            )
            branch_width, branch_bottom = _place_series(
                branch, group_left + BRANCH_INDENT, branch_center, placed, branches
            )
            centers.append(branch_center)
            widths.append(branch_width)
            max_width = max(max_width, branch_width)
        group_right = group_left + max_width + 2.0 * BRANCH_INDENT
        branches.append(
            PlacedBranch(
                group_left,
                group_right,
                # The branch rails join the main rung line and drop to each
                # parallel leg; they must not poke above the rung or below the
                # last leg.
                center,
                centers[-1],
                tuple(centers),
                tuple(widths),
            )
        )
        x = group_right
        bottom = max(bottom, branch_bottom, center + ELEMENT_HEIGHT / 2.0)
    return x - start, bottom


def _is_output(instruction: Instruction) -> bool:
    """A coil or instruction box ends a rung in RSLogix; a contact does not."""
    return instruction.mnemonic not in CONTACTS and instruction.mnemonic not in BRANCHES


def build_layout(rung: Rung, width: float | None = None) -> LadderLayout:
    """Lay out a Rung's instructions, including its branch groups.

    A trailing output instruction (the relay coil or an instruction box such as
    MOV or TON) is anchored at the right end of the rung, as RSLogix draws it.
    ``width`` is the pane width the rung should fill; long logic expands it.
    """
    instructions = list(rung.instructions)
    target = max(width or 0.0, 420.0)
    output: Instruction | None = None
    body = instructions
    if instructions and _is_output(instructions[-1]):
        output = instructions[-1]
        body = instructions[:-1]
    nodes, _index = _parse_nodes(body, 0, frozenset())
    center = MARGIN_Y + ELEMENT_HEIGHT / 2.0
    placed: list[PlacedInstruction] = []
    branches: list[PlacedBranch] = []
    body_width, bottom = _place_series(nodes, MARGIN_X, center, placed, branches)
    body_end = MARGIN_X + body_width
    if output is not None:
        output_width = _instruction_width(output)
        output_height = _instruction_height(output)
        output_x = max(body_end + GAP, target - MARGIN_X - output_width)
        placed.append(
            PlacedInstruction(
                output,
                len(instructions) - 1,
                output_x,
                center - output_height / 2.0,
                output_width,
                output_height,
            )
        )
        body_end = max(body_end, output_x + output_width)
        bottom = max(bottom, center + output_height / 2.0)
    return LadderLayout(
        width=max(body_end + MARGIN_X, target),
        height=max(bottom + MARGIN_Y, 150.0),
        center=center,
        placed=tuple(placed),
        branches=tuple(branches),
    )


def _contact(
    shapes: list[cv.Shape],
    placed: PlacedInstruction,
    scale: float,
    background: str,
) -> None:
    x = placed.x * scale
    y = placed.center * scale
    width = placed.width * scale
    gap_left = x + width * 0.28
    gap_right = x + width * 0.52
    shapes.append(
        cv.Rect(
            x=gap_left,
            y=y - 2 * scale,
            width=(gap_right - gap_left),
            height=4 * scale,
            paint=ft.Paint(color=background, style=ft.PaintingStyle.FILL),
        )
    )
    for bar in (gap_left, gap_right):
        shapes.append(
            cv.Line(
                x1=bar,
                y1=y - 12 * scale,
                x2=bar,
                y2=y + 12 * scale,
                paint=ft.Paint(color="#111111", stroke_width=1.8),
            )
        )
    if placed.instruction.mnemonic == "XIO":
        shapes.append(
            cv.Line(
                x1=gap_left + 2 * scale,
                y1=y + 12 * scale,
                x2=gap_right - 2 * scale,
                y2=y - 12 * scale,
                paint=ft.Paint(color="#111111", stroke_width=1.4),
            )
        )
    address = placed.instruction.operands[0] if placed.instruction.operands else ""
    shapes.append(
        cv.Text(
            x=x + width * 0.40,
            y=y - 40 * scale,
            value=address,
            alignment=ft.Alignment.CENTER,
            style=ft.TextStyle(
                size=9, color="#111111", font_family="Consolas"
            ),
        )
    )
def _coil(
    shapes: list[cv.Shape],
    placed: PlacedInstruction,
    scale: float,
    background: str,
) -> None:
    x = placed.x * scale
    y = placed.center * scale
    width = placed.width * scale
    left = x + width * 0.40
    right = left + 24.0 * scale
    radius_x = 7.5 * scale
    radius_y = 13.0 * scale
    # Erase the wire only between the arcs; the wire must stay joined to the
    # outside of each arc.
    shapes.append(
        cv.Rect(
            x=left + radius_x - 1.5 * scale,
            y=y - 2 * scale,
            width=max(0.0, (right - radius_x) - (left + radius_x) + 3 * scale),
            height=4 * scale,
            paint=ft.Paint(color=background, style=ft.PaintingStyle.FILL),
        )
    )
    for center, start in ((left, math.pi / 2), (right, -math.pi / 2)):
        shapes.append(
            cv.Arc(
                x=center - radius_x,
                y=y - radius_y,
                width=2 * radius_x,
                height=2 * radius_y,
                start_angle=start,
                sweep_angle=math.pi,
                paint=ft.Paint(
                    color="#111111",
                    stroke_width=2.0,
                    style=ft.PaintingStyle.STROKE,
                ),
            )
        )
    label = {"OTL": "L", "OTU": "U"}.get(placed.instruction.mnemonic, "")
    if label:
        shapes.append(
            cv.Text(
                x=(left + right) / 2,
                y=y,
                value=label,
                alignment=ft.Alignment.CENTER,
                style=ft.TextStyle(
                    size=9, color="#111111", font_family="Consolas"
                ),
            )
        )
    address = placed.instruction.operands[0] if placed.instruction.operands else ""
    shapes.append(
        cv.Text(
            x=(left + right) / 2,
            y=y - 40 * scale,
            value=address,
            alignment=ft.Alignment.CENTER,
            style=ft.TextStyle(
                size=9, color="#111111", font_family="Consolas"
            ),
        )
    )


def _box(
    shapes: list[cv.Shape],
    placed: PlacedInstruction,
    scale: float,
) -> None:
    x = placed.x * scale
    y = placed.y * scale
    width = placed.width * scale
    height = placed.height * scale
    shapes.append(
        cv.Rect(
            x=x,
            y=y,
            width=width,
            height=height,
            paint=ft.Paint(color="#ffffff", style=ft.PaintingStyle.FILL),
        )
    )
    shapes.append(
        cv.Rect(
            x=x,
            y=y,
            width=width,
            height=height,
            paint=ft.Paint(
                color="#222222",
                stroke_width=1.4,
                style=ft.PaintingStyle.STROKE,
            ),
        )
    )
    shapes.append(
        cv.Text(
            x=x + 5 * scale,
            y=y + 3 * scale,
            value=placed.instruction.mnemonic,
            style=ft.TextStyle(
                size=10,
                color="#111111",
                font_family="Consolas",
                weight=ft.FontWeight.BOLD,
            ),
        )
    )
    operands = placed.instruction.operands
    shown = operands[:4]
    for offset, operand in enumerate(shown):
        shapes.append(
            cv.Text(
                x=x + 5 * scale,
                y=y + (17 + offset * 12) * scale,
                value=operand,
                style=ft.TextStyle(
                    size=9, color="#333333", font_family="Consolas"
                ),
                max_lines=1,
                max_width=width - 10 * scale,
                ellipsis="…",
            )
        )
    if len(operands) > 4:
        shapes.append(
            cv.Text(
                x=x + 5 * scale,
                y=y + (17 + 4 * 12) * scale,
                value="…",
                style=ft.TextStyle(
                    size=9, color="#333333", font_family="Consolas"
                ),
            )
        )


def draw_ladder(
    canvas: cv.Canvas,
    layout: LadderLayout,
    *,
    selected: int | None,
    viewport_width: float,
) -> None:
    """Draw one rung into ``canvas`` in RSLogix-like black on light grey."""
    width = max(layout.width, viewport_width)
    height = max(layout.height, 210.0)
    canvas.width = width
    canvas.height = height
    scale = 1.0
    background = "#f4f5f6"
    shapes: list[cv.Shape] = [
        cv.Rect(
            x=0,
            y=0,
            width=width * scale,
            height=height * scale,
            paint=ft.Paint(color=background, style=ft.PaintingStyle.FILL),
        )
    ]
    rail_left = 10 * scale
    # The right rail is pinned to the pane edge by the caller's overlay.
    rail_right = width * scale
    top = 12 * scale
    bottom = (height - 12) * scale
    shapes.append(
        cv.Line(
            x1=rail_left,
            y1=top,
            x2=rail_left,
            y2=bottom,
            paint=ft.Paint(color="#111111", stroke_width=2.0),
        )
    )
    main_y = layout.center * scale
    shapes.append(
        cv.Line(
            x1=rail_left,
            y1=main_y,
            x2=rail_right,
            y2=main_y,
            paint=ft.Paint(color="#111111", stroke_width=1.4),
        )
    )
    for branch in layout.branches:
        left = branch.left * scale
        right = branch.right * scale
        shapes.append(
            cv.Line(
                x1=left,
                y1=branch.top * scale,
                x2=left,
                y2=branch.bottom * scale,
                paint=ft.Paint(color="#111111", stroke_width=1.6),
            )
        )
        shapes.append(
            cv.Line(
                x1=right,
                y1=branch.top * scale,
                x2=right,
                y2=branch.bottom * scale,
                paint=ft.Paint(color="#111111", stroke_width=1.6),
            )
        )

    for placed in layout.placed:
        if placed.instruction.mnemonic in CONTACTS:
            _contact(shapes, placed, scale, background)
        elif placed.instruction.mnemonic in COILS:
            _coil(shapes, placed, scale, background)
        else:
            _box(shapes, placed, scale)
    for placed in layout.placed:
        if placed.index == selected:
            shapes.append(
                cv.Rect(
                    x=placed.x * scale,
                    y=placed.y * scale,
                    width=placed.width * scale,
                    height=placed.height * scale,
                    paint=ft.Paint(
                        color="#1f6feb",
                        stroke_width=2.0,
                        style=ft.PaintingStyle.STROKE,
                    ),
                )
            )
            break

    for branch in layout.branches:
        for center, branch_width in zip(
            branch.centers, branch.widths, strict=False
        ):
            y = center * scale
            shapes.append(
                cv.Line(
                    x1=branch.left * scale,
                    y1=y,
                    x2=(branch.left + BRANCH_INDENT) * scale,
                    y2=y,
                    paint=ft.Paint(color="#111111", stroke_width=1.4),
                )
            )
            shapes.append(
                cv.Line(
                    x1=(branch.left + BRANCH_INDENT + branch_width) * scale,
                    y1=y,
                    x2=branch.right * scale,
                    y2=y,
                    paint=ft.Paint(color="#111111", stroke_width=1.4),
                )
            )
    canvas.shapes = shapes
