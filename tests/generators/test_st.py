import textwrap
from collections.abc import Sequence
from dataclasses import replace

import pytest

from p2plc.diagnostics import Err, Ok
from p2plc.frontend.compiler import compile_source
from p2plc.generators import available_languages, generator_for
from p2plc.generators.dialect import IEC, IecDialect, format_time
from p2plc.generators.st import StGenerator
from p2plc.ir.program import Language, Project

IMPORTS = (
    "from p2plc import ARRAY, BOOL, INT, REAL, STRING, TIME, TON, CTU, R_TRIG, "
    "TIMER, COUNTER, INSTANCE, INPUT, OUTPUT, INTERNAL, RETAIN, "
    "plc_program, routine, ST, LD\n"
)

DEFAULTS = (
    "    ready: BOOL = INPUT(di=0)\n"
    "    running: BOOL = OUTPUT(do=0)\n"
    "    count: INT = INTERNAL()\n"
    "    limit: INT = INTERNAL()\n"
    "    ratio: REAL = INTERNAL()\n"
)

EXTERNAL = 'E_Stop_Healthy: BOOL = INPUT(di=4, doc="Safety chain")\n\n'

BODY = "(* run [ST] *)\n"
TAIL = "\nEND_PROGRAM\n"


def one_pou(source: str, tags: str = DEFAULTS) -> str:
    """A one-routine program with `source` as the routine's body.

    Tags written at column 0 are module-level (controller-scoped); indented ones
    are program-scoped and land inside `P`.
    """
    controller: list[str] = []
    local: list[str] = []
    for line in tags.splitlines(keepends=True):
        if line[:1].isspace() or not line.strip():
            local.append(line)
        else:
            controller.append(line)
    return (
        IMPORTS
        + "\n"
        + "".join(controller)
        + '\n@plc_program(name="P")\n'
        + "class P:\n"
        + "".join(local)
        + "\n"
        + "    @routine(language=ST)\n"
        + "    def run(self):\n"
        + textwrap.indent(textwrap.dedent(source).strip() + "\n", " " * 8)
    )


def compile_program(source: str) -> Project:
    result = compile_source(source, "t.py")
    assert isinstance(result, Ok), result.diagnostics.items
    return result.value.project


def emitted(source: str, tags: str = DEFAULTS) -> str:
    """The ST emitted for a one-routine program built from `source`."""
    project = compile_program(one_pou(source, tags))
    artifact = StGenerator().emit(project, project.pous[0])
    assert isinstance(artifact, Ok), artifact.diagnostics.items
    return artifact.value.text


def emitted_project(source: str) -> tuple[tuple[str, str], ...]:
    """Every artifact's name and text, for a whole program."""
    project = compile_program(textwrap.dedent(source))
    out: list[tuple[str, str]] = []
    for pou in project.pous:
        artifact = StGenerator().emit(project, pou)
        assert isinstance(artifact, Ok), artifact.diagnostics.items
        out.append((artifact.value.name, artifact.value.text))
    return tuple(out)


# ── The shape of a program ──


def test_the_program_block_wraps_the_declarations_and_the_body() -> None:
    assert emitted("self.running = self.ready") == (
        "PROGRAM P\n"
        "\n"
        "VAR\n"
        "    ready : BOOL; (* DI channel 0 *)\n"
        "    running : BOOL; (* DO channel 0 *)\n"
        "    count : INT;\n"
        "    limit : INT;\n"
        "    ratio : REAL;\n"
        "END_VAR\n"
        "\n"
        + BODY
        + "running := ready;\n"
        + TAIL
    )


def test_an_array_tag_declares_its_initial_values_and_indexing() -> None:
    tags = (
        "    values: ARRAY[INT, 4] = INTERNAL(initial=(1, 2, 3, 4))\n"
        "    total: INT = INTERNAL(initial=0)\n"
    )
    text = emitted(
        "self.total = self.values[0] + self.values[3]\nself.values[1] = 9",
        tags,
    )
    assert "values : ARRAY[0..3] OF INT := [1, 2, 3, 4];" in text
    assert "total := (values[0] + values[3]);" in text
    assert "values[1] := 9;" in text


