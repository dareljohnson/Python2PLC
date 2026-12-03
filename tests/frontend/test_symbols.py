import ast
import textwrap

from p2plc.diagnostics import Err, Ok
from p2plc.frontend.loader import SpanFactory
from p2plc.frontend.symbols import (
    Declarations,
    SymbolTable,
    collect_declarations,
    is_iec_identifier,
    routine_header,
)
from p2plc.ir.program import CounterPreset, IoKind, Language, Scope, TagKind, TimerPreset
from p2plc.ir.types import IEC_INT, ArrayType, BoolType

EXAMPLE = """
from p2plc import (
    BOOL, INT, TIME, TON, CTU, R_TRIG, TIMER, COUNTER, INSTANCE,
    INPUT, OUTPUT, INTERNAL, RETAIN, plc_program, routine, ST, LD,
)

E_Stop_Healthy: BOOL = INPUT(di=0, doc="Safety chain, True = healthy")

@plc_program(name="Conveyor", doc="Conveyor start/stop")
class Conveyor:
    start_btn: BOOL = INPUT(di=1, doc="Start PB")
    run_motor: BOOL = OUTPUT(do=0)
    sealed: BOOL = INTERNAL(initial=False)
    part_count: INT = RETAIN(initial=0, doc="Survives power cycle")

    edge: R_TRIG = INSTANCE()
    jam: TON = TIMER(preset=TIME(s=5))
    parts: CTU = COUNTER(preset=100)

    @routine(language=ST, doc="Seal-in latch")
    def latch(self):
        self.sealed = self.start_btn
"""


def collect(source: str = EXAMPLE) -> Declarations:
    spans = SpanFactory("ex.py")
    result = collect_declarations(ast.parse(textwrap.dedent(source)), spans)
    assert isinstance(result, Ok), result
    return result.value


def failures(source: str) -> list[str]:
    spans = SpanFactory("ex.py")
    result = collect_declarations(ast.parse(textwrap.dedent(source)), spans)
    assert isinstance(result, Err), result
    return [d.code for d in result.diagnostics.items]


def test_module_declarations_are_controller_scoped() -> None:
    decls = collect()
    assert len(decls.controller_tags) == 1
    tag = decls.controller_tags[0]
    assert tag.name == "E_Stop_Healthy"
    assert tag.scope is Scope.CONTROLLER
    assert tag.kind is TagKind.INPUT
    assert tag.io is not None
    assert tag.io.kind is IoKind.DI
    assert tag.io.channel == 0
    assert tag.doc == "Safety chain, True = healthy"


def test_class_name_and_doc_come_from_the_decorator() -> None:
    (pou,) = collect().pous
    assert pou.name == "Conveyor"
    assert pou.doc == "Conveyor start/stop"


def test_class_tags_are_program_scoped() -> None:
    (pou,) = collect().pous
    by_name = {t.name: t for t in pou.tags}
    assert by_name["sealed"].scope is Scope.PROGRAM
    assert by_name["sealed"].kind is TagKind.INTERNAL
    assert by_name["sealed"].initial is False
    assert by_name["part_count"].kind is TagKind.RETAIN
    assert by_name["part_count"].initial == 0


def test_an_initial_value_must_fit_the_declared_type() -> None:
    """A literal that the type cannot hold is a type error, not a document.

    Each of these used to compile `Ok` and reach a generator as text no
    controller can accept: a BOOL declared `3`, an INT declared `'x'`, a TIME
    declared `250.5`, and an INT declared `40000`. `E-TYP-041` is the
    initial-value diagnostic; the value check lives beside the literal rule so
    the same representability test serves an assignment.
    """
    for declaration in (
        "a: INT = INTERNAL(initial='x')",
        "a: BOOL = INTERNAL(initial=3)",
        "a: TIME = INTERNAL(initial=250.5)",
        "a: INT = INTERNAL(initial=40000)",
        "a: UINT = INTERNAL(initial=-1)",
    ):
        assert failures(
            '@plc_program(name="P")\n'
            "class P:\n"
            "    keep: BOOL = INTERNAL(initial=False)\n"
            f"    {declaration}\n"
            "\n"
            "    @routine(language=ST)\n"
            "    def run(self):\n"
            "        self.keep = True\n"
        ) == ["E-TYP-041"], declaration


