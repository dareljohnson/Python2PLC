"""The IR-to-rung compiler: what it emits, and what it refuses by name."""

from __future__ import annotations

import csv
import io
from pathlib import Path

import pytest

from p2plc.build import BuildResult, build_target
from p2plc.diagnostics import CompileResult, Err, Ok
from p2plc.frontend.compiler import compile_source
from p2plc.ir.program import Language

EXPECTED = Path(__file__).parent / "expected"

TIMERS = '''
from p2plc import BOOL, TIME, TON, TOF, TIMER, INPUT, INTERNAL, plc_program, routine, ST


@plc_program(name="Timers")
class Timers:
    start: BOOL = INPUT(di=0)
    delayed: BOOL = INTERNAL(initial=False)
    held: BOOL = INTERNAL(initial=False)
    on_delay: TON = TIMER(preset=TIME(ms=30))
    off_delay: TOF = TIMER(preset=TIME(ms=20))

    @routine(language=ST)
    def run(self):
        self.on_delay(IN=self.start)
        self.off_delay(IN=self.start)
        self.delayed = self.on_delay.Q
        self.held = self.off_delay.Q
'''

CONVEYOR = '''
from p2plc import (
    BOOL, INT, CTU, R_TRIG, COUNTER, INSTANCE,
    INPUT, OUTPUT, INTERNAL, plc_program, routine, ST,
)


@plc_program(name="Conveyor")
class Conveyor:
    start_btn: BOOL = INPUT(di=0)
    stop_btn: BOOL = INPUT(di=1)
    run_motor: BOOL = OUTPUT(do=0)
    sealed: BOOL = INTERNAL(initial=False)
    part_count: INT = INTERNAL(initial=0)
    edge: R_TRIG = INSTANCE()
    parts: CTU = COUNTER(preset=2)

    @routine(language=ST)
    def latch(self):
        self.edge(CLK=self.start_btn)
        self.sealed = (self.edge.Q | self.sealed) & self.stop_btn
        self.run_motor = self.sealed
        self.parts(CU=self.sealed)
        self.part_count = self.parts.CV
'''

CONTROL = '''
from p2plc import BOOL, INT, INPUT, INTERNAL, plc_program, routine, ST


@plc_program(name="Choose")
class Choose:
    mode: BOOL = INPUT(di=0)
    a: INT = INTERNAL(initial=0)
    b: INT = INTERNAL(initial=0)
    flag: BOOL = INTERNAL(initial=False)
    other: BOOL = INTERNAL(initial=False)

    @routine(language=ST)
    def run(self):
        if self.mode:
            self.a = self.a + 1
            self.flag = True
        else:
            self.b = 5
            self.flag = False
        if self.a > 10:
            self.other = ~self.flag
'''

MATH = '''
from p2plc import INT, CTU, COUNTER, INTERNAL, plc_program, routine, ST


@plc_program(name="Math")
class Math:
    a: INT = INTERNAL(initial=10)
    b: INT = INTERNAL(initial=3)
    total: INT = INTERNAL(initial=0)
    diff: INT = INTERNAL(initial=0)
    product: INT = INTERNAL(initial=0)
    quotient: INT = INTERNAL(initial=0)
    parts: CTU = COUNTER(preset=2)

    @routine(language=ST)
    def run(self):
        self.total = self.a + self.b
        self.diff = self.a - self.b
        self.product = self.a * self.b
        self.quotient = self.a / self.b
        self.total = self.parts.CV + 5
'''

FALLING = '''
from p2plc import BOOL, F_TRIG, INSTANCE, INPUT, INTERNAL, plc_program, routine, ST


@plc_program(name="Falling")
class Falling:
    start: BOOL = INPUT(di=0)
    out: BOOL = INTERNAL(initial=False)
    edge: F_TRIG = INSTANCE()

    @routine(language=ST)
    def run(self):
        self.edge(CLK=self.start)
        self.out = self.edge.Q
'''

COUNT_DOWN = '''
from p2plc import BOOL, INT, CTD, COUNTER, INPUT, INTERNAL, plc_program, routine, ST


@plc_program(name="CountDown")
class CountDown:
    pulse: BOOL = INPUT(di=0)
    load: BOOL = INPUT(di=1)
    value: INT = INTERNAL(initial=0)
    done: BOOL = INTERNAL(initial=False)
    count: CTD = COUNTER(preset=3)

    @routine(language=ST)
    def run(self):
        self.count(CD=self.pulse, LD=self.load)
        self.value = self.count.CV
        self.done = self.count.Q
'''

BISTABLE = '''
from p2plc import BOOL, SR, RS, INPUT, OUTPUT, INSTANCE, plc_program, routine, ST


@plc_program(name="Latch")
class Latch:
    set_it: BOOL = INPUT(di=0)
    reset_it: BOOL = INPUT(di=1)
    out: BOOL = OUTPUT(do=0)
    set_dom: SR = INSTANCE()
    reset_dom: RS = INSTANCE()

    @routine(language=ST)
    def run(self):
        self.set_dom(S1=self.set_it, R=self.reset_it)
        self.reset_dom(S=self.set_it, R1=self.reset_it)
        self.out = self.set_dom.Q1 & self.reset_dom.Q1
'''

