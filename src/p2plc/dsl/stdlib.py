"""The IEC 61131-3 standard function-block and function vocabulary.

Parameter lists are ordered as IEC declares them, and the frontend carries that
order into the instance's type. Outputs appear in the same list as inputs,
because IEC spells an FB instance's outputs as members of the instance
(``jam.Q``); which names are inputs and which are read-only members is decided
by ``FB_PARAM_TYPES`` and ``FB_MEMBERS``.
"""

from __future__ import annotations

from dataclasses import dataclass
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
    "RTO": ("IN", "R", "PT", "Q", "ET"),
    "CTU": ("CU", "R", "PV", "Q", "CV"),
    "CTD": ("CD", "LD", "PV", "Q", "CV"),
    "CTUD": ("CU", "CD", "R", "LD", "PV", "QU", "QD", "CV"),
    "R_TRIG": ("CLK", "Q"),
    "F_TRIG": ("CLK", "Q"),
    "SR": ("S1", "R", "Q1"),
    "RS": ("S", "R1", "Q1"),
    "PID": ("PV", "SP", "KC", "TI", "TD", "UPDATE", "REVERSE", "OUT"),
}

# Input parameter -> its IEC type. PT and PV are the only non-BOOL parameters,
# which is why they are listed rather than assumed.
FB_PARAM_TYPES: dict[str, dict[str, IecType]] = {
    "TON": {"IN": IEC_BOOL, "PT": IEC_TIME},
    "TOF": {"IN": IEC_BOOL, "PT": IEC_TIME},
    "TP": {"IN": IEC_BOOL, "PT": IEC_TIME},
    "RTO": {"IN": IEC_BOOL, "R": IEC_BOOL, "PT": IEC_TIME},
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
    "PID": {
        "PV": IEC_INT,
        "SP": IEC_INT,
        "KC": IEC_INT,
        "TI": IEC_INT,
        "TD": IEC_INT,
        "UPDATE": IEC_INT,
        "REVERSE": IEC_BOOL,
    },
}

# Output members of an instance, with their IEC types. Reading any other member
# is an error; the frontend uses this to type `jam.Q` and to reject `jam.Z`.
FB_MEMBERS: dict[str, dict[str, IecType]] = {
    "TON": {"Q": IEC_BOOL, "ET": IEC_TIME},
    "TOF": {"Q": IEC_BOOL, "ET": IEC_TIME},
    "TP": {"Q": IEC_BOOL, "ET": IEC_TIME},
    "RTO": {"Q": IEC_BOOL, "ET": IEC_TIME},
    "CTU": {"Q": IEC_BOOL, "CV": IEC_INT},
    "CTD": {"Q": IEC_BOOL, "CV": IEC_INT},
    "CTUD": {"QU": IEC_BOOL, "QD": IEC_BOOL, "CV": IEC_INT},
    "R_TRIG": {"Q": IEC_BOOL},
    "F_TRIG": {"Q": IEC_BOOL},
    "SR": {"Q1": IEC_BOOL},
    "RS": {"Q1": IEC_BOOL},
    "PID": {"OUT": IEC_INT},
}

# function name -> accepted argument counts (a floor for names in STD_EXTENSIBLE)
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
    # Rockwell MicroLogix instructions exposed as functions. MEQ is the masked
    # equality contact, SCL and SCP scale a word, MVM is a masked move, SWP swaps
    # a word's bytes, and the five conversions are word-in/word-out. The target
    # pack decides whether the processor in hand has them.
    "MEQ": (3,),
    "SCL": (3,),
    "SCP": (5,),
    "MVM": (3,),
    "SWP": (1,),
    "DCD": (1,),
    "ENC": (1,),
    "TOD": (1,),
    "FRD": (1,),
    "GCD": (1,),
    # ASR is the MicroLogix string equality contact. It is a condition rather
    # than a statement, so it takes an expression result like MEQ.
    "ASR": (2,),
}