def test_a_file_instruction_has_no_structured_text_spelling() -> None:
    tags = (
        "    values: ARRAY[INT, 4] = INTERNAL(initial=(1, 2, 3, 4))\n"
        "    other: ARRAY[INT, 4] = INTERNAL(initial=(0, 0, 0, 0))\n"
    )
    project = compile_program(one_pou("COP(self.values, self.other, 4)", tags))
    artifact = StGenerator().emit(project, project.pous[0])
    assert isinstance(artifact, Err)
    assert any(
        "no IEC Structured Text spelling" in diagnostic.message
        for diagnostic in artifact.diagnostics.errors
    )


def test_each_pou_becomes_its_own_artifact_named_after_it() -> None:
    artifacts = emitted_project(
        IMPORTS
        + '\n@plc_program(name="First")\nclass First:\n'
        + "    a: BOOL = OUTPUT(do=0)\n"
        + "\n    @routine(language=ST)\n    def run(self):\n"
        + "        self.a = False\n"
        + '\n@plc_program(name="Second")\nclass Second:\n'
        + "    b: BOOL = OUTPUT(do=1)\n"
        + "\n    @routine(language=ST)\n    def run(self):\n"
        + "        self.b = True\n"
    )
    assert [name for name, _ in artifacts] == ["First.st", "Second.st"]
    assert "PROGRAM First\n" in artifacts[0][1]
    assert "PROGRAM Second\n" in artifacts[1][1]


def test_the_artifact_records_its_language() -> None:
    project = compile_program(one_pou("self.running = self.ready"))
    artifact = StGenerator().emit(project, project.pous[0])
    assert isinstance(artifact, Ok)
    assert artifact.value.language is Language.ST


def test_the_pou_doc_heads_the_file() -> None:
    ((_, text),) = emitted_project(
        IMPORTS
        + '\n@plc_program(name="P", doc="Conveyor start/stop")\nclass P:\n'
        + DEFAULTS
        + "\n    @routine(language=ST)\n    def run(self):\n"
        + "        self.running = self.ready\n"
    )
    assert text.startswith("(* Conveyor start/stop *)\nPROGRAM P\n")


def test_a_pou_with_no_doc_starts_with_its_keyword() -> None:
    assert emitted("self.running = self.ready").startswith("PROGRAM P\n")


# ── Declarations ──


def test_a_controller_tag_the_pou_uses_is_declared_as_var_external() -> None:
    text = emitted("self.running = E_Stop_Healthy", tags=EXTERNAL + DEFAULTS)
    assert (
        "VAR_EXTERNAL\n"
        "    E_Stop_Healthy : BOOL; (* Safety chain | DI channel 4 *)\n"
        "END_VAR\n"
    ) in text


def test_a_controller_tag_the_pou_does_not_use_is_left_out() -> None:
    text = emitted("self.running = self.ready", tags=EXTERNAL + DEFAULTS)
    assert "VAR_EXTERNAL" not in text
    assert "E_Stop_Healthy" not in text


def test_controller_tags_are_declared_in_declaration_order() -> None:
    tags = "Zed: BOOL = INPUT(di=4)\n\nAble: BOOL = INPUT(di=5)\n\n" + DEFAULTS
    text = emitted("self.running = Zed | Able", tags=tags)
    assert text.index("Zed") < text.index("Able")


def test_program_tags_are_used_bare_within_their_own_pou() -> None:
    """The IR qualifies a program tag as `P.ready`; inside `P` it is `ready`."""
    assert emitted("self.running = self.ready").endswith(BODY + "running := ready;\n" + TAIL)


def test_a_retained_tag_gets_its_own_block() -> None:
    tags = DEFAULTS + '    total: INT = RETAIN(initial=0, doc="Survives power cycle")\n'
    text = emitted("self.running = self.ready", tags=tags)
    assert "VAR RETAIN\n    total : INT := 0; (* Survives power cycle *)\nEND_VAR\n" in text