PULSE = '''
from p2plc import BOOL, TIME, TP, TIMER, INPUT, INTERNAL, plc_program, routine, ST


@plc_program(name="Pulse")
class Pulse:
    start: BOOL = INPUT(di=0)
    out: BOOL = INTERNAL(initial=False)
    pulse: TP = TIMER(preset=TIME(ms=10))

    @routine(language=ST)
    def run(self):
        self.pulse(IN=self.start)
        self.out = self.pulse.Q
'''

COUNT_UP_DOWN = '''
from p2plc import BOOL, INT, CTUD, COUNTER, INPUT, INTERNAL, plc_program, routine, ST


@plc_program(name="CountUpDown")
class CountUpDown:
    up: BOOL = INPUT(di=0)
    down: BOOL = INPUT(di=1)
    reset: BOOL = INPUT(di=2)
    load: BOOL = INPUT(di=3)
    value: INT = INTERNAL(initial=0)
    counter: CTUD = COUNTER(preset=5)

    @routine(language=ST)
    def run(self):
        self.counter(CU=self.up, CD=self.down, R=self.reset, LD=self.load)
        self.value = self.counter.CV
'''


def build_for(source: str, target: str) -> CompileResult[BuildResult]:
    compiled = compile_source(source, project_name="Program")
    assert isinstance(compiled, Ok), compiled.diagnostics.items
    return build_target(compiled.value, target)


def build(source: str) -> CompileResult[BuildResult]:
    return build_for(source, "ml1100")


def test_timers_become_ton_and_tof_rungs_with_q_reads() -> None:
    result = build(TIMERS)
    assert isinstance(result, Ok), result.diagnostics.items
    text = result.value.artifact.text
    assert result.value.artifact.language is Language.LD
    assert result.value.artifact.name == "Program.LAD.txt"
    assert "SOR XIC I:0.0/0 TON T4:0 0.01 3 0 EOR" in text
    assert "XIC I:0.0/0 TON T4:0 0.01 3 0" in text
    assert "ASCII Edit Mode (paste one line per rung)" in text
    assert "SOR XIC I:0.0/0 TOF T4:1 0.01 2 0 EOR" in text
    assert "SOR XIC T4:0/DN OTE B3:0/0 EOR" in text
    assert "SOR XIC T4:1/DN OTE B3:0/1 EOR" in text
    assert '"T4:0","0","on_delay"' in text


def test_a_counter_and_a_rising_edge_become_rungs() -> None:
    result = build(CONVEYOR)
    assert isinstance(result, Ok), result.diagnostics.items
    text = result.value.artifact.text
    assert "ONS" in text
    assert "SOR XIC B3:0/0 CTU C5:0 2 0 EOR" in text or "CTU C5:0 2 0" in text
    assert "MOV C5:0.ACC N7:0" in text
    assert "O:0.0/0" in text
    assert '"C5:0","0","parts"' in text


def test_the_database_rows_are_the_thirteen_field_rslogix_csv() -> None:
    result = build(MATH)
    assert isinstance(result, Ok), result.diagnostics.items
    text = result.value.artifact.text
    heading = "Address/Symbol database (RSLogix 500 CSV import; 13 fields per row):"
    start = text.index(heading) + len(heading)
    block = text[start:].strip().splitlines()
    rows = list(csv.reader(io.StringIO("\n".join(block))))
    assert len(rows) == 7
    assert all(len(row) == 13 for row in rows)
    assert rows[0][0] == "N7:0"
    assert rows[0][2] == "a"
    assert rows[-1][0] == "C5:0"
    assert rows[-1][2] == "parts"


def test_the_artifact_lists_the_files_the_rungs_address() -> None:
    conveyor = build(CONVEYOR)
    assert isinstance(conveyor, Ok), conveyor.diagnostics.items
    assert (
        "Data files (minimum element counts):\nB3 1\nN7 1\nC5 1"
        in conveyor.value.artifact.text
    )

    timers = build(TIMERS)
    assert isinstance(timers, Ok), timers.diagnostics.items
    assert "Data files (minimum element counts):\nB3 1\nT4 2" in timers.value.artifact.text


def test_if_else_latches_each_selection_before_its_body() -> None:
    result = build(CONTROL)
    assert isinstance(result, Ok), result.diagnostics.items
    text = result.value.artifact.text
    assert "SOR XIC I:0.0/0 OTE B3:0/2 EOR" in text
    assert "SOR XIC B3:0/2 ADD N7:0 1 N7:0 EOR" in text
    assert "SOR XIC B3:0/2 OTL B3:0/0 EOR" in text
    assert "SOR XIO B3:0/2 MOV 5 N7:1 EOR" in text
    assert "SOR XIO B3:0/2 OTU B3:0/0 EOR" in text
    assert "SOR GRT N7:0 10 OTE B3:0/3 EOR" in text
    assert "SOR XIO B3:0/0 OTE B3:0/4 EOR" in text
    assert "SOR XIC B3:0/3 XIC B3:0/4 OTL B3:0/1 EOR" in text
    assert "SOR XIC B3:0/3 XIO B3:0/4 OTU B3:0/1 EOR" in text
    assert "Data files (minimum element counts):\nB3 1\nN7 2" in text


def test_a_nested_if_guards_its_selection_with_the_outer_bit() -> None:
    source = '''
from p2plc import BOOL, INT, INPUT, INTERNAL, plc_program, routine, ST


@plc_program(name="Nested")
class Nested:
    mode: BOOL = INPUT(di=0)
    a: INT = INTERNAL(initial=0)
    b: INT = INTERNAL(initial=0)

    @routine(language=ST)
    def run(self):
        if self.mode:
            if self.a > 10:
                self.b = 1
'''
    result = build(source)
    assert isinstance(result, Ok), result.diagnostics.items
    text = result.value.artifact.text
    assert "SOR XIC I:0.0/0 OTE B3:0/0 EOR" in text
    assert "SOR XIC B3:0/0 GRT N7:0 10 OTE B3:0/1 EOR" in text
    assert "SOR XIC B3:0/1 MOV 1 N7:1 EOR" in text