# Standard functions with an extensible input list: the count in STD_FUNCTIONS is
# then a floor, not an exact count. IEC 61131-3 Ed. 3 Table 32 marks MAX and MIN
# extensible; the maximum is an implementation-defined parameter (Annex D).
STD_EXTENSIBLE: frozenset[str] = frozenset({"MIN", "MAX"})

@dataclass(frozen=True, slots=True)
class InstructionSpec:
    """One statement-level vendor instruction's parameters.

    ``arrays`` names the parameters that take a whole array tag rather than a
    scalar value; ``literals`` names the parameters that must be a positive
    integer literal, because the ladder backend turns them into fixed addresses.
    """

    params: tuple[str, ...]
    arrays: frozenset[str] = frozenset()
    literals: frozenset[str] = frozenset()


# The ASCII string instructions that work entirely on ST elements and words.
# Each parameter is paired with its operand kind: a STRING value, an INT value,
# a positive integer literal, or a writable tag that the instruction writes.
@dataclass(frozen=True, slots=True)
class StringSpec:
    """One ASCII string instruction's parameters and their operand kinds."""

    params: tuple[tuple[str, str], ...]


STD_STRINGS: dict[str, StringSpec] = {
    "ACI": StringSpec(
        (("source", "string"), ("destination", "int_destination"))
    ),
    "AIC": StringSpec(
        (("source", "int"), ("destination", "string_destination"))
    ),
    "ACN": StringSpec(
        (
            ("source_a", "string"),
            ("source_b", "string"),
            ("destination", "string_destination"),
        )
    ),
    "AEX": StringSpec(
        (
            ("source", "string"),
            ("index", "literal"),
            ("number", "literal"),
            ("destination", "string_destination"),
        )
    ),
    "ASC": StringSpec(
        (
            ("source", "string"),
            ("index", "literal"),
            ("search", "string"),
            ("result", "int_destination"),
        )
    ),
}


# Statement instructions, called as a bare line rather than as a value. They are
# Rockwell file instructions for the MicroLogix ladder backend; a target that
# cannot spell one refuses it by name just as it refuses a function.
STD_INSTRUCTIONS: dict[str, InstructionSpec] = {
    "COP": InstructionSpec(
        ("source", "destination", "length"),
        arrays=frozenset({"source", "destination"}),
        literals=frozenset({"length"}),
    ),
    "CPW": InstructionSpec(
        ("source", "destination", "length"),
        arrays=frozenset({"source", "destination"}),
        literals=frozenset({"length"}),
    ),
    "FLL": InstructionSpec(
        ("source", "destination", "length"),
        arrays=frozenset({"destination"}),
        literals=frozenset({"length"}),
    ),
    "SWP": InstructionSpec(
        ("source", "length"),
        arrays=frozenset({"source"}),
        literals=frozenset({"length"}),
    ),
}

@dataclass(frozen=True, slots=True)
class StackSpec:
    """A FIFO or LIFO stack instruction's direction and operands.

    A load has a scalar source and a stack array; an unload has a stack array
    and a scalar destination. The length is optional in the DSL and defaults to
    the array's declared length.
    """

    family: str
    source: bool
    destination: bool


STD_STACKS: dict[str, StackSpec] = {
    "FFL": StackSpec("FIFO", source=True, destination=False),
    "FFU": StackSpec("FIFO", source=False, destination=True),
    "LFL": StackSpec("LIFO", source=True, destination=False),
    "LFU": StackSpec("LIFO", source=False, destination=True),
}


@dataclass(frozen=True, slots=True)
class SequencerSpec:
    """One sequencer instruction's step limit on a MicroLogix controller."""

    length_limit: int


STD_SEQUENCERS: dict[str, SequencerSpec] = {
    "SQO": SequencerSpec(104),
    "SQC": SequencerSpec(255),
    "SQL": SequencerSpec(104),
}

# Bit-shift instructions: the direction each one shifts a BOOL array.
STD_SHIFTS: dict[str, str] = {"BSL": "left", "BSR": "right"}


@dataclass(frozen=True, slots=True)
class ControlSpec:
    """A program-control instruction's single parameter, if it has one."""

    parameter: str | None


