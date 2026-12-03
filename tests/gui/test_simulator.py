"""The window's simulator panel, tested without a window."""

from __future__ import annotations

from pathlib import Path

from p2plc.diagnostics import Err, Ok
from p2plc.gui.chassis import chassis_terminals
from p2plc.gui.controller import SAMPLE_PROGRAM
from p2plc.gui.simulator import (
    PLAYBACK_BASE_SECONDS,
    Playback,
    start,
    trace_csv,
    trace_text,
    waveform_lanes,
    write_trace,
)
from p2plc.gui.waveform import snapshot_from_payload, snapshot_payload
from p2plc.sim import Frame, Trace

DIVIDER = '''
from p2plc import INT, INPUT, INTERNAL, plc_program, routine, ST


@plc_program(name="Divider")
class Divider:
    a: INT = INPUT(ai=0)
    b: INT = INPUT(ai=1)
    quotient: INT = INTERNAL(initial=0)

    @routine(language=ST)
    def run(self):
        self.quotient = self.a / self.b
'''


def test_the_sample_program_seals_in_and_stops() -> None:
    result = start(SAMPLE_PROGRAM)
    assert isinstance(result, Ok), result.diagnostics.items
    simulation = result.value
    assert {tag.name for tag in simulation.inputs} == {"start_btn", "stop_btn"}

    simulation.drive("Conveyor.stop_btn", True)
    simulation.drive("Conveyor.start_btn", True)
    assert simulation.step() is None
    assert simulation.snapshot()["Conveyor.run_motor"] is True

    simulation.drive("Conveyor.start_btn", False)
    assert simulation.step() is None
    assert simulation.snapshot()["Conveyor.run_motor"] is True

    simulation.drive("Conveyor.stop_btn", False)
    assert simulation.step() is None
    assert simulation.snapshot()["Conveyor.run_motor"] is False


def test_the_sample_outputs_are_listed_read_only() -> None:
    result = start(SAMPLE_PROGRAM)
    assert isinstance(result, Ok), result.diagnostics.items
    simulation = result.value
    assert {tag.name for tag in simulation.outputs} == {"run_motor"}
    assert simulation.outputs[0].is_bool
    assert "run_motor" not in {tag.name for tag in simulation.inputs}


def test_the_counter_value_is_in_the_watch_table() -> None:
    result = start(SAMPLE_PROGRAM)
    assert isinstance(result, Ok), result.diagnostics.items
    simulation = result.value
    simulation.drive("Conveyor.stop_btn", True)
    simulation.drive("Conveyor.start_btn", True)
    simulation.step()
    assert simulation.snapshot()["Conveyor.part_count"] == 1


ARRAY_PROGRAM = '''
from p2plc import ARRAY, INT, INTERNAL, plc_program, routine, ST


@plc_program(name="Arrays")
class Arrays:
    values: ARRAY[INT, 4] = INTERNAL(initial=(1, 2, 3, 4))
    total: INT = INTERNAL(initial=0)

    @routine(language=ST)
    def run(self):
        self.total = self.values[0] + self.values[3]
        self.values[1] = 9
'''


def test_array_elements_are_watched_individually() -> None:
    result = start(ARRAY_PROGRAM)
    assert isinstance(result, Ok), result.diagnostics.items
    watched = {tag.path: tag for tag in result.value.watches}
    assert watched["Arrays.values[0]"].name == "values[0]"
    assert watched["Arrays.values[3]"].type_name == "INT"
    assert "Arrays.values" not in watched


def test_instance_members_are_watchable() -> None:
    result = start(SAMPLE_PROGRAM)
    assert isinstance(result, Ok), result.diagnostics.items
    simulation = result.value
    simulation.drive("Conveyor.stop_btn", True)
    simulation.drive("Conveyor.start_btn", True)
    simulation.step()
    assert simulation.snapshot()["Conveyor.parts.CV"] == 1
    watched = {tag.path: tag for tag in simulation.watches}
    assert watched["Conveyor.parts.CV"].name == "parts.CV"
    assert watched["Conveyor.parts.CV"].type_name == "INT"
    assert watched["Conveyor.edge.Q"].type_name == "BOOL"


