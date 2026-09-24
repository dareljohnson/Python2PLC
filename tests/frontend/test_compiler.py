import textwrap

from p2plc.diagnostics import CompileResult, DiagnosticSet, Err, Ok
from p2plc.frontend.compiler import Compiled, compile_source
from p2plc.ir.nodes import Assign, Binary, FbInvoke, For, Lit, Member
from p2plc.ir.program import IoKind, Language, PouKind, Project, Scope, TagKind
from p2plc.ir.types import IEC_BOOL, IEC_INT

# The worked example from the design spec, verbatim.
SPEC_EXAMPLE = '''
from p2plc import (
    BOOL, INT, TIME, TON, CTU, R_TRIG, TIMER, COUNTER, INSTANCE,
    INPUT, OUTPUT, INTERNAL, RETAIN, plc_program, routine, ST, LD,
)

# module scope = controller-scoped tags (global across programs)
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
        """Seal-in: start latches, stop breaks, E-stop is authoritative."""
        self.edge(CLK=self.start_btn)
        self.sealed = (self.edge.Q | self.sealed) & self.stop_btn & E_Stop_Healthy
        self.run_motor = self.sealed

    @routine(language=ST, doc="Jam detection")
    def jam_detect(self):
        """Motor commanded but not turning within 5s => jam."""
        self.jam(IN=self.run_motor & ~self.motion_ok, PT=TIME(s=5))
        self.jam_lamp = self.jam.Q

    @routine(language=LD, doc="Part counting")
    def count(self):
        self.parts(CU=self.edge.Q & self.sealed, R=False, PV=100)
        self.part_count = self.parts.CV
'''


def compile_example(source: str = SPEC_EXAMPLE) -> CompileResult[Compiled]:
    return compile_source(textwrap.dedent(source), "conveyor.py")


def project() -> Project:
    result = compile_example()
    assert isinstance(result, Ok), result.diagnostics.items
    return result.value.project


def first_error(source: str) -> str:
    result = compile_example(source)
    assert isinstance(result, Err), result
    return result.diagnostics.errors[0].code


def test_the_spec_worked_example_compiles() -> None:
    p = project()
    assert p.name == "conveyor"
    assert [pou.name for pou in p.pous] == ["Conveyor"]


def test_controller_and_program_tags_are_indexed_by_qualified_path() -> None:
    index = project().tag_index()
    assert "E_Stop_Healthy" in index
    assert "Conveyor.sealed" in index
    assert "Conveyor.jam" in index
    assert index["E_Stop_Healthy"].scope is Scope.CONTROLLER
    assert index["Conveyor.sealed"].scope is Scope.PROGRAM


def test_retain_survives_as_a_tag_kind() -> None:
    assert project().tag_index()["Conveyor.part_count"].kind is TagKind.RETAIN


def test_io_channels_are_recorded_per_tag() -> None:
    index = project().tag_index()
    assert index["E_Stop_Healthy"].io is not None
    assert index["Conveyor.run_motor"].io is not None
    assert index["E_Stop_Healthy"].io.kind is IoKind.DI
    assert index["E_Stop_Healthy"].io.channel == 0
    assert index["Conveyor.run_motor"].io.kind is IoKind.DO
    assert index["Conveyor.run_motor"].io.channel == 0


def test_routines_keep_their_authoring_language_and_order() -> None:
    (pou,) = project().pous
    assert pou.kind is PouKind.PROGRAM
    assert [(r.name, r.language) for r in pou.routines] == [
        ("latch", Language.ST),
        ("jam_detect", Language.ST),
        ("count", Language.LD),
    ]


def test_the_latch_routine_calls_the_edge_instance_then_assigns() -> None:
    (pou,) = project().pous
    edge_call, seal, drive = pou.routines[0].body
    assert isinstance(edge_call, FbInvoke)
    assert edge_call.fb_name == "R_TRIG"
    assert isinstance(seal, Assign)
    assert isinstance(seal.value, Binary)
    assert seal.target.path == "Conveyor.sealed"
    assert isinstance(drive, Assign)
    assert drive.target.path == "Conveyor.run_motor"


def test_the_jam_routine_reads_a_timer_output() -> None:
    (pou,) = project().pous
    call, lamp = pou.routines[1].body
    assert isinstance(call, FbInvoke)
    assert [name for name, _ in call.args] == ["IN", "PT"]
    assert isinstance(lamp, Assign)
    assert isinstance(lamp.value, Member)
    assert lamp.value.name == "Q"
    assert lamp.value.type is IEC_BOOL


def test_the_count_routine_reads_the_counter_value() -> None:
    (pou,) = project().pous
    call, store = pou.routines[2].body
    assert isinstance(call, FbInvoke)
    assert [name for name, _ in call.args] == ["CU", "R", "PV"]
    assert isinstance(store, Assign)
    assert isinstance(store.value, Member)
    assert store.value.name == "CV"
    assert store.value.type is IEC_INT


