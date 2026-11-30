"""The command line: build, inspect and sim.

Diagnostics go to stderr and results go to stdout, so a build can be piped while
still telling the user what went wrong. The exit code is the machine-readable
form of the same distinction: 0 when the program was translated, 1 when the
user's program or command line was at fault, and 2 when the command line itself
was malformed — the last being typer's own usage error.
"""

from __future__ import annotations

import contextlib
import os
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Annotated, NoReturn

import typer

from ..build import build_target
from ..diagnostics import (
    CompileResult,
    Diagnostic,
    DiagnosticSet,
    Err,
    Ok,
    Severity,
    error,
)
from ..frontend.compiler import Compiled, compile_file
from ..generators import Artifact, emit_project
from ..ir.program import Language, Project, Tag
from ..ir.types import BoolType, IecType, NumType, StringType
from ..sim import Fault, ScanRuntime, TagStore, TraceRecorder
from ..targets import TARGETS, available_targets
from ..targets.base import ControllerFacts

EXIT_OK = 0
EXIT_USER_ERROR = 1

app = typer.Typer(
    name="p2plc",
    help="Translate PLC-Python into IEC 61131-3 and Rockwell controller projects.",
    no_args_is_help=True,
    add_completion=False,
)

SourceArgument = Annotated[
    Path, typer.Argument(help="The PLC-Python source file to translate.")
]


# ── Reporting ──


def format_diagnostic(diagnostic: Diagnostic) -> str:
    """One diagnostic as one line, with a help line when it has one."""
    where = f"{diagnostic.span}: " if diagnostic.span is not None else ""
    rendered = f"{where}{diagnostic.severity.value} {diagnostic.code}: {diagnostic.message}"
    if diagnostic.help is not None:
        rendered += f"\n  help: {diagnostic.help}"
    return rendered


def format_fault(fault: Fault) -> str:
    """One simulated runtime fault as one line."""
    where = f" at {fault.span}" if fault.span is not None else ""
    return f"{fault.code}: {fault.message}{where} (scan {fault.scan})"


def report(problems: DiagnosticSet) -> None:
    """Print every diagnostic to stderr, errors before warnings."""
    for diagnostic in sorted(problems.items, key=lambda item: item.severity is not Severity.ERROR):
        typer.echo(format_diagnostic(diagnostic), err=True)


def refuse(problems: DiagnosticSet) -> NoReturn:
    """Report a diagnostic set and end the command with the user-error code."""
    report(problems)
    raise typer.Exit(EXIT_USER_ERROR)


# ── Tags on the command line ──


def resolve_path(project: Project, name: str) -> CompileResult[str]:
    """A tag name as the user typed it, resolved to its qualified IR path.

    ``sealed`` and ``Conveyor.sealed`` both name the same tag, so accepting only
    the qualified spelling would make the short one — the one the source file
    actually uses — fail for no reason a user could guess. Which candidates a
    name has is the project's answer (``Project.find_tags``); which of them to
    insist on, and how to say so, is this command's.
    """
    matches = project.find_tags(name)
    if len(matches) == 1:
        return Ok(matches[0])
    if not matches:
        known = ", ".join(sorted(project.tag_index())[:8])
        return Err(
            DiagnosticSet(
                (
                    error(
                        "E-IO-003",
                        f"no tag named {name!r}",
                        None,
                        f"known tags: {known}" if known else "the program declares no tags",
                    ),
                )
            )
        )
    return Err(
        DiagnosticSet(
            (
                error(
                    "E-IO-003",
                    f"{name!r} could name {len(matches)} tags: {', '.join(matches)}",
                    None,
                    "spell the whole path, for example one of the names above",
                ),
            )
        )
    )


def parse_value(text: str, iec: IecType, path: str) -> CompileResult[object]:
    """A command-line string as a value of the tag's type.

    Scalar types only. A TIME has a literal syntax of its own, an array has more
    than one cell, and a function-block instance has internal state a single
    value cannot express — each of those needs more of the command line than a
    ``NAME=VALUE`` pair, so each is refused rather than half-supported.
    """
    match iec:
        case BoolType():
            match text.strip().lower():
                case "true" | "1":
                    return Ok(True)
                case "false" | "0":
                    return Ok(False)
        case NumType(is_real=True):
            try:
                return Ok(float(text))
            except ValueError:
                pass
        case NumType():
            try:
                return Ok(int(text, 0))
            except ValueError:
                pass
        case StringType():
            return Ok(text)
    return Err(
        DiagnosticSet(
            (
                error(
                    "E-IO-004",
                    f"{text!r} is not a {iec.name}",
                    None,
                    f"{path} holds {iec.name}; pass a literal it can hold",
                ),
            )
        )
    )