def test_a_scalar_initial_value_becomes_a_declaration_initialiser() -> None:
    tags = DEFAULTS + "    sealed: BOOL = INTERNAL(initial=False)\n"
    text = emitted("self.running = self.ready", tags=tags)
    assert "    sealed : BOOL := FALSE;\n" in text


def test_a_time_initial_value_is_a_time_literal() -> None:
    """The IR holds nanoseconds; a bare integer is not a TIME literal.

    `t : TIME := 250000000;` is a declaration no IEC parser reads as 250 ms. An
    initialised TIME goes through the same spelling a body literal does, sign
    included.
    """
    tags = DEFAULTS + (
        "    delay: TIME = INTERNAL(initial=250_000_000)\n"
        "    signed: TIME = INTERNAL(initial=-5_000_000_000)\n"
    )
    text = emitted("self.running = self.ready", tags=tags)
    assert "    delay : TIME := T#250ms;\n" in text
    assert "    signed : TIME := -T#5s;\n" in text


def test_an_io_binding_is_recorded_as_a_comment() -> None:
    """IEC cannot express a terminal number, so it is documented, not declared."""
    assert "    ready : BOOL; (* DI channel 0 *)\n" in emitted("self.running = self.ready")


def test_a_tag_with_no_doc_and_no_channel_gets_no_comment() -> None:
    assert "    count : INT;\n" in emitted("self.running = self.ready")


def test_a_timer_preset_is_recorded_as_a_comment() -> None:
    tags = DEFAULTS + "    jam: TON = TIMER(preset=TIME(s=5))\n"
    text = emitted("self.running = self.ready", tags=tags)
    assert "    jam : TON; (* PT := T#5s *)\n" in text


def test_a_counter_preset_is_recorded_as_a_comment() -> None:
    tags = DEFAULTS + "    parts: CTU = COUNTER(preset=100)\n"
    text = emitted("self.running = self.ready", tags=tags)
    assert "    parts : CTU; (* PV := 100 *)\n" in text


def test_a_routine_is_headed_by_its_name_and_authoring_language() -> None:
    """A ladder routine emitted as ST is still a ladder routine to its author."""
    ((_, text),) = emitted_project(
        IMPORTS
        + '\n@plc_program(name="P")\nclass P:\n'
        + DEFAULTS
        + '\n    @routine(language=LD, doc="Seal-in latch")\n    def latch(self):\n'
        + "        self.running = self.ready\n"
    )
    assert "(* latch [LD] *)\n(* Seal-in latch *)\n" in text


def test_an_empty_routine_still_emits_its_header() -> None:
    """Built from the IR: the frontend rejects an empty routine (E-SYN-049)."""
    project = compile_program(one_pou("self.running = self.ready"))
    pou = replace(project.pous[0], routines=(replace(project.pous[0].routines[0], body=()),))
    artifact = StGenerator().emit(project, pou)
    assert isinstance(artifact, Ok)
    assert artifact.value.text.endswith(BODY + TAIL)


# ── Literals ──


def test_a_boolean_literal_is_spelled_true_or_false() -> None:
    assert emitted("self.running = True").endswith(BODY + "running := TRUE;\n" + TAIL)
    assert emitted("self.running = False").endswith(BODY + "running := FALSE;\n" + TAIL)


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("self.ratio = 1.0", "ratio := 1.0;"),
        ("self.ratio = 0.625", "ratio := 0.625;"),
        ("self.ratio = 2", "ratio := 2.0;"),
    ],
)
def test_a_real_literal_keeps_its_decimal_point(source: str, expected: str) -> None:
    """`1.0` spelled `1` would be an integer literal to every IEC parser."""
    assert emitted(source).endswith(BODY + expected + "\n" + TAIL)


