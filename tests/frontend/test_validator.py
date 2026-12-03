import ast
import textwrap

from p2plc.frontend.loader import SpanFactory
from p2plc.frontend.validator import validate_subset


def check(source: str) -> list[tuple[str, str]]:
    """Return (code, message) for every diagnostic the validator emits."""
    tree = ast.parse(textwrap.dedent(source))
    diags = validate_subset(tree, SpanFactory("t.py"))
    return [(d.code, d.message) for d in diags.items]


def codes(source: str) -> list[str]:
    return [c for c, _ in check(source)]


def test_a_clean_program_produces_no_diagnostics() -> None:
    assert codes(
        """
        from p2plc import BOOL, INPUT, OUTPUT, INTERNAL, ST, plc_program, routine

        alive: BOOL = INTERNAL(initial=False)

        @plc_program(name="P")
        class P:
            start: BOOL = INPUT(di=0)
            run: BOOL = OUTPUT(do=0)

            @routine(language=ST, doc="latch")
            def latch(self):
                \"\"\"Seal in.\"\"\"
                self.run = self.start & ~alive
        """
    ) == []


def test_and_is_rejected_because_it_short_circuits() -> None:
    assert "E-SYN-010" in codes("x = a & b and c\n")


def test_or_is_rejected_because_it_short_circuits() -> None:
    assert "E-SYN-010" in codes("x = a | b or c\n")


def test_not_is_rejected_because_it_short_circuits() -> None:
    assert "E-SYN-011" in codes("x = not a\n")


def test_the_and_message_names_the_replacement() -> None:
    (code, message), *_ = check("x = a and b\n")
    assert code == "E-SYN-010"
    assert "&" in message
    assert "short-circuit" in message


def test_lambda_is_rejected() -> None:
    assert "E-SYN-020" in codes("f = lambda x: x\n")


def test_comprehensions_are_rejected() -> None:
    assert "E-SYN-021" in codes("xs = [i for i in y]\n")


def test_exception_handling_is_rejected() -> None:
    assert "E-SYN-024" in codes(
        """
        try:
            x = 1
        except Exception:
            pass
        """
    )


def test_while_is_rejected_for_having_no_provable_bound() -> None:
    assert "E-SYN-026" in codes("while x:\n    y = 1\n")


def test_global_is_rejected() -> None:
    assert "E-SYN-025" in codes("def f():\n    global x\n    x = 1\n")


def test_importing_anything_but_p2plc_is_rejected() -> None:
    assert "E-SYN-012" in codes("import os\n")


def test_importing_p2plc_is_allowed() -> None:
    assert codes("from p2plc import BOOL\n") == []


def test_deleting_is_rejected() -> None:
    assert "E-SYN-028" in codes("x = 1\ndel x\n")


def test_augmented_assignment_is_rejected() -> None:
    assert "E-SYN-018" in codes("x = 1\nx += 1\n")


def test_a_class_without_plc_program_is_rejected() -> None:
    assert "E-SYN-013" in codes("class Helper:\n    pass\n")


def test_a_class_body_may_hold_only_tags_and_routines() -> None:
    assert "E-SYN-014" in codes(
        """
        @plc_program(name="P")
        class P:
            x = compute()
        """
    )


def test_a_function_without_routine_is_rejected() -> None:
    assert "E-SYN-015" in codes("def helper(self):\n    return 1\n")


def test_a_routine_must_take_self() -> None:
    assert "E-SYN-016" in codes(
        """
        @plc_program(name="P")
        class P:
            @routine(language=ST)
            def run():
                pass
        """
    )


def test_a_bare_expression_statement_is_rejected() -> None:
    assert "E-SYN-035" in codes(
        """
        @plc_program(name="P")
        class P:
            @routine(language=ST)
            def run(self):
                self.x
        """
    )


def test_a_function_block_invocation_is_allowed_as_a_bare_statement() -> None:
    assert codes(
        """
        @plc_program(name="P")
        class P:
            @routine(language=ST)
            def run(self):
                self.jam(IN=self.x, PT=TIME(s=5))
        """
    ) == []


def test_match_is_rejected_in_favour_of_if_elif() -> None:
    assert "E-SYN-027" in codes(
        """
        match x:
            case 1:
                y = 1
        """
    )


def test_a_malformed_array_annotation_is_rejected() -> None:
    """The array spelling is ``ARRAY[ELEMENT, LENGTH]``, not a bare subscript."""
    assert "E-SYN-017" in codes("x: ARRAY[0] = INTERNAL()\n")


def test_a_well_formed_array_annotation_reaches_the_declaration_pass() -> None:
    assert codes("from p2plc import ARRAY, INT\nx: ARRAY[INT, 4] = INTERNAL()\n") == []


def test_a_placeholder_body_is_allowed_and_left_for_the_builder() -> None:
    """``def run(self): ...`` is how a user sketches an empty routine."""
    assert codes(
        """
        @plc_program(name="P")
        class P:
            @routine(language=ST)
            def run(self):
                ...
        """
    ) == []


def test_every_diagnostic_has_a_span() -> None:
    tree = ast.parse("x = a and b\n")
    diags = validate_subset(tree, SpanFactory("t.py"))
    assert all(d.span is not None for d in diags.items)


# ── Banned names (E-SYN-036/037/038) ──
#
# The table had no coverage at all until this fix, which is how `range` came to be
# banned in the one position it is documented to be valid in: the iterable of a
# for loop. These four tests pin both halves of the exemption.

_FOR_LOOP = """
from p2plc import INT, INTERNAL, ST, plc_program, routine

@plc_program(name="P")
class P:
    i: INT = INTERNAL(initial=0)
    total: INT = INTERNAL(initial=0)

    @routine(language=ST)
    def run(self):
        for self.i in {iterable}:
            self.total = self.total + 1
"""

_RANGE_AS_VALUE = """
from p2plc import INT, INTERNAL, ST, plc_program, routine

@plc_program(name="P")
class P:
    i: INT = INTERNAL(initial=0)

    @routine(language=ST)
    def run(self):
        self.i = range(0, 3)
"""


def test_a_for_loop_over_range_is_allowed() -> None:
    """`range` means nothing outside a for loop, but inside one it is the loop."""
    assert "E-SYN-037" not in codes(_FOR_LOOP.format(iterable="range(0, 10)"))


def test_a_for_loop_over_range_with_a_step_is_allowed() -> None:
    assert "E-SYN-037" not in codes(_FOR_LOOP.format(iterable="range(0, 10, 2)"))


def test_range_outside_a_for_loop_is_still_rejected() -> None:
    """The exemption is exactly one position wide, not a hole in the table."""
    assert "E-SYN-037" in codes(_RANGE_AS_VALUE)


def test_a_banned_name_inside_a_range_bound_is_still_rejected() -> None:
    """Only the `range` name is exempt; its arguments are still validated."""
    assert "E-SYN-036" in codes(_FOR_LOOP.format(iterable="range(0, len(self.i))"))
