"""The window's simulator panel, tested without a window."""

from __future__ import annotations

from p2plc.diagnostics import Err, Ok
from p2plc.gui.controller import SAMPLE_PROGRAM
from p2plc.gui.simulator import start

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


def test_a_scan_time_must_be_positive() -> None:
    try:
        start(SAMPLE_PROGRAM, scan_ms=0)
    except ValueError:
        return
    raise AssertionError("a zero scan time was accepted")
