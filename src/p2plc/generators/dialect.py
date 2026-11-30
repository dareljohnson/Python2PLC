"""How a target spells Structured Text.

The IR is one thing and the text is another, and the two targets this project
knows disagree about a handful of spellings: how an FB instance is invoked, what
its members are called, how a TIME is written, whether a name is legal as it
stands. Everything else — IF, assignment, arithmetic, comparisons — is shared,
and stays in the traversal.

This module holds the abstraction and its IEC implementation and no logic of its
own: the protocol has no bodies, and `IecDialect` delegates to the same functions
the generator used before the abstraction existed, which is what keeps the corpus
goldens pinned. `targets/l5x/dialect.py` is the other implementation, and is the
only reason this exists.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from ..ir.program import CounterPreset, InitialValue, TimerPreset

# Time units, largest first, so an IEC TIME literal decomposes by division.
UNITS: tuple[tuple[str, int], ...] = (
    ("d", 86_400_000_000_000),
    ("h", 3_600_000_000_000),
    ("m", 60_000_000_000),
    ("s", 1_000_000_000),
    ("ms", 1_000_000),
    ("us", 1_000),
    ("ns", 1),
)


def format_time(ns: int) -> str:
    """An IEC TIME literal, in the largest units that divide evenly.

    ``T#5s`` and ``T#1s500ms`` rather than ``T#1.5s``: the decimal form is legal
    IEC but not universally parsed, and the compound form always is.
    """
    if ns == 0:
        return "T#0s"
    sign = "-" if ns < 0 else ""
    remaining = abs(ns)
    parts: list[str] = []
    for suffix, size in UNITS:
        if remaining >= size:
            count, remaining = divmod(remaining, size)
            parts.append(f"{count}{suffix}")
    return f"{sign}T#{''.join(parts)}"


def comment(text: str) -> str:
    """An IEC comment.

    IEC comments do not nest, so an embedded ``(*`` or ``*)`` would end the
    comment early and leave a broken file behind it. A space goes into each, so
    the text survives intact and the comment cannot be escaped out of.
    """
    safe = text.replace("(*", "( *").replace("*)", "* )")
    return f"(* {safe} *)"


def string_literal(value: str) -> str:
    """An IEC STRING literal.

    IEC escapes with ``$`` rather than a backslash, so a backslash in the source
    stays a backslash and a quote becomes ``$'``.
    """
    return "'" + value.replace("$", "$$").replace("'", "$'") + "'"


def literal(value: bool | int | float | str) -> str:
    """A literal in IEC spelling.

    ``repr`` for floats, so 1.0 stays ``1.0``: an IEC parser reads a bare ``1``
    as an integer literal and would narrow or reject it.
    """
    match value:
        case bool():
            return "TRUE" if value else "FALSE"
        case str():
            return string_literal(value)
        case float():
            return repr(value)
        case int():
            return str(value)
    raise AssertionError(f"unhandled literal {value!r}")


class Dialect(Protocol):
    """How one target spells the parts of Structured Text that differ.

    ``function`` takes the *IEC* name of the call — ``INT_TO_DINT``, ``ABS``,
    ``LIMIT`` — because that spelling already carries both of a conversion's
    types, which is the part the traversal had to work out and the part a target
    only has to re-spell.

    ``member`` takes the FB's name alongside the instance, because what a member
    is called depends on the instance's kind: Logix spells a timer's output
    differently from a counter's. A member of something that is not an FB
    instance — a nested structure, an array element — arrives with an empty
    ``fb_name``.
    """

    def name(self, raw: str) -> str:
        """A declared name, as this target spells it. Identity is a valid answer."""
        ...

    def literal(self, value: bool | int | float | str) -> str:
        """A literal value."""
        ...

    def time_literal(self, ns: int) -> str:
        """A duration, in nanoseconds."""
        ...

    def function(self, iec_name: str, args: Sequence[str]) -> str:
        """A standard function or conversion call, its arguments already rendered."""
        ...

    def invoke(self, fb_name: str, instance: str, args: Sequence[tuple[str, str]]) -> str:
        """A call of one FB instance: each argument's name, and its rendered value."""
        ...

    def prologue(
        self, fb_name: str, instance: str, initial: InitialValue | None
    ) -> str | None:
        """A statement to emit before a call, or ``None`` when the target needs none.

        A declaration's preset is not always a call operand. IEC carries it in
        the instance's declaration; Logix's function-block instructions take the
        preset as a *member* assigned before the instruction runs. This is the
        one place the traversal asks a target where the declaration's value goes,
        so neither the declaration renderer nor the call renderer has to know a
        target's shape.
        """
        ...

    def member(self, fb_name: str, instance: str, member: str) -> str:
        """A read of one member of an FB instance."""
        ...

    def comment(self, text: str) -> str:
        """A comment."""
        ...


class IecDialect:
    """IEC 61131-3 as this project has always emitted it.

    Every method delegates to this module's own functions rather than
    reimplementing them, so the corpus's `.st` goldens cannot move: this is the
    behaviour the generator had before the protocol existed, and the goldens are
    the proof.

    (``literal`` in the method below is the module-level function of the same
    name: the names collide on purpose, because the method *is* that function's
    spelling.)
    """

    def name(self, raw: str) -> str:
        return raw

    def literal(self, value: bool | int | float | str) -> str:
        return literal(value)

    def time_literal(self, ns: int) -> str:
        return format_time(ns)

    def function(self, iec_name: str, args: Sequence[str]) -> str:
        return f"{iec_name}({', '.join(args)})"

    def invoke(self, fb_name: str, instance: str, args: Sequence[tuple[str, str]]) -> str:
        passed = ", ".join(f"{name} := {value}" for name, value in args)
        return f"{instance}({passed})"

    def prologue(
        self, fb_name: str, instance: str, initial: InitialValue | None
    ) -> str | None:
        """The declaration's preset, assigned before the call that uses it.

        IEC keeps an FB instance's inputs between scans, but a preset declared on
        the tag is not a declaration initialiser: `PT` and `PV` have to be set
        somewhere or the instance runs on zero. The declaration's comment records
        the value for a reader; this assignment is what makes the emitted program
        do what the Python program does.
        """
        match initial:
            case TimerPreset(ns=ns) if fb_name in ("TON", "TOF", "TP"):
                return f"{instance}.PT := {format_time(ns)}"
            case CounterPreset(value=value) if fb_name in ("CTU", "CTD", "CTUD"):
                return f"{instance}.PV := {value}"
            case _:
                return None

    def member(self, fb_name: str, instance: str, member: str) -> str:
        return f"{instance}.{member}"

    def comment(self, text: str) -> str:
        return comment(text)


# One shared instance: the dialect is stateless, so a registry of them would be a
# registry of the same thing.
IEC = IecDialect()
