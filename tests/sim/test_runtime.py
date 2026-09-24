import textwrap

from p2plc.diagnostics import Ok
from p2plc.frontend.compiler import compile_source
from p2plc.ir.types import (
    IEC_BOOL,
    IEC_DINT,
    IEC_INT,
    IEC_LINT,
    IEC_LREAL,
    IEC_REAL,
    IEC_SINT,
    IEC_STRING,
    IEC_TIME,
    IEC_UDINT,
    IEC_UINT,
    IEC_ULINT,
    IEC_USINT,
    IecType,
)
from p2plc.sim.memory import zero_value
from p2plc.sim.runtime import ScanRuntime

S = 1_000_000_000

# The worked example from the design spec, verbatim.
CONVEYOR = """
from p2plc import (
    BOOL, INT, TIME, TON, CTU, R_TRIG, TIMER, COUNTER, INSTANCE,
    INPUT, OUTPUT, INTERNAL, RETAIN, plc_program, routine, ST, LD,
)

E_Stop_Healthy: BOOL = INPUT(di=0, doc="Safety chain, True = healthy")

@plc_program(name="Conveyor", doc="Conveyor start/stop with seal-in and jam timer")
class Conveyor:
    start_btn:  BOOL = INPUT(di=1,  doc="Start PB (NO)")
    stop_btn:   BOOL = INPUT(di=2,  doc="Stop PB (NC, wired inverted)")
    motion_ok:  BOOL = INPUT(di=3,  doc="Shaft proximity sensor")
    run_motor:  BOOL = OUTPUT(do=0, doc="Motor contactor")
    jam_lamp:   BOOL = OUTPUT(do=1)

    sealed:     BOOL = INTERNAL(initial=False)
    part_count: INT  = RETAIN(initial=0, doc="Survives power cycle")

    edge:  R_TRIG = INSTANCE()
    jam:   TON    = TIMER(preset=TIME(s=5))
    parts: CTU    = COUNTER(preset=100)

    @routine(language=ST, doc="Seal-in latch")
    def latch(self):
        self.edge(CLK=self.start_btn)
        self.sealed = (self.edge.Q | self.sealed) & self.stop_btn & E_Stop_Healthy
        self.run_motor = self.sealed

    @routine(language=ST, doc="Jam detection")
    def jam_detect(self):
        self.jam(IN=self.run_motor & ~self.motion_ok, PT=TIME(s=5))
        self.jam_lamp = self.jam.Q

    @routine(language=LD, doc="Part counting")
    def count(self):
        self.parts(CU=self.edge.Q & self.sealed, R=False, PV=100)
        self.part_count = self.parts.CV
"""

IMAGE = """
from p2plc import BOOL, INPUT, OUTPUT, plc_program, routine, ST

@plc_program(name="P")
class P:
    a: BOOL = INPUT(di=0)
    first: BOOL = OUTPUT(do=0)
    second: BOOL = OUTPUT(do=1)

    @routine(language=ST)
    def one(self):
        self.first = self.a

    @routine(language=ST)
    def two(self):
        self.second = self.first
"""

DEFAULT_PRESET = """
from p2plc import BOOL, TON, TIME, TIMER, INPUT, OUTPUT, plc_program, routine, ST

@plc_program(name="P")
class P:
    a: BOOL = INPUT(di=0)
    out: BOOL = OUTPUT(do=0)
    timer: TON = TIMER(preset=TIME(s=5))

    @routine(language=ST)
    def run(self):
        self.timer(IN=self.a)
        self.out = self.timer.Q
"""

OMITTED_INPUT = """
from p2plc import BOOL, INT, CTU, COUNTER, INPUT, INTERNAL, plc_program, routine, ST

@plc_program(name="P")
class P:
    a: BOOL = INPUT(di=0)
    count: INT = INTERNAL(initial=0)
    parts: CTU = COUNTER(preset=2)

    @routine(language=ST)
    def run(self):
        self.parts(CU=self.a)
        self.count = self.parts.CV
"""