STD_CONTROLS: dict[str, ControlSpec] = {
    "SUS": ControlSpec("suspend_id"),
    "TND": ControlSpec(None),
    "REF": ControlSpec(None),
}

# Interrupt-control instructions. Each takes a decimal mask whose bits select
# the interrupt types; bits 7-15 are reserved and must be zero.
STD_INTERRUPTS: frozenset[str] = frozenset({"UID", "UIE", "UIF"})

# Service Communications takes a channel-select mask: bit 0 is the RS-232
# channel, bit 1 the Ethernet channel. Bits 2-15 are reserved.
STD_SERVICE: frozenset[str] = frozenset({"SVC"})

# Selectable Timed Start sets the STI setpoint in milliseconds; 0 disables it.
STD_STI: frozenset[str] = frozenset({"STS"})

# Label and jump instructions. The DSL only accepts forward jumps, so a
# program's worst-case scan time stays bounded like every other construct.
STD_JUMPS: frozenset[str] = frozenset({"JMP", "LBL"})

# The controller instructions with no DSL form yet. Naming them here means a
# program gets a targeted refusal with the reason, rather than the generic
# "unknown function"; a target's capability table carries the same names so
# `p2plc targets` does not silently omit them either.
_ASCII_REFUSAL = (
    "the serial-channel ASCII instructions need channel configuration and "
    "ASCII control blocks, which this DSL does not model. The string-only "
    "instructions ACI, AIC, ACN, AEX, ASC and ASR are available."
)
_CONFIG_REFUSAL = (
    "this instruction needs a configuration or function file that this DSL "
    "does not model."
)

# Immediate-I/O instructions for the embedded I/O word. The DSL exposes the
# embedded slot only; a later slice can add slot and length operands.
STD_IO: frozenset[str] = frozenset({"IIM", "IOM"})

# MCR is a paired zone instruction: a start with a BOOL enable and an
# unconditional end.
STD_MCR: frozenset[str] = frozenset({"MCR"})

STD_JSR: frozenset[str] = frozenset({"JSR"})

REFUSED_INSTRUCTIONS: dict[str, str] = {
    "MSG": _CONFIG_REFUSAL,
    "RCP": _CONFIG_REFUSAL,
    "DLG": _CONFIG_REFUSAL,
    "LCD": _CONFIG_REFUSAL,
    "RTA": _CONFIG_REFUSAL,
    "HSL": _CONFIG_REFUSAL,
    "RAC": _CONFIG_REFUSAL,
    "HSC": _CONFIG_REFUSAL,
    "PTO": _CONFIG_REFUSAL,
    "PWM": _CONFIG_REFUSAL,
    "STI": _CONFIG_REFUSAL,
    "EII": _CONFIG_REFUSAL,
    "SBR": "SBR is emitted by the compiler around a subroutine file; the DSL exposes JSR only.",
    "RET": "RET is emitted by the compiler at the end of a subroutine file; JSR is its call form.",
    "END": "the ladder artifact ends at its last rung; an explicit END is not needed.",
    "OSR": "use R_TRIG; this pack emits ONS for the rising-edge one-shot.",
    "OSF": "use F_TRIG; this pack emits ONS for the falling-edge one-shot.",
    **{
        name: _ASCII_REFUSAL
        for name in ("ABL", "ACB", "ACL", "AHL", "ARD", "ARL", "AWA", "AWT")
    },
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
    "MEQ": IEC_BOOL,
    "SCL": IEC_INT,
    "SCP": IEC_INT,
    "MVM": IEC_INT,
    "SWP": IEC_INT,
    "DCD": IEC_INT,
    "ENC": IEC_INT,
    "TOD": IEC_INT,
    "FRD": IEC_INT,
    "GCD": IEC_INT,
    "ASR": IEC_BOOL,
    # ABS, SQRT, MIN and MAX take their result type from their operands, which
    # must share one type. SEL and LIMIT do not take it from their first
    # argument (SEL's is the BOOL selector G), so those six are absent here
    # deliberately rather than pinned. The vendor instructions above pin their
    # results because each has one fixed result type.
}
