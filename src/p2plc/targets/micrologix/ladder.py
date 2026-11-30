"""SLC/MicroLogix ASCII ladder text.

The forms are the ones Starter Lite's ASCII editor prints:

    XIC <address>       XIO <address>       OTE <address>
    ONS <storage bit>   EQU <a> <b>         RES <address>
    CTU <counter> <preset> <accum>
    TON <timer> <time-base> <preset> <accum>
    TOF <timer> <time-base> <preset> <accum>

A rung is ``SOR`` … ``EOR`` around those instructions. The operand order for a
TON is timer, time base, preset, accumulated; for a CTU it is counter, preset,
accumulated. Both were captured from Starter Lite's empty-instruction palette on
2026-11-29; the addresses in the palette are placeholders, so the allocator below
supplies real ones.

This module is deliberately only text and addresses. Mapping the IR to these
instructions is the next layer (`compile.py`); keeping the spelling here means the
mapping cannot quietly invent a second dialect.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ...ir.program import IoKind


def rung(*instructions: str) -> str:
    """One rung, wrapped the way the ASCII editor expects.

    Empty parts are ignored so a caller can build a conditional series with an
    optional input without a branch in its own code.
    """
    body = " ".join(part for part in instructions if part)
    if not body:
        raise ValueError("a rung has at least one instruction")
    return f"SOR {body} EOR"


def xic(address: str) -> str:
    """Examine if closed: the bit is the rung condition."""
    return f"XIC {address}"


def xio(address: str) -> str:
    """Examine if open: the bit is the rung condition, inverted."""
    return f"XIO {address}"


def ote(address: str) -> str:
    """Output energize: the rung condition writes the bit."""
    return f"OTE {address}"


def ons(storage: str) -> str:
    """One-shot: true for one scan on a rising edge, using ``storage``."""
    return f"ONS {storage}"


def equ(left: str, right: str) -> str:
    """Equal comparison; the rung condition is the comparison's result."""
    return f"EQU {left} {right}"


def mov(source: str, destination: str) -> str:
    """Copy one value to another. The rung condition is the move's enable."""
    return f"MOV {source} {destination}"


def res(address: str) -> str:
    """Reset a timer or counter structure."""
    return f"RES {address}"


def ctu(counter: str, preset: int, accum: int = 0) -> str:
    """Count up. The counter's done bit is ``<counter>/DN``; its count is ``.ACC``."""
    return f"CTU {counter} {preset} {accum}"


def ton(timer: str, time_base: str, preset: int, accum: int = 0) -> str:
    """Timer on-delay. ``time_base`` is ``1.0`` or ``0.01`` in Starter Lite."""
    return f"TON {timer} {time_base} {preset} {accum}"


def tof(timer: str, time_base: str, preset: int, accum: int = 0) -> str:
    """Timer off-delay, same operand order as TON."""
    return f"TOF {timer} {time_base} {preset} {accum}"


def io_address(kind: IoKind, channel: int) -> str:
    """An embedded I/O point for the 1100/1400.

    The 1100's embedded inputs and outputs are ``I:0.0/n`` and ``O:0.0/n``. Analog
    points and expansion modules are model-dependent and are not claimed here; a
    caller that reaches this with an analog kind is asking for an address this
    function cannot derive.
    """
    match kind:
        case IoKind.DI:
            return f"I:0.0/{channel}"
        case IoKind.DO:
            return f"O:0.0/{channel}"
        case _:
            raise ValueError(f"{kind} is not an embedded digital point")


@dataclass(slots=True)
class AddressBook:
    """Allocate data-table addresses in the order the program declares tags.

    Integer files start at N7 and bit files at B3 because those are the files
    RSLogix 500 projects have by default. Timers and counters get their own files
    (T4, C5). The allocator is deterministic: the same declaration order always
    produces the same addresses, which is what makes a rung listing reviewable.
    """

    bit_word: int = 3
    bit_index: int = 0
    int_word: int = 7
    int_index: int = 0
    timer_index: int = 0
    counter_index: int = 0
    _bits: dict[str, str] = field(default_factory=dict)
    _integers: dict[str, str] = field(default_factory=dict)
    _timers: dict[str, str] = field(default_factory=dict)
    _counters: dict[str, str] = field(default_factory=dict)

    def bit(self, name: str) -> str:
        """A named BOOL address, allocated once and remembered."""
        remembered = self._bits.get(name)
        if remembered is not None:
            return remembered
        address = f"B{self.bit_word}:0/{self.bit_index}"
        self.bit_index += 1
        if self.bit_index == 16:
            self.bit_index = 0
            self.bit_word += 1
        self._bits[name] = address
        return address

    def integer(self, name: str) -> str:
        """A named INT address, one word per tag."""
        remembered = self._integers.get(name)
        if remembered is not None:
            return remembered
        address = f"N{self.int_word}:{self.int_index}"
        self.int_index += 1
        if self.int_index == 256:
            self.int_index = 0
            self.int_word += 1
        self._integers[name] = address
        return address

    def timer(self, name: str) -> str:
        remembered = self._timers.get(name)
        if remembered is not None:
            return remembered
        address = f"T4:{self.timer_index}"
        self.timer_index += 1
        self._timers[name] = address
        return address

    def counter(self, name: str) -> str:
        remembered = self._counters.get(name)
        if remembered is not None:
            return remembered
        address = f"C5:{self.counter_index}"
        self.counter_index += 1
        self._counters[name] = address
        return address