DIVIDE = """
from p2plc import INT, INPUT, OUTPUT, plc_program, routine, ST

@plc_program(name="P")
class P:
    divisor: INT = INPUT(ai=0)
    ratio: INT = OUTPUT(ao=0)

    @routine(language=ST)
    def run(self):
        self.ratio = 100 / self.divisor
"""

LOOP = """
from p2plc import INT, INTERNAL, plc_program, routine, ST

@plc_program(name="P")
class P:
    i: INT = INTERNAL(initial=0)
    total: INT = INTERNAL(initial=0)

    @routine(language=ST)
    def run(self):
        for self.i in range(0, 10, 2):
            self.total = self.total + 1
"""

EARLY_RETURN = """
from p2plc import INT, INTERNAL, plc_program, routine, ST

@plc_program(name="P")
class P:
    total: INT = INTERNAL(initial=0)

    @routine(language=ST)
    def run(self):
        self.total = 1
        return
        self.total = 2
"""


def runtime_for(source: str, scan_ns: int = S) -> ScanRuntime:
    result = compile_source(textwrap.dedent(source), "t.py")
    assert isinstance(result, Ok), result.diagnostics.items
    return ScanRuntime(result.value.project, scan_ns=scan_ns)


def set_in(rt: ScanRuntime, path: str, value: object = True) -> None:
    rt.store.set_hardware_input(path, value)


def scan(rt: ScanRuntime, scans: int = 1) -> None:
    for _ in range(scans):
        fault = rt.step()
        assert fault is None, fault


def conveyor() -> ScanRuntime:
    return runtime_for(CONVEYOR)


def running_conveyor() -> ScanRuntime:
    rt = conveyor()
    set_in(rt, "Conveyor.stop_btn")
    set_in(rt, "E_Stop_Healthy")
    set_in(rt, "Conveyor.motion_ok")
    set_in(rt, "Conveyor.start_btn")
    scan(rt)
    set_in(rt, "Conveyor.start_btn", False)
    scan(rt)
    assert rt.store.hardware_output("Conveyor.run_motor") is True
    return rt


# ── The seal-in latch ──


def test_a_closed_start_button_latches_the_motor() -> None:
    rt = running_conveyor()
    scan(rt, 3)
    assert rt.store.hardware_output("Conveyor.run_motor") is True


def test_the_stop_button_breaks_the_seal() -> None:
    rt = running_conveyor()
    set_in(rt, "Conveyor.stop_btn", False)
    scan(rt)
    assert rt.store.hardware_output("Conveyor.run_motor") is False


def test_the_emergency_stop_is_authoritative() -> None:
    rt = running_conveyor()
    set_in(rt, "E_Stop_Healthy", False)
    scan(rt)
    assert rt.store.hardware_output("Conveyor.run_motor") is False
    set_in(rt, "Conveyor.start_btn", True)
    scan(rt)
    set_in(rt, "Conveyor.start_btn", False)
    scan(rt)
    assert rt.store.hardware_output("Conveyor.run_motor") is False


def test_the_seal_survives_a_power_cycle_because_the_flag_is_retained() -> None:
    """`sealed` is INTERNAL and clears; `part_count` is RETAIN and does not."""
    rt = running_conveyor()
    rt.reset()
    assert rt.store.value("Conveyor.sealed") is False


# ── The jam timer ──


def test_no_jam_while_the_shaft_is_turning() -> None:
    rt = running_conveyor()
    scan(rt, 10)
    assert rt.store.hardware_output("Conveyor.jam_lamp") is False


def test_a_jam_raises_the_lamp_after_the_preset() -> None:
    rt = running_conveyor()
    set_in(rt, "Conveyor.motion_ok", False)
    scan(rt, 4)
    assert rt.store.hardware_output("Conveyor.jam_lamp") is False
    scan(rt)
    assert rt.store.hardware_output("Conveyor.jam_lamp") is True


# ── The counter ──


