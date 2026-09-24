"""Python names for the vocabulary, so a reader can see what a program may use.

The frontend reads a program's ``from p2plc import TON`` line syntactically and
never imports it. That is a deliberate property of the compiler — see
``dsl/__init__.py`` — and it leaves one gap: an editor or ``mypy`` looking at a
program's source cannot resolve a name that only exists in a table.

So this module binds them. Every block name becomes a class carrying its
parameters and members as annotations, and every standard function becomes a
callable — the shapes the tables already describe, so there is one definition and
not two.

**None of it runs.** Every object here raises if it is called. A block instance
in a real program is a piece of controller state with a scan between writes,
which is not something a Python call can be; a value returned from here would be
a plausible number that means nothing, and a plausible wrong number is worse than
a refusal. ``vocabulary.pyi`` is the half an editor actually reads, and this
module exists so that the import resolves at all.
"""

from __future__ import annotations

from typing import Any

from .stdlib import FB_MEMBERS, FB_PARAM_TYPES, FB_PARAMS, STD_FUNCTIONS

_REFUSAL = (
    "{name} is vocabulary, not a runtime object: a PLC-Python program is translated, "
    "never executed, and this binding exists so that `from p2plc import {name}` "
    "resolves for an editor. It is never executed."
)


def _refuse(name: str) -> Any:
    def refuse(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError(_REFUSAL.format(name=name))

    refuse.__name__ = name
    return refuse


def _block_class(name: str) -> type:
    """One block as a class: its parameters and members as annotations.

    A class rather than a function because that is how a program uses it —
    ``on_delay: TON = TIMER(preset=...)`` is an annotation, so ``TON`` has to be
    something a type checker will accept in that position.
    """
    annotations = {
        parameter: FB_PARAM_TYPES.get(name, {}).get(parameter)
        for parameter in FB_PARAMS[name]
    }
    annotations.update(FB_MEMBERS.get(name, {}))
    namespace = {
        "__annotations__": annotations,
        "__doc__": f"The {name} block. Vocabulary; never executed.",
        "__call__": _refuse(name),
        "__init__": _refuse(name),
    }
    return type(name, (), namespace)


BLOCK_NAMES: tuple[str, ...] = tuple(FB_PARAMS)
FUNCTION_NAMES: tuple[str, ...] = tuple(STD_FUNCTIONS)

_BLOCKS: dict[str, type] = {name: _block_class(name) for name in BLOCK_NAMES}
_FUNCTIONS: dict[str, Any] = {
    name: _refuse(name) for name in FUNCTION_NAMES
}


def block(name: str) -> type:
    """The class bound to a block name. ``KeyError`` for a name not in the
    vocabulary: inventing one would let a typo resolve here and fail later with a
    message about a different thing."""
    return _BLOCKS[name]


def function(name: str) -> Any:
    """The callable bound to a standard function name."""
    return _FUNCTIONS[name]


# Bind each name as a real module attribute. Written as a loop rather than
# eighteen assignments so that the vocabulary's tables stay the single source of
# truth: a name added to FB_PARAMS appears here without an edit.
globals().update(_BLOCKS)
globals().update(_FUNCTIONS)

__all__ = [*BLOCK_NAMES, *FUNCTION_NAMES, "BLOCK_NAMES", "FUNCTION_NAMES", "block", "function"]
