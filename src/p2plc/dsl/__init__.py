"""The Python2PLC DSL vocabulary — the "custom Python libraries" users import.

This module defines names. It performs no translation, and the frontend never
executes it: everything here exists so the vocabulary has one definition and so
an editor, ``mypy`` or a plain ``python my_program.py`` can resolve it.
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