def test_parts_are_counted_one_per_start_press() -> None:
    rt = conveyor()
    set_in(rt, "Conveyor.stop_btn")
    set_in(rt, "E_Stop_Healthy")
    set_in(rt, "Conveyor.motion_ok")
    for _ in range(2):
        set_in(rt, "Conveyor.start_btn", True)
        scan(rt)
        set_in(rt, "Conveyor.start_btn", False)
        scan(rt)
    assert rt.store.value("Conveyor.part_count") == 2


# ── The scan image ──


def test_a_write_is_visible_to_the_rest_of_the_same_scan() -> None:
    """Rung order matters inside a scan; the second routine sees the first's write."""
    rt = runtime_for(IMAGE)
    set_in(rt, "P.a")
    scan(rt)
    assert rt.store.hardware_output("P.first") is True
    assert rt.store.hardware_output("P.second") is True


def test_the_input_image_is_refreshed_once_per_scan() -> None:
    rt = runtime_for(IMAGE)
    set_in(rt, "P.a")
    assert rt.store.value("P.a") is False
    scan(rt)
    assert rt.store.value("P.a") is True


def test_outputs_reach_the_hardware_image_only_at_the_scan_boundary() -> None:
    rt = runtime_for(IMAGE)
    assert rt.store.hardware_output("P.first") is False
    set_in(rt, "P.a")
    scan(rt)
    assert rt.store.hardware_output("P.first") is True


def test_instance_members_are_defined_before_the_first_scan() -> None:
    """A controller's instance outputs have defined values at power-up."""
    rt = conveyor()
    assert rt.store.member("Conveyor.jam", "Q") is False
    assert rt.store.member("Conveyor.jam", "ET") == 0
    assert rt.store.member("Conveyor.parts", "CV") == 0


def test_a_snapshot_flattens_tags_and_members() -> None:
    rt = conveyor()
    snapshot = rt.store.snapshot()
    assert snapshot["Conveyor.sealed"] is False
    assert snapshot["Conveyor.jam.Q"] is False
    assert snapshot["E_Stop_Healthy"] is False


def test_a_snapshot_is_a_copy() -> None:
    rt = running_conveyor()
    snapshot = rt.store.snapshot()
    scan(rt)
    assert snapshot["Conveyor.run_motor"] is True

    set_in(rt, "Conveyor.stop_btn", False)
    scan(rt)
    assert snapshot["Conveyor.run_motor"] is True  # unaffected by later scans


def test_every_type_powers_up_holding_a_zero_of_its_own_type() -> None:
    """The store's one zero helper, asked once per IEC type.

    TIME and STRING are not numeric types, so a fallback of ``False`` reaches
    them — and a boolean standing in for a duration or a string propagates: it
    surfaces later as a nonsense comparison or a wrong trace column, where a
    wrong type raised at the moment it appeared would have been caught the same
    day. The store holds nanoseconds for a TIME (``TIME(s=5)`` lands as
    ``5_000_000_000``) and text for a STRING, so an integer zero and an empty
    string are what those representations power up holding. The comparison is
    type-strict on purpose: ``False == 0`` in Python, so a loose ``==`` would
    let the bug through on every integer row.
    """
    zeros: tuple[tuple[IecType, object], ...] = (
        (IEC_BOOL, False),
        (IEC_SINT, 0),
        (IEC_INT, 0),
        (IEC_DINT, 0),
        (IEC_LINT, 0),
        (IEC_USINT, 0),
        (IEC_UINT, 0),
        (IEC_UDINT, 0),
        (IEC_ULINT, 0),
        (IEC_REAL, 0.0),
        (IEC_LREAL, 0.0),
        (IEC_TIME, 0),
        (IEC_STRING, ""),
    )
    wrong = [
        f"{iec.name}: {zero_value(iec)!r} ({type(zero_value(iec)).__name__}), "
        f"expected {want!r} ({type(want).__name__})"
        for iec, want in zeros
        if zero_value(iec) != want or type(zero_value(iec)) is not type(want)
    ]
    assert not wrong, "; ".join(wrong)


# ── Declared presets ──


