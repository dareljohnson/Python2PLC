"""The Python2PLC DSL vocabulary — the "custom Python libraries" users import.

This module defines names. It performs no translation, and the frontend never
executes it: everything here exists so the vocabulary has one definition, and so
the names resolve for an editor or ``mypy`` reading this module.

A program's ``from p2plc import BOOL`` line is *parsed* by the frontend and never
imported by Python: this package does not re-export the vocabulary, so that
spelling is an ``ImportError`` under a real interpreter. Import ``p2plc.dsl`` for
the names it binds — the types, the constructors, the decorators and the
languages; the block and function names are table entries here rather than Python
names, so ``from p2plc.dsl import TON`` is an ``ImportError`` too, and they exist
only inside a program's source, where the frontend reads them syntactically.
"""

from .decorators import FBD, IL, LD, SFC, ST, plc_program, routine
from .io import INPUT, INTERNAL, OUTPUT, RETAIN, TagSpec
from .stdlib import (
    FB_MEMBERS,
    FB_PARAM_TYPES,
    FB_PARAMS,
    STD_EXTENSIBLE,
    STD_FUNCTION_RESULTS,
    STD_FUNCTIONS,
)
from .types import (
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
    "RETAIN",
    "SFC",
    "SINT",
    "ST",
    "STD_EXTENSIBLE",
    "STD_FUNCTIONS",
    "STD_FUNCTION_RESULTS",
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
