import p2plc.dsl as dsl
from p2plc.dsl.stdlib import (
    FB_MEMBERS,
    FB_PARAM_TYPES,
    FB_PARAMS,
    STD_FUNCTION_RESULTS,
    STD_FUNCTIONS,
)
from p2plc.ir.program import IoKind, Language, TagKind
from p2plc.ir.types import IEC_BOOL, IEC_INT, IEC_REAL, IEC_TIME


def test_annotation_classes_carry_their_iec_type() -> None:
    assert dsl.BOOL.iec is IEC_BOOL
    assert dsl.INT.iec is IEC_INT
    assert dsl.TIME.iec is IEC_TIME


def test_time_constructor_accumulates_nanoseconds() -> None:
    assert dsl.TIME(s=5).ns == 5_000_000_000
    assert dsl.TIME(s=5, ms=50).ns == 5_050_000_000
    assert dsl.TIME(ms=1).ns == 1_000_000
    assert dsl.TIME(us=1).ns == 1_000


def test_time_is_both_an_annotation_and_a_constructor() -> None:
    """``x: TIME`` and ``TIMER(preset=TIME(s=1))`` must both be expressible."""
    assert isinstance(dsl.TIME(s=1), dsl.TIME)
    assert dsl.TIME.iec is IEC_TIME


def test_tag_specs_record_kind_and_channel() -> None:
    spec = dsl.INPUT(di=3, doc="sensor")
    assert spec.kind is TagKind.INPUT
    assert spec.io_kind is IoKind.DI
    assert spec.channel == 3
    assert spec.doc == "sensor"


def test_output_and_internal_specs() -> None:
    assert dsl.OUTPUT(do=1).io_kind is IoKind.DO
    internal = dsl.INTERNAL(initial=False)
    assert internal.kind is TagKind.INTERNAL
    assert internal.io_kind is None
    assert internal.initial is False
    assert dsl.RETAIN(initial=0).kind is TagKind.RETAIN


def test_timer_and_counter_specs() -> None:
    assert dsl.TIMER(preset=dsl.TIME(s=2)).preset_ns == 2_000_000_000
    assert dsl.COUNTER(preset=100).preset == 100
    assert dsl.INSTANCE().is_instance is True


def test_language_constants_match_the_ir_enum() -> None:
    assert dsl.ST is Language.ST
    assert dsl.LD is Language.LD


def test_plc_program_and_routine_leave_definitions_untouched() -> None:
    """They are markers for the frontend; importing the file must not break."""

    @dsl.plc_program(name="P")
    class P:
        @dsl.routine(language=dsl.ST)
        def run(self) -> None: ...

    assert P.__name__ == "P"
    assert callable(P.run)


def test_stdlib_declares_parameter_lists() -> None:
    assert FB_PARAMS["TON"] == ("IN", "PT", "Q", "ET")
    assert FB_PARAMS["CTU"] == ("CU", "R", "PV", "Q", "CV")
    assert FB_PARAMS["R_TRIG"] == ("CLK", "Q")


def test_stdlib_declares_accepted_arities() -> None:
    assert 1 in STD_FUNCTIONS["ABS"]
    assert 2 in STD_FUNCTIONS["MIN"]
    assert 3 in STD_FUNCTIONS["LIMIT"]


def test_stdlib_types_every_instance_member() -> None:
    assert FB_MEMBERS["TON"]["Q"] is IEC_BOOL
    assert FB_MEMBERS["TON"]["ET"] is IEC_TIME
    assert FB_MEMBERS["CTU"]["CV"] is IEC_INT
    assert "Z" not in FB_MEMBERS["TON"]


def test_inputs_and_outputs_partition_each_instance() -> None:
    """FB_PARAMS, FB_PARAM_TYPES and FB_MEMBERS must not drift apart."""
    for fb, params in FB_PARAMS.items():
        inputs = set(FB_PARAM_TYPES[fb])
        outputs = set(FB_MEMBERS[fb])
        assert inputs | outputs == set(params), fb
        assert inputs.isdisjoint(outputs), fb


def test_only_conversions_pin_their_result_type() -> None:
    assert STD_FUNCTION_RESULTS["TO_REAL"] is IEC_REAL
    assert "ABS" not in STD_FUNCTION_RESULTS
    assert "MIN" not in STD_FUNCTION_RESULTS
