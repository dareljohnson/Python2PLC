import ast
from pathlib import Path

from p2plc.diagnostics import Err, Ok
from p2plc.frontend.loader import LoadedSource, SpanFactory, load_source, load_source_text
from p2plc.ir.nodes import SourceSpan


def test_load_source_text_returns_a_parsed_module() -> None:
    result = load_source_text("x = 1\n", "buf.py")
    assert isinstance(result, Ok)
    assert isinstance(result.value, LoadedSource)
    assert result.value.path == "buf.py"
    assert result.value.text == "x = 1\n"


def test_load_source_reads_the_file(tmp_path: Path) -> None:
    f = tmp_path / "prog.py"
    f.write_text("y = 2\n", encoding="utf-8")
    result = load_source(f)
    assert isinstance(result, Ok)
    assert result.value.tree.body  # the assignment parsed


def test_missing_file_is_a_diagnostic_not_an_exception(tmp_path: Path) -> None:
    result = load_source(tmp_path / "nope.py")
    assert isinstance(result, Err)
    assert result.diagnostics.has_errors()
    assert result.diagnostics.errors[0].code == "E-SYN-003"


def test_syntax_error_is_reported_with_a_span() -> None:
    result = load_source_text("def broken(:\n", "bad.py")
    assert isinstance(result, Err)
    d = result.diagnostics.errors[0]
    assert d.code == "E-SYN-001"
    assert isinstance(d.span, SourceSpan)
    assert d.span.file == "bad.py"
    assert d.span.line == 1


def test_non_utf8_file_is_a_diagnostic(tmp_path: Path) -> None:
    f = tmp_path / "bin.py"
    f.write_bytes(b"\xff\xfe\x00\x00")
    result = load_source(f)
    assert isinstance(result, Err)
    assert result.diagnostics.errors[0].code == "E-SYN-004"


def test_span_factory_converts_zero_based_columns_to_one_based() -> None:
    """ast reports 0-based columns; SourceSpan is 1-based, like an editor caret."""
    result = load_source_text("abc = 1\n", "buf.py")
    assert isinstance(result, Ok)
    node = result.value.tree.body[0]
    assert isinstance(node, ast.Assign)
    span = SpanFactory("buf.py").span(node.targets[0])
    assert span.line == 1
    assert span.col == 1
    assert span.end_col == 4
    assert str(span) == "buf.py:1:1"


def test_span_factory_falls_back_when_position_is_missing() -> None:
    span = SpanFactory("buf.py").span(ast_expression_without_position())
    assert span.line == 1
    assert span.col == 1


def ast_expression_without_position() -> ast.AST:
    return ast.Constant(value=1)