@pytest.mark.parametrize(
    ("ns", "expected"),
    [
        (0, "T#0s"),
        (1_000_000, "T#1ms"),
        (5_000_000_000, "T#5s"),
        (1_500_000_000, "T#1s500ms"),
        (90_000_000_000, "T#1m30s"),
        (86_400_000_000_000, "T#1d"),
    ],
)
def test_a_time_literal_is_spelled_in_iec_units(ns: int, expected: str) -> None:
    """Compound units, because `T#1.5s` is legal but not universally parsed."""
    assert format_time(ns) == expected


def test_a_negative_duration_is_signed() -> None:
    assert format_time(-5_000_000_000) == "-T#5s"


def test_a_string_literal_is_quoted_and_dollar_escaped() -> None:
    """IEC escapes with `$`, not a backslash, so a quote becomes `$'`."""
    text = emitted(
        """
        self.label = "a$b'c"
        """,
        tags=DEFAULTS + "    label: STRING = INTERNAL(initial='')\n",
    )
    assert text.endswith(BODY + "label := 'a$$b$'c';\n" + TAIL)


# ── Expressions ──


def test_every_binary_expression_is_parenthesised() -> None:
    """No reliance on IEC's precedence table matching Python's.

    The brackets in the Python source are load-bearing: `|` binds tighter than a
    comparison in Python, so `ready | count > 3` would be a BOOL OR'd with an INT.
    """
    assert emitted("self.running = self.ready | (self.count > 3)").endswith(
        BODY + "running := (ready OR (count > 3));\n" + TAIL
    )


def test_a_conjunction_is_parenthesised_left_to_right() -> None:
    assert emitted(
        "self.running = (self.ready | self.running) & self.ready & E_Stop_Healthy",
        tags=EXTERNAL + DEFAULTS,
    ).endswith(BODY + "running := (((ready OR running) AND ready) AND E_Stop_Healthy);\n" + TAIL)


def test_a_negation_is_spelled_not() -> None:
    assert emitted("self.running = ~self.ready").endswith(BODY + "running := NOT ready;\n" + TAIL)


def test_a_member_access_keeps_its_base_bare() -> None:
    tags = DEFAULTS + "    edge: R_TRIG = INSTANCE()\n"
    assert emitted("self.running = self.edge.Q", tags=tags).endswith(
        BODY + "running := edge.Q;\n" + TAIL
    )


def test_a_conversion_names_its_source_type() -> None:
    """IEC has no INT_TO_INT, so the source type is part of the spelling."""
    assert emitted("self.count = TO_INT(self.ratio)").endswith(
        BODY + "count := REAL_TO_INT(ratio);\n" + TAIL
    )


def test_a_conversion_from_the_same_type_collapses_to_its_operand() -> None:
    assert emitted("self.count = TO_INT(self.limit)").endswith(BODY + "count := limit;\n" + TAIL)


def test_a_standard_function_call_keeps_its_name() -> None:
    assert emitted("self.count = ABS(self.count)").endswith(BODY + "count := ABS(count);\n" + TAIL)


# ── Statements ──


def test_an_if_becomes_if_elsif_else_end_if() -> None:
    assert emitted(
        """
        if self.ready:
            self.running = True
        elif self.count > 3:
            self.running = False
        else:
            self.count = 0
        """
    ).endswith(
        BODY
        + "IF ready THEN\n"
        + "    running := TRUE;\n"
        + "ELSIF (count > 3) THEN\n"
        + "    running := FALSE;\n"
        + "ELSE\n"
        + "    count := 0;\n"
        + "END_IF;\n"
        + TAIL
    )


def test_a_nested_if_is_indented() -> None:
    assert emitted(
        """
        if self.ready:
            if self.limit > 0:
                self.running = True
        """
    ).endswith(
        BODY
        + "IF ready THEN\n"
        + "    IF (limit > 0) THEN\n"
        + "        running := TRUE;\n"
        + "    END_IF;\n"
        + "END_IF;\n"
        + TAIL
    )


