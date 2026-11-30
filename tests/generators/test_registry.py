import textwrap
from collections.abc import Iterator
from typing import ClassVar

import pytest

from p2plc.diagnostics import CompileResult, DiagnosticSet, Err, Ok, error
from p2plc.frontend.compiler import compile_source
from p2plc.generators import (
    GENERATORS,
    Artifact,
    available_languages,
    emit_project,
    generator_for,
    register,
)
from p2plc.ir.program import Language, Pou, Project

PROGRAM = """
from p2plc import BOOL, INPUT, OUTPUT, plc_program, routine, ST

@plc_program(name="P")
class P:
    a: BOOL = INPUT(di=0)
    b: BOOL = OUTPUT(do=0)

    @routine(language=ST)
    def run(self):
        self.b = self.a
"""

TWO_POUS = """
from p2plc import BOOL, INPUT, OUTPUT, plc_program, routine, ST

@plc_program(name="First")
class First:
    a: BOOL = INPUT(di=0)
    b: BOOL = OUTPUT(do=0)

    @routine(language=ST)
    def run(self):
        self.b = self.a

@plc_program(name="Second")
class Second:
    c: BOOL = INPUT(di=1)
    d: BOOL = OUTPUT(do=1)

    @routine(language=ST)
    def run(self):
        self.d = self.c
"""


class FakeGenerator:
    """A stand-in so the registry can be tested before any real generator exists."""

    language: ClassVar[Language] = Language.LD

    def __init__(self, fail_on: str | None = None) -> None:
        self.calls: list[str] = []
        self._fail_on = fail_on

    def emit(self, project: Project, pou: Pou) -> CompileResult[Artifact]:
        self.calls.append(pou.name)
        if pou.name == self._fail_on:
            return Err(DiagnosticSet((error("E-CAP-999", f"{pou.name} will not fit", None),)))
        return Ok(Artifact(f"{pou.name}.ld", Language.LD, f"(* {pou.name} *)"))


@pytest.fixture(autouse=True)
def _clean_registry() -> Iterator[None]:
    """Leave the registry as it was, so the real generators stay unaffected."""
    saved = dict(GENERATORS)
    yield
    GENERATORS.clear()
    GENERATORS.update(saved)


def project(source: str = PROGRAM) -> Project:
    result = compile_source(textwrap.dedent(source), "t.py")
    assert isinstance(result, Ok), result.diagnostics.items
    return result.value.project


def test_the_registry_starts_without_a_generator_for_il() -> None:
    """IL is an IR output only: no Rockwell controller accepts it."""
    assert Language.IL not in available_languages()


def test_a_registered_generator_is_returned_for_its_language() -> None:
    generator = FakeGenerator()
    register(generator)
    result = generator_for(Language.LD)
    assert isinstance(result, Ok)
    assert result.value is generator


def test_a_registered_language_appears_in_the_listing() -> None:
    register(FakeGenerator())
    assert Language.LD in available_languages()


def test_the_listing_is_sorted_by_language_name() -> None:
    register(FakeGenerator())
    listing = available_languages()
    assert list(listing) == sorted(listing, key=lambda lang: lang.value)


def test_a_language_with_no_generator_reports_a_capability_diagnostic() -> None:
    result = generator_for(Language.IL)
    assert isinstance(result, Err)
    diagnostic = result.diagnostics.errors[0]
    assert diagnostic.code == "E-CAP-001"
    assert "IL" in diagnostic.message


def test_the_capability_diagnostic_says_what_is_available() -> None:
    register(FakeGenerator())
    result = generator_for(Language.SFC)
    assert isinstance(result, Err)
    assert "LD" in (result.diagnostics.errors[0].help or "")


def test_registering_twice_replaces_the_earlier_generator() -> None:
    """A later cycle's better generator must be able to win."""
    first, second = FakeGenerator(), FakeGenerator()
    register(first)
    register(second)
    result = generator_for(Language.LD)
    assert isinstance(result, Ok)
    assert result.value is second


def test_emitting_a_project_visits_every_pou_in_order() -> None:
    generator = FakeGenerator()
    register(generator)
    result = emit_project(project(TWO_POUS), Language.LD)
    assert isinstance(result, Ok)
    assert generator.calls == ["First", "Second"]
    assert [artifact.name for artifact in result.value] == ["First.ld", "Second.ld"]


def test_an_emitted_artifact_records_its_language_and_text() -> None:
    register(FakeGenerator())
    result = emit_project(project(), Language.LD)
    assert isinstance(result, Ok)
    (artifact,) = result.value
    assert artifact.language is Language.LD
    assert artifact.text == "(* P *)"


def test_emitting_a_project_stops_at_the_first_pou_that_will_not_fit() -> None:
    """A partial build is worse than a refused one, so nothing is returned."""
    generator = FakeGenerator(fail_on="Second")
    register(generator)
    result = emit_project(project(TWO_POUS), Language.LD)
    assert isinstance(result, Err)
    assert result.diagnostics.errors[0].code == "E-CAP-999"


def test_emitting_a_project_in_an_unregistered_language_never_calls_a_generator() -> None:
    register(FakeGenerator())
    result = emit_project(project(), Language.SFC)
    assert isinstance(result, Err)
    assert result.diagnostics.errors[0].code == "E-CAP-001"
