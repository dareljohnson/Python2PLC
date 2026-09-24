"""The target value types, and the invariants they hold."""

from dataclasses import FrozenInstanceError, replace

import pytest

from p2plc.ir.program import Language
from p2plc.ir.types import IEC_BOOL, IEC_INT
from p2plc.targets.base import Capabilities, ControllerFacts, IoModel


def test_capabilities_is_frozen_and_compares_by_value() -> None:
    """Frozen by behaviour, equal by value — the two properties this type is for.

    Not hashable, and deliberately not claimed to be: `refusals` is a `Mapping`,
    so a derived `__hash__` hashes a dict and raises. Nothing in this cycle puts
    a `Capabilities` in a set or in a dict key, so the property is a test's
    assumption rather than a design requirement; the day something needs it, the
    honest place to decide that is the field's own type, not this test.
    """
    caps = Capabilities(
        languages=frozenset({Language.ST}),
        types=frozenset({IEC_BOOL, IEC_INT}),
        time_base_ns=1_000_000,
        io_model=IoModel.TAG_BASED,
        supports_retain=True,
        vendor_packs=frozenset(),
        blocks=frozenset({"TON"}),
        functions=frozenset({"ABS"}),
        refusals={},
        unspellable_literals=frozenset(),
        time_limit_ns=2_147_483_647 * 1_000_000,
    )
    assert caps.time_base_ns == 1_000_000
    with pytest.raises(FrozenInstanceError):
        caps.time_base_ns = 2_000_000  # type: ignore[misc]
    # A second instance carrying the same field values is equal — a *new* object,
    # so this is equality by value and not by identity — and one field changed is
    # not equal. `replace` is how both are built from one construction, which is
    # also what keeps this test in step with `Capabilities` gaining a field.
    assert replace(caps) == caps
    assert replace(caps, time_base_ns=2_000_000) != caps


def test_controller_facts_defaults_to_no_processor() -> None:
    """A fact we cannot derive and must not invent starts absent."""
    assert ControllerFacts().processor is None
    assert ControllerFacts(processor="1769-L33ER").processor == "1769-L33ER"
