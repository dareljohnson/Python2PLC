"""What the editor does, with no widget in sight.

The window's job is to show the result; the translation itself is the same
composition the command line runs. Keeping it here means a GUI test does not
have to launch a window, and the two entry points cannot drift into two
different compilers.
"""

from __future__ import annotations

import contextlib
import os
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from ..build import build_target
from ..cli.main import write_artifact
from ..diagnostics import CompileResult, DiagnosticSet, Err, Ok
from ..frontend.compiler import compile_source
from ..generators import Artifact, emit_project
from ..ir.nodes import SourceSpan
from ..ir.program import Language
from ..targets import TARGETS
from ..targets.base import ControllerFacts

TARGET_IEC = "iec"
TARGET_L5X = "l5x"
TARGET_ML1100 = "ml1100"
TARGET_ML1400 = "ml1400"

TARGET_LABELS: dict[str, str] = {
    TARGET_IEC: "IEC 61131-3 (Structured Text)",
    TARGET_L5X: "Studio 5000 (.L5X)",
    TARGET_ML1100: "MicroLogix 1100 (Starter Lite)",
    TARGET_ML1400: "MicroLogix 1400 (full RSLogix Micro)",
}

# A complete program rather than a fragment: it is the README's quick start, and
# every construct in it is one the L5X target now maps (R_TRIG -> OSRI, CTU ->
# CTUD), so the first press of Translate produces a document in either mode.
SAMPLE_PROGRAM = '''"""Start a motor, seal the start button in, and count the parts."""

from p2plc import (
    BOOL, INT, CTU, R_TRIG, COUNTER, INSTANCE,
    INPUT, OUTPUT, INTERNAL, plc_program, routine, ST,
)


@plc_program(name="Conveyor", doc="Start, seal, count")
class Conveyor:
    start_btn: BOOL = INPUT(di=0, doc="Start pushbutton")
    stop_btn: BOOL = INPUT(di=1, doc="Stop pushbutton, wired normally closed")
    run_motor: BOOL = OUTPUT(do=0, doc="Motor contactor")
    sealed: BOOL = INTERNAL(initial=False)
    part_count: INT = INTERNAL(initial=0, doc="Parts seen")

    edge: R_TRIG = INSTANCE()
    parts: CTU = COUNTER(preset=5)

    @routine(language=ST, doc="Seal the start button in, and count while running")
    def latch(self):
        self.edge(CLK=self.start_btn)
        self.sealed = (self.edge.Q | self.sealed) & self.stop_btn
        self.run_motor = self.sealed
        self.parts(CU=self.sealed)
        self.part_count = self.parts.CV
'''


@dataclass(frozen=True, slots=True)
class Translation:
    """The files a translation produced, and everything worth telling the user."""

    artifacts: tuple[Artifact, ...]
    diagnostics: DiagnosticSet

    @property
    def preview(self) -> str:
        """The artifacts as one text, with a heading only when there are several.

        A single file is shown exactly as it would be written, so it can be copied
        out of the window; several files need their names or the boundary between
        two POUs is invisible.
        """
        if len(self.artifacts) == 1:
            return self.artifacts[0].text
        return "\n\n".join(
            f"===== {artifact.name} =====\n{artifact.text}" for artifact in self.artifacts
        )


def translate(
    source: str,
    *,
    target: str = TARGET_IEC,
    project_name: str = "Program",
    processor: str | None = None,
    io_aliases: Mapping[str, str] | None = None,
) -> CompileResult[Translation]:
    """Compile ``source`` and produce the artifact(s) for ``target``.

    ``target`` is one of the window's two choices. An IEC build runs the same
    generator the command line runs; an L5X build goes through `build_target`, so
    capability negotiation decides — and can refuse — before any text exists.
    ``io_aliases`` is the window's chassis map, the same fact `--io-map` carries on
    the command line.
    """
    compiled = compile_source(source, path="editor.py", project_name=project_name)
    if isinstance(compiled, Err):
        return compiled

    if target in (TARGET_L5X, TARGET_ML1100, TARGET_ML1400):
        built = build_target(
            compiled.value,
            target,
            facts=ControllerFacts(
                processor=processor or None,
                io_aliases=io_aliases or None,
            ),
        )
        if isinstance(built, Err):
            return built
        return Ok(
            Translation(
                artifacts=(built.value.artifact,),
                diagnostics=built.value.diagnostics,
            )
        )

    if target != TARGET_IEC:
        raise ValueError(f"unknown target {target!r}")

    emitted = emit_project(compiled.value.project, Language.ST)
    if isinstance(emitted, Err):
        return emitted
    return Ok(Translation(artifacts=emitted.value, diagnostics=compiled.value.diagnostics))


