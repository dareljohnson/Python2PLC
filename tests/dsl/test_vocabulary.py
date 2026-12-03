import ast
from pathlib import Path

import pytest

import p2plc.dsl as dsl
from p2plc.dsl import stdlib
from p2plc.dsl.stdlib import (
    FB_MEMBERS,
    FB_PARAM_TYPES,
    FB_PARAMS,
    STD_CONTROLS,
    STD_EXTENSIBLE,
    STD_FUNCTION_RESULTS,
    STD_FUNCTIONS,
    STD_INSTRUCTIONS,
    STD_INTERRUPTS,
    STD_IO,
    STD_JSR,
    STD_JUMPS,
    STD_MCR,
    STD_SEQUENCERS,
    STD_SERVICE,
    STD_SHIFTS,
    STD_STACKS,
    STD_STI,
)
from p2plc.dsl.types import TYPE_BY_NAME
from p2plc.dsl.vocabulary import (
    BLOCK_NAMES,
    FUNCTION_NAMES,
    INSTRUCTION_NAMES,
    REFUSED_INSTRUCTION_NAMES,
    block,
    function,
)
from p2plc.ir.program import IoKind, Language, TagKind
from p2plc.ir.types import IEC_BOOL, IEC_INT, IEC_REAL, IEC_TIME


def test_array_annotation_names_its_element_and_length() -> None:
    annotation = dsl.ARRAY[dsl.INT, 4]
    assert annotation.element is IEC_INT
    assert annotation.length == 4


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


def test_non_derived_results_pin_their_result_type() -> None:
    """A conversion's result is not a function of its argument, MEQ's is a BOOL
    contact, and the scaling instructions produce an INT; the arithmetic
    functions take their result from their operands and are absent."""
    assert STD_FUNCTION_RESULTS["TO_REAL"] is IEC_REAL
    assert STD_FUNCTION_RESULTS["MEQ"] is IEC_BOOL
    assert STD_FUNCTION_RESULTS["SCL"] is IEC_INT
    assert STD_FUNCTION_RESULTS["SCP"] is IEC_INT
    assert STD_FUNCTION_RESULTS["MVM"] is IEC_INT
    assert STD_FUNCTION_RESULTS["SWP"] is IEC_INT
    assert "ABS" not in STD_FUNCTION_RESULTS
    assert "MIN" not in STD_FUNCTION_RESULTS


def test_every_annotation_maps_to_the_iec_type_its_name_promises() -> None:
    """Independent of `.iec`: an off-by-one width or a sign slip here would make an
    unsigned tag signed for the life of the project."""
    expected = {
        "BOOL": "BOOL",
        "SINT": "SINT",
        "INT": "INT",
        "DINT": "DINT",
        "LINT": "LINT",
        "USINT": "USINT",
        "UINT": "UINT",
        "UDINT": "UDINT",
        "ULINT": "ULINT",
        "REAL": "REAL",
        "LREAL": "LREAL",
        "STRING": "STRING",
        "TIME": "TIME",
    }
    assert {name: iec.name for name, iec in TYPE_BY_NAME.items()} == expected


def test_every_fb_pins_its_parameter_list_in_iec_order() -> None:
    """IEC's declaration order and IEC's own names: a bistable's output is `Q1`,
    not `Q` (Ed. 2 Tables 34.1/34.2, Ed. 3 Tables 43.1a/43.2a)."""
    assert FB_PARAMS == {
        "TON": ("IN", "PT", "Q", "ET"),
        "TOF": ("IN", "PT", "Q", "ET"),
        "TP": ("IN", "PT", "Q", "ET"),
        "RTO": ("IN", "R", "PT", "Q", "ET"),
        "CTU": ("CU", "R", "PV", "Q", "CV"),
        "CTD": ("CD", "LD", "PV", "Q", "CV"),
        "CTUD": ("CU", "CD", "R", "LD", "PV", "QU", "QD", "CV"),
        "R_TRIG": ("CLK", "Q"),
        "F_TRIG": ("CLK", "Q"),
        "SR": ("S1", "R", "Q1"),
        "RS": ("S", "R1", "Q1"),
        "PID": ("PV", "SP", "KC", "TI", "TD", "UPDATE", "REVERSE", "OUT"),
    }


