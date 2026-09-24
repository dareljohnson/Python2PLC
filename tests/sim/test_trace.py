import textwrap

from p2plc.diagnostics import Ok
from p2plc.frontend.compiler import compile_source
from p2plc.sim.runtime import ScanRuntime
from p2plc.sim.trace import Frame, TraceRecorder

STEPPER = """
from p2plc import BOOL, INT, INPUT, INTERNAL, plc_program, routine, ST

@plc_program(name="P")
class P:
    step_input: BOOL = INPUT(di=0)
    count: INT = INTERNAL(initial=0)
    steady: INT = INTERNAL(initial=7)

    @routine(language=ST)
    def run(self):
        if self.step_input:
            self.count = self.count + 1
"""

DIVIDE = """
from p2plc import INT, INPUT, INTERNAL, plc_program, routine, ST

@plc_program(name="P")
class P:
    divisor: INT = INPUT(ai=0)
    ratio: INT = INTERNAL(initial=0)

    @routine(language=ST)
    def run(self):
        self.ratio = 100 / self.divisor
"""


def recorder_for(source: str, watch: list[str] | None = None) -> TraceRecorder:
    result = compile_source(textwrap.dedent(source), "t.py")
    assert isinstance(result, Ok), result.diagnostics.items
    return TraceRecorder(ScanRuntime(result.value.project), watch=watch)


def alternating() -> TraceRecorder:
    """Six scans with the input high on the even ones."""
    recorder = recorder_for(STEPPER)
    for value in (True, False, True, False, True, False):
        recorder.runtime.store.set_hardware_input("P.step_input", value)
        recorder.step()
    return recorder


def test_one_frame_is_recorded_per_scan() -> None:
    recorder = alternating()
    assert len(recorder.trace) == 6
    assert [frame.scan for frame in recorder.trace.frames] == [0, 1, 2, 3, 4, 5]


def test_a_column_is_one_tags_history() -> None:
    assert alternating().trace.column("P.count") == (1, 1, 2, 2, 3, 3)


def test_a_column_follows_the_input_too() -> None:
    assert alternating().trace.column("P.step_input") == (
        True,
        False,
        True,
        False,
        True,
        False,
    )


def test_changed_reports_only_the_scans_where_a_tag_moved() -> None:
    """A waveform view draws transitions, not samples."""
    assert alternating().trace.changed("P.count") == (2, 4)


def test_changed_is_empty_for_a_tag_that_never_moves() -> None:
    assert alternating().trace.changed("P.steady") == ()


def test_a_frame_can_be_addressed_by_its_scan_number() -> None:
    trace = alternating().trace
    assert trace.at(2)["P.count"] == 2
    assert trace.last["P.count"] == 3


def test_an_out_of_range_scan_raises() -> None:
    try:
        alternating().trace.at(99)
    except IndexError:
        return
    raise AssertionError("expected an IndexError")


def test_a_scan_before_the_first_frame_raises() -> None:
    """`at` guards the low end too: a negative offset indexes from the end."""
    trace = alternating().trace
    for scan in (-1, -6, -99):
        try:
            trace.at(scan)
        except IndexError:
            continue
        raise AssertionError(f"expected an IndexError for scan {scan}")


def test_columns_are_the_tags_in_declaration_order() -> None:
    assert alternating().trace.columns == ("P.step_input", "P.count", "P.steady")


def test_a_watch_list_records_only_those_columns() -> None:
    recorder = recorder_for(STEPPER, watch=["P.count"])
    recorder.runtime.store.set_hardware_input("P.step_input", True)
    recorder.step()
    assert recorder.trace.columns == ("P.count",)
    assert set(recorder.trace.frames[0].values) == {"P.count"}


def test_frames_are_snapshots_and_do_not_change_later() -> None:
    recorder = alternating()
    early = recorder.trace.at(0)
    recorder.runtime.store.set_hardware_input("P.step_input", True)
    recorder.step()
    assert early["P.count"] == 1
    assert recorder.trace.last["P.count"] == 4


def test_a_frame_is_a_plain_mapping_lookup() -> None:
    frame = Frame(0, {"a": 1})
    assert frame["a"] == 1
    assert frame.fault is None


def test_a_fault_is_recorded_on_the_frame_that_caused_it() -> None:
    recorder = recorder_for(DIVIDE)
    fault = recorder.run(5)
    assert fault is not None
    assert len(recorder.trace) == 1
    assert recorder.trace.frames[0].fault is fault
    assert recorder.trace.fault is fault


def test_a_run_stops_at_a_fault_rather_than_filling_the_trace() -> None:
    """Every frame after a fault would be an identical copy of the faulted state."""
    recorder = recorder_for(DIVIDE)
    recorder.run(100)
    assert recorder.trace.column("P.ratio") == (0,)


def test_a_clean_run_has_no_fault() -> None:
    recorder = alternating()
    assert recorder.trace.fault is None
    assert recorder.run(2) is None
    assert len(recorder.trace) == 8