def save(directory: Path, translation: Translation) -> CompileResult[tuple[Path, ...]]:
    """Write every artifact into ``directory``, atomically, and return the paths.

    The window writes through the same `write_artifact` the command line uses, so
    a file saved from the GUI is byte-identical to the one `p2plc build` writes —
    including the LF line endings and the temp-file-then-rename step.
    """
    written: list[Path] = []
    for artifact in translation.artifacts:
        result = write_artifact(directory / artifact.name, artifact)
        if isinstance(result, Err):
            return result
        written.append(result.value)
    return Ok(tuple(written))


# ── Program files ──


def normalize_source(text: str) -> str:
    """One line-ending convention in the window: LF, as the editor holds it.

    A file written on Windows may carry CRLF. The compiler's spans count
    characters in the source it is given, and Flutter's selection offsets count
    the text the editor holds, so both sides agree only after this conversion.
    """
    return text.replace("\r\n", "\n").replace("\r", "\n")


def read_program(path: Path) -> str:
    """Read a UTF-8 program with LF line endings. Raises OSError/UnicodeError."""
    return normalize_source(path.read_text(encoding="utf-8"))


def write_program(path: Path, source: str) -> Path:
    """Write a program atomically, UTF-8 and LF, and return the path used.

    A name without a ``.py`` suffix gets one, because the file picker's custom
    filter does not force an extension on every platform. The temp-then-rename
    step is the same one `write_artifact` uses: a failed write never truncates a
    program the user already has.
    """
    target = path if path.suffix.lower() == ".py" else path.with_suffix(".py")
    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(
        dir=target.parent, prefix=f".{target.stem}.", suffix=".tmp"
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(normalize_source(source))
        os.replace(temporary, target)
    except OSError:
        with contextlib.suppress(OSError):
            Path(temporary).unlink(missing_ok=True)
        raise
    return target


def selection_for_span(source: str, span: SourceSpan) -> tuple[int, int]:
    """The editor selection for a diagnostic span, as UTF-16 offsets.

    Flet's ``TextSelection`` counts UTF-16 code units, while the compiler counts
    Python characters; a span after an astral character (an emoji in a string)
    would land one or two units short without the conversion. Positions are
    clamped to the text so a stale diagnostic cannot raise.
    """
    text = normalize_source(source)
    start = _position_offset(text, span.line, span.col)
    end = _position_offset(text, span.end_line, span.end_col)
    if end < start:
        start, end = end, start
    return (_utf16_offset(text, start), _utf16_offset(text, end))


def _position_offset(text: str, line: int, col: int) -> int:
    """A Python string offset from a 1-based line and column, clamped."""
    if line <= 1:
        offset = 0
    else:
        offset = 0
        for _ in range(line - 1):
            newline = text.find("\n", offset)
            if newline < 0:
                return len(text)
            offset = newline + 1
    line_end = text.find("\n", offset)
    if line_end < 0:
        line_end = len(text)
    return min(offset + max(col - 1, 0), line_end)


def _utf16_offset(text: str, offset: int) -> int:
    return len(text[:offset].encode("utf-16-le")) // 2


def remember_recent(recent: Sequence[str], path: str, limit: int = 5) -> list[str]:
    """Most recent first, one entry per path, capped."""
    return [path, *(item for item in recent if item != path)][:limit]


# ── Target capabilities ──


def capability_hint(target: str) -> str:
    """One line beside the target selector: its size and what it refuses."""
    if target == TARGET_IEC:
        return "Structured Text output; no controller-specific refusals."
    found = TARGETS.get(target)
    if found is None:
        return "This build does not register that target."
    capabilities = found.capabilities
    counts = f"{len(capabilities.blocks)} blocks, {len(capabilities.functions)} functions"
    if capabilities.instructions:
        counts += f", {len(capabilities.instructions)} instructions"
    refused = sorted(capabilities.refusals)
    if not refused:
        return f"{counts}; refuses nothing."
    shown = ", ".join(refused[:3])
    more = f" (+{len(refused) - 3} more)" if len(refused) > 3 else ""
    return f"{counts}; refuses {shown}{more}."


def capability_report(target: str) -> tuple[str, tuple[tuple[str, str], ...]]:
    """A title and ``(heading, body)`` sections for the capability dialog.

    The IEC choice is a generator, not a controller pack, so it has no refusal
    table; the report says that rather than pretending to have one. Controller
    refusals carry long manual evidence in the registry; the report shortens
    each to its first sentence, since a dialog is a summary and the full text
    is in `p2plc targets` and the target's own docs.
    """
    title = TARGET_LABELS.get(target, target)
    if target == TARGET_IEC:
        return (
            title,
            (
                ("Languages", "Structured Text"),
                (
                    "Constructs",
                    "every block, function and control-flow form the frontend accepts",
                ),
                (
                    "Refusals",
                    "none at the target level; the ST generator refuses the "
                    "ladder-only file instructions",
                ),
            ),
        )
    found = TARGETS.get(target)
    if found is None:
        return (title, (("Target", "this build does not register that target"),))
    capabilities = found.capabilities
    languages = ", ".join(
        sorted(language.value for language in capabilities.languages)
    )
    refusals = "\n".join(
        f"{name} - {_short_reason(reason)}"
        for name, reason in sorted(capabilities.refusals.items())
    )
    return (
        title,
        (
            ("Languages", languages or "none"),
            ("Blocks", ", ".join(sorted(capabilities.blocks)) or "none"),
            ("Functions", ", ".join(sorted(capabilities.functions)) or "none"),
            (
                "Instructions",
                ", ".join(sorted(capabilities.instructions)) or "none",
            ),
            ("Refuses", refusals or "nothing"),
        ),
    )


def _short_reason(reason: str, limit: int = 150) -> str:
    """The first sentence of a refusal reason, truncated to fit a dialog."""
    first = reason.split(". ", 1)[0].strip()
    if not first.endswith("."):
        first += "."
    if len(first) <= limit:
        return first
    clipped = first[:limit].rsplit(" ", 1)[0]
    return f"{clipped}…"


def default_rss_path(directory: Path, translation: Translation) -> Path:
    """The compiled-project path beside the ladder artifact, for Starter Lite.

    The MicroLogix target writes ``<name>.LAD.txt``; the project Starter Lite
    saves for Emulate is ``<name>.RSS`` in the same directory.
    """
    if len(translation.artifacts) != 1:
        raise ValueError("the MicroLogix target writes exactly one ladder artifact")
    name = translation.artifacts[0].name
    stem = name.removesuffix(".LAD.txt") if name.endswith(".LAD.txt") else Path(name).stem
    return directory / f"{stem}.RSS"


def diagnostics_text(translation: Translation) -> str:
    """A one-line summary for the window's status bar."""
    errors = len(translation.diagnostics.errors)
    warnings = len(translation.diagnostics.warnings)
    files = len(translation.artifacts)
    parts = [f"{files} file{'s' if files != 1 else ''}"]
    if errors:
        parts.append(f"{errors} error{'s' if errors != 1 else ''}")
    if warnings:
        parts.append(f"{warnings} warning{'s' if warnings != 1 else ''}")
    return ", ".join(parts)


def first_error_message(diagnostics: DiagnosticSet) -> str:
    """The first error's message, or a generic line when a set is somehow empty."""
    if not diagnostics.errors:
        return "translation failed"
    return diagnostics.errors[0].message


__all__: Sequence[str] = (
    "SAMPLE_PROGRAM",
    "TARGET_IEC",
    "TARGET_L5X",
    "TARGET_LABELS",
    "TARGET_ML1100",
    "TARGET_ML1400",
    "Translation",
    "capability_hint",
    "capability_report",
    "default_rss_path",
    "diagnostics_text",
    "first_error_message",
    "normalize_source",
    "read_program",
    "remember_recent",
    "save",
    "selection_for_span",
    "translate",
    "write_program",
)