def parse_io_map(items: Sequence[str] | None) -> CompileResult[Mapping[str, str]]:
    """``DI0=Local:1:I.Data.0`` pairs as a channel-to-address map.

    A channel is one of the DSL's four logical bindings and a decimal channel
    number; everything after ``=`` is the target's own address, which this command
    deliberately does not parse. A duplicate key is refused rather than resolved:
    the user named one channel twice, and picking one silently would hide the
    other.
    """
    aliases: dict[str, str] = {}
    for item in items or ():
        key, separator, address = item.partition("=")
        key = key.strip().upper()
        address = address.strip()
        valid = (
            separator
            and len(key) >= 3
            and key[:2] in {"DI", "DO", "AI", "AO"}
            and key[2:].isdigit()
            and address
        )
        if not valid:
            return Err(
                DiagnosticSet(
                    (
                        error(
                            "E-IO-007",
                            f"{item!r} is not a channel mapping",
                            None,
                            "write --io-map DI0=Local:1:I.Data.0, or DO0=Local:1:O.Data.0",
                        ),
                    )
                )
            )
        if key in aliases:
            return Err(
                DiagnosticSet(
                    (
                        error(
                            "E-IO-007",
                            f"channel {key} is mapped twice",
                            None,
                            "give each channel one address",
                        ),
                    )
                )
            )
        aliases[key] = address
    return Ok(aliases)


def apply_assignment(store: TagStore, project: Project, spec: str) -> CompileResult[str]:
    """Apply one ``NAME=VALUE`` to a store, returning the path it set."""
    name, separator, text = spec.partition("=")
    if not separator:
        return Err(
            DiagnosticSet(
                (
                    error(
                        "E-IO-005",
                        f"{spec!r} is not an assignment",
                        None,
                        "write it as NAME=VALUE, for example run_motor=true",
                    ),
                )
            )
        )
    found = resolve_path(project, name)
    if isinstance(found, Err):
        return found
    path = found.value
    tag: Tag = project.tag_index()[path]
    value = parse_value(text, tag.type, path)
    if isinstance(value, Err):
        return value
    # `drive`, not `set`: a value written straight into the program image of a
    # wired input would be erased by the latch at the top of the next scan.
    store.drive(path, value.value)
    return Ok(path)


# ── Writing ──


def destinations(
    directory: Path, artifacts: tuple[Artifact, ...], *, force: bool
) -> CompileResult[tuple[Path, ...]]:
    """Where each artifact will land, refusing if any would clobber a file.

    Every clash is reported at once rather than one per run: a user who has to
    re-run the command once per collision will re-run it three times.
    """
    places = tuple(directory / artifact.name for artifact in artifacts)
    if force:
        return Ok(places)
    clashes = tuple(place for place in places if place.exists())
    if clashes:
        return Err(
            DiagnosticSet(
                tuple(
                    error(
                        "E-IO-001",
                        f"{clash} already exists",
                        None,
                        "pass --force to overwrite it",
                    )
                    for clash in clashes
                )
            )
        )
    return Ok(places)


def write_artifact(destination: Path, artifact: Artifact) -> CompileResult[Path]:
    """Write one artifact atomically: a temp file beside it, then rename.

    The temp file is created in the destination directory on purpose. A rename
    cannot cross a filesystem boundary, so a temp file in the system temp
    directory would fail exactly where atomicity matters most — on a different
    drive from the output folder.
    """
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(
            dir=destination.parent, prefix=f".{artifact.name}.", suffix=".tmp"
        )
    except OSError as exc:
        return Err(_cannot_write(destination, exc))
    try:
        # newline="\n" keeps the bytes of an artifact identical on every platform:
        # the artifact text is the contract, and a CRLF here would break a golden
        # comparison made on another machine.
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(artifact.text)
        os.replace(temporary, destination)
    except OSError as exc:
        with contextlib.suppress(OSError):
            Path(temporary).unlink(missing_ok=True)
        return Err(_cannot_write(destination, exc))
    return Ok(destination)


def _cannot_write(destination: Path, exc: OSError) -> DiagnosticSet:
    reason = exc.strerror or str(exc)
    return DiagnosticSet(
        (error("E-IO-002", f"cannot write {destination}: {reason}"),)
    )


# ── Shared front half ──


def compile_or_report(source: Path) -> Compiled | None:
    """Compile a file, printing every diagnostic. ``None`` means it failed."""
    result = compile_file(source)
    if isinstance(result, Err):
        report(result.diagnostics)
        return None
    return result.value


def require_a_pou(project: Project, source: Path) -> None:
    """Refuse a source that declares no program organisation unit.

    A build writes one file per POU and a simulation runs one, so a source with
    none is not a program — and succeeding while doing nothing is the most
    misleading outcome either command could have.
    """
    if project.pous:
        return
    refuse(
        DiagnosticSet(
            (
                error(
                    "E-SYN-052",
                    f"{source} declares no program organisation unit",
                    None,
                    "declare one with @plc_program and a @routine",
                ),
            )
        )
    )