def test_a_block_call_inside_a_branch_is_refused() -> None:
    source = '''
from p2plc import BOOL, TIME, TON, TIMER, INPUT, INTERNAL, plc_program, routine, ST


@plc_program(name="GuardedTimer")
class GuardedTimer:
    run_it: BOOL = INPUT(di=0)
    flag: BOOL = INTERNAL(initial=False)
    delay: TON = TIMER(preset=TIME(ms=10))

    @routine(language=ST)
    def run(self):
        if self.flag:
            self.delay(IN=self.run_it)
'''
    result = build(source)
    assert isinstance(result, Err)
    assert any(
        "block call inside a branch or loop" in d.message
        for d in result.diagnostics.errors
    )


def test_a_for_loop_unrolls_over_its_literal_range() -> None:
    source = '''
from p2plc import INT, INTERNAL, plc_program, routine, ST


@plc_program(name="Loop")
class Loop:
    total: INT = INTERNAL(initial=0)
    index: INT = INTERNAL(initial=0)

    @routine(language=ST)
    def run(self):
        self.total = 0
        for self.index in range(1, 5):
            self.total = self.total + self.index
'''
    result = build(source)
    assert isinstance(result, Ok), result.diagnostics.items
    text = result.value.artifact.text
    assert "SOR MOV 0 N7:0 EOR" in text
    for value in (1, 2, 3, 4):
        assert f"SOR MOV {value} N7:1 EOR" in text
    assert text.count("SOR ADD N7:0 N7:1 N7:0 EOR") == 4
    assert "Data files (minimum element counts):\nN7 2" in text


def test_a_for_loop_with_a_non_literal_bound_is_refused() -> None:
    source = '''
from p2plc import INT, INTERNAL, plc_program, routine, ST


@plc_program(name="Variable")
class Variable:
    limit: INT = INTERNAL(initial=3)
    index: INT = INTERNAL(initial=0)
    total: INT = INTERNAL(initial=0)

    @routine(language=ST)
    def run(self):
        for self.index in range(0, self.limit):
            self.total = self.total + 1
'''
    result = build(source)
    assert isinstance(result, Err)
    assert any(
        "for loop with a non-literal bound" in d.message
        for d in result.diagnostics.errors
    )


def test_a_for_loop_too_long_to_unroll_is_refused() -> None:
    source = '''
from p2plc import INT, INTERNAL, plc_program, routine, ST


@plc_program(name="Long")
class Long:
    index: INT = INTERNAL(initial=0)
    total: INT = INTERNAL(initial=0)

    @routine(language=ST)
    def run(self):
        for self.index in range(0, 300):
            self.total = self.total + 1
'''
    result = build(source)
    assert isinstance(result, Err)
    assert any(
        "300 iterations" in d.message for d in result.diagnostics.errors
    )


def test_a_block_call_inside_a_for_is_refused() -> None:
    source = '''
from p2plc import BOOL, INT, TIME, TON, TIMER, INPUT, INTERNAL, plc_program, routine, ST


@plc_program(name="LoopedTimer")
class LoopedTimer:
    run_it: BOOL = INPUT(di=0)
    index: INT = INTERNAL(initial=0)
    delay: TON = TIMER(preset=TIME(ms=10))

    @routine(language=ST)
    def run(self):
        for self.index in range(1, 3):
            self.delay(IN=self.run_it)
'''
    result = build(source)
    assert isinstance(result, Err)
    assert any(
        "block call inside a branch or loop" in d.message
        for d in result.diagnostics.errors
    )


def test_a_guarded_return_masks_the_rest_of_the_routine() -> None:
    source = '''
from p2plc import BOOL, INT, INPUT, INTERNAL, plc_program, routine, ST


@plc_program(name="Early")
class Early:
    fault: BOOL = INPUT(di=0)
    count: INT = INTERNAL(initial=0)
    done: BOOL = INTERNAL(initial=False)

    @routine(language=ST)
    def run(self):
        self.count = self.count + 1
        if self.fault:
            return
        self.done = True
'''
    result = build(source)
    assert isinstance(result, Ok), result.diagnostics.items
    text = result.value.artifact.text
    assert "SOR ADD N7:0 1 N7:0 EOR" in text
    assert "SOR XIC I:0.0/0 OTE B3:0/1 EOR" in text
    assert "SOR XIC B3:0/1 OTE B3:0/2 EOR" in text
    assert "SOR XIO B3:0/2 OTL B3:0/0 EOR" in text
    assert "Data files (minimum element counts):\nB3 1\nN7 1" in text


