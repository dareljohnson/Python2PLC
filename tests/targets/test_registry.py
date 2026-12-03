"""The target registry: a missing target is a diagnostic, not an exception."""

from collections.abc import Mapping

from p2plc.diagnostics import DiagnosticSet, Err, Ok
from p2plc.generators.base import Artifact
from p2plc.generators.dialect import IEC, Dialect
from p2plc.ir.program import Language, Project
from p2plc.targets import TARGETS, available_targets, register, target_for
from p2plc.targets.base import Capabilities, ControllerFacts, IoModel


class Stub:
    """A target that writes nothing, for testing the registry and nothing else."""

    def __init__(self, name: str = "stub") -> None:
        self.name = name
        self.uses_texts = True
        self.capabilities = Capabilities(
            languages=frozenset({Language.ST}),
            types=frozenset(),
            time_base_ns=1_000_000,
            io_model=IoModel.TAG_BASED,
            supports_retain=True,
            vendor_packs=frozenset(),
            blocks=frozenset(),
            functions=frozenset(),
            refusals={},
            unspellable_literals=frozenset(),
            time_limit_ns=None,
        )
        # Annotated, and not as a matter of style: `Target.dialect` is a Protocol
        # variable member, which is invariant, so an unannotated assignment infers
        # `IecDialect` — the concrete class `IEC` happens to be — and every call
        # that hands this stub to `register` or `negotiate` becomes an `arg-type`
        # error against `Target` (13 of them in Task 7's own file). The annotation
        # is what makes the member's type the protocol's.
        self.dialect: Dialect = IEC

    def identifier(self, raw: str) -> str:
        return raw

    def validate(self, project: Project) -> DiagnosticSet:
        return DiagnosticSet()

    def write(
        self,
        project: Project,
        texts: Mapping[tuple[str, str], str],
        facts: ControllerFacts,
    ) -> Artifact:
        """Writes nothing: the registry tests never build a document.

        The three annotations are `Target.write`'s, copied from the protocol
        rather than loosened: `register` takes a `Target`, so mypy checks this
        class against that protocol at every call below.
        """
        return Artifact(f"{project.name}.txt", Language.ST, "")


def test_an_unknown_target_lists_the_ones_there_are() -> None:
    result = target_for("no-such-controller")
    assert isinstance(result, Err)
    diagnostic = result.diagnostics.items[0]
    assert diagnostic.code == "E-CAP-004"
    assert "no-such-controller" in diagnostic.message
    assert diagnostic.help is not None
    for name in available_targets():
        assert name in diagnostic.help


def test_registration_replaces_rather_than_refuses() -> None:
    """A later cycle's better target wins without a migration step, as generators do."""
    first, second = Stub(), Stub()
    register(first)
    register(second)
    found = target_for("stub")
    assert isinstance(found, Ok)
    assert found.value is second
    del TARGETS["stub"]


def test_available_targets_is_sorted() -> None:
    """Sorted by name, not by insertion order — those two orders differ here.

    Registering out of order is what makes this falsifiable: `available_targets`
    returning `tuple(TARGETS)` would satisfy the brief's original assertion (a
    tuple always equals its own sort) and fails the first line below. The
    assertions name only these two stubs rather than the whole registry, so
    Task 11 registering `L5X` into this same module cannot break this test.
    """
    register(Stub("zeta"))
    register(Stub("alpha"))
    try:
        names = available_targets()
        assert names == tuple(sorted(names))
        assert "alpha" in names and "zeta" in names
    finally:
        del TARGETS["zeta"]
        del TARGETS["alpha"]