def test_an_initial_value_the_declared_type_can_hold_is_kept() -> None:
    decls = collect(
        """
        @plc_program(name="P")
        class P:
            signed_value: INT = INTERNAL(initial=-32768)
            big_value: DINT = INTERNAL(initial=40000)
            tiny_value: SINT = INTERNAL(initial=-128)
            positive_value: UINT = INTERNAL(initial=65535)
            real_value: REAL = INTERNAL(initial=2)
            text_value: STRING = INTERNAL(initial="hello")
            delay_value: TIME = INTERNAL(initial=-1_000_000)

            @routine(language=ST)
            def run(self):
                self.signed_value = 0
        """
    )
    by_name = {tag.name: tag for tag in decls.pous[0].tags}
    assert by_name["signed_value"].initial == -32768
    assert by_name["big_value"].initial == 40000
    assert by_name["tiny_value"].initial == -128
    assert by_name["positive_value"].initial == 65535
    assert by_name["real_value"].initial == 2
    assert by_name["text_value"].initial == "hello"
    assert by_name["delay_value"].initial == -1_000_000


def test_timer_instance_records_its_preset_in_nanoseconds() -> None:
    (pou,) = collect().pous
    jam = next(t for t in pou.tags if t.name == "jam")
    assert jam.type.name == "TON"
    assert jam.initial == TimerPreset(ns=5_000_000_000)
    assert jam.kind is TagKind.INTERNAL
    assert jam.io is None


def test_counter_instance_records_its_preset() -> None:
    (pou,) = collect().pous
    parts = next(t for t in pou.tags if t.name == "parts")
    assert parts.type.name == "CTU"
    assert parts.initial == CounterPreset(value=100)


def test_edge_instance_takes_no_preset() -> None:
    (pou,) = collect().pous
    edge = next(t for t in pou.tags if t.name == "edge")
    assert edge.type.name == "R_TRIG"
    assert edge.initial is None


def test_symbol_table_resolves_each_scope_separately() -> None:
    decls = collect()
    (pou,) = decls.pous
    table = SymbolTable(
        controller={t.name: t for t in decls.controller_tags},
        pou_name=pou.name,
        pou={t.name: t for t in pou.tags},
    )
    assert table.lookup_global("E_Stop_Healthy") is not None
    assert table.lookup_global("sealed") is None
    assert table.lookup_local("sealed") is not None
    assert table.lookup_local("E_Stop_Healthy") is None


def test_routine_header_reads_language_and_doc() -> None:
    tree = ast.parse(textwrap.dedent(EXAMPLE))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef))
    fn = next(n for n in cls.body if isinstance(n, ast.FunctionDef))
    result = routine_header(fn, SpanFactory("ex.py"))
    assert isinstance(result, Ok)
    name, language, doc, subroutine = result.value
    assert name == "latch"
    assert subroutine is False
    assert language is Language.ST
    assert doc == "Seal-in latch"


def test_a_tag_with_no_declaration_call_is_rejected() -> None:
    assert "E-TYP-033" in failures("only_a_name: BOOL = True\n")


def test_an_input_needs_exactly_one_channel() -> None:
    assert "E-TYP-034" in failures("a: BOOL = INPUT()\n")
    assert "E-TYP-034" in failures("a: BOOL = INPUT(di=0, ai=0)\n")


def test_an_unknown_annotation_is_rejected() -> None:
    assert "E-TYP-035" in failures("a: FANCY = INTERNAL()\n")


def test_a_function_block_instance_may_not_be_controller_scoped() -> None:
    assert "E-SYN-044" in failures("t: TON = TIMER(preset=TIME(s=1))\n")


def test_a_timer_preset_must_be_a_time_value() -> None:
    assert "E-TYP-043" in failures(
        """
        @plc_program(name="P")
        class P:
            t: TON = TIMER(preset=5)
        """
    )


def test_a_timer_needs_a_preset_at_all() -> None:
    assert "E-TYP-036" in failures(
        """
        @plc_program(name="P")
        class P:
            t: TON = TIMER()
        """
    )


def test_a_counter_needs_an_integer_preset() -> None:
    assert "E-TYP-036" in failures(
        """
        @plc_program(name="P")
        class P:
            c: CTU = COUNTER(preset=TIME(s=1))
        """
    )


def test_an_edge_instance_takes_no_arguments() -> None:
    assert "E-TYP-037" in failures(
        """
        @plc_program(name="P")
        class P:
            e: R_TRIG = INSTANCE(preset=1)
        """
    )


def test_duplicate_tag_names_are_rejected() -> None:
    assert "E-TYP-021" in failures(
        """
        @plc_program(name="P")
        class P:
            a: BOOL = INTERNAL()
            a: BOOL = INTERNAL()
        """
    )


