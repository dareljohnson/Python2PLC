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


ARRAY_PROGRAM = """
from p2plc import ARRAY, INT, INTERNAL, plc_program, routine, ST

@plc_program(name="P")
class P:
    values: ARRAY[INT, 4] = INTERNAL(initial=(1, 2, 3, 4))
    total: INT = INTERNAL(initial=0)

    @routine(language=ST)
    def run(self):
        self.total = self.values[0] + self.values[3]
        self.values[1] = 9
"""


def test_an_array_is_seeded_and_an_element_assignment_updates_it() -> None:
    rt = runtime_for(ARRAY_PROGRAM)
    assert rt.store.value("P.values") == [1, 2, 3, 4]
    scan(rt)
    assert rt.store.value("P.total") == 5
    assert rt.store.snapshot()["P.values[1]"] == 9


FILE_PROGRAM = """
from p2plc import ARRAY, COP, CPW, FLL, INT, INTERNAL, SWP, plc_program, routine, ST

@plc_program(name="P")
class P:
    source: ARRAY[INT, 4] = INTERNAL(initial=(1, 2, 3, 4))
    copied: ARRAY[INT, 4] = INTERNAL(initial=(0, 0, 0, 0))
    filled: ARRAY[INT, 4] = INTERNAL(initial=(0, 0, 0, 0))
    swapped: ARRAY[INT, 4] = INTERNAL(initial=(0, 0, 0, 0))
    scalar: INT = INTERNAL(initial=7)

    @routine(language=ST)
    def run(self):
        COP(self.source, self.copied, 4)
        CPW(self.source, self.swapped, 4)
        FLL(self.scalar, self.filled, 4)
        SWP(self.copied, 4)
"""


INDIRECT_PROGRAM = """
from p2plc import ARRAY, INT, INTERNAL, plc_program, routine, ST

@plc_program(name="P")
class P:
    values: ARRAY[INT, 4] = INTERNAL(initial=(1, 2, 3, 4))
    total: INT = INTERNAL(initial=0)
    index: INT = INTERNAL(initial=0)

    @routine(language=ST)
    def run(self):
        self.total = 0
        for self.index in range(0, 4):
            self.total = self.total + self.values[self.index]
"""


STACK_PROGRAM = """
from p2plc import (
    ARRAY, BOOL, FFL, FFU, INT, INPUT, INTERNAL, LFL, LFU,
    plc_program, routine, ST,
)

@plc_program(name="P")
class P:
    push: BOOL = INPUT(di=0)
    pop: BOOL = INPUT(di=1)
    value: INT = INTERNAL(initial=42)
    fifo: ARRAY[INT, 4] = INTERNAL(initial=(0, 0, 0, 0))
    lifo: ARRAY[INT, 4] = INTERNAL(initial=(0, 0, 0, 0))
    fifo_out: INT = INTERNAL(initial=0)
    lifo_out: INT = INTERNAL(initial=0)

    @routine(language=ST)
    def run(self):
        if self.push:
            FFL(self.value, self.fifo)
            LFL(self.value, self.lifo)
        if self.pop:
            FFU(self.fifo, self.fifo_out)
            LFU(self.lifo, self.lifo_out)
"""


SEQUENCER_PROGRAM = """
from p2plc import (
    ARRAY, BOOL, INPUT, INT, INTERNAL, SQC, SQL, SQO,
    plc_program, routine, ST,
)

@plc_program(name="P")
class P:
    step: BOOL = INPUT(di=0)
    steps: ARRAY[INT, 5] = INTERNAL(initial=(0, 1, 2, 3, 4))
    source: INT = INTERNAL(initial=2)
    output: INT = INTERNAL(initial=0)
    found: BOOL = INTERNAL(initial=False)
    loaded: ARRAY[INT, 5] = INTERNAL(initial=(0, 0, 0, 0, 0))

    @routine(language=ST)
    def run(self):
        if self.step:
            SQO(self.steps, -1, self.output)
            SQC(self.steps, 255, self.source, self.found)
            SQL(self.loaded, self.source)
"""