def test_a_runtime_fault_is_returned_and_stops_the_scan() -> None:
    result = start(DIVIDER)
    assert isinstance(result, Ok), result.diagnostics.items
    simulation = result.value
    simulation.drive("Divider.a", 10)
    simulation.drive("Divider.b", 0)
    fault = simulation.step()
    assert fault is not None
    assert fault.code == "E-RUN-001"
    assert simulation.faulted is fault


def test_a_refused_program_does_not_start() -> None:
    result = start("this is not a program")
    assert isinstance(result, Err)


def test_a_trace_records_the_machine_interface() -> None:
    result = start(SAMPLE_PROGRAM, trace=True)
    assert isinstance(result, Ok), result.diagnostics.items
    simulation = result.value
    assert simulation.recording
    simulation.drive("Conveyor.stop_btn", True)
    simulation.drive("Conveyor.start_btn", True)
    assert simulation.step() is None
    trace = simulation.trace
    assert len(trace) == 1
    assert trace.columns == (
        "Conveyor.start_btn",
        "Conveyor.stop_btn",
        "Conveyor.run_motor",
    )
    assert trace.last.values["Conveyor.run_motor"] is True
    lines = trace_text(trace, labels=simulation.trace_labels).splitlines()
    assert lines[0].split() == ["scan", "start_btn", "stop_btn", "run_motor"]
    assert lines[1].split() == ["0", "True", "True", "True"]


def test_tracing_can_be_stopped_and_cleared() -> None:
    result = start(SAMPLE_PROGRAM)
    assert isinstance(result, Ok), result.diagnostics.items
    simulation = result.value
    assert not simulation.recording
    simulation.set_trace(True)
    simulation.step()
    assert len(simulation.trace) == 1
    simulation.set_trace(False)
    simulation.step()
    assert len(simulation.trace) == 1
    simulation.clear_trace()
    assert len(simulation.trace) == 0


def test_a_trace_is_bounded() -> None:
    result = start(SAMPLE_PROGRAM, trace=True, trace_limit=2)
    assert isinstance(result, Ok), result.diagnostics.items
    simulation = result.value
    simulation.step()
    simulation.step()
    simulation.step()
    assert len(simulation.trace) == 2
    assert simulation.trace_full


def test_trace_text_is_an_aligned_table() -> None:
    trace = Trace(
        frames=(
            Frame(0, {"a": False, "b": 1}),
            Frame(1, {"a": True, "b": 2}),
        ),
        columns=("a", "b"),
    )
    lines = trace_text(trace).splitlines()
    assert lines[0].split() == ["scan", "a", "b"]
    assert lines[1].split() == ["0", "False", "1"]
    assert lines[2].split() == ["1", "True", "2"]
    assert len(trace_text(trace, limit=1).splitlines()) == 2
    newest = trace_text(trace, newest_first=True).splitlines()
    assert newest[1].split() == ["1", "True", "2"]
    assert newest[2].split() == ["0", "False", "1"]


def test_a_boolean_waveform_steps_at_its_transitions() -> None:
    trace = Trace(
        frames=(
            Frame(0, {"a": False}),
            Frame(1, {"a": True}),
            Frame(2, {"a": True}),
        ),
        columns=("a",),
    )
    (lane,) = waveform_lanes(trace)
    assert lane.is_bool
    assert lane.points == (
        (0.0, 0.0),
        (0.5, 0.0),
        (0.5, 1.0),
        (1.0, 1.0),
    )
    assert lane.last == "True"


def test_a_numeric_waveform_is_scaled_to_its_own_range() -> None:
    trace = Trace(
        frames=(
            Frame(0, {"n": 0}),
            Frame(1, {"n": 10}),
            Frame(2, {"n": 5}),
        ),
        columns=("n",),
    )
    (lane,) = waveform_lanes(trace)
    assert not lane.is_bool
    assert lane.points == ((0.0, 0.0), (0.5, 1.0), (1.0, 0.5))
    assert lane.last == "5"


def test_waveform_lanes_are_named_and_capped() -> None:
    frames = tuple(Frame(i, {"a": bool(i % 2), "b": i}) for i in range(4))
    trace = Trace(frames=frames, columns=("a", "b"))
    lanes = waveform_lanes(trace, labels=("A", "B"), max_lanes=1)
    assert len(lanes) == 1
    assert lanes[0].label == "A"
    assert waveform_lanes(Trace()) == ()