def test_a_return_inside_a_loop_masks_the_later_iterations() -> None:
    source = '''
from p2plc import BOOL, INT, INPUT, INTERNAL, plc_program, routine, ST


@plc_program(name="LoopReturn")
class LoopReturn:
    stop: BOOL = INPUT(di=0)
    index: INT = INTERNAL(initial=0)
    total: INT = INTERNAL(initial=0)

    @routine(language=ST)
    def run(self):
        for self.index in range(1, 3):
            if self.stop:
                return
            self.total = self.total + self.index
'''
    result = build(source)
    assert isinstance(result, Ok), result.diagnostics.items
    text = result.value.artifact.text
    assert "SOR MOV 1 N7:0 EOR" in text
    assert "SOR XIC I:0.0/0 OTE B3:0/0 EOR" in text
    assert "SOR XIC B3:0/0 OTE B3:0/1 EOR" in text
    assert "SOR XIO B3:0/1 ADD N7:1 N7:0 N7:1 EOR" in text
    assert "SOR XIO B3:0/1 MOV 2 N7:0 EOR" in text
    assert "SOR XIO B3:0/1 XIC I:0.0/0 OTE B3:0/2 EOR" in text
    assert "SOR XIC B3:0/2 XIO B3:0/1 OTE B3:0/3 EOR" in text
    assert "SOR XIO B3:0/1 XIO B3:0/3 ADD N7:1 N7:0 N7:1 EOR" in text
    assert "Data files (minimum element counts):\nB3 1\nN7 2" in text


def test_a_block_call_after_a_return_is_refused() -> None:
    source = '''
from p2plc import BOOL, TIME, TON, TIMER, INPUT, INTERNAL, plc_program, routine, ST


@plc_program(name="AfterReturn")
class AfterReturn:
    run_it: BOOL = INPUT(di=0)
    flag: BOOL = INTERNAL(initial=False)
    delay: TON = TIMER(preset=TIME(ms=10))

    @routine(language=ST)
    def run(self):
        if self.flag:
            return
        self.delay(IN=self.run_it)
'''
    result = build(source)
    assert isinstance(result, Err)
    assert any(
        "block call after a return" in d.message for d in result.diagnostics.errors
    )


def test_a_time_tag_assignment_is_refused_instead_of_crashing() -> None:
    source = '''
from p2plc import TIME, INTERNAL, plc_program, routine, ST


@plc_program(name="Timed")
class Timed:
    elapsed: TIME = INTERNAL(initial=0)
    copy: TIME = INTERNAL(initial=0)

    @routine(language=ST)
    def run(self):
        self.copy = self.elapsed
'''
    result = build(source)
    assert isinstance(result, Err)
    assert any("TIME assignment" in d.message for d in result.diagnostics.errors)
    assert any("TIME tag as a value" in d.message for d in result.diagnostics.errors)


def test_integer_arithmetic_becomes_math_rungs() -> None:
    result = build(MATH)
    assert isinstance(result, Ok), result.diagnostics.items
    text = result.value.artifact.text
    assert "SOR ADD N7:0 N7:1 N7:2 EOR" in text
    assert "SOR SUB N7:0 N7:1 N7:3 EOR" in text
    assert "SOR MUL N7:0 N7:1 N7:4 EOR" in text
    assert "SOR DIV N7:0 N7:1 N7:5 EOR" in text
    assert "SOR ADD C5:0.ACC 5 N7:2 EOR" in text
    assert "Data files (minimum element counts):\nN7 6\nC5 1" in text


def test_declared_initial_values_are_seeded_on_the_first_scan() -> None:
    result = build(MATH)
    assert isinstance(result, Ok), result.diagnostics.items
    text = result.value.artifact.text
    manual = text.split("ASCII Edit Mode (paste one line per rung):\n", 1)[1]
    manual = manual.split("\n\nAutomation helper", 1)[0]
    lines = manual.splitlines()
    assert lines[:6] == [
        "XIC S:1/15 MOV 10 N7:0",
        "XIC S:1/15 MOV 3 N7:1",
        "XIC S:1/15 MOV 0 N7:2",
        "XIC S:1/15 MOV 0 N7:3",
        "XIC S:1/15 MOV 0 N7:4",
        "XIC S:1/15 MOV 0 N7:5",
    ]
    assert lines[6] == "ADD N7:0 N7:1 N7:2"


def test_a_true_initial_latches_on_the_first_scan() -> None:
    source = '''
from p2plc import BOOL, INTERNAL, plc_program, routine, ST


@plc_program(name="Seeded")
class Seeded:
    flag: BOOL = INTERNAL(initial=True)
    other: BOOL = INTERNAL(initial=False)

    @routine(language=ST)
    def run(self):
        self.other = self.flag
'''
    result = build(source)
    assert isinstance(result, Ok), result.diagnostics.items
    text = result.value.artifact.text
    assert "SOR XIC S:1/15 OTL B3:0/0 EOR" in text
    assert "SOR XIC S:1/15 OTU B3:0/1 EOR" in text


def test_a_retained_tag_is_not_reseeded() -> None:
    source = '''
from p2plc import INT, RETAIN, plc_program, routine, ST


@plc_program(name="Retained")
class Retained:
    count: INT = RETAIN(initial=5)

    @routine(language=ST)
    def run(self):
        self.count = self.count + 1
'''
    result = build(source)
    assert isinstance(result, Ok), result.diagnostics.items
    text = result.value.artifact.text
    assert "S:1/15" not in text
    assert "SOR ADD N7:0 1 N7:0 EOR" in text


def test_nested_arithmetic_uses_a_temp_word() -> None:
    source = MATH.replace(
        "self.total = self.a + self.b", "self.total = (self.a + self.b) * 2"
    )
    result = build(source)
    assert isinstance(result, Ok), result.diagnostics.items
    text = result.value.artifact.text
    assert "SOR ADD N7:0 N7:1 N7:6 EOR" in text
    assert "SOR MUL N7:6 2 N7:2 EOR" in text
    assert "Data files (minimum element counts):\nN7 7\nC5 1" in text