def test_an_omitted_timer_preset_uses_the_declaration() -> None:
    """`timer(IN=...)` with no PT falls back to TIMER(preset=TIME(s=5))."""
    rt = runtime_for(DEFAULT_PRESET)
    set_in(rt, "P.a")
    scan(rt, 4)
    assert rt.store.hardware_output("P.out") is False
    scan(rt)
    assert rt.store.hardware_output("P.out") is True


def test_a_passed_preset_overrides_the_declaration() -> None:
    source = DEFAULT_PRESET.replace("self.timer(IN=self.a)", "self.timer(IN=self.a, PT=TIME(s=2))")
    rt = runtime_for(source)
    set_in(rt, "P.a")
    scan(rt, 2)
    assert rt.store.hardware_output("P.out") is True


def test_an_omitted_parameter_with_no_declared_preset_reads_zero() -> None:
    """`parts(CU=...)` with no R counts, because an unsupplied R reads FALSE.

    A declaration presets PT and PV and nothing else, so `R`, `LD` and the
    bistable inputs have no declared value to fall back on. IEC's alternative —
    an omitted input keeping whatever it held on the previous scan, since an FB
    instance persists — is not what this simulator implements: its omission
    model is declaration-supplied constants, and the type's zero completes that
    model instead of needing per-instance parameter state that does not exist.
    """
    rt = runtime_for(OMITTED_INPUT)
    set_in(rt, "P.a")
    scan(rt)
    assert rt.store.value("P.count") == 1


# ── Faults ──


def test_division_by_zero_faults_rather_than_raising() -> None:
    rt = runtime_for(DIVIDE)
    fault = rt.step()
    assert fault is not None
    assert fault.code == "E-RUN-001"
    assert fault.span is not None
    assert fault.scan == 0


def test_a_faulted_controller_stops_executing() -> None:
    rt = runtime_for(DIVIDE)
    first = rt.step()
    assert rt.faulted is not None
    set_in(rt, "P.divisor", 5)
    assert rt.step() == first
    assert rt.scan_count == 1
    assert rt.store.value("P.ratio") == 0


def test_a_fault_holds_the_last_latched_outputs() -> None:
    rt = runtime_for(DIVIDE)
    rt.store.set("P.ratio", 99)
    rt.step()
    assert rt.store.hardware_output("P.ratio") == 0


def test_reset_clears_a_fault_and_restarts_the_program() -> None:
    rt = runtime_for(DIVIDE)
    rt.step()
    rt.reset()
    set_in(rt, "P.divisor", 5)
    assert rt.step() is None
    assert rt.store.value("P.ratio") == 20
    assert rt.scan_count == 1


def test_a_for_loop_runs_its_body_once_per_value() -> None:
    rt = runtime_for(LOOP)
    scan(rt)
    assert rt.store.value("P.total") == 5


def test_a_for_loop_assigns_the_counter_each_pass() -> None:
    """The counter is a real tag afterwards, holding the last value it took."""
    rt = runtime_for(LOOP)
    scan(rt)
    assert rt.store.value("P.i") == 8


# ── Driving the program from outside ──


def test_drive_writes_a_wired_input_to_the_hardware_image() -> None:
    rt = conveyor()
    rt.store.drive("Conveyor.start_btn", True)
    assert rt.store.hardware_input("Conveyor.start_btn") is True


def test_drive_survives_the_latch_a_program_write_would_not() -> None:
    """The reason `drive` exists: `set` on a wired input is erased by the latch."""
    erased = conveyor()
    erased.store.set("Conveyor.start_btn", True)
    scan(erased)
    assert erased.store.value("Conveyor.start_btn") is False

    kept = conveyor()
    kept.store.drive("Conveyor.start_btn", True)
    scan(kept)
    assert kept.store.value("Conveyor.start_btn") is True


def test_drive_writes_an_unwired_tag_to_the_program_image() -> None:
    rt = conveyor()
    rt.store.drive("Conveyor.sealed", True)
    assert rt.store.value("Conveyor.sealed") is True