def test_waveform_lanes_keep_every_traced_column_by_default() -> None:
    columns = tuple(f"tag{index}" for index in range(25))
    frame = Frame(0, {path: index for index, path in enumerate(columns)})
    trace = Trace(frames=(frame,), columns=columns)
    lanes = waveform_lanes(trace)
    assert len(lanes) == 25
    assert lanes[-1].label == "tag24"


def test_playback_advances_a_frozen_trace_and_stops_at_the_end() -> None:
    trace = Trace(
        frames=(
            Frame(0, {"a": False}),
            Frame(1, {"a": True}),
            Frame(2, {"a": True}),
        ),
        columns=("a",),
    )
    playback = Playback(trace)
    assert playback.frame is not None and playback.frame.scan == 0
    assert playback.start()
    assert playback.playing
    assert playback.advance()
    assert playback.frame is not None and playback.frame.scan == 1
    assert playback.advance()
    assert playback.frame is not None and playback.frame.scan == 2
    assert not playback.advance()
    assert not playback.playing

    assert playback.start()
    assert playback.index == 0
    playback.speed = 2.0
    assert playback.delay_seconds == PLAYBACK_BASE_SECONDS / 2
    playback.seek(99)
    assert playback.index == 2
    playback.seek(-1)
    assert playback.index == 0


def test_a_trace_exports_as_csv_with_qualified_tags() -> None:
    trace = Trace(
        frames=(
            Frame(0, {"pou.a": True, "pou.n": 3}),
            Frame(1, {"pou.a": False, "pou.n": 4}),
        ),
        columns=("pou.a", "pou.n"),
    )
    assert trace_csv(trace) == "scan,pou.a,pou.n\n0,True,3\n1,False,4\n"


def test_io_tags_carry_their_chassis_channel() -> None:
    result = start(SAMPLE_PROGRAM)
    assert isinstance(result, Ok), result.diagnostics.items
    tags = {tag.name: tag for tag in (*result.value.inputs, *result.value.outputs)}
    assert tags["start_btn"].channel == 0
    assert tags["start_btn"].io_kind == "DI"
    assert tags["stop_btn"].channel == 1
    assert tags["run_motor"].channel == 0
    assert tags["run_motor"].io_kind == "DO"


def test_the_chassis_lays_out_one_pad_per_io_tag() -> None:
    result = start(SAMPLE_PROGRAM)
    assert isinstance(result, Ok), result.diagnostics.items
    sim = result.value
    terminals = chassis_terminals(
        sim.inputs,
        sim.outputs,
        sim.snapshot(),
        width=1000.0,
        height=500.0,
    )
    assert [terminal.label for terminal in terminals] == ["DI 0", "DI 1", "DO 0"]
    assert all(terminal.hit_left >= 0 for terminal in terminals)
    assert all(terminal.hit_top >= 0 for terminal in terminals)
    assert chassis_terminals(
        sim.inputs, sim.outputs, {}, width=100.0, height=100.0
    ) == ()


def test_a_waveform_snapshot_round_trips() -> None:
    trace = Trace(
        frames=(
            Frame(0, {"pou.a": True, "pou.n": 3}),
            Frame(1, {"pou.a": False, "pou.n": 4}),
        ),
        columns=("pou.a", "pou.n"),
    )
    payload = snapshot_payload(
        trace,
        labels=("a", "n"),
        inputs={"pou.a"},
        outputs={"pou.n"},
        speed=2.0,
        title="Line waveform",
    )
    restored, labels, inputs, outputs, speed = snapshot_from_payload(payload)
    assert restored == trace
    assert labels == ("a", "n")
    assert inputs == frozenset({"pou.a"})
    assert outputs == frozenset({"pou.n"})
    assert speed == 2.0


def test_writing_a_trace_adds_csv_and_uses_lf(tmp_path: Path) -> None:
    trace = Trace(frames=(Frame(0, {"a": 1}),), columns=("a",))
    written = write_trace(tmp_path / "run", trace)
    assert written == tmp_path / "run.csv"
    with written.open("r", encoding="utf-8", newline="") as stream:
        assert stream.read() == "scan,a\n0,1\n"
    assert [path.name for path in tmp_path.iterdir()] == ["run.csv"]


def test_a_scan_time_must_be_positive() -> None:
    try:
        start(SAMPLE_PROGRAM, scan_ms=0)
    except ValueError:
        return
    raise AssertionError("a zero scan time was accepted")