def test_arithmetic_inside_a_condition_uses_a_temp_word() -> None:
    source = MATH.replace(
        "self.total = self.a + self.b",
        "self.flag = self.a + 1 > 2",
    ).replace(
        "    total: INT = INTERNAL(initial=0)",
        "    total: INT = INTERNAL(initial=0)\n    flag: BOOL = INTERNAL(initial=False)",
    ).replace(
        "from p2plc import INT, CTU, COUNTER, INTERNAL, plc_program, routine, ST",
        "from p2plc import BOOL, INT, CTU, COUNTER, INTERNAL, plc_program, routine, ST",
    )
    result = build(source)
    assert isinstance(result, Ok), result.diagnostics.items
    text = result.value.artifact.text
    assert "SOR ADD N7:0 1 N7:6 EOR" in text
    assert "SOR GRT N7:6 2 OTE B3:0/0 EOR" in text
    assert "Data files (minimum element counts):\nB3 1\nN7 7\nC5 1" in text


def test_modulo_becomes_divide_multiply_subtract() -> None:
    source = MATH.replace(
        "self.total = self.parts.CV + 5",
        "self.total = self.a % self.b",
    )
    result = build(source)
    assert isinstance(result, Ok), result.diagnostics.items
    text = result.value.artifact.text
    assert "SOR DIV N7:0 N7:1 N7:6 EOR" in text
    assert "SOR MUL N7:6 N7:1 N7:7 EOR" in text
    assert "SOR SUB N7:0 N7:7 N7:2 EOR" in text
    assert "Data files (minimum element counts):\nN7 8\nC5 1" in text


def test_negation_becomes_neg() -> None:
    source = MATH.replace("self.diff = self.a - self.b", "self.diff = -self.a")
    result = build(source)
    assert isinstance(result, Ok), result.diagnostics.items
    text = result.value.artifact.text
    assert "SOR NEG N7:0 N7:6 EOR" in text
    assert "SOR MOV N7:6 N7:3 EOR" in text
    assert "Data files (minimum element counts):\nN7 7\nC5 1" in text


def test_division_by_a_literal_zero_is_refused() -> None:
    source = MATH.replace("self.quotient = self.a / self.b", "self.quotient = self.a / 0")
    result = build(source)
    assert isinstance(result, Err)
    assert any("literal zero" in d.message for d in result.diagnostics.errors)


def test_a_falling_edge_becomes_xio_ons_ote() -> None:
    result = build(FALLING)
    assert isinstance(result, Ok), result.diagnostics.items
    text = result.value.artifact.text
    assert "SOR XIO I:0.0/0 ONS B3:0/1 OTE B3:0/2 EOR" in text


def test_a_count_down_block_becomes_ctd_and_a_load_move() -> None:
    result = build(COUNT_DOWN)
    assert isinstance(result, Ok), result.diagnostics.items
    text = result.value.artifact.text
    assert "SOR XIC I:0.0/0 XIO I:0.0/1 CTD C5:0 3 0 EOR" in text
    assert "SOR XIC I:0.0/1 MOV 3 C5:0.ACC EOR" in text
    assert "SOR MOV C5:0.ACC N7:0 EOR" in text
    assert "SOR XIC C5:0/DN OTE B3:0/0 EOR" in text
    assert "Data files (minimum element counts):\nB3 1\nN7 1\nC5 1" in text


def test_set_and_reset_dominant_bistables_become_otl_and_otu() -> None:
    result = build(BISTABLE)
    assert isinstance(result, Ok), result.diagnostics.items
    text = result.value.artifact.text
    assert "SOR XIC I:0.0/0 OTL B3:0/0 EOR" in text
    assert "SOR XIC I:0.0/1 XIO I:0.0/0 OTU B3:0/0 EOR" in text
    assert "SOR XIC I:0.0/1 OTU B3:0/1 EOR" in text
    assert "SOR XIC I:0.0/0 XIO I:0.0/1 OTL B3:0/1 EOR" in text
    assert "SOR XIC B3:0/0 XIC B3:0/1 OTE O:0.0/0 EOR" in text


def test_a_pulse_timer_uses_ton_and_a_run_latch() -> None:
    result = build(PULSE)
    assert isinstance(result, Ok), result.diagnostics.items
    text = result.value.artifact.text
    assert "SOR XIC I:0.0/0 ONS B3:0/1 OTL B3:0/2 EOR" in text
    assert "SOR XIC B3:0/2 TON T4:0 0.01 1 0 EOR" in text
    assert "SOR XIC T4:0/DN OTU B3:0/2 EOR" in text
    assert "SOR XIC B3:0/2 OTE B3:0/0 EOR" in text
    assert "Data files (minimum element counts):\nB3 1\nT4 1" in text


LOGIC = '''
from p2plc import BOOL, INPUT, OUTPUT, plc_program, routine, ST


@plc_program(name="Logic")
class Logic:
    a: BOOL = INPUT(di=0)
    b: BOOL = INPUT(di=1)
    out: BOOL = OUTPUT(do=0)
    other: BOOL = OUTPUT(do=1)

    @routine(language=ST)
    def run(self):
        self.out = self.a | self.b
        self.other = ~(self.a & self.b)
'''


