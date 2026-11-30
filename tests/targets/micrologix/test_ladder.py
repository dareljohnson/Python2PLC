"""The ASCII rung spelling, as Starter Lite prints it.

The two operand orders were captured from Starter Lite's empty-instruction
palette: `CTU ? 0 0` and `TON ? 1.0 0 0`. The `?` was the unresolved address, so
these tests supply real ones and pin the resulting text.
"""

import pytest

from p2plc.ir.program import IoKind
from p2plc.targets.micrologix.ladder import (
    AddressBook,
    ctu,
    equ,
    io_address,
    ons,
    ote,
    res,
    rung,
    tof,
    ton,
    xic,
    xio,
)


def test_a_rung_is_wrapped_in_sor_and_eor() -> None:
    assert rung(xic("B3:0/0"), ote("O:0.0/0")) == "SOR XIC B3:0/0 OTE O:0.0/0 EOR"


def test_empty_parts_do_not_leave_double_spaces() -> None:
    assert rung(xic("B3:0/0"), "", ote("B3:0/1")) == "SOR XIC B3:0/0 OTE B3:0/1 EOR"


def test_a_rung_needs_an_instruction() -> None:
    with pytest.raises(ValueError):
        rung()


def test_the_captured_instruction_orders() -> None:
    """`CTU ? 0 0` and `TON ? 1.0 0 0` with the address filled in."""
    assert ctu("C5:0", 2) == "CTU C5:0 2 0"
    assert ton("T4:0", "0.01", 30) == "TON T4:0 0.01 30 0"
    assert tof("T4:1", "0.01", 20) == "TOF T4:1 0.01 20 0"


def test_the_input_output_instructions() -> None:
    assert xic("I:0.0/0") == "XIC I:0.0/0"
    assert xio("I:0.0/1") == "XIO I:0.0/1"
    assert ote("O:0.0/0") == "OTE O:0.0/0"
    assert ons("B3:0/5") == "ONS B3:0/5"
    assert equ("N7:0", "5") == "EQU N7:0 5"
    assert res("C5:0") == "RES C5:0"


def test_embedded_digital_addresses() -> None:
    assert io_address(IoKind.DI, 0) == "I:0.0/0"
    assert io_address(IoKind.DO, 3) == "O:0.0/3"
    with pytest.raises(ValueError):
        io_address(IoKind.AI, 0)


def test_the_address_book_is_stable_and_sequential() -> None:
    book = AddressBook()
    assert book.bit("sealed") == "B3:0/0"
    assert book.bit("sealed") == "B3:0/0"  # remembered, not reallocated
    assert book.bit("other") == "B3:0/1"
    assert book.integer("count") == "N7:0"
    assert book.integer("total") == "N7:1"
    assert book.timer("jam") == "T4:0"
    assert book.counter("parts") == "C5:0"


def test_the_bit_file_advances_at_sixteen_bits() -> None:
    book = AddressBook()
    for index in range(16):
        assert book.bit(f"b{index}") == f"B3:0/{index}"
    assert book.bit("seventeenth") == "B4:0/0"