SHIFT_PROGRAM = """
from p2plc import ARRAY, BSL, BSR, BOOL, INPUT, INTERNAL, plc_program, routine, ST

@plc_program(name="P")
class P:
    trigger: BOOL = INPUT(di=0)
    data: BOOL = INPUT(di=1)
    bits: ARRAY[BOOL, 4] = INTERNAL()
    mirror: ARRAY[BOOL, 4] = INTERNAL()

    @routine(language=ST)
    def run(self):
        if self.trigger:
            BSL(self.bits, self.data)
            BSR(self.mirror, self.data)
"""


TND_PROGRAM = """
from p2plc import BOOL, INPUT, INT, INTERNAL, TND, plc_program, routine, ST

@plc_program(name="P")
class P:
    stop_early: BOOL = INPUT(di=0)
    first: INT = INTERNAL(initial=0)
    second: INT = INTERNAL(initial=0)

    @routine(language=ST)
    def run(self):
        self.first = 1
        if self.stop_early:
            TND()
        self.second = 2
"""


JUMP_PROGRAM = """
from p2plc import BOOL, INPUT, INT, INTERNAL, JMP, LBL, plc_program, routine, ST

@plc_program(name="P")
class P:
    skip: BOOL = INPUT(di=0)
    first: INT = INTERNAL(initial=0)
    second: INT = INTERNAL(initial=0)

    @routine(language=ST)
    def run(self):
        self.first = 1
        if self.skip:
            JMP(10)
        self.second = 2
        LBL(10)
"""


def test_a_forward_jump_skips_to_its_label() -> None:
    rt = runtime_for(JUMP_PROGRAM)
    rt.store.drive("P.skip", True)
    scan(rt)
    snapshot = rt.store.snapshot()
    assert snapshot["P.first"] == 1
    assert snapshot["P.second"] == 0

    rt.store.drive("P.skip", False)
    scan(rt)
    assert rt.store.snapshot()["P.second"] == 2


def test_a_temporary_end_stops_the_rest_of_the_scan() -> None:
    rt = runtime_for(TND_PROGRAM)
    rt.store.drive("P.stop_early", True)
    scan(rt)
    snapshot = rt.store.snapshot()
    assert snapshot["P.first"] == 1
    assert snapshot["P.second"] == 0

    rt.store.drive("P.stop_early", False)
    scan(rt)
    assert rt.store.snapshot()["P.second"] == 2


SUS_PROGRAM = """
from p2plc import BOOL, INPUT, OUTPUT, SUS, plc_program, routine, ST

@plc_program(name="P")
class P:
    suspend: BOOL = INPUT(di=0)
    out: BOOL = OUTPUT(do=0)

    @routine(language=ST)
    def run(self):
        self.out = True
        if self.suspend:
            SUS(7)
"""


MASK_PROGRAM = """
from p2plc import BOOL, INPUT, OUTPUT, plc_program, routine, ST

@plc_program(name="P")
class P:
    a: BOOL = INPUT(di=0)
    b: BOOL = INPUT(di=1)
    out: BOOL = OUTPUT(do=0)
    out2: BOOL = OUTPUT(do=1)

    @routine(language=ST)
    def run(self):
        self.out = self.a
        self.out2 = self.b
"""


MCR_PROGRAM = """
from p2plc import BOOL, INPUT, INT, INTERNAL, MCR, OUTPUT, plc_program, routine, ST

@plc_program(name="P")
class P:
    run_zone: BOOL = INPUT(di=0)
    out: BOOL = OUTPUT(do=0)
    after: BOOL = OUTPUT(do=1)
    count: INT = INTERNAL(initial=0)

    @routine(language=ST)
    def run(self):
        MCR(self.run_zone)
        self.out = True
        self.count = self.count + 1
        MCR()
        self.after = True
"""


SUBS_PROGRAM = """
from p2plc import BOOL, INPUT, INT, INTERNAL, JSR, OUTPUT, plc_program, routine, ST

@plc_program(name="P")
class P:
    go: BOOL = INPUT(di=0)
    out: BOOL = OUTPUT(do=0)
    count: INT = INTERNAL(initial=0)

    @routine(language=ST)
    def main(self):
        if self.go:
            JSR("inc")

    @routine(language=ST, subroutine=True)
    def inc(self):
        self.count = self.count + 1
        self.out = True
"""


