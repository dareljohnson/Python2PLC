"""The pipeline's seams: the same program in, the same artifacts out."""

from __future__ import annotations

from functools import cache

from hypothesis import given
from hypothesis.strategies import booleans, integers, text
from strategies import PROPERTIES

from p2plc.diagnostics import Err, Ok
from p2plc.frontend.compiler import compile_source
from p2plc.generators import emit_project
from p2plc.ir.program import Language, Project
from p2plc.sim import DEFAULT_SCAN_NS, ScanRuntime, TraceRecorder

PROGRAM = '''
"""A program small enough to compile once and run many times."""

from p2plc import BOOL, INT, TON, TIMER, TIME, INPUT, INTERNAL, plc_program, routine, ST


@plc_program(name="Blink", doc="A counter and a timer")
class Blink:
    run: BOOL = INPUT(di=0, doc="Counts while this is on")
    ticks: INT = INTERNAL(initial=0)
    done: BOOL = INTERNAL(initial=False)

    delay: TON = TIMER(preset=TIME(s=1))

    @routine(language=ST, doc="Count the scans and time the run")
    def step(self):
        if self.run:
            self.ticks = self.ticks + 1
        else:
            self.ticks = 0
        self.delay(IN=self.run)
        self.done = self.delay.Q
'''


def compile_fresh(source: str) -> Project:
    result = compile_source(source, path="<property>")
    if isinstance(result, Err):
        raise AssertionError(result.diagnostics.items)
    return result.value.project


@cache
def program() -> Project:
    """Compiled once.

    Unlike a trace, a compiled project is frozen and nothing here mutates it, so
    caching is safe — and the last test in this module exists because that
    reasoning is the kind that is wrong in an interesting way.
    """
    return compile_fresh(PROGRAM)


def texts(project: Project) -> tuple[tuple[str, str], ...]:
    """Every artifact's name and text, in emission order."""
    result = emit_project(project, Language.ST)
    if isinstance(result, Err):
        raise AssertionError(result.diagnostics.items)
    return tuple((artifact.name, artifact.text) for artifact in result.value)


def test_emitting_is_repeatable_and_leaves_the_project_alone() -> None:
    """Five emissions of one project, then one of a fresh compile of the same
    source, all byte-identical.

    Every other test in the project emits once, so a generator that mutated a
    node in place, or a registry handing back a stateful generator, would drift
    here and nowhere else.
    """
    project = program()
    first = texts(project)
    for _ in range(4):
        assert texts(project) == first
    assert texts(compile_fresh(PROGRAM)) == first


@PROPERTIES
@given(integers(min_value=0, max_value=60), booleans())
def test_a_run_records_one_frame_per_scan(scans: int, run: bool) -> None:
    """Scan numbering is contiguous from zero, however long the run is."""
    runtime = ScanRuntime(program(), scan_ns=DEFAULT_SCAN_NS)
    runtime.store.drive("Blink.run", run)
    recorder = TraceRecorder(runtime, ("Blink.ticks",))
    recorder.run(scans)
    trace = recorder.trace
    assert len(trace) == scans
    assert [frame.scan for frame in trace.frames] == list(range(scans))
    assert runtime.scan_count == scans


@PROPERTIES
@given(integers(min_value=1, max_value=60))
def test_an_enabled_counter_counts_every_scan_it_ran(scans: int) -> None:
    """The program says 'add one each scan', so that is what the column shows."""
    runtime = ScanRuntime(program())
    runtime.store.drive("Blink.run", True)
    recorder = TraceRecorder(runtime, ("Blink.ticks",))
    recorder.run(scans)
    assert recorder.trace.column("Blink.ticks") == tuple(range(1, scans + 1))


@PROPERTIES
@given(text(max_size=2000))
def test_the_frontend_never_raises_on_arbitrary_input(source: str) -> None:
    """The spec's own property: no input produces a traceback.

    Arbitrary text is nearly always a diagnostic, and that is the point — a bad
    program must come back as a value. The assertion is about the shape of the
    result, because "it did not raise" is what the test completing means.
    """
    assert isinstance(compile_source(source, path="<property>"), (Ok, Err))


@PROPERTIES
@given(
    integers(min_value=0, max_value=len(PROGRAM) - 1),
    integers(min_value=1, max_value=40),
)
def test_the_frontend_never_raises_on_a_damaged_program(start: int, length: int) -> None:
    """A valid program with a random slice removed.

    Arbitrary text almost always stops at the parser. A damaged program gets
    through it and reaches the validator, the symbol table and the type checker,
    which is where an unguarded lookup would live.
    """
    damaged = PROGRAM[:start] + PROGRAM[start + length :]
    assert isinstance(compile_source(damaged, path="<property>"), (Ok, Err))
