"""The Flet window: one editor, one target, one translation, one diagnostics list.

Nothing here decides what a translation *is*. The buttons call `controller.py`,
which runs the same compiler, target negotiation and writer the command line
runs; this module only turns the result into controls. That boundary is why the
GUI's behaviour can be tested without a desktop client (see
``tests/gui/test_controller.py``).
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any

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
from ..sim import Fault, Trace
from ..targets.micrologix.ladder import DataFile, SubroutineFile
from .chassis import chassis_terminals, draw_chassis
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
from .ladder_canvas import build_layout, draw_ladder
from .ladder_editor import (
    PALETTE,
    Instruction,
    LadderFile,
    Rung,
    ladder_files_text,
    palette_entry,
    parse_rungs,
    short_rung,
)
from .simulator import (
    PLAYBACK_SPEEDS,
    TRACE_DISPLAY,
    WAVE_FRAMES,
    Playback,
    Simulation,
    format_value,
    trace_text,
    write_trace,
)
from .simulator import (
    start as start_simulation,
)
from .waveform import WavePane, draw_waveform, snapshot_payload

MONO = ft.TextStyle(font_family="Consolas", size=12)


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
    # Fit the whole editor to the display; a fixed logical size is scaled by
    # Windows DPI and can open larger than the screen at 125-150%.
    page.window.maximized = True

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
        height=260,
        visible=False,
    )
    wave_canvas = cv.Canvas(shapes=[])
    play_button = ft.OutlinedButton(content=ft.Text("Play"), disabled=True)
    playback_speed = ft.Dropdown(
        options=[
            ft.DropdownOption(key=f"{speed:g}", text=f"{speed:g}x")
            for speed in PLAYBACK_SPEEDS
        ],
        value="1",
        width=100,
        dense=True,
        label="Speed",
    )
    live_button = ft.TextButton(content=ft.Text("Live"), disabled=True)
    detach_button = ft.OutlinedButton(content=ft.Text("Detach"), disabled=True)
    playback_status = ft.Text("Live", size=12, color=ft.Colors.GREY_600)
    wave_pane = WavePane(
        wave_canvas,
        viewport_height=360.0,
        controls={
            "play": play_button,
            "speed": playback_speed,
            "live": live_button,
            "status": playback_status,
        },
    )
    wave_viewport = ft.Container(
        content=ft.Column(
            [wave_canvas],
            scroll=ft.ScrollMode.AUTO,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            expand=True,
        ),
        height=360,
        clip_behavior=ft.ClipBehavior.HARD_EDGE,
    )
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
    input_checks: dict[str, ft.Checkbox] = {}
    sim_watch = ft.ListView([], spacing=2, height=180, padding=0)

    chassis_start_button = ft.FilledButton(content=ft.Text("Start simulation"))
    open_3d_button = ft.FilledTonalButton(content=ft.Text("Open 3D window"))
    chassis_step_button = ft.OutlinedButton(content=ft.Text("Step"), disabled=True)
    chassis_run_button = ft.OutlinedButton(content=ft.Text("Run"), disabled=True)
    chassis_reset_button = ft.OutlinedButton(content=ft.Text("Reset"), disabled=True)
    chassis_status = ft.Text(
        "Start the simulation in this tab or the Simulate tab.",
        selectable=True,
    )
    chassis_canvas = cv.Canvas(shapes=[], expand=True)
    chassis_overlay = ft.Stack([], expand=True)
    chassis_stack = ft.Stack(
        [chassis_canvas, chassis_overlay],
        expand=True,
        fit=ft.StackFit.EXPAND,
        clip_behavior=ft.ClipBehavior.HARD_EDGE,
    )
    chassis_frame = ft.Container(
        content=chassis_stack,
        height=420,
        clip_behavior=ft.ClipBehavior.HARD_EDGE,
    )
    chassis_size = {"width": 900.0, "height": 500.0}

    ladder_status = ft.Text(
        "Translate with the MicroLogix 1100 target to load the generated ladder.",
        size=12,
        color=ft.Colors.GREY_600,
        selectable=True,
    )
    ladder_reload_button = ft.OutlinedButton(
        content=ft.Text("Reload from translation")
    )
    ladder_file = ft.Dropdown(
        label="Program file",
        width=260,
        options=[],
        value="0",
    )
    ladder_save_button = ft.OutlinedButton(content=ft.Text("Save ladder…"))
    ladder_send_button = ft.FilledButton(content=ft.Text("Send to Starter Lite"))
    ladder_detach_button = ft.OutlinedButton(
        content=ft.Text("Open ladder window")
    )
    ladder_add_rung_button = ft.OutlinedButton(content=ft.Text("Add rung"))
    ladder_delete_rung_button = ft.OutlinedButton(content=ft.Text("Delete rung"))
    ladder_rung_list = ft.Column(
        [], spacing=4, scroll=ft.ScrollMode.AUTO, expand=True
    )
    ladder_canvas = cv.Canvas(shapes=[])
    ladder_hit = ft.Stack([], expand=True)
    ladder_preview_stack = ft.Stack(
        [ladder_canvas, ladder_hit],
        width=900,
        height=180,
    )
    ladder_preview = ft.Stack(
        [
            ft.Row(
                [ladder_preview_stack],
                scroll=ft.ScrollMode.AUTO,
                spacing=0,
            ),
            # The right power rail belongs to the pane, not the scrolling rung.
            ft.Container(
                width=2,
                bgcolor="#111111",
                right=0,
                top=12,
                bottom=16,
            ),
        ],
        expand=True,
    )
    ladder_preview_box = ft.Container(
        content=ladder_preview,
        height=230,
        padding=8,
        border_radius=8,
        bgcolor=ft.Colors.GREY_100,
        border=ft.Border.all(1, ft.Colors.GREY_400),
        clip_behavior=ft.ClipBehavior.HARD_EDGE,
    )
    ladder_mnemonic = ft.TextField(
        label="Mnemonic", width=130, text_style=MONO
    )
    ladder_operands = ft.TextField(
        label="Operands (space separated)", expand=True, text_style=MONO
    )
    ladder_apply_button = ft.FilledTonalButton(content=ft.Text("Apply"))
    ladder_delete_instruction_button = ft.OutlinedButton(
        content=ft.Text("Delete instruction")
    )
    ladder_left_button = ft.OutlinedButton(content=ft.Text("←"))
    ladder_right_button = ft.OutlinedButton(content=ft.Text("→"))
    ladder_goto_sub_button = ft.OutlinedButton(
        content=ft.Text("Go to subroutine")
    )
    ladder_edit_status = ft.Text("", size=12, color=ft.Colors.GREY_600)
    ladder_palette = ft.Column(
        [], spacing=6, scroll=ft.ScrollMode.AUTO, expand=True
    )
    ladder_files: list[LadderFile] = [LadderFile(None, "main")]
    ladder_active = {"file": 0}
    ladder_rungs: list[Rung] = ladder_files[0].rungs
    ladder_selection = {"rung": 0, "instruction": 0}
    ladder_dirty = {"value": False}
    # page.width can be stale until the first resize event; the event carries
    # the logical width the Row is actually laid out in.
    ladder_view_width = {"value": 0.0}

    chassis_dir = Path(tempfile.mkdtemp(prefix="p2plc_chassis_"))
    chassis_state_path = chassis_dir / "state.json"
    chassis_command_dir = chassis_dir / "commands"
    chassis_command_dir.mkdir()
    chassis_process: dict[str, subprocess.Popen[bytes] | None] = {"process": None}
    ladder_window_process: dict[str, subprocess.Popen[bytes] | None] = {
        "process": None
    }
    ladder_state_path = chassis_dir / "ladder.json"
    chassis_active = {"running": True}
    simulation: dict[str, Simulation | None] = {"value": None}
    watch_values: dict[str, ft.Text] = {}
    running = threading.Event()
    # Why the scan loop was asked to stop, so its exit message does not overwrite
    # a Reset or a new Start with "Paused".
    stopped = {"reason": "pause"}

    playback: dict[str, Playback | None] = {"value": None}
    playback_speed_value = {"value": 1.0}
    playback_task = {"running": False}
    wave_window_process: dict[str, subprocess.Popen[bytes] | None] = {
        "process": None
    }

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
        chassis_status.value = text
        chassis_status.color = colour
        page.update()

    def publish_chassis_state(
        sim: Simulation | None, snapshot: dict[str, object]
    ) -> None:
        """Write the state the native 3D window polls through the temp directory."""
        if sim is None:
            state: dict[str, object] = {
                "ready": False,
                "running": False,
                "scan": 0,
                "status": sim_status.value,
                "fault": None,
                "inputs": [],
                "outputs": [],
            }
        else:
            def tag_state(tag: Any) -> dict[str, object]:
                return {
                    "path": tag.path,
                    "name": tag.name,
                    "kind": tag.io_kind,
                    "channel": tag.channel,
                    "is_bool": tag.is_bool,
                    "value": snapshot.get(tag.path),
                    "doc": tag.doc,
                }

            fault = sim.faulted
            state = {
                "ready": True,
                "running": running.is_set(),
                "scan": sim.runtime.scan_count,
                "status": sim_status.value,
                "fault": (
                    None if fault is None else f"{fault.code}: {fault.message}"
                ),
                "inputs": [tag_state(tag) for tag in sim.inputs],
                "outputs": [tag_state(tag) for tag in sim.outputs],
            }
        temporary = chassis_state_path.with_suffix(".tmp")
        try:
            temporary.write_text(json.dumps(state), encoding="utf-8")
            os.replace(temporary, chassis_state_path)
        except OSError:
            return

    def build_watch(sim: Simulation) -> None:
        """Lay the watch list out once; `refresh_sim` only changes the values."""
        watch_values.clear()
        sim_watch.controls.clear()
        for tag in sim.watches:
            value = ft.Text("", size=13, font_family="Consolas")
            watch_values[tag.path] = value
            sim_watch.controls.append(
                ft.Row(
                    [
                        ft.Text(
                            tag.path,
                            width=180,
                            size=12,
                            max_lines=1,
                            overflow=ft.TextOverflow.ELLIPSIS,
                            tooltip=tag.doc,
                        ),
                        ft.Text(tag.type_name, width=56, size=12),
                        value,
                    ],
                    spacing=8,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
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

    def _wave_trace(sim: Simulation) -> Trace:
        """The frames the waveform shows: the frozen playback or the live tail."""
        state = playback["value"]
        if state is not None:
            return state.trace
        return Trace(sim.trace.frames[-WAVE_FRAMES:], sim.trace.columns)

    def draw_wave(pane: WavePane) -> None:
        sim = simulation["value"]
        if sim is None or not pane.canvas.visible:
            pane.canvas.shapes = []
            return
        draw_waveform(
            pane,
            _wave_trace(sim),
            labels=sim.trace_labels,
            inputs={tag.path for tag in sim.inputs},
            outputs={tag.path for tag in sim.outputs},
            playback=playback["value"],
        )

    def render_waves() -> None:
        draw_wave(wave_pane)

    def on_chassis_canvas_resize(event: cv.CanvasResizeEvent) -> None:
        """The canvas is the drawing space; its size is the geometry's size."""
        chassis_size["width"] = float(event.width)
        chassis_size["height"] = float(event.height)
        render_chassis()
        page.update()

    def toggle_chassis_input(path: str) -> None:
        sim = simulation["value"]
        if sim is None:
            return
        drive_bool(path, not bool(sim.snapshot().get(path, False)))

    def render_chassis() -> None:
        """Draw the isometric chassis and its click targets from the live image.

        Flet reports the canvas size in device pixels while it scales shape
        coordinates by the page's device pixel ratio, so the geometry and the
        hit areas are divided by that ratio.
        """
        sim = simulation["value"]
        ratio = float(getattr(page.media, "device_pixel_ratio", 0) or 1.0)
        if ratio <= 0:
            ratio = 1.0
        width = chassis_size["width"] / ratio
        height = chassis_size["height"] / ratio
        if width < 320 or height < 180:
            chassis_canvas.shapes = []
            chassis_overlay.controls.clear()
            return
        values = sim.snapshot() if sim is not None else {}
        terminals = (
            chassis_terminals(
                sim.inputs,
                sim.outputs,
                values,
                width=width,
                height=height,
            )
            if sim is not None
            else ()
        )
        draw_chassis(chassis_canvas, terminals, width=width, height=height)
        controls: list[ft.Control] = []
        for terminal in terminals:
            tip = (
                f"{terminal.name} ({terminal.label}) = "
                f"{format_value(terminal.value)}"
            )
            if terminal.is_input and terminal.is_bool:
                controls.append(
                    ft.GestureDetector(
                        content=ft.Container(
                            bgcolor=ft.Colors.with_opacity(
                                0.01, ft.Colors.BLACK
                            ),
                            tooltip=tip,
                        ),
                        on_tap=lambda _, path=terminal.path: (
                            toggle_chassis_input(path)
                        ),
                        left=terminal.hit_left,
                        top=terminal.hit_top,
                        width=terminal.hit_width,
                        height=terminal.hit_height,
                    )
                )
            else:
                controls.append(
                    ft.Container(
                        left=terminal.hit_left,
                        top=terminal.hit_top,
                        width=terminal.hit_width,
                        height=terminal.hit_height,
                        bgcolor=ft.Colors.with_opacity(0.01, ft.Colors.BLACK),
                        tooltip=tip,
                    )
                )
        chassis_overlay.controls = controls

    def sync_chassis_controls() -> None:
        chassis_step_button.disabled = sim_step_button.disabled
        chassis_run_button.disabled = sim_run_button.disabled
        content = sim_run_button.content
        label = content.value if isinstance(content, ft.Text) else "Run"
        chassis_run_button.content = ft.Text(label)
        chassis_reset_button.disabled = sim_reset_button.disabled

    def _ladder_rung() -> Rung | None:
        if not 0 <= ladder_selection["rung"] < len(ladder_rungs):
            return None
        return ladder_rungs[ladder_selection["rung"]]

    def _ladder_instruction() -> Instruction | None:
        rung = _ladder_rung()
        if rung is None or not 0 <= ladder_selection["instruction"] < len(
            rung.instructions
        ):
            return None
        return rung.instructions[ladder_selection["instruction"]]

    def _is_end_rung() -> bool:
        return (
            ladder_active["file"] == 0
            and ladder_selection["rung"] == len(ladder_rungs)
        )

    def _end_rung() -> Rung:
        return Rung([Instruction("END")])

    def _subroutine_file_index(number: str) -> int | None:
        for index, file in enumerate(ladder_files):
            if file.number is not None and str(file.number) == number:
                return index
        return None

    def _jsr_target(instruction: Instruction | None) -> tuple[str, int | None]:
        if instruction is None or instruction.mnemonic != "JSR":
            return "", None
        if not instruction.operands:
            return "", None
        number = instruction.operands[0]
        return number, _subroutine_file_index(number)

    def render_ladder_rungs() -> None:
        ladder_rung_list.controls.clear()
        if not ladder_rungs:
            ladder_rung_list.controls.append(
                ft.Text(
                    "No ladder loaded. Translate with the MicroLogix 1100 "
                    "target, then press Reload.",
                    size=12,
                    color=ft.Colors.GREY_600,
                    width=206,
                )
            )
        else:
            for index, rung in enumerate(ladder_rungs):
                selected = index == ladder_selection["rung"]
                ladder_rung_list.controls.append(
                    ft.Container(
                        content=ft.Column(
                            [
                                ft.Text(
                                    f"Rung {index + 1}",
                                    size=12,
                                    weight=(
                                        ft.FontWeight.BOLD
                                        if selected
                                        else ft.FontWeight.NORMAL
                                    ),
                                ),
                                ft.Text(
                                    short_rung(rung),
                                    size=10,
                                    color=ft.Colors.GREY_500,
                                    max_lines=2,
                                    overflow=ft.TextOverflow.ELLIPSIS,
                                ),
                            ],
                            spacing=1,
                        ),
                        padding=6,
                        border_radius=6,
                        bgcolor=(
                            ft.Colors.with_opacity(0.18, ft.Colors.BLUE)
                            if selected
                            else None
                        ),
                        on_click=lambda _, position=index: select_ladder_rung(
                            position
                        ),
                    )
                )
        if ladder_active["file"] == 0:
            selected = ladder_selection["rung"] == len(ladder_rungs)
            ladder_rung_list.controls.append(
                ft.Container(
                    content=ft.Column(
                        [
                            ft.Text(
                                "END",
                                size=12,
                                weight=(
                                    ft.FontWeight.BOLD
                                    if selected
                                    else ft.FontWeight.NORMAL
                                ),
                            ),
                            ft.Text(
                                "Program end (fixed)",
                                size=10,
                                color=ft.Colors.GREY_500,
                            ),
                        ],
                        spacing=1,
                    ),
                    padding=6,
                    border_radius=6,
                    bgcolor=(
                        ft.Colors.with_opacity(0.18, ft.Colors.BLUE)
                        if selected
                        else None
                    ),
                    on_click=lambda _: select_ladder_rung(len(ladder_rungs)),
                )
            )
        ladder_delete_rung_button.disabled = not ladder_rungs or _is_end_rung()

    def render_ladder_preview() -> None:
        page_width = float(
            ladder_view_width["value"]
            or getattr(page, "width", None)
            or 1400
        )
        # Page padding (32) + two Row gaps (24) + the fixed side columns (470),
        # plus a small margin so the box border never clips the right rail.
        available = max(460.0, page_width - 526.0 - 24.0)
        ladder_preview_box.width = available
        viewport = max(420.0, available - 18.0)
        rung = _ladder_rung()
        if rung is None and _is_end_rung():
            rung = _end_rung()
        layout = build_layout(
            rung if rung is not None else Rung(), width=viewport
        )
        draw_ladder(
            ladder_canvas,
            layout,
            selected=ladder_selection["instruction"] if rung is not None else None,
            viewport_width=viewport,
        )
        ladder_preview_stack.width = ladder_canvas.width
        ladder_preview_stack.height = ladder_canvas.height
        ladder_hit.controls.clear()
        for placed in layout.placed:
            ladder_hit.controls.append(
                ft.Container(
                    left=placed.x,
                    top=placed.y,
                    width=placed.width,
                    height=placed.height,
                    bgcolor=ft.Colors.with_opacity(0.001, ft.Colors.BLACK),
                    border_radius=4,
                    tooltip=placed.instruction.text,
                    on_click=lambda _, position=placed.index: (
                        select_ladder_instruction(position)
                    ),
                )
            )

    def render_ladder_editor() -> None:
        instruction = _ladder_instruction()
        if _is_end_rung():
            ladder_mnemonic.value = "END"
            ladder_operands.value = ""
            ladder_apply_button.disabled = True
            ladder_delete_instruction_button.disabled = True
            ladder_left_button.disabled = True
            ladder_right_button.disabled = True
            ladder_goto_sub_button.disabled = True
            ladder_edit_status.value = "END is the fixed program terminator."
        elif instruction is None:
            ladder_mnemonic.value = ""
            ladder_operands.value = ""
            ladder_apply_button.disabled = True
            ladder_delete_instruction_button.disabled = True
            ladder_left_button.disabled = True
            ladder_right_button.disabled = True
            ladder_goto_sub_button.disabled = True
            ladder_edit_status.value = "Select a rung and an instruction."
        else:
            ladder_mnemonic.value = instruction.mnemonic
            ladder_operands.value = " ".join(instruction.operands)
            ladder_apply_button.disabled = False
            ladder_delete_instruction_button.disabled = False
            position = ladder_selection["instruction"]
            rung = _ladder_rung()
            count = len(rung.instructions) if rung is not None else 0
            ladder_left_button.disabled = position <= 0
            ladder_right_button.disabled = position >= count - 1
            number, target = _jsr_target(instruction)
            ladder_goto_sub_button.disabled = target is None
            status = f"Instruction {position + 1} of {count}."
            if number:
                if target is None:
                    status += f" JSR {number} has no loaded program file."
                else:
                    status += f" JSR → {ladder_files[target].label}."
            ladder_edit_status.value = status

    def publish_ladder_state() -> None:
        active = ladder_files[ladder_active["file"]]
        rungs = [rung.text for rung in ladder_rungs]
        if active.number is None:
            # LAD 2 always ends with END; it is supplied by the controller and
            # is not an editable rung, but the full ladder view shows it.
            rungs.append("END")
        state = {
            "title": project.value or "Program",
            "file": active.label,
            "rungs": rungs,
            "selected_rung": ladder_selection["rung"],
            "selected_instruction": ladder_selection["instruction"],
            "dirty": ladder_dirty["value"],
        }
        temporary = ladder_state_path.with_suffix(".tmp")
        try:
            temporary.write_text(json.dumps(state), encoding="utf-8")
            os.replace(temporary, ladder_state_path)
        except OSError:
            return

    def render_ladder() -> None:
        render_ladder_rungs()
        render_ladder_preview()
        render_ladder_editor()
        publish_ladder_state()

    def on_page_resize(event: ft.PageResizeEvent) -> None:
        ladder_view_width["value"] = float(event.width)
        render_ladder_preview()
        page.update()

    def select_ladder_file(index: int) -> None:
        nonlocal ladder_rungs
        if not 0 <= index < len(ladder_files):
            return
        ladder_active["file"] = index
        ladder_rungs = ladder_files[index].rungs
        ladder_selection["rung"] = 0
        ladder_selection["instruction"] = 0
        ladder_file.value = str(index)
        render_ladder()
        page.update()

    def on_ladder_file_select(_: object) -> None:
        raw = ladder_file.value
        if raw is None:
            return
        try:
            index = int(raw)
        except ValueError:
            return
        select_ladder_file(index)

    def go_to_ladder_subroutine(_: object) -> None:
        number, target = _jsr_target(_ladder_instruction())
        if target is None:
            if number:
                ladder_edit_status.value = f"No LAD {number} file is loaded."
                ladder_edit_status.color = ft.Colors.ORANGE_400
            else:
                ladder_edit_status.value = "Select a JSR instruction first."
                ladder_edit_status.color = ft.Colors.GREY_600
            page.update()
            return
        select_ladder_file(target)

    def select_ladder_rung(index: int) -> None:
        limit = len(ladder_rungs) + (1 if ladder_active["file"] == 0 else 0)
        if not 0 <= index < limit:
            return
        ladder_selection["rung"] = index
        ladder_selection["instruction"] = 0
        render_ladder()
        page.update()

    def select_ladder_instruction(index: int) -> None:
        rung = _ladder_rung()
        if rung is None or not 0 <= index < len(rung.instructions):
            return
        ladder_selection["instruction"] = index
        render_ladder_preview()
        render_ladder_editor()
        page.update()

    def apply_ladder_instruction(_: object) -> None:
        instruction = _ladder_instruction()
        if instruction is None:
            return
        mnemonic = (ladder_mnemonic.value or "").strip().upper()
        if not mnemonic or not mnemonic.isalpha():
            ladder_edit_status.value = "A mnemonic is uppercase letters, e.g. XIC."
            ladder_edit_status.color = ft.Colors.RED_400
            page.update()
            return
        instruction.mnemonic = mnemonic
        instruction.operands = (ladder_operands.value or "").split()
        ladder_dirty["value"] = True
        ladder_edit_status.value = "Updated the instruction."
        ladder_edit_status.color = ft.Colors.GREEN_400
        render_ladder()
        page.update()

    def add_ladder_instruction(text: str) -> None:
        if not ladder_rungs:
            ladder_rungs.append(Rung())
            ladder_selection["rung"] = 0
        rung = _ladder_rung()
        if rung is None:
            return
        rung.instructions.append(palette_entry(text))
        ladder_selection["instruction"] = len(rung.instructions) - 1
        ladder_dirty["value"] = True
        render_ladder()
        page.update()

    def delete_ladder_instruction(_: object) -> None:
        rung = _ladder_rung()
        if rung is None or not rung.instructions:
            return
        rung.instructions.pop(ladder_selection["instruction"])
        ladder_selection["instruction"] = min(
            ladder_selection["instruction"], max(0, len(rung.instructions) - 1)
        )
        ladder_dirty["value"] = True
        render_ladder()
        page.update()

    def move_ladder_instruction(delta: int) -> None:
        rung = _ladder_rung()
        if rung is None:
            return
        position = ladder_selection["instruction"]
        target_index = position + delta
        if not 0 <= target_index < len(rung.instructions):
            return
        rung.instructions[position], rung.instructions[target_index] = (
            rung.instructions[target_index],
            rung.instructions[position],
        )
        ladder_selection["instruction"] = target_index
        ladder_dirty["value"] = True
        render_ladder()
        page.update()

    def add_ladder_rung(_: object) -> None:
        ladder_rungs.append(parse_rungs(["XIC B3:0/0 OTE B3:0/1"])[0])
        ladder_selection["rung"] = len(ladder_rungs) - 1
        ladder_selection["instruction"] = 0
        ladder_dirty["value"] = True
        render_ladder()
        page.update()

    def delete_ladder_rung(_: object) -> None:
        if (
            not ladder_rungs
            or ladder_selection["rung"] >= len(ladder_rungs)
        ):
            return
        ladder_rungs.pop(ladder_selection["rung"])
        ladder_selection["rung"] = min(
            ladder_selection["rung"], max(0, len(ladder_rungs) - 1)
        )
        ladder_selection["instruction"] = 0
        ladder_dirty["value"] = True
        render_ladder()
        page.update()

    def reload_ladder(force: bool = False) -> None:
        nonlocal ladder_rungs
        translation = current["value"]
        if translation is None or target.value != TARGET_ML1100:
            ladder_status.value = (
                "Translate with the MicroLogix 1100 target first; the ladder "
                "editor reads that artifact."
            )
            ladder_status.color = ft.Colors.ORANGE_400
            page.update()
            return
        if ladder_dirty["value"] and not force:

            def discard(_: object) -> None:
                page.pop_dialog()
                reload_ladder(True)

            page.show_dialog(
                ft.AlertDialog(
                    modal=True,
                    title=ft.Text("Discard ladder edits?"),
                    content=ft.Text(
                        "Reloading replaces the edited rungs with the "
                        "translation's generated ladder."
                    ),
                    actions=[
                        ft.TextButton(
                            content=ft.Text("Cancel"),
                            on_click=lambda _: page.pop_dialog(),
                        ),
                        ft.TextButton(
                            content=ft.Text("Discard edits"),
                            on_click=discard,
                        ),
                    ],
                )
            )
            return
        try:
            main_rungs = parse_rungs(artifact_rungs(translation.preview))
            subroutines = artifact_subroutines(translation.preview)
        except RockwellError as exc:
            ladder_status.value = str(exc)
            ladder_status.color = ft.Colors.RED_400
            page.update()
            return
        files = [LadderFile(None, "main", main_rungs)]
        files.extend(
            LadderFile(
                subroutine.number,
                subroutine.name,
                parse_rungs(subroutine.rungs),
            )
            for subroutine in subroutines
        )
        ladder_files[:] = files
        ladder_active["file"] = 0
        ladder_file.options = [
            ft.DropdownOption(key=str(index), text=file.label)
            for index, file in enumerate(ladder_files)
        ]
        ladder_file.value = "0"
        ladder_rungs = ladder_files[0].rungs
        ladder_selection["rung"] = 0
        ladder_selection["instruction"] = 0
        ladder_dirty["value"] = False
        render_ladder()
        ladder_status.value = (
            f"Loaded {len(main_rungs)} main-file rungs"
            + (f" and {len(subroutines)} subroutine files" if subroutines else "")
            + "; every file is editable from the Program file list."
        )
        ladder_status.color = ft.Colors.GREEN_400
        page.update()

    def build_ladder_palette() -> None:
        ladder_palette.controls.clear()
        for heading, entries in PALETTE:
            ladder_palette.controls.append(
                ft.Text(heading, weight=ft.FontWeight.BOLD, size=12)
            )
            row = ft.Row(spacing=4, run_spacing=2, wrap=True)
            for name, text in entries:
                row.controls.append(
                    ft.TextButton(
                        content=ft.Text(name, size=11),
                        on_click=lambda _, template=text: (
                            add_ladder_instruction(template)
                        ),
                    )
                )
            ladder_palette.controls.append(row)

    def refresh_sim() -> None:
        """Write the runtime's current memory image into the tables."""
        sim = simulation["value"]
        snapshot: dict[str, object] = {}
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
            for path, check in input_checks.items():
                check.value = bool(snapshot.get(path, False))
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
        publish_chassis_state(sim, snapshot)
        render_waves()
        render_chassis()
        sync_playback_ui()
        sync_chassis_controls()
        page.update()

    def on_wave_resize(event: cv.CanvasResizeEvent) -> None:
        wave_pane.width = float(event.width)
        render_waves()
        page.update()

    def on_trace_mode(_: object) -> None:
        wave = "wave" in (trace_mode.selected or [])
        wave_canvas.visible = wave
        wave_viewport.visible = wave
        trace_view.visible = not wave
        state = playback["value"]
        if not wave and state is not None and state.playing:
            state.stop()
        refresh_sim()

    def on_tab_change(event: object) -> None:
        control = getattr(event, "control", None)
        index = getattr(control, "selected_index", 0)
        if index == 2:
            render_chassis()
            sync_chassis_controls()
            page.update()
        elif index == 3:
            if not any(file.rungs for file in ladder_files):
                reload_ladder()
            else:
                render_ladder()
                page.update()

    def speed_from_key(key: str | None) -> float:
        try:
            speed = float(key or "1")
        except ValueError:
            return 1.0
        return speed if speed in PLAYBACK_SPEEDS else 1.0

    def speed_key(speed: float) -> str:
        return f"{speed:g}"

    def playback_text() -> str:
        state = playback["value"]
        if state is None:
            return "Live"
        frame = state.frame
        if frame is None:
            return "Playback"
        verb = "Playing" if state.playing else "Paused"
        return f"{verb} {state.index + 1}/{len(state.frames)} · scan {frame.scan}"

    def sync_playback_ui() -> None:
        """Keep the embedded and detached playback controls on one state."""
        sim = simulation["value"]
        state = playback["value"]
        ready = state is not None or (sim is not None and bool(sim.trace))
        busy = running.is_set()
        for pane in (wave_pane,):
            if pane.controls is None:
                continue
            controls = pane.controls
            play = controls["play"]
            play.content = ft.Text(
                "Pause" if state is not None and state.playing else "Play"
            )
            play.disabled = not ready or busy
            position = controls.get("position")
            if position is not None:
                position.disabled = state is None or not state.frames
                position.max = (
                    max(1, len(state.frames) - 1) if state is not None else 1
                )
                position.value = state.index if state is not None else 0
            controls["live"].disabled = state is None
            controls["speed"].value = speed_key(playback_speed_value["value"])
            controls["status"].value = playback_text()
            controls["status"].color = (
                ft.Colors.BLUE_400
                if state is not None and state.playing
                else ft.Colors.ORANGE_400
                if state is not None
                else ft.Colors.GREY_600
            )
        detach_button.disabled = not ready

    def clear_playback() -> None:
        state = playback["value"]
        if state is not None:
            state.stop()
        playback["value"] = None
        render_waves()
        sync_playback_ui()

    def on_speed(event: object) -> None:
        control = getattr(event, "control", None)
        speed = speed_from_key(getattr(control, "value", None))
        playback_speed_value["value"] = speed
        state = playback["value"]
        if state is not None:
            state.speed = speed
        sync_playback_ui()
        page.update()

    def on_seek_start(_: object) -> None:
        state = playback["value"]
        if state is not None and state.playing:
            state.stop()
            sync_playback_ui()
            page.update()

    def on_seek(event: object) -> None:
        state = playback["value"]
        if state is None:
            return
        control = getattr(event, "control", None)
        state.seek(int(getattr(control, "value", 0) or 0))
        render_waves()
        sync_playback_ui()
        page.update()

    def on_play(_: object) -> None:
        sim = simulation["value"]
        state = playback["value"]
        if state is not None and state.playing:
            state.stop()
            sync_playback_ui()
            page.update()
            return
        if running.is_set():
            sim_set_status(
                "Pause the simulation before playing back the trace.",
                ft.Colors.ORANGE_400,
            )
            return
        if "wave" not in (trace_mode.selected or []):
            sim_set_status(
                "Switch to Waveform to play back the trace.",
                ft.Colors.ORANGE_400,
            )
            return
        if state is None:
            if sim is None or not sim.trace:
                sim_set_status(
                    "Record a trace before pressing Play.", ft.Colors.ORANGE_400
                )
                return
            state = Playback(
                Trace(sim.trace.frames[-WAVE_FRAMES:], sim.trace.columns),
                speed=playback_speed_value["value"],
            )
            playback["value"] = state
        if not state.start():
            playback["value"] = None
            sim_set_status(
                "The trace has no frames to play.", ft.Colors.ORANGE_400
            )
            sync_playback_ui()
            page.update()
            return
        render_waves()
        sync_playback_ui()
        page.update()
        if not playback_task["running"]:
            playback_task["running"] = True
            page.run_task(playback_loop)

    def on_live(_: object) -> None:
        clear_playback()
        page.update()

    async def playback_loop() -> None:
        playback_task["running"] = True
        try:
            while True:
                state = playback["value"]
                if state is None or not state.playing:
                    break
                await asyncio.sleep(state.delay_seconds)
                state = playback["value"]
                if state is None or not state.playing:
                    break
                state.advance()
                render_waves()
                sync_playback_ui()
                page.update()
                if not state.playing:
                    break
        finally:
            playback_task["running"] = False
            sync_playback_ui()
            page.update()

    def on_detach(_: object) -> None:
        """Open a real, movable OS window with a snapshot of the current trace.

        Flet 1.0 has one window per process, so the detached view is a second
        process running the waveform viewer. Closing that window is the snap
        back; the embedded waveform stays where it was.
        """
        sim = simulation["value"]
        state = playback["value"]
        if sim is None and state is None:
            sim_set_status(
                "Start the simulation before detaching the waveform.",
                ft.Colors.ORANGE_400,
            )
            return
        if state is not None:
            trace = state.trace
            speed = state.speed
        else:
            assert sim is not None
            trace = Trace(sim.trace.frames[-WAVE_FRAMES:], sim.trace.columns)
            speed = playback_speed_value["value"]
        if not trace.frames:
            sim_set_status(
                "Record a trace before detaching the waveform.",
                ft.Colors.ORANGE_400,
            )
            return
        process = wave_window_process["process"]
        if process is not None and process.poll() is None:
            sim_set_status(
                "The waveform window is already open.", ft.Colors.BLUE_400
            )
            return
        labels = sim.trace_labels if sim is not None else trace.columns
        inputs = {tag.path for tag in sim.inputs} if sim is not None else set()
        outputs = {tag.path for tag in sim.outputs} if sim is not None else set()
        payload = snapshot_payload(
            trace,
            labels=labels,
            inputs=inputs,
            outputs=outputs,
            speed=speed,
            title=f"{project.value or 'Program'} waveform",
        )
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            suffix=".json",
            prefix="p2plc_wave_",
            delete=False,
        ) as handle:
            json.dump(payload, handle)
            path = Path(handle.name)
        try:
            child = subprocess.Popen(
                [sys.executable, "-m", "p2plc.gui.wave_window", str(path)]
            )
        except OSError as exc:
            path.unlink(missing_ok=True)
            sim_set_status(
                f"Could not open the waveform window: {exc}",
                ft.Colors.RED_400,
            )
            return
        wave_window_process["process"] = child
        sim_set_status(
            "Waveform window opened; move it anywhere and close it to snap back.",
            ft.Colors.GREEN_400,
        )

    def close_wave_window() -> None:
        process = wave_window_process["process"]
        if process is not None and process.poll() is None:
            process.terminate()

    def drive_bool(path: str, value: bool) -> None:
        sim = simulation["value"]
        if sim is None:
            return
        sim.drive(path, value)
        refresh_sim()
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
        refresh_sim()
        sim_set_status(
            f"{path} = {format_value(value)}. Press Step, or Run to keep scanning.",
            ft.Colors.BLUE_400,
        )

    def build_inputs(sim: Simulation) -> None:
        sim_inputs.controls.clear()
        input_checks.clear()
        if not sim.inputs:
            sim_inputs.controls.append(
                ft.Text("This program declares no inputs.", color=ft.Colors.GREY_600)
            )
            return
        snapshot = sim.snapshot()
        for tag in sim.inputs:
            if tag.is_bool:
                check = ft.Checkbox(
                    label=tag.name,
                    value=bool(snapshot.get(tag.path, False)),
                    tooltip=tag.doc,
                    on_change=lambda event, path=tag.path: drive_bool(
                        path, bool(event.control.value)
                    ),
                )
                input_checks[tag.path] = check
                sim_inputs.controls.append(check)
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
        clear_playback()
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
        clear_playback()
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
        clear_playback()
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
        clear_playback()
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
        clear_playback()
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
            sim_watch.controls.clear()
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

    def write_chassis_state_now() -> None:
        sim = simulation["value"]
        publish_chassis_state(sim, sim.snapshot() if sim is not None else {})

    def on_open_3d(_: object) -> None:
        process = chassis_process["process"]
        if process is not None and process.poll() is None:
            sim_set_status(
                "The 3D chassis window is already open.", ft.Colors.BLUE_400
            )
            return
        write_chassis_state_now()
        executable = Path(sys.executable)
        if sys.platform == "win32":
            pythonw = executable.with_name("pythonw.exe")
            if pythonw.exists():
                executable = pythonw
        try:
            child = subprocess.Popen(
                [
                    str(executable),
                    "-m",
                    "p2plc.gui.chassis_window",
                    str(chassis_state_path),
                    str(chassis_command_dir),
                ]
            )
        except OSError as exc:
            sim_set_status(
                f"Could not open the 3D chassis window: {exc}",
                ft.Colors.RED_400,
            )
            return
        chassis_process["process"] = child
        sim_set_status(
            "3D chassis window opened; drag to orbit and click an input pad.",
            ft.Colors.GREEN_400,
        )

    def on_open_ladder_window(_: object) -> None:
        process = ladder_window_process["process"]
        if process is not None and process.poll() is None:
            ladder_status.value = "The ladder window is already open."
            ladder_status.color = ft.Colors.BLUE_400
            page.update()
            return
        if not ladder_rungs:
            ladder_status.value = "Load the ladder from a translation first."
            ladder_status.color = ft.Colors.ORANGE_400
            page.update()
            return
        publish_ladder_state()
        executable = Path(sys.executable)
        if sys.platform == "win32":
            pythonw = executable.with_name("pythonw.exe")
            if pythonw.exists():
                executable = pythonw
        try:
            child = subprocess.Popen(
                [
                    str(executable),
                    "-m",
                    "p2plc.gui.ladder_window",
                    str(ladder_state_path),
                ]
            )
        except OSError as exc:
            ladder_status.value = f"Could not open the ladder window: {exc}"
            ladder_status.color = ft.Colors.RED_400
            page.update()
            return
        ladder_window_process["process"] = child
        ladder_status.value = (
            "Ladder window opened; it follows edits made here."
        )
        ladder_status.color = ft.Colors.GREEN_400
        page.update()

    async def chassis_commands_loop() -> None:
        while chassis_active["running"]:
            try:
                files = sorted(chassis_command_dir.glob("*.json"))
            except OSError:
                files = []
            for path in files:
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    data = {}
                path.unlink(missing_ok=True)
                action = data.get("action") if isinstance(data, dict) else None
                if action == "toggle":
                    toggled = data.get("path")
                    sim = simulation["value"]
                    if isinstance(toggled, str) and sim is not None:
                        drive_bool(
                            toggled,
                            not bool(sim.snapshot().get(toggled, False)),
                        )
                elif action == "start":
                    on_sim_start(None)
                elif action == "step":
                    on_sim_step(None)
                elif action == "run":
                    on_sim_run(None)
                elif action == "reset":
                    on_sim_reset(None)
            await asyncio.sleep(0.05)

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
                if not ladder_dirty["value"]:
                    reload_ladder(True)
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

    async def on_save_ladder(_: object) -> None:
        if not any(file.rungs for file in ladder_files):
            ladder_status.value = "There are no edited rungs to save."
            ladder_status.color = ft.Colors.ORANGE_400
            page.update()
            return
        stem = (
            program_file["value"].stem
            if program_file["value"] is not None
            else (project.value or "Program")
        )
        try:
            chosen = await picker.save_file(
                dialog_title="Save the edited ladder",
                file_name=f"{stem}.LAD.txt",
                file_type=ft.FilePickerFileType.CUSTOM,
                allowed_extensions=["txt"],
            )
        except Exception as exc:
            ladder_status.value = f"Could not open the file picker: {exc}"
            ladder_status.color = ft.Colors.RED_400
            page.update()
            return
        if not chosen:
            return
        target_path = Path(chosen)
        text = ladder_files_text(ladder_files)
        try:
            target_path.write_text(text, encoding="utf-8", newline="\n")
        except OSError as exc:
            ladder_status.value = f"Could not save the ladder: {exc}"
            ladder_status.color = ft.Colors.RED_400
        else:
            ladder_status.value = f"Saved the edited ladder to {target_path.name}."
            ladder_status.color = ft.Colors.GREEN_400
        page.update()

    def on_send_ladder(_: object) -> None:
        translation = current["value"]
        if translation is None or target.value != TARGET_ML1100:
            ladder_status.value = "Translate with the MicroLogix 1100 target first."
            ladder_status.color = ft.Colors.ORANGE_400
            page.update()
            return
        if not ladder_files[0].rungs:
            ladder_status.value = "The main program file has no rungs to send."
            ladder_status.color = ft.Colors.ORANGE_400
            page.update()
            return
        try:
            data_files = artifact_data_files(translation.preview)
            database_csv = artifact_database_csv(translation.preview)
        except RockwellError as exc:
            ladder_status.value = str(exc)
            ladder_status.color = ft.Colors.RED_400
            page.update()
            return
        subroutines: list[SubroutineFile] = []
        for file in ladder_files:
            if file.number is None:
                continue
            subroutines.append(
                SubroutineFile(
                    file.number,
                    file.name,
                    tuple(rung.text for rung in file.rungs),
                )
            )
        raw = (rss_path.value or "").strip()
        path = Path(raw) if raw else default_rss_path(
            Path(outdir.value or "out"), translation
        )
        if path.suffix.lower() != ".rss":
            path = path.with_suffix(".RSS")
        rss_path.value = str(path)
        rungs = tuple(rung.text for rung in ladder_files[0].rungs)
        set_busy(True)
        set_status(
            f"Entering {len(rungs)} edited rungs in Starter Lite"
            + (
                f" and {len(subroutines)} subroutine files..."
                if subroutines
                else "..."
            ),
            ft.Colors.BLUE_400,
        )
        ladder_status.value = "Sending the edited ladder to Starter Lite..."
        ladder_status.color = ft.Colors.BLUE_400
        page.update()
        page.run_thread(
            export_worker,
            rungs,
            data_files,
            database_csv,
            tuple(subroutines),
            path,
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
    play_button.on_click = on_play
    playback_speed.on_select = on_speed
    live_button.on_click = on_live
    detach_button.on_click = on_detach
    chassis_start_button.on_click = on_sim_start
    chassis_step_button.on_click = on_sim_step
    chassis_run_button.on_click = on_sim_run
    chassis_reset_button.on_click = on_sim_reset
    open_3d_button.on_click = on_open_3d
    chassis_canvas.on_resize = on_chassis_canvas_resize
    ladder_file.on_select = on_ladder_file_select
    ladder_reload_button.on_click = lambda _: reload_ladder()
    ladder_save_button.on_click = on_save_ladder
    ladder_send_button.on_click = on_send_ladder
    ladder_detach_button.on_click = on_open_ladder_window
    ladder_add_rung_button.on_click = add_ladder_rung
    ladder_delete_rung_button.on_click = delete_ladder_rung
    ladder_apply_button.on_click = apply_ladder_instruction
    ladder_delete_instruction_button.on_click = delete_ladder_instruction
    ladder_left_button.on_click = lambda _: move_ladder_instruction(-1)
    ladder_right_button.on_click = lambda _: move_ladder_instruction(1)
    ladder_goto_sub_button.on_click = go_to_ladder_subroutine

    def on_disconnect(_: object) -> None:
        running.clear()
        chassis_active["running"] = False
        process = chassis_process["process"]
        if process is not None and process.poll() is None:
            process.terminate()
        ladder_process = ladder_window_process["process"]
        if ladder_process is not None and ladder_process.poll() is None:
            ladder_process.terminate()
        shutil.rmtree(chassis_dir, ignore_errors=True)
        close_wave_window()

    page.on_disconnect = on_disconnect
    page.on_resize = on_page_resize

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
                    play_button,
                    playback_speed,
                    live_button,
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
                            ft.Container(
                                sim_inputs,
                                height=150,
                                clip_behavior=ft.ClipBehavior.HARD_EDGE,
                            ),
                        ],
                        expand=1,
                    ),
                    ft.Column(
                        [
                            ft.Text("Outputs", weight=ft.FontWeight.BOLD),
                            ft.Container(
                                sim_outputs,
                                height=150,
                                clip_behavior=ft.ClipBehavior.HARD_EDGE,
                            ),
                        ],
                        expand=1,
                    ),
                    ft.Column(
                        [
                            ft.Text("Tags", weight=ft.FontWeight.BOLD),
                            sim_watch,
                        ],
                        expand=2,
                    ),
                ],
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
                    playback_status,
                    detach_button,
                ],
                spacing=12,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            trace_view,
            wave_viewport,
        ],
        expand=True,
        spacing=14,
        scroll=ft.ScrollMode.AUTO,
    )

    chassis_view = ft.Column(
        [
            ft.Container(height=10),
            ft.Row(
                [
                    chassis_start_button,
                    chassis_step_button,
                    chassis_run_button,
                    chassis_reset_button,
                    open_3d_button,
                ],
                wrap=True,
                spacing=12,
                run_spacing=8,
            ),
            chassis_status,
            ft.Text(
                "Click a blue input pad to drive it; outputs light on a scan.",
                size=12,
                color=ft.Colors.GREY_600,
            ),
            chassis_frame,
        ],
        expand=True,
        spacing=14,
    )

    ladder_view = ft.Column(
        [
            ft.Container(height=10),
            ft.Row(
                [
                    ladder_file,
                    ladder_reload_button,
                    ladder_save_button,
                    ladder_send_button,
                    ladder_detach_button,
                ],
                wrap=True,
                spacing=12,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            ladder_status,
            ft.Row(
                [
                    ft.Container(
                        width=230,
                        clip_behavior=ft.ClipBehavior.HARD_EDGE,
                        content=ft.Column(
                            [
                                ft.Text("Rungs", weight=ft.FontWeight.BOLD),
                                ladder_rung_list,
                                ft.Row(
                                    [
                                        ladder_add_rung_button,
                                        ladder_delete_rung_button,
                                    ],
                                    spacing=8,
                                ),
                            ],
                            expand=True,
                            spacing=6,
                        ),
                    ),
                    ft.Column(
                        [
                            ft.Text("Rung preview", weight=ft.FontWeight.BOLD),
                            ladder_preview_box,
                            ft.Text("Instruction", weight=ft.FontWeight.BOLD),
                            ft.Row(
                                [ladder_mnemonic, ladder_operands],
                                spacing=8,
                            ),
                            ft.Row(
                                [
                                    ladder_apply_button,
                                    ladder_delete_instruction_button,
                                    ladder_left_button,
                                    ladder_right_button,
                                    ladder_goto_sub_button,
                                    ladder_edit_status,
                                ],
                                wrap=True,
                                spacing=8,
                                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            ),
                        ],
                        expand=True,
                        spacing=8,
                    ),
                    ft.Container(
                        width=240,
                        clip_behavior=ft.ClipBehavior.HARD_EDGE,
                        content=ft.Column(
                            [
                                ft.Text("Palette", weight=ft.FontWeight.BOLD),
                                ladder_palette,
                            ],
                            expand=True,
                            spacing=6,
                        ),
                    ),
                ],
                expand=True,
                spacing=12,
                vertical_alignment=ft.CrossAxisAlignment.START,
            ),
        ],
        expand=True,
        spacing=12,
    )

    main_view = ft.Column(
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
                    length=4,
                    selected_index=0,
                    expand=True,
                    on_change=on_tab_change,
                    content=ft.Column(
                        [
                            ft.TabBar(
                                tabs=[
                                    ft.Tab(label="Translate"),
                                    ft.Tab(label="Simulate"),
                                    ft.Tab(label="Chassis"),
                                    ft.Tab(label="Ladder"),
                                ]
                            ),
                            ft.TabBarView(
                                expand=True,
                                controls=[
                                    translate_view,
                                    simulate_view,
                                    chassis_view,
                                    ladder_view,
                                ],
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
    build_ladder_palette()
    render_ladder()
    page.add(main_view)
    page.run_task(chassis_commands_loop)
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