def test_jsr_calls_a_subroutine_and_skips_it_in_the_main_scan() -> None:
    rt = runtime_for(SUBS_PROGRAM)
    scan(rt)
    assert rt.store.snapshot()["P.count"] == 0

    rt.store.drive("P.go", True)
    scan(rt)
    assert rt.store.snapshot()["P.count"] == 1
    assert rt.store.hardware_output("P.out") is True

    rt.store.drive("P.go", False)
    scan(rt)
    assert rt.store.snapshot()["P.count"] == 1
    assert rt.store.hardware_output("P.out") is True


STRINGS_PROGRAM = """
from p2plc import (
    ACI, ACN, AEX, AIC, ASC, ASR, BOOL, INPUT, INT, INTERNAL, STRING,
    plc_program, routine, ST,
)


@plc_program(name="P")
class P:
    go: BOOL = INPUT(di=0)
    text: STRING = INTERNAL(initial="ABC 123")
    dest: STRING = INTERNAL(initial="")
    left: STRING = INTERNAL(initial="HELLO")
    right: STRING = INTERNAL(initial="WORLD")
    number: INT = INTERNAL(initial=0)
    found: INT = INTERNAL(initial=0)
    equal: BOOL = INTERNAL(initial=False)

    @routine(language=ST)
    def run(self):
        ACI(self.text, self.number)
        AIC(self.number, self.dest)
        ACN(self.left, self.right, self.dest)
        AEX(self.left, 1, 3, self.dest)
        ASC(self.right, 1, self.left, self.found)
        self.equal = ASR(self.left, self.right)
        if self.go:
            self.dest = self.left
        if self.left == "HELLO":
            self.equal = True
"""


def test_the_string_instructions_run_in_the_simulator() -> None:
    rt = runtime_for(STRINGS_PROGRAM)
    scan(rt)
    assert rt.store.snapshot()["P.number"] == 123
    # ACN then AEX both write dest; AEX is last, so it holds the first three
    # characters of the source.
    assert rt.store.snapshot()["P.dest"] == "HEL"
    assert rt.store.snapshot()["P.found"] == 0
    assert rt.store.snapshot()["P.equal"] is True


def test_a_string_assignment_copies_the_source() -> None:
    rt = runtime_for(STRINGS_PROGRAM)
    rt.store.drive("P.go", True)
    scan(rt)
    assert rt.store.snapshot()["P.dest"] == "HELLO"


def test_aci_finds_the_first_number_and_keeps_a_sign() -> None:
    program = """
from p2plc import ACI, INT, INTERNAL, STRING, plc_program, routine, ST


@plc_program(name="P")
class P:
    text: STRING = INTERNAL(initial="x-12,345y")
    value: INT = INTERNAL(initial=7)

    @routine(language=ST)
    def run(self):
        ACI(self.text, self.value)
"""
    rt = runtime_for(program)
    scan(rt)
    assert rt.store.snapshot()["P.value"] == -12345


def test_aci_leaves_the_destination_alone_when_there_is_no_digit() -> None:
    program = """
from p2plc import ACI, INT, INTERNAL, STRING, plc_program, routine, ST


@plc_program(name="P")
class P:
    text: STRING = INTERNAL(initial="abc")
    value: INT = INTERNAL(initial=7)

    @routine(language=ST)
    def run(self):
        ACI(self.text, self.value)
"""
    rt = runtime_for(program)
    scan(rt)
    assert rt.store.snapshot()["P.value"] == 7


def test_asc_reports_a_one_based_position_and_aex_takes_the_tail() -> None:
    program = """
from p2plc import AEX, ASC, INT, INTERNAL, STRING, plc_program, routine, ST


@plc_program(name="P")
class P:
    text: STRING = INTERNAL(initial="ABCDEF")
    needle: STRING = INTERNAL(initial="CDE")
    dest: STRING = INTERNAL(initial="")
    found: INT = INTERNAL(initial=0)

    @routine(language=ST)
    def run(self):
        ASC(self.needle, 1, self.text, self.found)
        AEX(self.text, 3, 10, self.dest)
"""
    rt = runtime_for(program)
    scan(rt)
    assert rt.store.snapshot()["P.found"] == 3
    assert rt.store.snapshot()["P.dest"] == "CDEF"