def test_a_for_loop_bound_is_folded_by_one_for_iec() -> None:
    """IEC's TO is inclusive; the IR stores Python's exclusive bound."""
    assert emitted(
        """
        for self.count in range(0, 10, 2):
            self.running = True
        """
    ).endswith(
        BODY + "FOR count := 0 TO 9 BY 2 DO\n    running := TRUE;\nEND_FOR;\n" + TAIL
    )


def test_a_for_loop_bound_held_in_a_tag_is_adjusted_in_the_output() -> None:
    assert emitted(
        """
        for self.count in range(0, self.limit):
            self.running = True
        """
    ).endswith(
        BODY + "FOR count := 0 TO (limit - 1) BY 1 DO\n    running := TRUE;\nEND_FOR;\n" + TAIL
    )


def test_a_return_becomes_a_return_statement() -> None:
    assert emitted(
        """
        if self.ready:
            return
        """
    ).endswith(BODY + "IF ready THEN\n    RETURN;\nEND_IF;\n" + TAIL)


def test_an_fb_invocation_lists_only_the_parameters_passed() -> None:
    """The IR holds the named arguments the author wrote, in that order."""
    tags = DEFAULTS + "    jam: TON = TIMER(preset=TIME(s=5))\n"
    text = emitted("self.jam(IN=self.running, PT=TIME(s=2))", tags=tags)
    assert text.endswith(BODY + "jam(IN := running, PT := T#2s);\n" + TAIL)


def test_a_timer_preset_is_assigned_before_the_call() -> None:
    """The declaration's preset has to reach the instance on the controller.

    IEC keeps an instance's inputs between scans, but an input nobody assigns is
    zero; the declaration's comment is documentation, not an assignment. The
    statement below is what makes the emitted program use the five seconds the
    Python program declares.
    """
    tags = DEFAULTS + "    jam: TON = TIMER(preset=TIME(s=5))\n"
    text = emitted("self.jam(IN=self.running)", tags=tags)
    assert "jam.PT := T#5s;\njam(IN := running);\n" in text


def test_a_counter_preset_is_assigned_before_the_call() -> None:
    tags = DEFAULTS + "    parts: CTU = COUNTER(preset=100)\n"
    text = emitted("self.parts(CU=self.running)", tags=tags)
    assert "parts.PV := 100;\nparts(CU := running);\n" in text


# ── Comments ──


def test_a_doc_cannot_close_the_st_comment_it_sits_in() -> None:
    """IEC comments do not nest, so an embedded `*)` would end the comment early."""
    ((_, text),) = emitted_project(
        IMPORTS
        + '\n@plc_program(name="P", doc="ends here *) and then code")\nclass P:\n'
        + DEFAULTS
        + "\n    @routine(language=ST)\n    def run(self):\n"
        + "        self.running = self.ready\n"
    )
    assert text.startswith("(* ends here * ) and then code *)\n")


# ── Registration, and the whole program ──


def test_the_st_generator_registers_itself() -> None:
    assert Language.ST in available_languages()
    found = generator_for(Language.ST)
    assert isinstance(found, Ok)
    assert found.value.language is Language.ST


CONVEYOR = """
from p2plc import (
    BOOL, INT, TIME, TON, CTU, R_TRIG, TIMER, COUNTER, INSTANCE,
    INPUT, OUTPUT, INTERNAL, RETAIN, plc_program, routine, ST,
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
        self.edge(CLK=self.start_btn)
        self.sealed = (self.edge.Q | self.sealed) & self.start_btn & E_Stop_Healthy
        self.run_motor = self.sealed
"""


