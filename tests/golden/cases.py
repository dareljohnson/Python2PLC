"""The corpus: one row per program, and everything that program must do.

A row is a claim about the whole pipeline at once, so the fields are
expectations rather than inputs. ``drive`` pokes an input before the scan whose
number is the key; ``column`` is what a watched tag holds in every frame;
``expect`` is where the run ends; ``fault`` is the runtime fault it must raise,
as a code and the scan that raised it.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class Case:
    """One corpus program, and what running it must do.

    ``column`` is per scan, not per transition. ``Trace.changed`` skips the
    first frame by design, so a table of transitions could never assert
    anything about scan 0 — and scan 0 is where the first-scan edge rule and a
    counter's first counting edge both live.
    """

    name: str
    scans: int
    drive: Mapping[int, Mapping[str, object]] = field(default_factory=dict)
    column: Mapping[str, tuple[object, ...]] = field(default_factory=dict)
    expect: Mapping[str, object] = field(default_factory=dict)
    fault: tuple[str, int] | None = None
    contains: tuple[str, ...] = ()
    not_contains: tuple[str, ...] = ()
    scan_ms: int = 10


CASES: tuple[Case, ...] = (
    Case(
        name="conveyor",
        scans=5,
        # A panel driving a normally-closed stop button: it opens at scan 2 and
        # is closed again at scan 3. Unlisted inputs keep the last value they
        # were driven with, exactly as a real input card does.
        drive={
            0: {"start_btn": True, "stop_btn": True, "E_Stop_Healthy": True},
            1: {"start_btn": False},
            2: {"stop_btn": False},
            3: {"start_btn": True, "stop_btn": True},
            4: {"start_btn": False},
        },
        column={
            "run_motor": (True, True, False, True, True),
            "part_count": (1, 1, 1, 2, 2),
        },
        expect={"sealed": True, "part_count": 2, "run_motor": True},
        contains=(
            "sealed := (((edge.Q OR sealed) AND stop_btn) AND E_Stop_Healthy);",
            "part_count := parts.CV;",
        ),
        # IEC has short-circuit AND_THEN and OR_ELSE. This program must not use
        # them: the frontend rejects Python's short-circuit operators precisely
        # so that every operand is evaluated on every scan.
        not_contains=("AND_THEN", "OR_ELSE"),
    ),
    Case(
        name="timers",
        scans=5,
        scan_ms=10,
        # start runs from scan 0 and drops at scan 3.
        drive={0: {"start": True}, 3: {"start": False}},
        column={
            # 30 ms of a 10 ms scan is three scans: PT is reached on the third.
            "delayed": (False, False, True, False, False),
            # 20 ms of hold after the input drops: true at scan 3, false at 4.
            "held": (True, True, True, True, False),
        },
        expect={"delayed": False, "held": False},
    ),
    Case(
        name="counters",
        scans=6,
        # load at scan 0, an edge at 1, a joint edge at 3, a reset at 5.
        drive={
            0: {"load": True},
            1: {"load": False, "pulse": True},
            2: {"pulse": False},
            3: {"pulse": True, "down_pulse": True},
            4: {"pulse": False, "down_pulse": False},
            5: {"clear": True},
        },
        column={
            # CTU counts edges of CU, not scans: scan 3 is the second one.
            "up_count": (0, 1, 1, 2, 2, 0),
            "up_done": (False, False, False, True, True, False),
            # CTD loads its preset at scan 0 and reaches zero at scan 3.
            "down_count": (2, 1, 1, 0, 0, 0),
            # CTUD counts up from its loaded 2, and scan 3's two edges cancel.
            "both_count": (2, 3, 3, 3, 3, 0),
            "both_up": (True, True, True, True, True, False),
            "both_down": (False, False, False, False, False, True),
        },
        expect={
            "up_count": 0,
            "down_count": 0,
            "both_count": 0,
            "up_done": False,
            "both_down": True,
        },
    ),
    Case(
        name="functions",
        scans=2,
        # a starts negative, which is what makes the sign rules visible.
        drive={0: {"a": -7, "b": 2}, 1: {"a": 3}},
        column={
            "quotient": (-3, 1),
            "remainder": (-1, 1),
            "ratio": (-3.5, 1.5),
            "smallest": (-7, 2),
            "largest": (2, 3),
            "clamped": (0, 3),
            "magnitude": (7, 3),
            "picked": (-7, 2),
        },
        expect={
            "quotient": 1,
            "remainder": 1,
            "smallest": 2,
            "largest": 3,
            "clamped": 3,
            "magnitude": 3,
            "picked": 2,
        },
        # The three lines this case exists for. Python would answer -4, 1 and
        # -3.5 for the first two if the source's operators meant what they mean
        # in Python; IEC truncates toward zero and takes MOD's sign from the
        # dividend, so the source's operators do not.
        contains=(
            "quotient := (a / b);",
            "remainder := (a MOD b);",
            "ratio := (INT_TO_REAL(a) / INT_TO_REAL(b));",
        ),
    ),
    Case(
        name="control_flow",
        scans=4,
        # One scan per branch, then a negative mode that returns early.
        drive={0: {"mode": 0}, 1: {"mode": 2}, 2: {"mode": 1}, 3: {"mode": -1}},
        column={
            "label": (100, 300, 200, 300),
            "total": (10, 10, 10, 10),
            "index": (4, 4, 4, 4),
            "early": (True, True, True, False),
        },
        expect={"label": 300, "total": 10, "index": 4, "early": False},
        # range(1, 5) runs 1 to 4, and the emitted bound is 5 - 1 because IEC's
        # TO is inclusive — the adjustment this generator exists to make.
        contains=(
            "IF (mode = 0) THEN",
            "ELSIF (mode = 1) THEN",
            "FOR index := 1 TO 4 BY 1 DO",
            "RETURN;",
        ),
    ),
    Case(
        name="edges",
        scans=5,
        # pulse is low at scan 0, which is what makes the first-scan rule
        # visible; set_it and reset_it are asserted together at scan 2, which is
        # the only scan where the two bistables can differ.
        drive={
            0: {"set_it": True},
            1: {"pulse": True, "set_it": False},
            2: {"set_it": True, "reset_it": True},
            3: {"set_it": False, "reset_it": False},
            4: {"pulse": False},
        },
        column={
            "rising": (False, True, False, False, False),
            # True at scan 0 and not at 1: with no history, F_TRIG's input is
            # already in the state it detects (docs/simulator.md).
            "falling": (True, False, False, False, True),
            # SR is set dominant: both asserted sets.
            "set_dominant": (True, True, True, True, True),
            # RS is reset dominant: both asserted resets.
            "reset_dominant": (True, True, False, False, False),
        },
        expect={
            "rising": False,
            "falling": True,
            "set_dominant": True,
            "reset_dominant": False,
        },
    ),
    Case(
        name="fault_divide",
        scans=3,
        # 100 / 10 is 10; 100 / 0 stops the scan.
        drive={0: {"divisor": 10}, 1: {"divisor": 0}},
        # Two frames and not three: the recorder stops at the fault, and the
        # faulting frame is the last one. That ratio is still 10 in it is the
        # point — the assignment never happened.
        column={"ratio": (10, 10)},
        expect={"ratio": 10},
        fault=("E-RUN-001", 1),
    ),
)