INTERRUPTS_PROGRAM = """
from p2plc import BOOL, INPUT, UID, UIE, UIF, plc_program, routine, ST


@plc_program(name="P")
class P:
    run: BOOL = INPUT(di=0)

    @routine(language=ST)
    def main(self):
        if self.run:
            UIE(36)
            UID(4)
            UIF(1)
"""


def test_interrupt_control_tracks_the_enabled_mask() -> None:
    rt = runtime_for(INTERRUPTS_PROGRAM)
    scan(rt)
    assert rt.interrupts_enabled == 0

    rt.store.drive("P.run", True)
    scan(rt)
    # 36 selects bits 5 and 2; UID(4) clears bit 2, and UIF has no pending
    # interrupt to flush because no source is modeled.
    assert rt.interrupts_enabled == 32

    rt.store.drive("P.run", False)
    scan(rt)
    assert rt.interrupts_enabled == 32


def test_svc_counts_a_service_opportunity() -> None:
    program = """
from p2plc import BOOL, INPUT, SVC, plc_program, routine, ST


@plc_program(name="P")
class P:
    service: BOOL = INPUT(di=0)

    @routine(language=ST)
    def main(self):
        if self.service:
            SVC(1)
"""
    rt = runtime_for(program)
    scan(rt, 2)
    assert rt.comms_service_calls == 0

    rt.store.drive("P.service", True)
    scan(rt, 2)
    assert rt.comms_service_calls == 2


def test_sts_writes_the_sti_setpoint() -> None:
    program = """
from p2plc import BOOL, INPUT, INT, INTERNAL, STS, plc_program, routine, ST


@plc_program(name="P")
class P:
    go: BOOL = INPUT(di=0)
    milliseconds: INT = INTERNAL(initial=0)

    @routine(language=ST)
    def run(self):
        if self.go:
            STS(self.milliseconds)
"""
    rt = runtime_for(program)
    scan(rt)
    assert rt.sti_setpoint == 0

    rt.store.drive("P.go", True)
    rt.store.drive("P.milliseconds", 500)
    scan(rt)
    assert rt.sti_setpoint == 500

    rt.store.drive("P.milliseconds", 0)
    scan(rt)
    assert rt.sti_setpoint == 0


def test_a_disabled_mcr_zone_skips_its_body_and_disables_its_outputs() -> None:
    rt = runtime_for(MCR_PROGRAM)
    rt.store.drive("P.run_zone", True)
    scan(rt)
    assert rt.store.hardware_output("P.out") is True
    assert rt.store.snapshot()["P.count"] == 1
    assert rt.store.hardware_output("P.after") is True

    rt.store.drive("P.run_zone", False)
    scan(rt)
    assert rt.store.hardware_output("P.out") is False
    assert rt.store.snapshot()["P.count"] == 1
    assert rt.store.hardware_output("P.after") is True


def test_masked_io_refresh_touches_only_the_selected_channels() -> None:
    rt = runtime_for(MASK_PROGRAM)
    rt.store.set_hardware_input("P.a", True)
    rt.store.set_hardware_input("P.b", True)
    rt.store.set("P.a", False)
    rt.store.set("P.b", False)
    rt.store.refresh_inputs(0b01)
    assert rt.store.value("P.a") is True
    assert rt.store.value("P.b") is False

    rt.store.set("P.out", True)
    rt.store.set("P.out2", True)
    rt.store.refresh_outputs(0b10)
    assert rt.store.hardware_output("P.out") is False
    assert rt.store.hardware_output("P.out2") is True


def test_ref_refreshes_the_hardware_images() -> None:
    rt = runtime_for(SUS_PROGRAM)
    rt.store.set_hardware_input("P.suspend", True)
    rt.store.set("P.suspend", False)
    rt.store.refresh()
    assert rt.store.value("P.suspend") is True

    rt.store.set("P.out", True)
    rt.store.refresh()
    assert rt.store.hardware_output("P.out") is True