def test_a_whole_program_emits_exactly_the_expected_text() -> None:
    """The end-to-end statement of what this generator produces."""
    ((_, text),) = emitted_project(CONVEYOR)
    assert text == (
        "(* Conveyor start/stop *)\n"
        "PROGRAM Conveyor\n"
        "\n"
        "VAR_EXTERNAL\n"
        "    E_Stop_Healthy : BOOL; (* Safety chain, True = healthy | DI channel 0 *)\n"
        "END_VAR\n"
        "\n"
        "VAR\n"
        "    start_btn : BOOL; (* Start PB | DI channel 1 *)\n"
        "    run_motor : BOOL; (* DO channel 0 *)\n"
        "    sealed : BOOL := FALSE;\n"
        "    edge : R_TRIG;\n"
        "    jam : TON; (* PT := T#5s *)\n"
        "    parts : CTU; (* PV := 100 *)\n"
        "END_VAR\n"
        "\n"
        "VAR RETAIN\n"
        "    part_count : INT := 0; (* Survives power cycle *)\n"
        "END_VAR\n"
        "\n"
        "(* latch [ST] *)\n"
        "(* Seal-in latch *)\n"
        "edge(CLK := start_btn);\n"
        "sealed := (((edge.Q OR sealed) AND start_btn) AND E_Stop_Healthy);\n"
        "run_motor := sealed;\n"
        "\n"
        "END_PROGRAM\n"
    )


# ── The routine alone, through a dialect ──

TIMER_SOURCE = '''
from p2plc import (
    BOOL, INT, TIME, TON, TO_INT,
    INPUT, OUTPUT, INTERNAL, plc_program, routine, ST,
)


@plc_program
class Timers:
    start: BOOL = INPUT(di=0)
    done: BOOL = OUTPUT(do=0)
    ticks: INT = INTERNAL(initial=0)
    jam: TON = TIMER(preset=TIME(s=5))

    @routine(language=ST)
    def run(self) -> None:
        self.jam(IN=self.start, PT=TIME(s=5))
        self.ticks = TO_INT(self.start)
        if self.jam.Q:
            self.done = True
'''


def test_emit_routine_is_the_routine_without_the_file_around_it() -> None:
    """The L5X document carries logic in CDATA and tags in XML.

    So there is no PROGRAM keyword, no VAR block and no terminator in what the
    document carries — and the routine's own heading comment is still there, so a
    reader of the CDATA knows which routine this is.
    """
    project = compile_program(CONVEYOR)
    pou = project.pous[0]
    routine = pou.routines[0]
    text = StGenerator().emit_routine(project, pou, routine, IEC)
    assert "PROGRAM" not in text
    assert "VAR" not in text
    assert "END_PROGRAM" not in text
    assert text.startswith(f"(* {routine.name} [ST] *)")


def test_the_traversal_speaks_every_dialect_member() -> None:
    """A dialect that rewrites all seven members changes all seven places.

    This is the test that makes "parameterized by a dialect" more than a claim:
    if any member stops being consulted, a marker below goes missing.
    """

    class Shouting(IecDialect):
        """Marks every spelling it is asked for, so the traversal is visible."""

        def name(self, raw: str) -> str:
            return f"<name:{raw}>"

        def literal(self, value: bool | int | float | str) -> str:
            return f"<lit:{value}>"

        def time_literal(self, ns: int) -> str:
            return f"<time:{ns}>"

        def function(self, iec_name: str, args: Sequence[str]) -> str:
            return f"<fn:{iec_name}>({', '.join(args)})"

        def invoke(self, fb_name: str, instance: str, args: Sequence[tuple[str, str]]) -> str:
            # The rendered parameters have to survive into the marker: the TIME
            # literal below is reached only as an invocation argument, so dropping
            # them here would hide a member the traversal did consult.
            passed = ", ".join(f"{name} := {value}" for name, value in args)
            return f"<inv:{fb_name}:{instance}>({passed})"

        def member(self, fb_name: str, instance: str, member: str) -> str:
            return f"<mem:{fb_name}:{instance}.{member}>"

        def comment(self, text: str) -> str:
            return f"<comment:{text}>"

    compiled = compile_source(TIMER_SOURCE, project_name="Timers")
    assert isinstance(compiled, Ok)
    project = compiled.value.project
    pou = project.pous[0]
    text = StGenerator().emit_routine(project, pou, pou.routines[0], Shouting())
    for marker in ("<comment:", "<name:", "<inv:", "<mem:", "<time:", "<lit:", "<fn:"):
        assert marker in text, f"the traversal never asked the dialect for {marker}"