def test_the_project_passes_its_own_invariant_check() -> None:
    """compile_source runs validate_project itself, so reaching here means it passed."""
    assert len(project().all_tags()) == 11


def test_a_syntax_error_short_circuits_before_any_other_pass() -> None:
    assert first_error("def broken(:\n") == "E-SYN-001"


def test_a_rejected_construct_stops_the_pipeline() -> None:
    assert first_error(
        """
        from p2plc import BOOL, INTERNAL
        x: BOOL = INTERNAL()
        y = x and x
        """
    ) == "E-SYN-010"


def test_a_type_error_is_reported_with_the_other_passes_clean() -> None:
    assert first_error(
        """
        from p2plc import BOOL, INT, INPUT, INTERNAL, plc_program, routine, ST

        @plc_program(name="P")
        class P:
            n: INT = INTERNAL(initial=0)

            @routine(language=ST)
            def run(self):
                if self.n:
                    self.n = 1
        """
    ) == "E-TYP-081"


def test_a_routine_with_no_statements_is_a_user_error_not_a_crash() -> None:
    """A placeholder body must produce a diagnostic, never an IR invariant raise."""
    assert first_error(
        """
        from p2plc import BOOL, INTERNAL, plc_program, routine, ST

        @plc_program(name="P")
        class P:
            a: BOOL = INTERNAL(initial=False)

            @routine(language=ST)
            def run(self):
                ...
        """
    ) == "E-SYN-049"


def test_two_routines_with_the_same_name_are_rejected() -> None:
    """Two methods the decorator names alike are one name, not two routines."""
    assert first_error(
        """
        from p2plc import BOOL, INTERNAL, plc_program, routine, ST

        @plc_program(name="P")
        class P:
            a: BOOL = INTERNAL(initial=False)

            @routine(language=ST)
            def run(self):
                self.a = True

            @routine(language=ST)
            def run(self):
                self.a = False
        """
    ) == "E-TYP-097"


def test_the_project_name_defaults_to_the_file_stem() -> None:
    result = compile_source("x = 1\n", "C:/work/MyProgram.py")
    assert isinstance(result, Err)  # module-level assignment is rejected
    result = compile_source(
        textwrap.dedent(
            """
            from p2plc import BOOL, INTERNAL, plc_program, routine, ST

            @plc_program(name="P")
            class P:
                a: BOOL = INTERNAL(initial=False)

                @routine(language=ST)
                def run(self):
                    self.a = True
            """
        ),
        "C:/work/MyProgram.py",
    )
    assert isinstance(result, Ok)
    assert result.value.project.name == "MyProgram"


def test_diagnostics_survive_as_a_set_and_not_a_traceback() -> None:
    """No input may produce a traceback: everything comes back as a value."""
    # An empty file is an empty program, not an error: nothing in, nothing out.
    assert isinstance(compile_source("", "x.py"), Ok)
    for bad in ("class", "\x00", "self.x = 1\n", "def f(:\n"):
        result = compile_source(bad, "x.py")
        assert isinstance(result, Err)
        assert result.diagnostics.has_errors()


FOR_LOOP = '''
from p2plc import INT, INTERNAL, ST, plc_program, routine

@plc_program(name="P")
class P:
    i: INT = INTERNAL(initial=0)
    total: INT = INTERNAL(initial=0)

    @routine(language=ST)
    def run(self):
        for self.i in range(0, 10, 2):
            self.total = self.total + 1
'''


def test_a_successful_compile_carries_its_warnings() -> None:
    """A warning-only pass is a success that says something, not a silent one.

    No pass emits a warning yet, so this drives the contract with the one
    diagnostic `validate_subset` can produce today: a program that compiles
    cleanly must arrive with an empty set rather than with nothing to hang one
    on, and the shape must be `Compiled(project, diagnostics)`.
    """
    result = compile_source(SPEC_EXAMPLE, project_name="conveyor")
    assert isinstance(result, Ok)
    assert result.value.project.name == "conveyor"
    assert result.value.diagnostics == DiagnosticSet()


def test_compiled_project_is_what_the_simulator_compiles_from() -> None:
    """`.project` is the IR; nothing downstream reaches into the box."""
    result = compile_source(SPEC_EXAMPLE)
    assert isinstance(result, Ok)
    project = result.value.project
    assert [pou.name for pou in project.pous] == ["Conveyor"]


def test_a_for_loop_survives_the_whole_pipeline() -> None:
    """The builder accepts range() as a loop bound, so the validator must too."""
    result = compile_example(FOR_LOOP)
    assert isinstance(result, Ok), result.diagnostics.items
    (pou,) = result.value.project.pous
    (routine,) = pou.routines
    (stmt,) = routine.body
    assert isinstance(stmt, For)
    assert isinstance(stmt.step, Lit)
    assert stmt.step.value == 2