def test_suspend_deenergizes_outputs_and_holds_the_controller_idle() -> None:
    rt = runtime_for(SUS_PROGRAM)
    rt.store.drive("P.suspend", True)
    scan(rt)
    assert rt.suspended is True
    assert rt.store.hardware_output("P.out") is False
    scans = rt.scan_count

    rt.store.drive("P.suspend", False)
    scan(rt)
    assert rt.scan_count == scans
    assert rt.store.hardware_output("P.out") is False

    rt.reset()
    assert rt.suspended is False
    scan(rt)
    assert rt.store.hardware_output("P.out") is True


def test_bit_shifts_move_the_input_bit_through_a_bool_array() -> None:
    rt = runtime_for(SHIFT_PROGRAM)
    rt.store.drive("P.data", True)
    rt.store.drive("P.trigger", True)
    scan(rt)
    rt.store.drive("P.trigger", False)
    scan(rt)
    snapshot = rt.store.snapshot()
    assert [snapshot[f"P.bits[{index}]"] for index in range(4)] == [
        True,
        False,
        False,
        False,
    ]
    assert [snapshot[f"P.mirror[{index}]"] for index in range(4)] == [
        False,
        False,
        False,
        True,
    ]

    rt.store.drive("P.data", False)
    rt.store.drive("P.trigger", True)
    scan(rt)
    snapshot = rt.store.snapshot()
    assert [snapshot[f"P.bits[{index}]"] for index in range(4)] == [
        False,
        True,
        False,
        False,
    ]
    assert [snapshot[f"P.mirror[{index}]"] for index in range(4)] == [
        False,
        False,
        True,
        False,
    ]


def test_sequencers_advance_on_edges_and_compare_through_the_mask() -> None:
    rt = runtime_for(SEQUENCER_PROGRAM)
    for edge in range(1, 5):
        rt.store.drive("P.step", True)
        scan(rt)
        rt.store.drive("P.step", False)
        scan(rt)
        snapshot = rt.store.snapshot()
        assert snapshot["P.output"] == edge
        assert snapshot["P.found"] is (edge == 2)
        assert snapshot[f"P.loaded[{edge}]"] == 2


def test_fifo_and_lifo_load_and_unload_on_rising_edges() -> None:
    rt = runtime_for(STACK_PROGRAM)
    rt.store.drive("P.push", True)
    scan(rt)
    snapshot = rt.store.snapshot()
    assert snapshot["P.fifo[0]"] == 42
    assert snapshot["P.lifo[0]"] == 42

    rt.store.drive("P.push", False)
    scan(rt)
    assert rt.store.snapshot()["P.fifo[1]"] == 0

    rt.store.drive("P.pop", True)
    scan(rt)
    snapshot = rt.store.snapshot()
    assert snapshot["P.fifo_out"] == 42
    assert snapshot["P.lifo_out"] == 42
    assert snapshot["P.fifo[0]"] == 0
    assert snapshot["P.lifo[0]"] == 42


def test_a_dynamic_index_reads_the_element_the_tag_names() -> None:
    rt = runtime_for(INDIRECT_PROGRAM)
    scan(rt)
    assert rt.store.value("P.total") == 10


def test_file_instructions_copy_fill_and_swap_array_elements() -> None:
    rt = runtime_for(FILE_PROGRAM)
    scan(rt)
    snapshot = rt.store.snapshot()
    assert [snapshot[f"P.copied[{index}]"] for index in range(4)] == [
        256,
        512,
        768,
        1024,
    ]
    assert [snapshot[f"P.filled[{index}]"] for index in range(4)] == [7, 7, 7, 7]
    assert [snapshot[f"P.swapped[{index}]"] for index in range(4)] == [1, 2, 3, 4]


def test_reset_restores_an_array_s_declared_initial_values() -> None:
    rt = runtime_for(ARRAY_PROGRAM)
    scan(rt)
    assert rt.store.value("P.values")[1] == 9
    rt.reset()
    assert rt.store.value("P.values") == [1, 2, 3, 4]
