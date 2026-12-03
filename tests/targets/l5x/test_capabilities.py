"""The pack's capability table: what it promises, and what it refuses by name.

The completeness test here is local to the pack. Task 15 widens it to the whole
DSL vocabulary, which is the form §13.5 asks for; this one fails first and
closer to the table when a name is forgotten.
"""

from p2plc.dsl.stdlib import (
    FB_PARAMS,
    REFUSED_INSTRUCTIONS,
    STD_CONTROLS,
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
    STD_STRINGS,
)
from p2plc.ir.program import Language
from p2plc.ir.types import IEC_BOOL, IEC_DINT, IEC_TIME
from p2plc.targets.base import IoModel
from p2plc.targets.l5x.capabilities import CAPABILITIES, REFUSALS

EXPRESSED = (
    CAPABILITIES.blocks | CAPABILITIES.functions | CAPABILITIES.instructions
)


def test_a_name_is_either_expressed_or_refused() -> None:
    """No name may be silently absent: the negotiation would then say nothing at
    all about a block the program calls, and silence reads as permission."""
    missing = sorted(
        (
            set(FB_PARAMS)
            | set(STD_FUNCTIONS)
            | set(STD_INSTRUCTIONS)
            | set(STD_STRINGS)
            | set(STD_STACKS)
            | set(STD_SEQUENCERS)
            | set(STD_SERVICE)
            | set(STD_SHIFTS)
            | set(STD_CONTROLS)
            | set(STD_INTERRUPTS)
            | set(STD_STI)
            | set(STD_JUMPS)
            | set(REFUSED_INSTRUCTIONS)
            | set(STD_IO)
            | set(STD_JSR)
            | set(STD_MCR)
        )
        - EXPRESSED
        - set(REFUSALS)
    )
    assert not missing, f"neither expressible nor refused: {missing}"


def test_every_refusal_says_why() -> None:
    """A refusal without a reason is indistinguishable from an oversight."""
    for name, reason in REFUSALS.items():
        assert len(reason.strip()) > 20, f"{name}'s reason helps nobody: {reason!r}"


def test_a_refused_name_is_not_also_claimed() -> None:
    """The two tables are complements, not opinions that get to disagree."""
    assert not (set(REFUSALS) & EXPRESSED)


def test_the_pack_accepts_only_what_it_emits() -> None:
    """The artifact's text is ST, so any other language is refused at §10's
    `E-CAP-002` before a file exists."""
    assert CAPABILITIES.languages == frozenset({Language.ST})


def test_the_declared_types_include_the_ones_the_writer_writes() -> None:
    assert IEC_BOOL in CAPABILITIES.types
    assert IEC_DINT in CAPABILITIES.types


def test_time_is_not_a_declared_type() -> None:
    """Logix has no `TIME` tag; `W-CAP-012` is the warning that says so out loud
    when a program declares one."""
    assert IEC_TIME not in CAPABILITIES.types


def test_the_time_base_is_the_millisecond_a_preset_counts() -> None:
    """§7: a Logix preset is a DINT count of milliseconds."""
    assert CAPABILITIES.time_base_ns == 1_000_000


def test_a_duration_past_dint_milliseconds_is_out_of_range() -> None:
    """§10's third row: 2 147 483 647 ms, about 24.9 days."""
    assert CAPABILITIES.time_limit_ns == 2_147_483_647 * 1_000_000


def test_io_is_tag_based_so_an_unbound_tag_is_a_warning() -> None:
    """§9: the module path an alias would need is not derivable, so the pack
    emits the tag unbound and says so with `W-CAP-013`."""
    assert CAPABILITIES.io_model is IoModel.TAG_BASED


def test_the_pack_has_no_vendor_packs() -> None:
    """`vendor_packs` names packs layered on this target; there are none yet."""
    assert CAPABILITIES.vendor_packs == frozenset()