def table(header: Sequence[str], rows: Sequence[Sequence[str]], *, indent: str) -> list[str]:
    """A left-aligned text table, each column padded to its widest cell."""
    widths = [len(cell) for cell in header]
    for row in rows:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], len(cell))
    lines: list[str] = []
    for row in (header, *rows):
        cells = (cell.ljust(widths[index]) for index, cell in enumerate(row))
        lines.append((indent + "  ".join(cells)).rstrip())
    return lines


def render(value: object) -> str:
    """A value as a person reads it: BOOL as the word, everything else as itself."""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    return str(value)


# ── Commands ──


@app.command()
def build(
    source: SourceArgument,
    language: Annotated[
        Language,
        typer.Option("--language", "-l", help="Target IEC 61131-3 language."),
    ] = Language.ST,
    target: Annotated[
        str | None,
        typer.Option(
            "--target", "-t",
            help="Write a controller project for this vendor target instead of an IEC file.",
        ),
    ] = None,
    processor: Annotated[
        str | None,
        typer.Option(
            "--processor",
            help="The controller's processor type, recorded in the project. Requires --target.",
        ),
    ] = None,
    io_map: Annotated[
        list[str] | None,
        typer.Option(
            "--io-map",
            help=(
                "Bind a logical I/O channel to its chassis address, for a target "
                "that can carry an alias: DI0=Local:1:I.Data.0. Repeat for each "
                "channel; unmentioned channels are emitted unbound with W-CAP-013."
            ),
        ),
    ] = None,
    out: Annotated[
        Path, typer.Option("--out", "-o", help="Directory to write the artifacts into.")
    ] = Path("."),
    force: Annotated[
        bool, typer.Option("--force", help="Overwrite artifacts that already exist.")
    ] = False,
) -> None:
    """Translate SOURCE and write one file per program organisation unit.

    With ``--target`` the file is a controller project for that vendor, and the
    language option does not apply: the target decides what it can spell, and
    ``negotiate`` refuses the program rather than this command.
    """
    if processor is not None and target is None:
        # Exit code 2, not 1: the command line itself is malformed, which is the
        # distinction this module's docstring draws. Ignoring the option would
        # let a user believe they had recorded a controller.
        raise typer.BadParameter("--processor needs --target: it names hardware for a vendor")

    # `--io-map` is target syntax; refusing it on the IEC path is the same
    # distinction, and better than silently dropping a map the user typed.
    if io_map and target is None:
        raise typer.BadParameter("--io-map needs --target: it names a controller's chassis")
    parsed_io = parse_io_map(io_map)
    if isinstance(parsed_io, Err):
        refuse(parsed_io.diagnostics)

    compiled = compile_or_report(source)
    if compiled is None:
        raise typer.Exit(EXIT_USER_ERROR)
    project = compiled.project

    require_a_pou(project, source)

    if target is not None:
        _build_for_target(compiled, target, processor, parsed_io.value, out, force=force)
        return

    report(compiled.diagnostics)

    emitted = emit_project(project, language)
    if isinstance(emitted, Err):
        refuse(emitted.diagnostics)
    _write_all(out, emitted.value, force=force)


def _build_for_target(
    compiled: Compiled,
    target: str,
    processor: str | None,
    io_aliases: Mapping[str, str],
    out: Path,
    *,
    force: bool,
) -> None:
    """Build a controller project, or say every reason there is not one.

    ``processor or None`` is §6's rule in one expression: an empty string and an
    unset option are the same fact — the user did not say — and both leave
    `ProcessorType` out rather than inventing a controller.

    The diagnostics are reported once, after the build has decided, and not
    before: `build_target`'s set already contains the frontend's, so reporting
    the frontend's first would print each warning twice.
    """
    result = build_target(
        compiled,
        target,
        facts=ControllerFacts(processor=processor or None, io_aliases=io_aliases or None),
    )
    if isinstance(result, Err):
        refuse(result.diagnostics)

    report(result.value.diagnostics)
    _write_all(out, (result.value.artifact,), force=force)


def _write_all(out: Path, artifacts: tuple[Artifact, ...], *, force: bool) -> None:
    """Resolve every destination, then write. Shared by both build paths so a
    clash is reported the same way whichever one ran."""
    places = destinations(out, artifacts, force=force)
    if isinstance(places, Err):
        refuse(places.diagnostics)
    for place, artifact in zip(places.value, artifacts, strict=True):
        written = write_artifact(place, artifact)
        if isinstance(written, Err):
            refuse(written.diagnostics)
        typer.echo(str(written.value))