def test_or_and_negated_and_use_branch_rungs() -> None:
    """OR and NOT(AND) are real BST/NXB/BND branches, not helper bits."""
    result = build(LOGIC)
    assert isinstance(result, Ok), result.diagnostics.items
    text = result.value.artifact.text
    assert "SOR BST XIC I:0.0/0 NXB XIC I:0.0/1 BND OTE O:0.0/0 EOR" in text
    assert "SOR BST XIO I:0.0/0 NXB XIO I:0.0/1 BND OTE O:0.0/1 EOR" in text
    assert "B3:" not in text


def test_a_count_up_down_becomes_a_software_counter() -> None:
    result = build(COUNT_UP_DOWN)
    assert isinstance(result, Ok), result.diagnostics.items
    text = result.value.artifact.text
    assert "SOR XIC I:0.0/0 ONS B3:0/0 OTE B3:0/4 EOR" in text
    assert "SOR XIC I:0.0/1 ONS B3:0/1 OTE B3:0/4 EOR" in text
    assert (
        "SOR XIC B3:0/0 XIO B3:0/1 XIO I:0.0/2 XIO I:0.0/3 "
        "LES N7:1 32767 ADD N7:1 1 N7:1 EOR"
    ) in text
    assert (
        "SOR XIC B3:0/1 XIO B3:0/0 XIO I:0.0/2 XIO I:0.0/3 "
        "GRT N7:1 -32768 SUB N7:1 1 N7:1 EOR"
    ) in text
    assert "SOR XIC I:0.0/3 XIO I:0.0/2 MOV 5 N7:1 EOR" in text
    assert "SOR XIC I:0.0/2 MOV 0 N7:1 EOR" in text
    assert "SOR GEQ N7:1 5 OTE B3:0/2 EOR" in text
    assert "SOR LEQ N7:1 0 OTE B3:0/3 EOR" in text
    assert "SOR MOV N7:1 N7:0 EOR" in text
    assert "Data files (minimum element counts):\nB3 1\nN7 2" in text
    assert '"N7:1","0","counter"' in text


def test_a_ctud_without_reset_or_load_emits_only_the_count_rungs() -> None:
    source = COUNT_UP_DOWN.replace(
        "self.counter(CU=self.up, CD=self.down, R=self.reset, LD=self.load)",
        "self.counter(CU=self.up, CD=self.down)",
    )
    result = build(source)
    assert isinstance(result, Ok), result.diagnostics.items
    text = result.value.artifact.text
    assert "SOR XIC B3:0/0 XIO B3:0/1 LES N7:1 32767 ADD N7:1 1 N7:1 EOR" in text
    assert "SOR XIC B3:0/1 XIO B3:0/0 GRT N7:1 -32768 SUB N7:1 1 N7:1 EOR" in text
    assert "MOV 5 N7:1" not in text
    assert "MOV 0 N7:1" not in text


def test_an_analog_input_is_refused_before_its_address_is_needed() -> None:
    source = '''
from p2plc import INT, INPUT, INTERNAL, plc_program, routine, ST


@plc_program(name="Divider")
class Divider:
    divisor: INT = INPUT(ai=0)
    ratio: INT = INTERNAL(initial=100)

    @routine(language=ST)
    def run(self):
        self.ratio = self.ratio / self.divisor
'''
    result = build(source)
    assert isinstance(result, Err)
    assert any("analog I/O point" in d.message for d in result.diagnostics.errors)


def test_an_explicit_timer_preset_is_refused_where_it_cannot_be_honoured() -> None:
    source = TIMERS.replace(
        "self.on_delay(IN=self.start)",
        "self.on_delay(IN=self.start, PT=TIME(ms=5))",
    )
    result = build(source)
    assert isinstance(result, Err)
    assert any("explicit PT" in d.message for d in result.diagnostics.errors)


def test_an_explicit_counter_preset_is_refused_where_it_cannot_be_honoured() -> None:
    source = COUNT_UP_DOWN.replace(
        "self.counter(CU=self.up, CD=self.down, R=self.reset, LD=self.load)",
        "self.counter(CU=self.up, CD=self.down, R=self.reset, LD=self.load, PV=9)",
    )
    ctud = build(source)
    assert isinstance(ctud, Ok), ctud.diagnostics.items
    ctud_text = ctud.value.artifact.text
    assert "SOR XIC I:0.0/3 XIO I:0.0/2 MOV 9 N7:1 EOR" in ctud_text
    assert "SOR GEQ N7:1 9 OTE B3:0/2 EOR" in ctud_text

    ctu = CONVEYOR.replace("self.parts(CU=self.sealed)", "self.parts(CU=self.sealed, PV=9)")
    result = build(ctu)
    assert isinstance(result, Err)
    assert any("explicit PV" in d.message for d in result.diagnostics.errors)


def test_a_ctud_without_both_edge_inputs_is_refused() -> None:
    source = COUNT_UP_DOWN.replace(
        "self.counter(CU=self.up, CD=self.down, R=self.reset, LD=self.load)",
        "self.counter(CU=self.up, R=self.reset, LD=self.load)",
    )
    result = build(source)
    assert isinstance(result, Err)
    assert any("CTUD with no CU or CD" in d.message for d in result.diagnostics.errors)