def test_every_fb_input_pins_its_iec_type() -> None:
    """The types an invocation's arguments are checked against; a wrong value both
    refuses a legal call and accepts an illegal one."""
    expected = {
        "TON": {"IN": "BOOL", "PT": "TIME"},
        "TOF": {"IN": "BOOL", "PT": "TIME"},
        "TP": {"IN": "BOOL", "PT": "TIME"},
        "RTO": {"IN": "BOOL", "R": "BOOL", "PT": "TIME"},
        "CTU": {"CU": "BOOL", "R": "BOOL", "PV": "INT"},
        "CTD": {"CD": "BOOL", "LD": "BOOL", "PV": "INT"},
        "CTUD": {
            "CU": "BOOL",
            "CD": "BOOL",
            "R": "BOOL",
            "LD": "BOOL",
            "PV": "INT",
        },
        "R_TRIG": {"CLK": "BOOL"},
        "F_TRIG": {"CLK": "BOOL"},
        "SR": {"S1": "BOOL", "R": "BOOL"},
        "RS": {"S": "BOOL", "R1": "BOOL"},
        "PID": {
            "PV": "INT",
            "SP": "INT",
            "KC": "INT",
            "TI": "INT",
            "TD": "INT",
            "UPDATE": "INT",
            "REVERSE": "BOOL",
        },
    }
    actual = {fb: {p: t.name for p, t in ps.items()} for fb, ps in FB_PARAM_TYPES.items()}
    assert actual == expected


def test_every_fb_member_pins_its_iec_type() -> None:
    """The readable outputs of an instance, and their types."""
    expected = {
        "TON": {"Q": "BOOL", "ET": "TIME"},
        "TOF": {"Q": "BOOL", "ET": "TIME"},
        "TP": {"Q": "BOOL", "ET": "TIME"},
        "RTO": {"Q": "BOOL", "ET": "TIME"},
        "CTU": {"Q": "BOOL", "CV": "INT"},
        "CTD": {"Q": "BOOL", "CV": "INT"},
        "CTUD": {"QU": "BOOL", "QD": "BOOL", "CV": "INT"},
        "R_TRIG": {"Q": "BOOL"},
        "F_TRIG": {"Q": "BOOL"},
        "SR": {"Q1": "BOOL"},
        "RS": {"Q1": "BOOL"},
        "PID": {"OUT": "INT"},
    }
    actual = {fb: {m: t.name for m, t in ms.items()} for fb, ms in FB_MEMBERS.items()}
    assert actual == expected


def test_every_standard_function_pins_its_arity() -> None:
    """MIN and MAX are extensible, so their count is a floor (Ed. 3 Table 32);
    SEL and LIMIT are fixed at 3, and every conversion takes one argument."""
    assert STD_FUNCTIONS == {
        "TO_INT": (1,),
        "TO_DINT": (1,),
        "TO_LINT": (1,),
        "TO_SINT": (1,),
        "TO_REAL": (1,),
        "TO_LREAL": (1,),
        "ABS": (1,),
        "SQRT": (1,),
        "MIN": (2,),
        "MAX": (2,),
        "LIMIT": (3,),
        "SEL": (3,),
        "MEQ": (3,),
        "SCL": (3,),
        "SCP": (5,),
        "MVM": (3,),
        "SWP": (1,),
        "DCD": (1,),
        "ENC": (1,),
        "TOD": (1,),
        "FRD": (1,),
        "GCD": (1,),
        "ASR": (2,),
    }
    assert frozenset({"MIN", "MAX"}) == STD_EXTENSIBLE


def test_every_conversion_pins_its_result_type() -> None:
    assert {name: iec.name for name, iec in STD_FUNCTION_RESULTS.items()} == {
        "TO_INT": "INT",
        "TO_DINT": "DINT",
        "TO_LINT": "LINT",
        "TO_SINT": "SINT",
        "TO_REAL": "REAL",
        "TO_LREAL": "LREAL",
        "MEQ": "BOOL",
        "SCL": "INT",
        "SCP": "INT",
        "MVM": "INT",
        "SWP": "INT",
        "DCD": "INT",
        "ENC": "INT",
        "TOD": "INT",
        "FRD": "INT",
        "GCD": "INT",
        "ASR": "BOOL",
    }


