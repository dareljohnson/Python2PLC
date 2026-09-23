from p2plc.diagnostics import (
    Diagnostic,
    DiagnosticSet,
    Err,
    Ok,
    Severity,
)


def test_empty_set_is_falsy() -> None:
    assert not DiagnosticSet()


def test_set_with_only_warnings_is_falsy() -> None:
    """Warnings do not block compilation, so the set must not read as failure."""
    warnings = DiagnosticSet((Diagnostic("W-SYN-001", Severity.WARNING, "meh"),))
    assert not warnings
    assert warnings.has_errors() is False
    assert len(warnings.warnings) == 1


def test_set_with_an_error_is_truthy() -> None:
    errors = DiagnosticSet((Diagnostic("E-TYP-001", Severity.ERROR, "bad"),))
    assert errors
    assert errors.has_errors() is True
    assert len(errors.errors) == 1


def test_sets_concatenate_preserving_order() -> None:
    a = DiagnosticSet((Diagnostic("E-TYP-001", Severity.ERROR, "first"),))
    b = DiagnosticSet((Diagnostic("E-TYP-002", Severity.ERROR, "second"),))
    assert [d.code for d in (a + b).items] == ["E-TYP-001", "E-TYP-002"]


def test_ok_and_err_carry_their_payloads() -> None:
    assert Ok(42).value == 42
    assert Err(DiagnosticSet()).diagnostics.has_errors() is False
