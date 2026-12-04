"""The ladder canvas layout, tested without a Flet window."""

from __future__ import annotations

from p2plc.gui.ladder_canvas import build_layout
from p2plc.gui.ladder_editor import parse_rung


def test_a_branch_group_joins_the_rung_line_and_ends_on_its_last_leg() -> None:
    layout = build_layout(
        parse_rung("BST XIC B3:0/0 NXB XIC B3:0/1 BND OTE B3:0/2")
    )
    assert len(layout.branches) == 1
    branch = layout.branches[0]
    assert len(branch.centers) == 2
    assert branch.top == layout.center
    assert branch.bottom == branch.centers[-1]


def test_a_trailing_coil_is_anchored_at_the_right_end() -> None:
    layout = build_layout(parse_rung("XIC B3:0/0 OTE B3:0/1"), width=800.0)
    coil = layout.placed[-1]
    assert coil.instruction.mnemonic == "OTE"
    assert coil.x == 800.0 - 26.0 - coil.width
    assert layout.width == 800.0


def test_a_trailing_instruction_box_is_anchored_like_a_coil() -> None:
    layout = build_layout(parse_rung("XIC B3:0/0 MOV 1 N7:0"), width=800.0)
    box = layout.placed[-1]
    assert box.instruction.mnemonic == "MOV"
    assert box.x == 800.0 - 26.0 - box.width


def test_a_rung_ending_in_a_contact_is_not_anchored() -> None:
    layout = build_layout(parse_rung("XIC B3:0/0 XIC B3:0/1"), width=800.0)
    assert layout.placed[-1].x < 200.0


def test_a_nested_branch_starts_on_the_outer_leg() -> None:
    layout = build_layout(
        parse_rung(
            "BST XIC B3:0/0 NXB BST XIC B3:0/1 NXB XIC B3:0/2 BND BND OTE B3:0/3"
        )
    )
    outer = next(branch for branch in layout.branches if branch.top == layout.center)
    inner = next(branch for branch in layout.branches if branch is not outer)
    assert len(outer.centers) == 2
    assert len(inner.centers) == 2
    assert inner.top == outer.centers[-1]
    assert inner.centers[0] == outer.centers[-1]
    assert outer.bottom == outer.centers[-1]
