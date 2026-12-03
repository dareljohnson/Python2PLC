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


def otl(address: str) -> str:
    """Output latch: set the bit, leaving it set after the rung goes false."""
    return f"OTL {address}"


def otu(address: str) -> str:
    """Output unlatch: clear the bit, leaving it clear after the rung goes false."""
    return f"OTU {address}"


def equ(left: str, right: str) -> str:
    """Equal comparison; the rung condition is the comparison's result."""
    return f"EQU {left} {right}"


def mov(source: str, destination: str) -> str:
    """Copy one value to another. The rung condition is the move's enable."""
    return f"MOV {source} {destination}"


def absolute(source: str, destination: str) -> str:
    """Absolute value of one word into a destination."""
    return f"ABS {source} {destination}"


def negate(source: str, destination: str) -> str:
    """Change the sign of one word into a destination."""
    return f"NEG {source} {destination}"


def square_root(source: str, destination: str) -> str:
    """Integer square root of one word into a destination."""
    return f"SQR {source} {destination}"


def add(source_a: str, source_b: str, destination: str) -> str:
    """Add two words into a destination."""
    return f"ADD {source_a} {source_b} {destination}"


def sub(source_a: str, source_b: str, destination: str) -> str:
    """Subtract source B from source A into a destination."""
    return f"SUB {source_a} {source_b} {destination}"


def mul(source_a: str, source_b: str, destination: str) -> str:
    """Multiply two words into a destination."""
    return f"MUL {source_a} {source_b} {destination}"


def div(source_a: str, source_b: str, destination: str) -> str:
    """Divide source A by source B; the quotient goes to the destination."""
    return f"DIV {source_a} {source_b} {destination}"


def res(address: str) -> str:
    """Reset a timer or counter structure."""
    return f"RES {address}"


def ctu(counter: str, preset: int, accum: int = 0) -> str:
    """Count up. The counter's done bit is ``<counter>/DN``; its count is ``.ACC``."""
    return f"CTU {counter} {preset} {accum}"


def ctd(counter: str, preset: int, accum: int = 0) -> str:
    """Count down. The done bit is ``<counter>/DN``; its count is ``.ACC``."""
    return f"CTD {counter} {preset} {accum}"


def pid(control_block: str, process_variable: str, control_variable: str) -> str:
    """The SLC PID instruction: control block, PV address, CV address."""
    return f"PID {control_block} {process_variable} {control_variable}"


def ton(timer: str, time_base: str, preset: int, accum: int = 0) -> str:
    """Timer on-delay. ``time_base`` is ``1.0`` or ``0.01`` in Starter Lite."""
    return f"TON {timer} {time_base} {preset} {accum}"


def tof(timer: str, time_base: str, preset: int, accum: int = 0) -> str:
    """Timer off-delay, same operand order as TON."""
    return f"TOF {timer} {time_base} {preset} {accum}"


def rto(timer: str, time_base: str, preset: int, accum: int = 0) -> str:
    """Retentive timer on-delay, same operand order as TON; RES clears it."""
    return f"RTO {timer} {time_base} {preset} {accum}"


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


@dataclass(frozen=True, slots=True)
class DataFile:
    """One data file the rungs address, and its minimum element count."""

    address: str
    size: int


@dataclass(frozen=True, slots=True)
class SubroutineFile:
    """One subroutine program file: LAD 3 and up, with SBR/body/RET."""

    number: int
    name: str
    rungs: tuple[str, ...]


