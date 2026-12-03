"""The Flet window: one editor, one target, one translation, one diagnostics list.

Nothing here decides what a translation *is*. The buttons call `controller.py`,
which runs the same compiler, target negotiation and writer the command line
runs; this module only turns the result into controls. That boundary is why the
GUI's behaviour can be tested without a desktop client (see
``tests/gui/test_controller.py``).
"""

from __future__ import annotations

import asyncio
import sys
import threading
from pathlib import Path

import flet as ft
import flet.canvas as cv
import flet_code_editor as fce  # type: ignore[import-untyped]

from ..cli.main import parse_io_map
from ..diagnostics import DiagnosticSet, Err, Severity
from ..ir.nodes import SourceSpan
from ..rockwell import (
    RockwellError,
    artifact_data_files,
    artifact_database_csv,
    artifact_rungs,
    artifact_subroutines,
    export_project,
    open_in_emulate,
)
from ..sim import Fault
from ..targets.micrologix.ladder import DataFile, SubroutineFile
from .controller import (
    SAMPLE_PROGRAM,
    TARGET_IEC,
    TARGET_LABELS,
    TARGET_ML1100,
    Translation,
    capability_hint,
    capability_report,
    default_rss_path,
    diagnostics_text,
    first_error_message,
    read_program,
    remember_recent,
    save,
    selection_for_span,
    translate,
    write_program,
)
from .simulator import (
    TRACE_DISPLAY,
    WAVE_FRAMES,
    Simulation,
    format_value,
    trace_text,
    waveform_lanes,
    write_trace,
)
from .simulator import (
    start as start_simulation,
)

MONO = ft.TextStyle(font_family="Consolas", size=12)

WAVE_LABEL_WIDTH = 170
WAVE_AXIS_HEIGHT = 18

# The DSL's own vocabulary, offered by the editor's completion popup. The
# package has no IEC grammar, so these are completed as plain words.
AUTOCOMPLETE_WORDS = [
    "BOOL",
    "INT",
    "DINT",
    "REAL",
    "TIME",
    "STRING",
    "INPUT",
    "OUTPUT",
    "INTERNAL",
    "RETAIN",
    "INSTANCE",
    "plc_program",
    "routine",
    "ST",
    "LD",
    "TON",
    "TOF",
    "TP",
    "RTO",
    "CTU",
    "CTD",
    "CTUD",
    "R_TRIG",
    "F_TRIG",
    "SR",
    "RS",
    "PID",
    "self",
]

_ISSUE_TYPES = {
    Severity.ERROR: fce.IssueType.ERROR,
    Severity.WARNING: fce.IssueType.WARNING,
    Severity.INFO: fce.IssueType.INFO,
}