def test_file_instructions_pin_their_parameters_and_operand_kinds() -> None:
    assert STD_INSTRUCTIONS["COP"].params == ("source", "destination", "length")
    assert STD_INSTRUCTIONS["COP"].arrays == frozenset({"source", "destination"})
    assert STD_INSTRUCTIONS["COP"].literals == frozenset({"length"})
    assert STD_INSTRUCTIONS["FLL"].arrays == frozenset({"destination"})
    assert STD_INSTRUCTIONS["SWP"].params == ("source", "length")


def test_string_instructions_pin_their_operand_kinds() -> None:
    assert stdlib.STD_STRINGS["ACI"].params == (
        ("source", "string"),
        ("destination", "int_destination"),
    )
    assert stdlib.STD_STRINGS["AIC"].params == (
        ("source", "int"),
        ("destination", "string_destination"),
    )
    assert stdlib.STD_STRINGS["ACN"].params == (
        ("source_a", "string"),
        ("source_b", "string"),
        ("destination", "string_destination"),
    )
    assert stdlib.STD_STRINGS["AEX"].params[1] == ("index", "literal")
    assert stdlib.STD_STRINGS["ASC"].params[2] == ("search", "string")


def test_stack_instructions_pin_their_family_and_operands() -> None:
    assert STD_STACKS["FFL"].family == "FIFO"
    assert STD_STACKS["FFL"].source is True
    assert STD_STACKS["FFL"].destination is False
    assert STD_STACKS["FFU"].source is False
    assert STD_STACKS["FFU"].destination is True
    assert STD_STACKS["LFL"].family == "LIFO"
    assert STD_STACKS["LFU"].family == "LIFO"


def test_jsr_instruction_name_is_declared() -> None:
    assert frozenset({"JSR"}) == STD_JSR


def test_mcr_instruction_name_is_declared() -> None:
    assert frozenset({"MCR"}) == STD_MCR


def test_interrupt_control_names_are_declared() -> None:
    assert frozenset({"UID", "UIE", "UIF"}) == STD_INTERRUPTS


def test_service_instruction_name_is_declared() -> None:
    assert frozenset({"SVC"}) == STD_SERVICE


def test_selectable_timed_start_name_is_declared() -> None:
    assert frozenset({"STS"}) == STD_STI


def test_immediate_io_instruction_names_are_declared() -> None:
    assert frozenset({"IIM", "IOM"}) == STD_IO


def test_jump_instruction_names_are_declared() -> None:
    assert frozenset({"JMP", "LBL"}) == STD_JUMPS


def test_control_instructions_pin_their_parameter() -> None:
    assert STD_CONTROLS["SUS"].parameter == "suspend_id"
    assert STD_CONTROLS["TND"].parameter is None


def test_bit_shift_instructions_pin_their_direction() -> None:
    assert STD_SHIFTS["BSL"] == "left"
    assert STD_SHIFTS["BSR"] == "right"


def test_sequencer_instructions_pin_their_step_limits() -> None:
    assert STD_SEQUENCERS["SQO"].length_limit == 104
    assert STD_SEQUENCERS["SQC"].length_limit == 255
    assert STD_SEQUENCERS["SQL"].length_limit == 104


def test_marker_decorators_record_their_keyword_arguments() -> None:
    """What the existing 'leave definitions untouched' test asserts about identity
    is not what it asserts about the markers; this pins the markers themselves."""

    @dsl.plc_program(name="P", doc="program doc")
    class P:
        @dsl.routine(language=dsl.LD, doc="routine doc")
        def run(self) -> None: ...

    # mypy applies a function decorator's return type to later references but not
    # a class decorator's, so `.run` reads as `Any` above while `P` does not.
    assert P.__plc_program_name__ == "P"  # type: ignore[attr-defined]
    assert P.__plc_program_doc__ == "program doc"  # type: ignore[attr-defined]
    assert P.run.__plc_routine_language__ is dsl.LD
    assert P.run.__plc_routine_doc__ == "routine doc"


# The vocabulary's Python names: every one bound, and the stub agreeing.
#
# Two claims, and they are different claims. The runtime binding is what makes
# `from p2plc import TON` resolve. The stub is what a type checker reads, and it
# reads it for `p2plc.dsl.vocabulary` only — a checker does not follow the binding
# loops above it, and it does not check a block's parameters, which is why the
# tests below hold the names and the declared types rather than a call's arguments.
# A stub that drifted from the tables would be worse than none, because it would be
# confidently wrong.