@app.command()
def inspect(source: SourceArgument) -> None:
    """Parse SOURCE and print what the compiler understood from it."""
    compiled = compile_or_report(source)
    if compiled is None:
        raise typer.Exit(EXIT_USER_ERROR)

    project = compiled.project
    typer.echo(f"project {project.name}")
    if project.tags:
        typer.echo("")
        typer.echo("controller tags")
        for tag in project.tags:
            typer.echo(f"  {describe(tag)}")
    for pou in project.pous:
        typer.echo("")
        typer.echo(f"{pou.kind.value} {pou.name}")
        for tag in pou.tags:
            typer.echo(f"  {describe(tag)}")
        for routine in pou.routines:
            typer.echo(
                f"  routine {routine.name} ({routine.language.value}), "
                f"{len(routine.body)} statements"
            )


def describe(tag: Tag) -> str:
    """One tag as one line: name, type, kind, channel and doc."""
    channel = f"{tag.io.kind.value}{tag.io.channel}" if tag.io is not None else "-"
    doc = f"  # {tag.doc}" if tag.doc else ""
    return f"{tag.name:<20}{tag.type.name:<8}{tag.kind.value:<9}{channel}{doc}"


@app.command()
def targets() -> None:
    """List the controller targets this build can write."""
    if not TARGETS:
        typer.echo("no targets are registered in this build")
        return
    for name in available_targets():
        found = TARGETS[name]
        typer.echo(name)
        capabilities = found.capabilities
        languages = ", ".join(sorted(language.value for language in capabilities.languages))
        typer.echo(f"  languages  {languages}")
        if capabilities.blocks:
            typer.echo(f"  blocks     {', '.join(sorted(capabilities.blocks))}")
        if capabilities.vendor_packs:
            typer.echo(f"  packs      {', '.join(sorted(capabilities.vendor_packs))}")
        refused = ", ".join(sorted(capabilities.refusals))
        typer.echo(f"  refuses    {refused}" if refused else "  refuses    nothing")


@app.command()
def gui() -> None:
    """Open the editor window (requires the optional ``gui`` extra)."""
    try:
        from ..gui.app import run
    except ImportError:
        refuse(
            DiagnosticSet(
                (
                    error(
                        "E-IO-006",
                        "the GUI needs Flet, which is not installed in this environment",
                        None,
                        "install it with: uv sync --extra gui",
                    ),
                )
            )
        )
    run()


@app.command()
def sim(
    source: SourceArgument,
    scans: Annotated[
        int, typer.Option("--scans", "-n", help="How many scans to run.")
    ] = 1,
    scan_ms: Annotated[
        int, typer.Option("--scan-ms", help="Scan period in milliseconds.")
    ] = 10,
    assignments: Annotated[
        list[str] | None,
        typer.Option("--set", help="NAME=VALUE, applied before the first scan."),
    ] = None,
    watch: Annotated[
        list[str] | None,
        typer.Option("--watch", help="With --trace, record only these tags."),
    ] = None,
    trace: Annotated[
        bool, typer.Option("--trace", help="Print every scan, not just the last.")
    ] = False,
) -> None:
    """Run SOURCE as a soft-PLC and print what its tags hold afterwards."""
    if scans < 1:
        raise typer.BadParameter("--scans must be at least 1")

    compiled = compile_or_report(source)
    if compiled is None:
        raise typer.Exit(EXIT_USER_ERROR)

    project = compiled.project
    require_a_pou(project, source)

    runtime = ScanRuntime(project, scan_ns=scan_ms * 1_000_000)
    for spec in assignments or []:
        applied = apply_assignment(runtime.store, project, spec)
        if isinstance(applied, Err):
            refuse(applied.diagnostics)

    watched: list[str] = []
    for name in watch or []:
        found = resolve_path(project, name)
        if isinstance(found, Err):
            refuse(found.diagnostics)
        watched.append(found.value)

    recorder = TraceRecorder(runtime, watched or None)
    fault = recorder.run(scans)
    if fault is not None:
        typer.echo(format_fault(fault), err=True)
        raise typer.Exit(EXIT_USER_ERROR)

    recorded = recorder.trace
    typer.echo(f"{scans} {'scan' if scans == 1 else 'scans'} of {scan_ms} ms")
    typer.echo("")
    if trace:
        header = ("scan", *recorded.columns)
        rows = [
            (str(frame.scan), *(render(frame.values[path]) for path in recorded.columns))
            for frame in recorded.frames
        ]
    else:
        last = recorded.last
        header = ("tag", "value")
        rows = (
            []
            if last is None
            else [(path, render(value)) for path, value in last.values.items()]
        )
    for line in table(header, rows, indent="  "):
        typer.echo(line)