RTO_PROGRAM = '''
from p2plc import (
    BOOL, INT, TIME, RTO, TIMER, INPUT, INTERNAL, TO_INT,
    plc_program, routine, ST,
)


@plc_program(name="RunTime")
class RunTime:
    run_it: BOOL = INPUT(di=0)
    reset_it: BOOL = INPUT(di=1)
    done: BOOL = INTERNAL(initial=False)
    ms: INT = INTERNAL(initial=0)
    runtime: RTO = TIMER(preset=TIME(s=5))

    @routine(language=ST)
    def run(self):
        self.runtime(IN=self.run_it, R=self.reset_it)
        self.done = self.runtime.Q
        self.ms = TO_INT(self.runtime.ET)
'''


def test_a_retentive_timer_emits_rto_and_res() -> None:
    result = build(RTO_PROGRAM)
    assert isinstance(result, Ok), result.diagnostics.items
    text = result.value.artifact.text
    assert "SOR XIC I:0.0/0 RTO T4:0 0.01 500 0 EOR" in text
    assert "SOR XIC I:0.0/1 RES T4:0 EOR" in text
    assert "SOR XIC T4:0/DN OTE B3:0/0 EOR" in text
    assert "SOR MUL T4:0.ACC 10 N7:1 EOR" in text
    assert "SOR MOV N7:1 N7:0 EOR" in text
    assert "Data files (minimum element counts):\nB3 1\nN7 2\nT4 1" in text


PID = '''
from p2plc import INT, PID, INSTANCE, INTERNAL, plc_program, routine, ST


@plc_program(name="Level")
class Level:
    level: INT = INTERNAL(initial=0)
    output: INT = INTERNAL(initial=0)
    loop: PID = INSTANCE()

    @routine(language=ST)
    def run(self):
        self.loop(
            PV=self.level,
            SP=8000,
            KC=200,
            TI=300,
            TD=0,
            UPDATE=100,
            REVERSE=True,
        )
        self.output = self.loop.OUT
'''


def test_a_pid_becomes_a_control_block_and_a_pid_rung() -> None:
    result = build_for(PID, "ml1400")
    assert isinstance(result, Ok), result.diagnostics.items
    text = result.value.artifact.text
    assert "SOR PID PD9:0 N7:0 N7:2 EOR" in text
    assert "SOR MOV N7:2 N7:1 EOR" in text
    assert "Data files (minimum element counts):\nN7 3\nPD9 23" in text
    assert '"PD9:0","0","loop"' in text
    assert (
        "Level.loop (PD9:0): SP=8000, KC=2.00, TI=3.00, TD=0.00, "
        "UPDATE=1.00 s, REVERSE=True"
    ) in text
    assert "PID setup (enter in the instruction's Setup Screen):" in text


def test_a_pid_with_a_dynamic_gain_is_refused() -> None:
    source = PID.replace("KC=200", "KC=self.level")
    result = build_for(source, "ml1400")
    assert isinstance(result, Err)
    assert any("non-literal KC" in d.message for d in result.diagnostics.errors)


def test_pid_is_refused_on_the_1100() -> None:
    result = build(PID)
    assert isinstance(result, Err)
    assert any(
        "PID" in d.message and "ml1100" in d.message
        for d in result.diagnostics.errors
    )
    assert any("1400" in (d.help or "") for d in result.diagnostics.errors)


FUNCTIONS = '''
from p2plc import (
    BOOL, INT, ABS, MIN, MAX, LIMIT, SEL,
    INPUT, INTERNAL, plc_program, routine, ST,
)


@plc_program(name="Functions")
class Functions:
    pick: BOOL = INPUT(di=0)
    a: INT = INTERNAL(initial=7)
    b: INT = INTERNAL(initial=2)
    magnitude: INT = INTERNAL(initial=0)
    smallest: INT = INTERNAL(initial=0)
    largest: INT = INTERNAL(initial=0)
    bounded: INT = INTERNAL(initial=0)
    chosen: INT = INTERNAL(initial=0)
    total: INT = INTERNAL(initial=0)

    @routine(language=ST)
    def run(self):
        self.magnitude = ABS(self.a)
        self.smallest = MIN(self.a, self.b)
        self.largest = MAX(self.a, self.b)
        self.bounded = LIMIT(self.a, self.b, self.a)
        self.chosen = SEL(self.pick, self.b, self.a)
        self.total = MIN(self.a, self.b) + MAX(self.a, self.b)
'''


def test_standard_functions_become_comparisons_moves_and_abs() -> None:
    result = build(FUNCTIONS)
    assert isinstance(result, Ok), result.diagnostics.items
    text = result.value.artifact.text
    assert "SOR ABS N7:0 N7:2 EOR" in text
    assert "SOR LES N7:0 N7:1 MOV N7:0 N7:3 EOR" in text
    assert "SOR GEQ N7:0 N7:1 MOV N7:1 N7:3 EOR" in text
    assert "SOR GRT N7:0 N7:1 MOV N7:0 N7:4 EOR" in text
    assert "SOR LEQ N7:0 N7:1 MOV N7:1 N7:4 EOR" in text
    assert "SOR LES N7:1 N7:0 MOV N7:1 N7:8 EOR" in text
    assert "SOR GEQ N7:1 N7:0 MOV N7:0 N7:8 EOR" in text
    assert "SOR LEQ N7:8 N7:0 MOV N7:0 N7:5 EOR" in text
    assert "SOR GRT N7:8 N7:0 MOV N7:8 N7:5 EOR" in text
    assert "SOR XIC I:0.0/0 OTE B3:0/0 EOR" in text
    assert "SOR XIC B3:0/0 MOV N7:0 N7:6 EOR" in text
    assert "SOR XIO B3:0/0 MOV N7:1 N7:6 EOR" in text
    assert "SOR ADD N7:9 N7:10 N7:7 EOR" in text
    assert "Data files (minimum element counts):\nB3 1\nN7 11" in text


