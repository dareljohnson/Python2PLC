"""The Python2PLC DSL vocabulary — the "custom Python libraries" users import.

This module defines names. It performs no translation, and the frontend never
executes it: everything here exists so the vocabulary has one definition, and so
the names resolve.

A program's ``from p2plc import BOOL`` line is *parsed* by the frontend, never
imported by Python: the frontend reads a program's import syntactically, so that a
PLC-Python file is a description of a program rather than a program with
controller side effects. The names resolve all the same — the types, the
constructors, the decorators and the languages, and the block and function names
that ``vocabulary.py`` binds. For a type checker those block and function names are
declared in ``vocabulary.pyi``, which it reads for ``p2plc.dsl.vocabulary``; the
loop below is a loop, and no checker follows one. None of them executes: the
vocabulary's blocks and functions raise if they are called, and the tables in
``stdlib.py`` remain the single definition the frontend checks against.
"""

from . import vocabulary as _vocabulary
from .decorators import FBD, IL, LD, SFC, ST, plc_program, routine
from .io import INPUT, INTERNAL, OUTPUT, RETAIN, TagSpec
from .stdlib import (
    FB_MEMBERS,
    FB_PARAM_TYPES,
    FB_PARAMS,
    REFUSED_INSTRUCTIONS,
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
    STD_STRINGS,
)
from .types import (
    ARRAY,
    BOOL,
    COUNTER,
    DINT,
    INSTANCE,
    INT,
    LINT,
    LREAL,
    REAL,
    SINT,
    STRING,
    TIME,
    TIMER,
    TYPE_BY_NAME,
    UDINT,
    UINT,
    ULINT,
    USINT,
    CounterSpec,
    InstanceSpec,
    TimerSpec,
)

__all__ = [
    "ARRAY",
    "BOOL",
    "COUNTER",
    "DINT",
    "FBD",
    "FB_MEMBERS",
    "FB_PARAMS",
    "FB_PARAM_TYPES",
    "IL",
    "INPUT",
    "INSTANCE",
    "INT",
    "INTERNAL",
    "LD",
    "LINT",
    "LREAL",
    "OUTPUT",
    "REAL",
    "REFUSED_INSTRUCTIONS",
    "RETAIN",
    "SFC",
    "SINT",
    "ST",
    "STD_CONTROLS",
    "STD_EXTENSIBLE",
    "STD_FUNCTIONS",
    "STD_FUNCTION_RESULTS",
    "STD_INSTRUCTIONS",
    "STD_INTERRUPTS",
    "STD_IO",
    "STD_JSR",
    "STD_JUMPS",
    "STD_MCR",
    "STD_SEQUENCERS",
    "STD_SERVICE",
    "STD_SHIFTS",
    "STD_STACKS",
    "STD_STI",
    "STD_STRINGS",
    "STRING",
    "TIME",
    "TIMER",
    "TYPE_BY_NAME",
    "UDINT",
    "UINT",
    "ULINT",
    "USINT",
    "CounterSpec",
    "InstanceSpec",
    "TagSpec",
    "TimerSpec",
    "plc_program",
    "routine",
]

# The names themselves, bound here too, so that `dsl.__all__` is the whole list a
# reader can import from either module. The loop is what keeps the tables the one
# definition: a name added to `FB_PARAMS` appears in both without a second edit.
for _name in _vocabulary.__all__:
    globals()[_name] = getattr(_vocabulary, _name)
__all__ = [*__all__, *_vocabulary.__all__]