def test_two_tags_claiming_one_controller_channel_are_rejected() -> None:
    """A channel belongs to the controller, not to a scope.

    So a module-level tag and a program-level one collide exactly as two
    program-level ones do, and the collector has to see both at once. Two
    program-level tags in *different* POUs collide too, even when they share a
    short name — that pair is why the clash is keyed on the qualified path.
    """
    assert "E-TYP-096" in failures(
        """
        @plc_program(name="P")
        class P:
            a: BOOL = INPUT(di=0)
            b: BOOL = INPUT(di=0)
        """
    )
    assert "E-TYP-096" in failures(
        """
        clash: BOOL = INPUT(di=0)

        @plc_program(name="P")
        class P:
            a: BOOL = INPUT(di=0)
        """
    )
    assert "E-TYP-096" in failures(
        """
        @plc_program(name="P")
        class P:
            a: BOOL = INPUT(di=0)

        @plc_program(name="Q")
        class Q:
            a: BOOL = INPUT(di=0)
        """
    )


def test_reserved_words_are_not_valid_identifiers() -> None:
    assert is_iec_identifier("Conveyor_1") is True
    assert is_iec_identifier("IF") is False
    assert is_iec_identifier("1bad") is False
    assert is_iec_identifier("has space") is False


def test_a_reserved_word_as_a_pou_name_is_rejected() -> None:
    assert "E-TYP-020" in failures(
        """
        @plc_program(name="PROGRAM")
        class P:
            @routine(language=ST)
            def run(self):
                ...
        """
    )


ARRAY_PROGRAM = """
from p2plc import ARRAY, INT, INTERNAL, plc_program, routine, ST

@plc_program(name="P")
class P:
    values: ARRAY[INT, 4] = INTERNAL(initial=(1, 2, 3, 4))

    @routine(language=ST)
    def run(self):
        self.values[0] = 1
"""


def test_an_array_tag_carries_its_element_type_length_and_initial() -> None:
    (tag,) = collect(ARRAY_PROGRAM).pous[0].tags
    assert isinstance(tag.type, ArrayType)
    assert tag.type.element is IEC_INT
    assert tag.type.length == 4
    assert tag.initial == (1, 2, 3, 4)


def test_a_bool_array_holds_bits() -> None:
    source = (
        ARRAY_PROGRAM.replace("ARRAY[INT, 4]", "ARRAY[BOOL, 4]")
        .replace("initial=(1, 2, 3, 4)", "initial=(True, False, True, False)")
        .replace("self.values[0] = 1", "self.values[0] = True")
    )
    (tag,) = collect(source).pous[0].tags
    assert isinstance(tag.type, ArrayType)
    assert isinstance(tag.type.element, BoolType)
    assert tag.initial == (True, False, True, False)


def test_a_bool_array_may_be_longer_than_a_word_file() -> None:
    source = (
        ARRAY_PROGRAM.replace("ARRAY[INT, 4]", "ARRAY[BOOL, 300]")
        .replace("initial=(1, 2, 3, 4)", "")
        .replace("self.values[0] = 1", "self.values[0] = True")
    )
    (tag,) = collect(source).pous[0].tags
    assert isinstance(tag.type, ArrayType)
    assert tag.type.length == 300


def test_an_array_element_cannot_be_a_real() -> None:
    assert "E-TYP-042" in failures(
        ARRAY_PROGRAM.replace("ARRAY[INT, 4]", "ARRAY[REAL, 4]")
    )


def test_an_array_initial_must_have_one_value_per_element() -> None:
    assert "E-TYP-041" in failures(
        ARRAY_PROGRAM.replace("(1, 2, 3, 4)", "(1, 2, 3)")
    )


def test_an_array_length_must_be_positive() -> None:
    assert "E-TYP-042" in failures(
        ARRAY_PROGRAM.replace("ARRAY[INT, 4]", "ARRAY[INT, 0]")
    )


def test_an_array_tag_cannot_be_an_input_point() -> None:
    assert "E-TYP-043" in failures(
        ARRAY_PROGRAM.replace("INTERNAL(initial=(1, 2, 3, 4))", "INPUT(di=0)")
    )


def test_routine_header_reads_the_subroutine_flag() -> None:
    tree = ast.parse(
        textwrap.dedent(
            """
            @plc_program(name="P")
            class P:
                @routine(language=ST, subroutine=True)
                def sub(self):
                    ...
            """
        )
    )
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef))
    fn = next(n for n in cls.body if isinstance(n, ast.FunctionDef))
    result = routine_header(fn, SpanFactory("ex.py"))
    assert isinstance(result, Ok)
    assert result.value[3] is True


def test_routine_language_defaults_to_st_when_the_decorator_omits_it() -> None:
    tree = ast.parse(
        textwrap.dedent(
            """
            @plc_program(name="P")
            class P:
                @routine()
                def run(self):
                    ...
            """
        )
    )
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef))
    fn = next(n for n in cls.body if isinstance(n, ast.FunctionDef))
    result = routine_header(fn, SpanFactory("ex.py"))
    assert isinstance(result, Ok)
    assert result.value[1] is Language.ST