@dataclass(slots=True)
class AddressBook:
    """Allocate data-table addresses in the order the program declares tags.

    A new ML1100 project has files 0-8 in use (O, I, S, B3, T4, C5, R6, N7, F8),
    so B3 and N7 grow to 256 elements before a new file is needed; new files take
    the next free number from 9 upward. The allocator is deterministic: the same
    declaration order always produces the same addresses, which is what makes a
    rung listing reviewable.
    """

    bit_file: int = 3
    bit_word: int = 0
    bit_index: int = 0
    int_file: int = 7
    int_index: int = 0
    # ST files may only be numbered 9 to 255, so the first string allocation
    # takes the next free file; 0 means no ST file has been opened yet.
    string_file: int = 0
    string_index: int = 0
    timer_index: int = 0
    counter_index: int = 0
    control_index: int = 0
    next_file: int = 9
    _bits: dict[str, str] = field(default_factory=dict)
    _integers: dict[str, str] = field(default_factory=dict)
    _timers: dict[str, str] = field(default_factory=dict)
    _counters: dict[str, str] = field(default_factory=dict)
    _bit_sizes: dict[int, int] = field(default_factory=dict)
    _int_sizes: dict[int, int] = field(default_factory=dict)
    _pid_sizes: dict[int, int] = field(default_factory=dict)
    _arrays: dict[str, tuple[str, ...]] = field(default_factory=dict)
    _controls: dict[str, str] = field(default_factory=dict)
    _strings: dict[str, str] = field(default_factory=dict)
    _string_sizes: dict[int, int] = field(default_factory=dict)

    def bit(self, name: str) -> str:
        """A named BOOL address, allocated once and remembered."""
        remembered = self._bits.get(name)
        if remembered is not None:
            return remembered
        address = f"B{self.bit_file}:{self.bit_word}/{self.bit_index}"
        self._bits[name] = address
        self._bit_sizes[self.bit_file] = max(
            self._bit_sizes.get(self.bit_file, 0), self.bit_word + 1
        )
        self.bit_index += 1
        if self.bit_index == 16:
            self.bit_index = 0
            self.bit_word += 1
            if self.bit_word == 256:
                self.bit_file = self._next_file()
                self.bit_word = 0
        return address

    def integer(self, name: str) -> str:
        """A named INT address, one word per tag."""
        remembered = self._integers.get(name)
        if remembered is not None:
            return remembered
        address = f"N{self.int_file}:{self.int_index}"
        self._integers[name] = address
        self._int_sizes[self.int_file] = max(
            self._int_sizes.get(self.int_file, 0), self.int_index + 1
        )
        self.int_index += 1
        if self.int_index == 256:
            self.int_index = 0
            self.int_file = self._next_file()
        return address

    def integer_array(self, name: str, length: int) -> tuple[str, ...]:
        """A contiguous run of N-file words, allocated once and remembered.

        A run never crosses a file boundary: 256 words is the whole of an N
        file, so an array that would not fit starts a new one. The same
        declaration order always produces the same addresses.
        """
        remembered = self._arrays.get(name)
        if remembered is not None:
            return remembered
        if length <= 0:
            raise ValueError("an array has at least one element")
        if length > 256:
            raise ValueError("an array fits in one 256-word data file")
        if self.int_index + length > 256:
            self.int_index = 0
            self.int_file = self._next_file()
        start = self.int_index
        addresses = tuple(
            f"N{self.int_file}:{start + offset}" for offset in range(length)
        )
        self.int_index += length
        self._int_sizes[self.int_file] = max(
            self._int_sizes.get(self.int_file, 0), self.int_index
        )
        if self.int_index == 256:
            self.int_index = 0
            self.int_file = self._next_file()
        self._arrays[name] = addresses
        return addresses

    def _next_file(self) -> int:
        number = self.next_file
        self.next_file += 1
        return number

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

    def bit_array(self, name: str, length: int) -> tuple[str, ...]:
        """A contiguous run of bits, aligned to a 16-bit element boundary.

        The bit file is a sequence of 16-bit words; a bit array must start at
        bit 0 of a word, and its words cannot straddle the 256-word file. Bits
        after ``length`` in the last word are unusable, as the instruction help
        says.
        """
        remembered = self._arrays.get(name)
        if remembered is not None:
            return remembered
        if length <= 0:
            raise ValueError("an array has at least one element")
        if length > 4096:
            raise ValueError("a BOOL array fits in one 4096-bit file")
        words = (length + 15) // 16
        if self.bit_index != 0:
            self.bit_index = 0
            self.bit_word += 1
            if self.bit_word == 256:
                self.bit_file = self._next_file()
                self.bit_word = 0
        if self.bit_word + words > 256:
            self.bit_file = self._next_file()
            self.bit_word = 0
        start = self.bit_word
        addresses = tuple(
            f"B{self.bit_file}:{start + offset // 16}/{offset % 16}"
            for offset in range(length)
        )
        self.bit_word += words
        self.bit_index = 0
        self._bit_sizes[self.bit_file] = max(
            self._bit_sizes.get(self.bit_file, 0), self.bit_word
        )
        if self.bit_word == 256:
            self.bit_word = 0
            self.bit_file = self._next_file()
        self._arrays[name] = addresses
        return addresses

    def string(self, name: str) -> str:
        """One ST element, allocated once and remembered.

        A string element is 42 words: ``.LEN`` and 41 ``.DATA`` words holding 82
        characters. ST files start at file 9 and hold at most 256 elements.
        """
        remembered = self._strings.get(name)
        if remembered is not None:
            return remembered
        if self.string_file == 0:
            self.string_file = self._next_file()
        address = f"ST{self.string_file}:{self.string_index}"
        self._strings[name] = address
        self._string_sizes[self.string_file] = max(
            self._string_sizes.get(self.string_file, 0), self.string_index + 1
        )
        self.string_index += 1
        if self.string_index == 256:
            self.string_index = 0
            self.string_file = 0
        return address

    def control_block(self, name: str) -> str:
        """One R6 control element, allocated once per stack and remembered."""
        remembered = self._controls.get(name)
        if remembered is not None:
            return remembered
        address = f"R6:{self.control_index}"
        self.control_index += 1
        self._controls[name] = address
        return address

    def pid_block(self, size: int) -> str:
        """A fresh PID (PD) file of ``size`` elements; returns its base address."""
        number = self._next_file()
        self._pid_sizes[number] = size
        return f"PD{number}:0"

    def data_files(self) -> tuple[DataFile, ...]:
        """The data files these addresses need, and their minimum sizes.

        B3 and N7 are grown first; a new file is created only after 256
        elements. The sizes are minimums — the Starter Lite project may already
        be larger.
        """
        files = [
            DataFile(f"B{number}", size)
            for number, size in sorted(self._bit_sizes.items())
        ]
        files.extend(
            DataFile(f"N{number}", size)
            for number, size in sorted(self._int_sizes.items())
        )
        files.extend(
            DataFile(f"PD{number}", size)
            for number, size in sorted(self._pid_sizes.items())
        )
        files.extend(
            DataFile(f"ST{number}", size)
            for number, size in sorted(self._string_sizes.items())
        )
        if self.timer_index:
            files.append(DataFile("T4", self.timer_index))
        if self.counter_index:
            files.append(DataFile("C5", self.counter_index))
        if self.control_index:
            files.append(DataFile("R6", self.control_index))
        return tuple(files)