def test_sel_with_a_comparison_selector_uses_the_negated_comparison() -> None:
    source = FUNCTIONS.replace(
        "self.chosen = SEL(self.pick, self.b, self.a)",
        "self.chosen = SEL(self.a > self.b, self.b, self.a)",
    )
    result = build(source)
    assert isinstance(result, Ok), result.diagnostics.items
    text = result.value.artifact.text
    assert "SOR GRT N7:0 N7:1 OTE B3:0/0 EOR" in text
    assert "SOR XIC B3:0/0 MOV N7:0 N7:6 EOR" in text
    assert "SOR XIO B3:0/0 MOV N7:1 N7:6 EOR" in text


def test_a_standard_function_on_non_int_values_is_refused() -> None:
    source = FUNCTIONS.replace(
        "    chosen: INT = INTERNAL(initial=0)",
        "    chosen: INT = INTERNAL(initial=0)\n    both: BOOL = INTERNAL(initial=False)",
    ).replace(
        "self.chosen = SEL(self.pick, self.b, self.a)",
        "self.both = MIN(self.pick, self.pick)",
    )
    result = build(source)
    assert isinstance(result, Err)
    assert any("non-INT argument to MIN" in d.message for d in result.diagnostics.errors)


def test_timer_elapsed_is_read_as_milliseconds_through_to_int() -> None:
    source = TIMERS.replace(
        "from p2plc import BOOL, TIME, TON, TOF, TIMER, INPUT, INTERNAL, "
        "plc_program, routine, ST",
        "from p2plc import BOOL, TIME, TON, TOF, TIMER, INPUT, INTERNAL, TO_INT, "
        "plc_program, routine, ST",
    ).replace(
        "self.delayed = self.on_delay.Q",
        "self.elapsed = TO_INT(self.on_delay.ET)",
    ).replace(
        "    delayed: BOOL = INTERNAL(initial=False)",
        "    delayed: BOOL = INTERNAL(initial=False)\n    elapsed: INT = INTERNAL(initial=0)",
    )
    result = build(source)
    assert isinstance(result, Ok), result.diagnostics.items
    text = result.value.artifact.text
    assert "SOR MUL T4:0.ACC 10 N7:1 EOR" in text
    assert "SOR MOV N7:1 N7:0 EOR" in text
    assert "Data files (minimum element counts):\nB3 1\nN7 2\nT4 2" in text


def test_sqrt_of_an_int_is_sqr_through_to_int() -> None:
    source = '''
from p2plc import INT, INTERNAL, SQRT, TO_INT, plc_program, routine, ST


@plc_program(name="Root")
class Root:
    value: INT = INTERNAL(initial=100)
    root: INT = INTERNAL(initial=0)

    @routine(language=ST)
    def run(self):
        self.root = TO_INT(SQRT(self.value))
'''
    result = build(source)
    assert isinstance(result, Ok), result.diagnostics.items
    text = result.value.artifact.text
    assert "SOR SQR N7:0 N7:2 EOR" in text
    assert "SOR MUL N7:2 N7:2 N7:3 EOR" in text
    assert "SOR GRT N7:3 N7:0 SUB N7:2 1 N7:4 EOR" in text
    assert "SOR LEQ N7:3 N7:0 MOV N7:2 N7:4 EOR" in text
    assert "SOR MOV N7:4 N7:1 EOR" in text
    assert "Data files (minimum element counts):\nN7 5" in text


def test_to_int_and_sqrt_reject_the_shapes_ladder_cannot_take() -> None:
    bool_source = '''
from p2plc import BOOL, INT, INTERNAL, TO_INT, plc_program, routine, ST


@plc_program(name="Cast")
class Cast:
    flag: BOOL = INTERNAL(initial=False)
    value: INT = INTERNAL(initial=0)

    @routine(language=ST)
    def run(self):
        self.value = TO_INT(self.flag)
'''
    result = build(bool_source)
    assert isinstance(result, Err)
    assert any(
        "TO_INT of a non-INT value" in d.message for d in result.diagnostics.errors
    )

    root_source = '''
from p2plc import INT, INTERNAL, SQRT, TO_INT, plc_program, routine, ST


@plc_program(name="Root")
class Root:
    value: INT = INTERNAL(initial=0)
    root: INT = INTERNAL(initial=0)

    @routine(language=ST)
    def run(self):
        self.root = TO_INT(SQRT(-9))
'''
    result = build(root_source)
    assert isinstance(result, Err)
    assert any(
        "SQRT of a literal negative" in d.message
        for d in result.diagnostics.errors
    )


@pytest.mark.parametrize(
    ("name", "source"),
    [("timers", TIMERS), ("conveyor", CONVEYOR), ("math", MATH)],
)
def test_the_verified_listing_matches_its_golden(name: str, source: str) -> None:
    """The text Starter Lite accepted is pinned byte for byte.

    The goldens were approved after the listings were pasted into a new ML1100
    project and Starter Lite's verification reported no errors. A change to the
    header, a rung, or the symbol rows has to be approved deliberately.
    """
    result = build(source)
    assert isinstance(result, Ok), result.diagnostics.items
    golden = EXPECTED / f"{name}.LAD.txt"
    with golden.open("r", encoding="utf-8", newline="") as stream:
        assert result.value.artifact.text == stream.read()