STUB = Path(__file__).resolve().parents[2] / "src" / "p2plc" / "dsl" / "vocabulary.pyi"


def test_every_block_name_is_bound() -> None:
    """The completeness rule, from the vocabulary's side: a name the frontend
    accepts and this module does not bind is a name the user's editor refuses."""
    assert set(BLOCK_NAMES) == set(stdlib.FB_PARAMS)


def test_every_function_name_is_bound() -> None:
    assert set(FUNCTION_NAMES) == set(stdlib.STD_FUNCTIONS)


def test_every_instruction_name_is_bound() -> None:
    assert set(INSTRUCTION_NAMES) == (
        set(stdlib.STD_INSTRUCTIONS)
        | set(stdlib.STD_STRINGS)
        | set(stdlib.STD_STACKS)
        | set(stdlib.STD_SEQUENCERS)
        | set(stdlib.STD_SHIFTS)
        | set(stdlib.STD_CONTROLS)
        | set(stdlib.STD_INTERRUPTS)
        | set(stdlib.STD_SERVICE)
        | set(stdlib.STD_STI)
        | set(stdlib.STD_JUMPS)
        | set(stdlib.STD_IO)
        | set(stdlib.STD_JSR)
        | set(stdlib.STD_MCR)
        | set(REFUSED_INSTRUCTION_NAMES)
    )


def test_every_bound_name_is_a_real_attribute() -> None:
    import p2plc.dsl.vocabulary as vocabulary

    for name in (*BLOCK_NAMES, *FUNCTION_NAMES, *INSTRUCTION_NAMES):
        assert getattr(vocabulary, name, None) is not None, name


def test_the_stub_declares_every_name() -> None:
    """Read with `ast`, not imported: a `.pyi` is for tools, and importing one
    is not what a tool does."""
    declared = {
        node.name
        for node in ast.parse(STUB.read_text(encoding="utf-8")).body
        if isinstance(node, (ast.ClassDef, ast.FunctionDef))
    }
    missing = (set(BLOCK_NAMES) | set(FUNCTION_NAMES) | set(INSTRUCTION_NAMES)) - declared
    assert not missing, f"the stub does not declare: {sorted(missing)}"


def test_the_stub_declares_nothing_the_tables_do_not_know() -> None:
    """The other direction, and the more dangerous one: a stub that promises a
    parameter the frontend rejects would let a user write a program their editor
    approves and this compiler refuses."""
    declared = {
        node.name
        for node in ast.parse(STUB.read_text(encoding="utf-8")).body
        if isinstance(node, (ast.ClassDef, ast.FunctionDef))
    }
    # `_Block` is the helper base class the block classes inherit, so it is a
    # declaration for the checker rather than a vocabulary name — measured, it is
    # the one entry this reports without the exclusion.
    unknown = (
        declared
        - (set(BLOCK_NAMES) | set(FUNCTION_NAMES) | set(INSTRUCTION_NAMES))
        - {"_Block"}
    )
    assert not unknown, f"the stub declares names the vocabulary does not have: {sorted(unknown)}"


def test_a_block_s_class_carries_every_input_and_member() -> None:
    """`jam.IN`, `jam.Q`, `jam.ET` and `jam.PT` — the members a program reads —
    must exist with the types `FB_PARAM_TYPES` and `FB_MEMBERS` give them."""
    for name in BLOCK_NAMES:
        cls = block(name)
        declared = dict(getattr(cls, "__annotations__", {}))
        tables = {**FB_PARAM_TYPES[name], **FB_MEMBERS[name]}
        expected = {parameter: tables[parameter] for parameter in FB_PARAMS[name]}
        assert declared == expected, f"{name}: {declared} != {expected}"


