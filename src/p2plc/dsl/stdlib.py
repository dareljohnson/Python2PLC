"""The IEC 61131-3 standard function-block and function vocabulary.

Parameter lists are ordered as IEC declares them. Outputs appear in the same
list as inputs, because IEC spells an FB instance's outputs as members of the
instance (``jam.Q``); the frontend distinguishes them by position in this table
only when validating invocation arguments, and treats the trailing names as
read-only members.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..ir.types import (
    IEC_BOOL,
    IEC_DINT,
    IEC_INT,
    IEC_LINT,
    IEC_LREAL,
    IEC_REAL,
    IEC_SINT,
    IEC_TIME,
)

if TYPE_CHECKING:
    from ..ir.types import IecType

# name -> (inputs..., outputs...)
FB_PARAMS: dict[str, tuple[str, ...]] = {
    "TON": ("IN", "PT", "Q", "ET"),
    "TOF": ("IN", "PT", "Q", "ET"),
    "TP": ("IN", "PT", "Q", "ET"),
    "CTU": ("CU", "R", "PV", "Q", "CV"),
    "CTD": ("CD", "LD", "PV", "Q", "CV"),
    "CTUD": ("CU", "CD", "R", "LD", "PV", "QU", "QD", "CV"),
    "R_TRIG": ("CLK", "Q"),
    "F_TRIG": ("CLK", "Q"),
    "SR": ("S1", "R", "Q"),
    "RS": ("S", "R1", "Q"),
}

# Input parameter -> its IEC type. PT and PV are the only non-BOOL parameters,
# which is why they are listed rather than assumed.
FB_PARAM_TYPES: dict[str, dict[str, IecType]] = {
    "TON": {"IN": IEC_BOOL, "PT": IEC_TIME},
    "TOF": {"IN": IEC_BOOL, "PT": IEC_TIME},
    "TP": {"IN": IEC_BOOL, "PT": IEC_TIME},
    "CTU": {"CU": IEC_BOOL, "R": IEC_BOOL, "PV": IEC_INT},
    "CTD": {"CD": IEC_BOOL, "LD": IEC_BOOL, "PV": IEC_INT},
    "CTUD": {
        "CU": IEC_BOOL,
        "CD": IEC_BOOL,
        "R": IEC_BOOL,
        "LD": IEC_BOOL,
        "PV": IEC_INT,
    },
    "R_TRIG": {"CLK": IEC_BOOL},
    "F_TRIG": {"CLK": IEC_BOOL},
    "SR": {"S1": IEC_BOOL, "R": IEC_BOOL},
    "RS": {"S": IEC_BOOL, "R1": IEC_BOOL},
}

# Output members of an instance, with their IEC types. Reading any other member
# is an error; the frontend uses this to type `jam.Q` and to reject `jam.Z`.
FB_MEMBERS: dict[str, dict[str, IecType]] = {
    "TON": {"Q": IEC_BOOL, "ET": IEC_TIME},
    "TOF": {"Q": IEC_BOOL, "ET": IEC_TIME},
    "TP": {"Q": IEC_BOOL, "ET": IEC_TIME},
    "CTU": {"Q": IEC_BOOL, "CV": IEC_INT},
    "CTD": {"Q": IEC_BOOL, "CV": IEC_INT},
    "CTUD": {"QU": IEC_BOOL, "QD": IEC_BOOL, "CV": IEC_INT},
    "R_TRIG": {"Q": IEC_BOOL},
    "F_TRIG": {"Q": IEC_BOOL},
    "SR": {"Q": IEC_BOOL},
    "RS": {"Q": IEC_BOOL},
}

# function name -> accepted argument counts
STD_FUNCTIONS: dict[str, tuple[int, ...]] = {
    "TO_INT": (1,),
    "TO_DINT": (1,),
    "TO_LINT": (1,),
    "TO_SINT": (1,),
    "TO_REAL": (1,),
    "TO_LREAL": (1,),
    "ABS": (1,),
    "SQRT": (1,),
    "MIN": (2,),
    "MAX": (2,),
    "LIMIT": (3,),
    "SEL": (3,),
}

# The IEC result type of each standard function. Conversions are listed
# explicitly because their result type is not a function of their argument.
STD_FUNCTION_RESULTS: dict[str, IecType] = {
    "TO_INT": IEC_INT,
    "TO_DINT": IEC_DINT,
    "TO_LINT": IEC_LINT,
    "TO_SINT": IEC_SINT,
    "TO_REAL": IEC_REAL,
    "TO_LREAL": IEC_LREAL,
    # ABS, SQRT, MIN, MAX, LIMIT and SEL take their result type from the
    # first argument; they are absent here deliberately.
}