def main(page: ft.Page) -> None:
    page.title = "Python2PLC"
    page.padding = 16
    page.theme_mode = ft.ThemeMode.SYSTEM
    page.window.width = 1440
    page.window.height = 900
    page.window.min_width = 1120
    page.window.min_height = 700

    editor = fce.CodeEditor(
        value=SAMPLE_PROGRAM,
        language=fce.CodeLanguage.PYTHON,
        code_theme=fce.CodeTheme.ATOM_ONE_DARK,
        text_style=MONO,
        gutter_style=fce.GutterStyle(show_line_numbers=True, show_errors=True),
        autocomplete=True,
        autocomplete_words=AUTOCOMPLETE_WORDS,
        expand=True,
    )
    output = ft.TextField(
        label="Translation",
        multiline=True,
        min_lines=8,
        read_only=True,
        text_style=MONO,
        expand=2,
    )
    diagnostics = ft.ListView(expand=1, spacing=4, auto_scroll=True)
    status = ft.Text("Press Translate to compile the program.", selectable=True)

    # ── The program file ──
    program_name = ft.Text("Untitled", color=ft.Colors.GREY_600, size=13, selectable=True)
    open_button = ft.OutlinedButton(content=ft.Text("Open…"))
    save_program_button = ft.OutlinedButton(content=ft.Text("Save program"))
    save_program_as_button = ft.OutlinedButton(content=ft.Text("Save as…"))
    recent_programs = ft.Dropdown(label="Recent programs", width=400, options=[])
    picker = ft.FilePicker()
    preferences = ft.SharedPreferences()
    page.services.append(picker)
    page.services.append(preferences)
    program_file: dict[str, Path | None] = {"value": None}
    pending_open: dict[str, Path | None] = {"value": None}
    saved_program: dict[str, str] = {"value": SAMPLE_PROGRAM}
    dirty = {"value": False}
    recent: list[str] = []
    recent_key = "recent_programs"

    target = ft.Dropdown(
        label="Target",
        value=TARGET_IEC,
        width=300,
        options=[
            ft.DropdownOption(key=key, text=label)
            for key, label in TARGET_LABELS.items()
        ],
    )
    target_hint = ft.Text(
        capability_hint(TARGET_IEC),
        size=12,
        color=ft.Colors.GREY_600,
        selectable=True,
    )
    capabilities_button = ft.TextButton(content=ft.Text("Capabilities…"))
    cap_title = ft.Text("")
    cap_body = ft.Column([], spacing=8, scroll=ft.ScrollMode.AUTO, expand=True)
    cap_dialog = ft.AlertDialog(
        modal=True,
        title=cap_title,
        content=ft.Container(content=cap_body, width=620, height=420),
        actions=[
            ft.TextButton(
                content=ft.Text("Close"),
                on_click=lambda _: page.pop_dialog(),
            )
        ],
        actions_alignment=ft.MainAxisAlignment.END,
    )
    project = ft.TextField(label="Controller name", value="Conveyor", width=200)
    processor = ft.TextField(label="Processor type (L5X only)", width=200)
    outdir = ft.TextField(label="Save directory", value="out", width=170)
    io_map = ft.TextField(
        label="I/O aliases (L5X only, comma-separated)",
        hint_text="DI0=Local:1:I.Data.0, DO0=Local:1:O.Data.0",
        width=400,
    )

    rss_path = ft.TextField(
        label="Compiled .RSS path",
        hint_text=r"out\Conveyor.RSS",
        width=360,
    )
    station = ft.TextField(label="Emulate station", value="1", width=130)
    export_button = ft.OutlinedButton(content=ft.Text("Send to Starter Lite"))
    emulate_button = ft.OutlinedButton(content=ft.Text("Run in Emulate 500"))

    # ── The built-in soft PLC ──
    sim_scan = ft.TextField(label="Scan (ms)", value="10", width=140, text_style=MONO)
    sim_start_button = ft.FilledButton(content=ft.Text("Start simulation"))
    sim_step_button = ft.OutlinedButton(content=ft.Text("Step"), disabled=True)
    sim_run_button = ft.OutlinedButton(content=ft.Text("Run"), disabled=True)
    sim_reset_button = ft.OutlinedButton(content=ft.Text("Reset"), disabled=True)
    trace_check = ft.Checkbox(label="Record trace", value=True)
    trace_status = ft.Text(
        "Records inputs and outputs.", color=ft.Colors.GREY_600, size=12
    )
    clear_trace_button = ft.TextButton(content=ft.Text("Clear trace"))
    save_trace_button = ft.OutlinedButton(content=ft.Text("Save trace…"))
    trace_view = ft.TextField(
        multiline=True,
        read_only=True,
        text_style=MONO,
        min_lines=6,
        expand=2,
        visible=False,
    )
    wave_canvas = cv.Canvas(shapes=[], expand=2)
    wave_size = {"width": 900.0, "height": 180.0}
    trace_mode = ft.SegmentedButton(
        segments=[
            ft.Segment(value="wave", label="Waveform"),
            ft.Segment(value="table", label="Table"),
        ],
        selected=["wave"],
    )
    sim_status = ft.Text(
        "Start the simulation to compile the Program source, then drive its inputs.",
        selectable=True,
    )
    sim_inputs = ft.Column([], spacing=6, scroll=ft.ScrollMode.AUTO, expand=True)
    sim_outputs = ft.Column([], spacing=6, scroll=ft.ScrollMode.AUTO, expand=True)
    output_values: dict[str, ft.Text] = {}
    sim_watch = ft.DataTable(
        columns=[
            ft.DataColumn(label=ft.Text("Tag")),
            ft.DataColumn(label=ft.Text("Type")),
            ft.DataColumn(label=ft.Text("Value")),
            ft.DataColumn(label=ft.Text("Documentation")),
        ],
        rows=[],
        heading_text_style=ft.TextStyle(weight=ft.FontWeight.BOLD),
        column_spacing=24,
        data_row_min_height=30,
        data_row_max_height=30,
    )
    simulation: dict[str, Simulation | None] = {"value": None}
    watch_values: dict[str, ft.Text] = {}
    running = threading.Event()
    # Why the scan loop was asked to stop, so its exit message does not overwrite
    # a Reset or a new Start with "Paused".
    stopped = {"reason": "pause"}

    # The last successful translation, so Save writes what the window is showing
    # rather than compiling a second time and possibly a different program.
    current: dict[str, Translation | None] = {"value": None}
    last_rss: dict[str, Path | None] = {"path": None}

    def set_status(text: str, colour: str) -> None:
        status.value = text
        status.color = colour
        page.update()

    def set_busy(busy: bool) -> None:
        export_button.disabled = busy
        emulate_button.disabled = busy
        page.update()

    def program_title(name: str, changed: bool) -> str:
        return f"{'*' if changed else ''}{name} - Python2PLC"

    def show_recents() -> None:
        recent_programs.options = [
            ft.DropdownOption(
                key=path,
                text=f"{Path(path).name}  -  {Path(path).parent}",
            )
            for path in recent
        ]
        page.update()

    async def load_recents() -> None:
        """Read the persisted list once the client has mounted the service."""
        try:
            stored = await preferences.get(recent_key)
        except Exception:  # storage is a convenience, not a requirement
            return
        if isinstance(stored, list):
            recent[:] = stored[:5]
            show_recents()

    def add_recent(path: Path) -> None:
        recent[:] = remember_recent(recent, str(path))
        show_recents()
        page.run_task(preferences.set, recent_key, list(recent))

    def forget_recent(path: Path) -> None:
        """Drop a recent path whose file has disappeared."""
        item = str(path)
        if item not in recent:
            return
        recent.remove(item)
        show_recents()
        page.run_task(preferences.set, recent_key, list(recent))

    def open_program(path: Path) -> None:
        try:
            source = read_program(path)
        except (OSError, UnicodeDecodeError) as exc:
            if not path.exists():
                forget_recent(path)
            set_status(f"Could not open {path}: {exc}", ft.Colors.RED_400)
            return
        editor.value = source
        editor.selection = ft.TextSelection(base_offset=0, extent_offset=0)
        program_file["value"] = path
        saved_program["value"] = source
        dirty["value"] = False
        program_name.value = path.name
        page.title = program_title(path.name, False)
        add_recent(path)
        # A preview and diagnostics belong to the text that produced them.
        current["value"] = None
        output.value = ""
        diagnostics.controls.clear()
        editor.issues = []
        set_status(f"Opened {path}.", ft.Colors.GREEN_400)

    def cancel_open(_: object) -> None:
        pending_open["value"] = None
        page.pop_dialog()

    def discard_and_open(_: object) -> None:
        path = pending_open["value"]
        pending_open["value"] = None
        page.pop_dialog()
        if path is not None:
            open_program(path)

    discard_text = ft.Text("")
    discard_dialog = ft.AlertDialog(
        modal=True,
        title=ft.Text("Discard unsaved changes?"),
        content=discard_text,
        actions=[
            ft.TextButton(content=ft.Text("Cancel"), on_click=cancel_open),
            ft.FilledButton(
                content=ft.Text("Discard and open"), on_click=discard_and_open
            ),
        ],
        actions_alignment=ft.MainAxisAlignment.END,
    )

    def request_open(path: Path) -> None:
        """Load a program, asking first when the editor has unsaved changes."""
        if not dirty["value"]:
            open_program(path)
            return
        pending_open["value"] = path
        discard_text.value = (
            f"Open {path.name} and discard the unsaved changes in the editor?"
        )
        page.show_dialog(discard_dialog)

    async def on_open(_: object) -> None:
        try:
            files = await picker.pick_files(
                dialog_title="Open a Python2PLC program",
                file_type=ft.FilePickerFileType.CUSTOM,
                allowed_extensions=["py"],
            )
        except Exception as exc:  # platform pickers fail in platform-specific ways
            set_status(f"Could not open the file picker: {exc}", ft.Colors.RED_400)
            return
        if not files:
            return
        chosen = files[0].path
        if chosen is None:
            set_status("The file picker did not return a path.", ft.Colors.ORANGE_400)
            return
        request_open(Path(chosen))

    def save_program_to(path: Path) -> None:
        try:
            written = write_program(path, editor.value or "")
        except OSError as exc:
            set_status(f"Could not save {path}: {exc}", ft.Colors.RED_400)
            return
        program_file["value"] = written
        saved_program["value"] = editor.value or ""
        dirty["value"] = False
        program_name.value = written.name
        page.title = program_title(written.name, False)
        add_recent(written)
        set_status(f"Saved {written}.", ft.Colors.GREEN_400)

    async def choose_and_save() -> None:
        path = program_file["value"]
        try:
            chosen = await picker.save_file(
                dialog_title="Save the Python2PLC program",
                file_name=path.name if path is not None else "program.py",
                initial_directory=str(path.parent) if path is not None else None,
                file_type=ft.FilePickerFileType.CUSTOM,
                allowed_extensions=["py"],
            )
        except Exception as exc:
            set_status(f"Could not open the file picker: {exc}", ft.Colors.RED_400)
            return
        if chosen:
            save_program_to(Path(chosen))

    async def on_save_program(_: object) -> None:
        path = program_file["value"]
        if path is None:
            await choose_and_save()
        else:
            save_program_to(path)

    async def on_save_program_as(_: object) -> None:
        await choose_and_save()

    def on_recent_select(_: object) -> None:
        chosen = recent_programs.value
        recent_programs.value = None
        page.update()
        if chosen:
            request_open(Path(chosen))

    def on_target_select(_: object) -> None:
        target_hint.value = capability_hint(target.value or TARGET_IEC)
        page.update()

    def show_capabilities(_: object) -> None:
        title, sections = capability_report(target.value or TARGET_IEC)
        cap_title.value = title
        cap_body.controls.clear()
        for heading, body in sections:
            cap_body.controls.append(
                ft.Text(heading, weight=ft.FontWeight.BOLD, size=13)
            )
            cap_body.controls.append(ft.Text(body, selectable=True, size=12))
        page.show_dialog(cap_dialog)

    def on_editor_change(_: object) -> None:
        changed = (editor.value or "") != saved_program["value"]
        if changed == dirty["value"]:
            return
        dirty["value"] = changed
        name = (
            program_file["value"].name
            if program_file["value"] is not None
            else "Untitled"
        )
        page.title = program_title(name, changed)
        page.update()

    async def jump_to(span: SourceSpan) -> None:
        start, end = selection_for_span(editor.value or "", span)
        editor.selection = ft.TextSelection(base_offset=start, extent_offset=end)
        await editor.focus()
        set_status(f"Selected {span}.", ft.Colors.BLUE_400)

    def station_number() -> int | None:
        try:
            number = int((station.value or "1").strip())
        except ValueError:
            set_status("Emulate station must be a whole number.", ft.Colors.RED_400)
            return None
        if not 0 <= number <= 255:
            set_status("Emulate station must be between 0 and 255.", ft.Colors.RED_400)
            return None
        return number

    def show_diagnostics(found: DiagnosticSet) -> None:
        diagnostics.controls.clear()
        issues: list[fce.Issue] = []
        for diagnostic in found.items:
            where = f"{diagnostic.span}: " if diagnostic.span is not None else ""
            line = f"{where}{diagnostic.severity.value} {diagnostic.code}: {diagnostic.message}"
            if diagnostic.help is not None:
                line += f"\n  help: {diagnostic.help}"
            colour = (
                ft.Colors.RED_400
                if diagnostic.severity.value == "error"
                else ft.Colors.ORANGE_400
            )
            item = ft.Text(line, color=colour, selectable=True, size=12)
            span = diagnostic.span
            if span is not None:
                item.on_tap = lambda event, selected=span: page.run_task(
                    jump_to, selected
                )
                issues.append(
                    fce.Issue(
                        # Issue lines are 0-indexed; SourceSpan lines are 1-based.
                        line=max(span.line - 1, 0),
                        message=f"{diagnostic.code}: {diagnostic.message}",
                        type=_ISSUE_TYPES[diagnostic.severity],
                        suggestion=diagnostic.help,
                    )
                )
            diagnostics.controls.append(item)
        editor.issues = issues
        page.update()

    def sim_set_status(text: str, colour: str) -> None:
        sim_status.value = text
        sim_status.color = colour
        page.update()

    def build_watch(sim: Simulation) -> None:
        """Lay the watch table out once; `refresh_sim` only changes the values."""
        watch_values.clear()
        sim_watch.rows.clear()
        for tag in sim.watches:
            value = ft.Text("")
            watch_values[tag.path] = value
            sim_watch.rows.append(
                ft.DataRow(
                    cells=[
                        ft.DataCell(ft.Text(tag.path)),
                        ft.DataCell(ft.Text(tag.type_name)),
                        ft.DataCell(value),
                        ft.DataCell(ft.Text(tag.doc or "")),
                    ]
                )
            )

    def build_outputs(sim: Simulation) -> None:
        """Lay out the read-only outputs column."""
        output_values.clear()
        sim_outputs.controls.clear()
        if not sim.outputs:
            sim_outputs.controls.append(
                ft.Text("This program declares no outputs.", color=ft.Colors.GREY_600)
            )
            return
        for tag in sim.outputs:
            value = ft.Text("", size=14)
            output_values[tag.path] = value
            sim_outputs.controls.append(
                ft.Row(
                    [
                        ft.Text(tag.name, tooltip=tag.doc),
                        value,
                    ],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                )
            )

    def render_wave() -> None:
        """Draw the traced tags as lanes on the canvas, oldest to newest."""
        sim = simulation["value"]
        if sim is None or not wave_canvas.visible:
            wave_canvas.shapes = []
            return
        lanes = waveform_lanes(sim.trace, labels=sim.trace_labels)
        width = wave_size["width"]
        height = wave_size["height"]
        if not lanes or width < WAVE_LABEL_WIDTH + 40 or height < 60:
            wave_canvas.shapes = []
            return
        input_paths = {tag.path for tag in sim.inputs}
        output_paths = {tag.path for tag in sim.outputs}
        label_style = ft.TextStyle(
            size=11, color=ft.Colors.GREY_400, font_family="Consolas"
        )
        axis_style = ft.TextStyle(
            size=10, color=ft.Colors.GREY_500, font_family="Consolas"
        )
        grid_paint = ft.Paint(
            color=ft.Colors.with_opacity(0.18, ft.Colors.GREY_500),
            stroke_width=1,
        )
        top_pad = 8.0
        lane_height = (height - WAVE_AXIS_HEIGHT - top_pad) / len(lanes)
        wave_x = float(WAVE_LABEL_WIDTH)
        wave_width = width - wave_x - 14
        shapes: list[cv.Shape] = []
        for index, lane in enumerate(lanes):
            top = top_pad + index * lane_height
            middle = top + lane_height / 2
            if lane.path in output_paths:
                colour = ft.Colors.GREEN_400
            elif lane.path in input_paths:
                colour = ft.Colors.BLUE_300
            else:
                colour = ft.Colors.AMBER_300
            shapes.append(
                cv.Line(
                    x1=0,
                    y1=top + lane_height,
                    x2=width,
                    y2=top + lane_height,
                    paint=grid_paint,
                )
            )
            shapes.append(
                cv.Text(
                    x=6,
                    y=middle - 9,
                    value=f"{lane.label} = {lane.last}",
                    style=label_style,
                    max_lines=1,
                    max_width=WAVE_LABEL_WIDTH - 12,
                    ellipsis="…",
                )
            )
            paint = ft.Paint(
                color=colour,
                stroke_width=1.6,
                style=ft.PaintingStyle.STROKE,
            )
            pad = min(max(lane_height * 0.18, 2.0), 6.0)
            low = top + lane_height - pad
            high = top + pad
            points = [
                (wave_x + x * wave_width, low + (high - low) * y)
                for x, y in lane.points
            ]
            if len(points) == 1:
                shapes.append(
                    cv.Circle(
                        x=points[0][0],
                        y=points[0][1],
                        radius=2.2,
                        paint=ft.Paint(
                            color=colour, style=ft.PaintingStyle.FILL
                        ),
                    )
                )
            else:
                elements: list[cv.Path.PathElement] = [
                    cv.Path.MoveTo(points[0][0], points[0][1])
                ]
                elements.extend(
                    cv.Path.LineTo(x, y) for x, y in points[1:]
                )
                shapes.append(cv.Path(elements=elements, paint=paint))
        frames = sim.trace.frames[-WAVE_FRAMES:]
        if frames:
            shapes.append(
                cv.Text(
                    x=wave_x,
                    y=height - 15,
                    value=str(frames[0].scan),
                    style=axis_style,
                )
            )
            shapes.append(
                cv.Text(
                    x=width - 60,
                    y=height - 15,
                    value=str(frames[-1].scan),
                    style=axis_style,
                )
            )
        wave_canvas.shapes = shapes

    def refresh_sim() -> None:
        """Write the runtime's current memory image into the tables."""
        sim = simulation["value"]
        if sim is None:
            for value in watch_values.values():
                value.value = ""
            for value in output_values.values():
                value.value = ""
            trace_view.value = ""
            trace_status.value = "Records inputs and outputs."
            trace_status.color = ft.Colors.GREY_600
        else:
            snapshot = sim.snapshot()
            for tag in sim.watches:
                watch_values[tag.path].value = format_value(snapshot.get(tag.path))
            for tag in sim.outputs:
                raw = snapshot.get(tag.path)
                cell = output_values[tag.path]
                cell.value = format_value(raw)
                if tag.is_bool:
                    cell.color = ft.Colors.GREEN_400 if raw else ft.Colors.GREY_500
            trace = sim.trace
            trace_view.value = trace_text(
                trace,
                labels=sim.trace_labels,
                limit=TRACE_DISPLAY,
                newest_first=True,
            )
            if sim.trace_full:
                trace_status.value = (
                    f"Trace full at {sim.trace_limit} frames; Clear to record again."
                )
                trace_status.color = ft.Colors.ORANGE_400
            elif trace:
                hidden = (
                    f", showing last {TRACE_DISPLAY}"
                    if len(trace) > TRACE_DISPLAY
                    else ""
                )
                state = "" if sim.recording else ", recording off"
                trace_status.value = f"{len(trace)} frames{hidden}{state}."
                trace_status.color = ft.Colors.GREY_600
            else:
                trace_status.value = "0 frames." if sim.recording else "Recording off."
                trace_status.color = ft.Colors.GREY_600
        render_wave()
        page.update()

    def on_wave_resize(event: cv.CanvasResizeEvent) -> None:
        wave_size["width"] = float(event.width)
        wave_size["height"] = float(event.height)
        render_wave()
        page.update()

    def on_trace_mode(_: object) -> None:
        wave = "wave" in (trace_mode.selected or [])
        wave_canvas.visible = wave
        trace_view.visible = not wave
        refresh_sim()

    def drive_bool(path: str, value: bool) -> None:
        sim = simulation["value"]
        if sim is None:
            return
        sim.drive(path, value)
        sim_set_status(
            f"{path} = {format_value(value)}. Press Step, or Run to keep scanning.",
            ft.Colors.BLUE_400,
        )

    def drive_number(path: str, type_name: str, raw: str) -> None:
        sim = simulation["value"]
        if sim is None:
            return
        text = raw.strip()
        real = type_name in ("REAL", "LREAL")
        try:
            value = float(text) if real else int(text)
        except ValueError:
            sim_set_status(
                f"{path} needs {'a number' if real else 'a whole number'}.",
                ft.Colors.RED_400,
            )
            return
        sim.drive(path, value)
        sim_set_status(
            f"{path} = {format_value(value)}. Press Step, or Run to keep scanning.",
            ft.Colors.BLUE_400,
        )

    def build_inputs(sim: Simulation) -> None:
        sim_inputs.controls.clear()
        if not sim.inputs:
            sim_inputs.controls.append(
                ft.Text("This program declares no inputs.", color=ft.Colors.GREY_600)
            )
            return
        snapshot = sim.snapshot()
        for tag in sim.inputs:
            if tag.is_bool:
                sim_inputs.controls.append(
                    ft.Checkbox(
                        label=tag.name,
                        value=bool(snapshot.get(tag.path, False)),
                        tooltip=tag.doc,
                        on_change=lambda event, path=tag.path: drive_bool(
                            path, bool(event.control.value)
                        ),
                    )
                )
            else:
                sim_inputs.controls.append(
                    ft.TextField(
                        label=f"{tag.name} ({tag.type_name})",
                        value=format_value(snapshot.get(tag.path, 0)),
                        width=260,
                        text_style=MONO,
                        tooltip=tag.doc,
                        on_submit=lambda event, path=tag.path, type_name=tag.type_name: (
                            drive_number(path, type_name, event.control.value or "")
                        ),
                        on_blur=lambda event, path=tag.path, type_name=tag.type_name: (
                            drive_number(path, type_name, event.control.value or "")
                        ),
                    )
                )

    def show_fault(fault: Fault) -> None:
        where = f" at {fault.span}" if fault.span is not None else ""
        sim_set_status(
            f"Fault {fault.code}: {fault.message}{where}", ft.Colors.RED_400
        )

    def on_trace_toggle(_: object) -> None:
        sim = simulation["value"]
        if sim is None:
            return
        sim.set_trace(bool(trace_check.value))
        refresh_sim()

    def on_clear_trace(_: object) -> None:
        sim = simulation["value"]
        if sim is None:
            return
        sim.clear_trace()
        refresh_sim()

    async def on_save_trace(_: object) -> None:
        sim = simulation["value"]
        if sim is None or not sim.trace:
            trace_status.value = "No frames to save."
            trace_status.color = ft.Colors.ORANGE_400
            page.update()
            return
        stem = (
            program_file["value"].stem
            if program_file["value"] is not None
            else (project.value or "Program")
        )
        try:
            chosen = await picker.save_file(
                dialog_title="Save the trace",
                file_name=f"{stem}.trace.csv",
                file_type=ft.FilePickerFileType.CUSTOM,
                allowed_extensions=["csv"],
            )
        except Exception as exc:
            trace_status.value = f"Could not open the file picker: {exc}"
            trace_status.color = ft.Colors.RED_400
            page.update()
            return
        if not chosen:
            return
        try:
            written = write_trace(Path(chosen), sim.trace)
        except OSError as exc:
            trace_status.value = f"Could not save the trace: {exc}"
            trace_status.color = ft.Colors.RED_400
        else:
            trace_status.value = (
                f"Saved {len(sim.trace)} frames to {written.name}."
            )
            trace_status.color = ft.Colors.GREEN_400
        page.update()

    def on_sim_step(_: object) -> None:
        sim = simulation["value"]
        if sim is None:
            return
        fault = sim.step()
        refresh_sim()
        if fault is None:
            sim_set_status(
                f"Scan {sim.runtime.scan_count} complete.", ft.Colors.GREEN_400
            )
        else:
            show_fault(fault)

    async def run_loop(sim: Simulation) -> None:
        """Scan on the page's event loop, so every update reaches the client."""
        interval = max(sim.runtime.scan_ns / 1_000_000_000, 0.001)
        ticks = 0
        while running.is_set() and simulation["value"] is sim:
            fault = sim.step()
            ticks += 1
            if ticks % 10 == 0:
                sim_status.value = (
                    f"Running, scan {sim.runtime.scan_count} "
                    f"({sim.runtime.scan_ns // 1_000_000} ms)."
                )
                sim_status.color = ft.Colors.BLUE_400
                refresh_sim()
            if fault is not None:
                refresh_sim()
                if simulation["value"] is sim:
                    running.clear()
                    sim_run_button.content = ft.Text("Run")
                    sim_step_button.disabled = False
                    show_fault(fault)
                return
            await asyncio.sleep(interval)
        refresh_sim()
        if simulation["value"] is sim:
            sim_run_button.content = ft.Text("Run")
            sim_step_button.disabled = False
            if stopped["reason"] == "pause":
                sim_status.value = f"Paused at scan {sim.runtime.scan_count}."
                sim_status.color = ft.Colors.ORANGE_400
            page.update()

    def on_sim_run(_: object) -> None:
        sim = simulation["value"]
        if sim is None:
            return
        if running.is_set():
            stopped["reason"] = "pause"
            running.clear()
            return
        if sim.faulted is not None:
            sim_set_status("Reset the fault before running.", ft.Colors.ORANGE_400)
            return
        running.set()
        sim_run_button.content = ft.Text("Pause")
        sim_step_button.disabled = True
        sim_set_status(
            f"Running, {sim.runtime.scan_ns // 1_000_000} ms scan.", ft.Colors.BLUE_400
        )
        page.run_task(run_loop, sim)

    def on_sim_reset(_: object) -> None:
        sim = simulation["value"]
        if sim is None:
            return
        stopped["reason"] = "reset"
        running.clear()
        sim.reset()
        sim_run_button.content = ft.Text("Run")
        sim_step_button.disabled = False
        refresh_sim()
        sim_set_status(
            "Reset to power-up state; the inputs you set are kept.",
            ft.Colors.GREEN_400,
        )

    def on_sim_start(_: object) -> None:
        stopped["reason"] = "start"
        running.clear()
        try:
            scan_ms = int((sim_scan.value or "10").strip())
        except ValueError:
            sim_set_status(
                "Scan time must be a whole number of milliseconds.", ft.Colors.RED_400
            )
            return
        if scan_ms <= 0:
            sim_set_status("Scan time must be positive.", ft.Colors.RED_400)
            return
        result = start_simulation(
            editor.value or "",
            project_name=project.value or "Program",
            scan_ms=scan_ms,
            trace=bool(trace_check.value),
        )
        if isinstance(result, Err):
            simulation["value"] = None
            sim_inputs.controls.clear()
            sim_outputs.controls.clear()
            output_values.clear()
            watch_values.clear()
            sim_watch.rows.clear()
            refresh_sim()
            sim_step_button.disabled = True
            sim_run_button.disabled = True
            sim_reset_button.disabled = True
            sim_run_button.content = ft.Text("Run")
            show_diagnostics(result.diagnostics)
            sim_set_status(
                f"Refused: {first_error_message(result.diagnostics)}",
                ft.Colors.RED_400,
            )
            return
        sim = result.value
        simulation["value"] = sim
        build_inputs(sim)
        build_outputs(sim)
        build_watch(sim)
        sim_step_button.disabled = False
        sim_run_button.disabled = False
        sim_reset_button.disabled = False
        sim_run_button.content = ft.Text("Run")
        refresh_sim()
        sim_set_status(
            f"Ready: {len(sim.watches)} tags, {len(sim.inputs)} inputs. "
            "Drive an input, then Step or press Run.",
            ft.Colors.GREEN_400,
        )

    def on_translate(_: object) -> None:
        parsed_io = parse_io_map(
            [part.strip() for part in (io_map.value or "").split(",") if part.strip()]
        )
        if isinstance(parsed_io, Err):
            current["value"] = None
            output.value = ""
            show_diagnostics(parsed_io.diagnostics)
            status.value = f"I/O map: {first_error_message(parsed_io.diagnostics)}"
            status.color = ft.Colors.RED_400
            page.update()
            return
        result = translate(
            editor.value or "",
            target=target.value or TARGET_IEC,
            project_name=project.value or "Program",
            processor=processor.value or None,
            io_aliases=parsed_io.value or None,
        )
        if isinstance(result, Err):
            current["value"] = None
            output.value = ""
            show_diagnostics(result.diagnostics)
            status.value = f"Refused: {first_error_message(result.diagnostics)}"
            status.color = ft.Colors.RED_400
        else:
            current["value"] = result.value
            output.value = result.value.preview
            show_diagnostics(result.value.diagnostics)
            status.value = f"Translated: {diagnostics_text(result.value)}"
            status.color = ft.Colors.GREEN_400
            if target.value == TARGET_ML1100:
                rss_path.value = str(
                    default_rss_path(Path(outdir.value or "out"), result.value)
                )
                last_rss["path"] = None
        page.update()

    def on_save(_: object) -> None:
        translation = current["value"]
        if translation is None:
            status.value = "Translate a program first."
            status.color = ft.Colors.ORANGE_400
            page.update()
            return
        written = save(Path(outdir.value or "out"), translation)
        if isinstance(written, Err):
            status.value = first_error_message(written.diagnostics)
            status.color = ft.Colors.RED_400
        else:
            status.value = "Saved: " + ", ".join(str(path) for path in written.value)
            status.color = ft.Colors.GREEN_400
        page.update()

    async def worker_status(text: str, colour: str) -> None:
        """Apply a worker's result on the page's event loop.

        A `run_thread` worker must not call `page.update()` itself: the field
        change is local to that thread and only reaches the client with the next
        loop-side update. `run_task` puts the write back on the loop, so the
        status bar and the re-enabled buttons appear when the work finishes.
        """
        set_busy(False)
        set_status(text, colour)

    def export_worker(
        rungs: tuple[str, ...],
        data_files: tuple[DataFile, ...],
        database_csv: str,
        subroutines: tuple[SubroutineFile, ...],
        path: Path,
    ) -> None:
        try:
            written = export_project(
                rungs,
                path,
                data_files=data_files,
                database_csv=database_csv,
                subroutines=subroutines,
            )
        except RockwellError as exc:
            page.run_task(worker_status, str(exc), ft.Colors.RED_400)
        except Exception as exc:  # Windows automation can raise many exception types
            page.run_task(
                worker_status, f"Starter Lite export failed: {exc}", ft.Colors.RED_400
            )
        else:
            last_rss["path"] = written
            page.run_task(
                worker_status, f"Compiled project: {written}", ft.Colors.GREEN_400
            )

    def emulate_worker(path: Path, number: int) -> None:
        try:
            open_in_emulate(path, station=number)
        except RockwellError as exc:
            page.run_task(worker_status, str(exc), ft.Colors.RED_400)
        except Exception as exc:  # Windows automation can raise many exception types
            page.run_task(
                worker_status, f"Emulate step failed: {exc}", ft.Colors.RED_400
            )
        else:
            page.run_task(
                worker_status,
                f"Emulate is running {path.name}.",
                ft.Colors.GREEN_400,
            )

    def on_export(_: object) -> None:
        translation = current["value"]
        if translation is None:
            set_status("Translate a program first.", ft.Colors.ORANGE_400)
            return
        if target.value != TARGET_ML1100:
            set_status(
                "The Starter Lite export needs the MicroLogix 1100 target; "
                "Starter Lite does not support the 1400.",
                ft.Colors.ORANGE_400,
            )
            return
        try:
            rungs = artifact_rungs(translation.preview)
            data_files = artifact_data_files(translation.preview)
            database_csv = artifact_database_csv(translation.preview)
            subroutines = artifact_subroutines(translation.preview)
        except RockwellError as exc:
            set_status(str(exc), ft.Colors.RED_400)
            return
        raw = (rss_path.value or "").strip()
        path = Path(raw) if raw else default_rss_path(Path(outdir.value or "out"), translation)
        if path.suffix.lower() != ".rss":
            path = path.with_suffix(".RSS")
        rss_path.value = str(path)
        set_busy(True)
        set_status(
            f"Entering {len(rungs)} rungs in Starter Lite"
            + (f" and {len(subroutines)} subroutine files..." if subroutines else "..."),
            ft.Colors.BLUE_400,
        )
        page.run_thread(
            export_worker, rungs, data_files, database_csv, subroutines, path
        )

    def on_emulate(_: object) -> None:
        number = station_number()
        if number is None:
            return
        raw = (rss_path.value or "").strip()
        path = last_rss["path"]
        if path is None and raw:
            candidate = Path(raw)
            if candidate.suffix.lower() != ".rss":
                candidate = candidate.with_suffix(".RSS")
            if candidate.exists():
                path = candidate
        if path is None or not path.exists():
            set_status("Export a compiled .RSS from Starter Lite first.", ft.Colors.ORANGE_400)
            return
        set_busy(True)
        set_status(f"Loading {path.name} in RSLogix Emulate 500...", ft.Colors.BLUE_400)
        page.run_thread(emulate_worker, path, number)

    open_button.on_click = on_open
    save_program_button.on_click = on_save_program
    save_program_as_button.on_click = on_save_program_as
    recent_programs.on_select = on_recent_select
    target.on_select = on_target_select
    capabilities_button.on_click = show_capabilities
    editor.on_change = on_editor_change
    export_button.on_click = on_export
    emulate_button.on_click = on_emulate
    sim_start_button.on_click = on_sim_start
    sim_step_button.on_click = on_sim_step
    sim_run_button.on_click = on_sim_run
    sim_reset_button.on_click = on_sim_reset
    trace_check.on_change = on_trace_toggle
    clear_trace_button.on_click = on_clear_trace
    save_trace_button.on_click = on_save_trace
    trace_mode.on_change = on_trace_mode
    wave_canvas.on_resize = on_wave_resize
    page.on_disconnect = lambda _: running.clear()

    translate_view = ft.Column(
        [
            ft.Container(height=10),
            ft.Row(
                [target, project, processor, outdir, io_map],
                wrap=True,
                spacing=12,
                run_spacing=8,
            ),
            ft.Row(
                [target_hint, capabilities_button],
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            ft.Row(
                [
                    rss_path,
                    station,
                    export_button,
                    emulate_button,
                    ft.Text(
                        "Starter Lite / Emulate 500 - Windows, elevated",
                        color=ft.Colors.GREY_600,
                        size=11,
                    ),
                ],
                wrap=True,
                spacing=12,
                run_spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                visible=sys.platform == "win32",
            ),
            ft.Row(
                [
                    open_button,
                    save_program_button,
                    save_program_as_button,
                    program_name,
                    recent_programs,
                ],
                wrap=True,
                spacing=12,
                run_spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            ft.Row(
                [
                    ft.Column([editor], expand=3),
                    ft.Column(
                        [
                            ft.Row(
                                [
                                    ft.FilledButton(
                                        content=ft.Text("Translate"),
                                        on_click=on_translate,
                                    ),
                                    ft.OutlinedButton(
                                        content=ft.Text("Write files"),
                                        on_click=on_save,
                                    ),
                                ],
                                spacing=8,
                            ),
                            output,
                            ft.Text("Diagnostics", weight=ft.FontWeight.BOLD),
                            diagnostics,
                        ],
                        expand=2,
                        spacing=8,
                    ),
                ],
                expand=True,
                spacing=16,
                vertical_alignment=ft.CrossAxisAlignment.START,
            ),
            status,
        ],
        expand=True,
        spacing=14,
    )

    simulate_view = ft.Column(
        [
            ft.Container(height=10),
            ft.Row(
                [
                    sim_start_button,
                    sim_scan,
                    sim_step_button,
                    sim_run_button,
                    sim_reset_button,
                ],
                wrap=True,
                spacing=12,
                run_spacing=8,
            ),
            sim_status,
            ft.Row(
                [
                    ft.Column(
                        [
                            ft.Text("Inputs", weight=ft.FontWeight.BOLD),
                            sim_inputs,
                        ],
                        expand=1,
                    ),
                    ft.Column(
                        [
                            ft.Text("Outputs", weight=ft.FontWeight.BOLD),
                            sim_outputs,
                        ],
                        expand=1,
                    ),
                    ft.Column(
                        [
                            ft.Text("Tags", weight=ft.FontWeight.BOLD),
                            ft.Column(
                                [sim_watch],
                                scroll=ft.ScrollMode.AUTO,
                                expand=True,
                            ),
                        ],
                        expand=2,
                    ),
                ],
                expand=3,
                spacing=24,
                vertical_alignment=ft.CrossAxisAlignment.START,
            ),
            ft.Row(
                [
                    ft.Text("Trace", weight=ft.FontWeight.BOLD),
                    trace_check,
                    trace_status,
                    clear_trace_button,
                    save_trace_button,
                    trace_mode,
                ],
                spacing=12,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            trace_view,
            wave_canvas,
        ],
        expand=True,
        spacing=14,
    )

    page.add(
        ft.Column(
            [
                ft.Row(
                    [
                        ft.Text("Python2PLC", size=24, weight=ft.FontWeight.BOLD),
                        ft.Text(
                            "write, translate, simulate",
                            color=ft.Colors.GREY_600,
                            size=13,
                        ),
                    ],
                    spacing=12,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                ft.Tabs(
                    length=2,
                    selected_index=0,
                    expand=True,
                    content=ft.Column(
                        [
                            ft.TabBar(
                                tabs=[
                                    ft.Tab(label="Translate"),
                                    ft.Tab(label="Simulate"),
                                ]
                            ),
                            ft.TabBarView(
                                expand=True,
                                controls=[translate_view, simulate_view],
                            ),
                        ],
                        expand=True,
                        spacing=0,
                    ),
                ),
            ],
            expand=True,
            spacing=10,
        )
    )
    # Send the initial tree (which mounts the picker and preferences services)
    # before asking the client for the persisted recent-program list.
    page.update()
    page.run_task(load_recents)


def run() -> None:
    """Open the window. The CLI calls this; it blocks until the window closes.

    Flet 1.0 split the desktop client into `flet-desktop`. The core package can
    be imported without it, and `ft.run` then fails with a message about running
    pip; catching the condition here turns that into the one command a user can
    act on.
    """
    import importlib.util

    if importlib.util.find_spec("flet_desktop") is None:
        raise SystemExit(
            "p2plc gui needs the Flet desktop client: run "
            "`uv sync --extra gui` (or `uv pip install 'flet[desktop]'`)."
        )
    ft.run(main)


if __name__ == "__main__":
    run()