def test_the_stub_s_block_annotations_spell_the_tables_types() -> None:
    """The drift guard the comment above describes, from the stub's side: every
    annotation it declares for a block is compared against the *name* the tables'
    type carries, so `PT: BOOL` where the table says TIME fails here rather than
    being believed by an editor. Both directions, so an invented member or an
    omitted one is the same failure.

    Blocks only, and only for the *types*: a standard function's row of the
    tables holds arities and not parameter types, so its parameters cannot be
    compared against a type. Its arity can, and
    `test_the_stub_s_function_arity_matches_the_tables` below is what compares
    it. The sentence here used to say there was "nothing to compare it against",
    which was false — there is exactly the arity."""
    declared: dict[str, dict[str, str]] = {}
    for node in ast.parse(STUB.read_text(encoding="utf-8")).body:
        if not isinstance(node, ast.ClassDef) or node.name not in BLOCK_NAMES:
            continue
        members: dict[str, str] = {}
        for statement in node.body:
            if isinstance(statement, ast.AnnAssign) and isinstance(statement.target, ast.Name):
                members[statement.target.id] = ast.unparse(statement.annotation)
        declared[node.name] = members

    for name in BLOCK_NAMES:
        expected = {parameter: iec.name for parameter, iec in FB_PARAM_TYPES[name].items()}
        expected.update({member: iec.name for member, iec in FB_MEMBERS[name].items()})
        assert declared.get(name) == expected, f"{name}: {declared.get(name)} != {expected}"


def test_the_stub_s_function_arity_matches_the_tables() -> None:
    """The drift guard the block test above used to say could not be written.

    `STD_FUNCTIONS` carries each standard function's arity — `TO_INT (1,)`,
    `LIMIT (3,)`, `SEL (3,)`, and `MIN`/`MAX` a floor of 2 under
    `STD_EXTENSIBLE` — so a stub that promised the wrong number of arguments
    would be an editor approving a call this compiler refuses, which is the
    failure the comment above the stub tests calls worse than no stub at all.
    Nothing checked it, and the sentence claiming nothing *could* is why.

    Two rules, because the tables state two things. A fixed function declares
    exactly the number of positional parameters its row names. An extensible one
    declares a *variadic* parameter, because a fixed signature cannot be a floor.
    `checked` is asserted nonzero so the guard cannot pass by iterating nothing —
    an empty loop is the failure mode a completeness check like this has.
    """
    declared = {
        node.name: node
        for node in ast.parse(STUB.read_text(encoding="utf-8")).body
        if isinstance(node, ast.FunctionDef)
    }
    checked = 0
    for name, arities in STD_FUNCTIONS.items():
        node = declared.get(name)
        assert node is not None, f"the stub does not declare {name} at all"
        if name in STD_EXTENSIBLE:
            assert node.args.vararg is not None, (
                f"{name}: the tables call it extensible, so its stub must declare a "
                f"variadic parameter; it declares {len(node.args.args)} fixed ones"
            )
        else:
            positional = len(node.args.posonlyargs) + len(node.args.args)
            assert positional in arities, (
                f"{name}: the stub declares {positional} positional parameters, but "
                f"STD_FUNCTIONS says {arities}"
            )
        checked += 1
    assert checked == len(STD_FUNCTIONS), f"the guard checked {checked} of {len(STD_FUNCTIONS)}"
    assert checked > 0, "the guard checked no functions at all, so it proved nothing"


def test_a_block_s_class_refuses_to_be_constructed() -> None:
    """Every one of these exists for a reader, never for a running program. A
    block that could be instantiated would invite someone to run one and get a
    value that means nothing."""
    with pytest.raises(RuntimeError, match="never executed"):
        block("TON")(IN=True, PT=1)


def test_a_function_refuses_to_be_called() -> None:
    with pytest.raises(RuntimeError, match="never executed"):
        function("TO_INT")(True)


def test_the_bound_block_is_the_same_object_every_time() -> None:
    """Two `from p2plc import TON` sites must be the same class, or an editor
    would report a mismatch between two annotations that are the same."""
    assert block("TON") is block("TON")


def test_an_unknown_name_is_a_key_error_not_a_new_class() -> None:
    """Inventing a class for `TONN` would make a typo resolve and then fail in
    the compiler with a message about a different thing."""
    with pytest.raises(KeyError):
        block("TONN")
    with pytest.raises(KeyError):
        function("TO_BOOL")


def test_the_public_package_exports_the_vocabulary() -> None:
    """The gap, as one assertion: this is the line that used to raise."""
    import p2plc

    for name in (*BLOCK_NAMES, *FUNCTION_NAMES, *INSTRUCTION_NAMES):
        assert hasattr(p2plc, name), f"from p2plc import {name} does not resolve"
    for name in ("BOOL", "TIME", "TIMER", "COUNTER", "INPUT", "OUTPUT", "routine", "plc_program"):
        assert hasattr(p2plc, name), name
