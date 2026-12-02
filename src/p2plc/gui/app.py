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

from ..cli.main import parse_io_map
from ..diagnostics import DiagnosticSet, Err
from ..rockwell import (
    RockwellError,
    artifact_data_files,
    artifact_database_csv,
    artifact_rungs,
    export_project,
    open_in_emulate,
)
from ..sim import Fault
from ..targets.micrologix.ladder import DataFile
from .controller import (
    SAMPLE_PROGRAM,
    TARGET_IEC,
    TARGET_L5X,
    TARGET_ML1100,
    TARGET_ML1400,
    Translation,
    default_rss_path,
    diagnostics_text,
    first_error_message,
    save,
    translate,
)
from .simulator import Simulation
from .simulator import start as start_simulation

MONO = ft.TextStyle(font_family="Consolas", size=12)


def format_value(value: object) -> str:
    """A tag value the way the watch table shows it."""
    if isinstance(value, bool):
        return "True" if value else "False"
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)


def main(page: ft.Page) -> None:
    page.title = "Python2PLC"
    page.padding = 16
    page.theme_mode = ft.ThemeMode.SYSTEM

    editor = ft.TextField(
        value=SAMPLE_PROGRAM,
        label="Program",
        multiline=True,
        min_lines=24,
        max_lines=30,
        text_style=MONO,
        expand=True,
    )
    output = ft.TextField(
        label="Translation",
        multiline=True,
        min_lines=24,
        max_lines=30,
        read_only=True,
        text_style=MONO,
        expand=True,
    )
    diagnostics = ft.ListView(expand=True, spacing=4, auto_scroll=True)
    status = ft.Text("Press Translate to compile the program.", selectable=True)

    target = ft.Dropdown(
        label="Target",
        value=TARGET_IEC,
        width=300,
        options=[
            ft.DropdownOption(key=TARGET_IEC, text="IEC 61131-3 (Structured Text)"),
            ft.DropdownOption(key=TARGET_L5X, text="Studio 5000 (.L5X)"),
            ft.DropdownOption(key=TARGET_ML1100, text="MicroLogix 1100 (Starter Lite)"),
            ft.DropdownOption(key=TARGET_ML1400, text="MicroLogix 1400 (full RSLogix Micro)"),
        ],
    )
    project = ft.TextField(label="Controller name", value="Conveyor", width=220)
    processor = ft.TextField(label="Processor type (L5X only)", width=220)
    outdir = ft.TextField(label="Save directory", value="out", width=220)
    io_map = ft.TextField(
        label="I/O aliases (L5X only, comma-separated)",
        hint_text="DI0=Local:1:I.Data.0, DO0=Local:1:O.Data.0",
        width=460,
    )

    rss_path = ft.TextField(
        label="Compiled .RSS path",
        hint_text=r"out\Conveyor.RSS",
        width=420,
    )
    station = ft.TextField(label="Emulate station", value="1", width=140)
    export_button = ft.OutlinedButton(content=ft.Text("Send to Starter Lite"))
    emulate_button = ft.OutlinedButton(content=ft.Text("Run in Emulate 500"))

    # ── The built-in soft PLC ──
    sim_scan = ft.TextField(label="Scan (ms)", value="10", width=140, text_style=MONO)
    sim_start_button = ft.FilledButton(content=ft.Text("Start simulation"))
    sim_step_button = ft.OutlinedButton(content=ft.Text("Step"), disabled=True)
    sim_run_button = ft.OutlinedButton(content=ft.Text("Run"), disabled=True)
    sim_reset_button = ft.OutlinedButton(content=ft.Text("Reset"), disabled=True)
    sim_status = ft.Text(
        "Start the simulation to compile the Program source, then drive its inputs.",
        selectable=True,
    )
    sim_inputs = ft.Column([], spacing=6, scroll=ft.ScrollMode.AUTO, expand=True)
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
            diagnostics.controls.append(ft.Text(line, color=colour, selectable=True, size=12))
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

    def refresh_sim() -> None:
        """Write the runtime's current memory image into the watch table."""
        sim = simulation["value"]
        if sim is None:
            for value in watch_values.values():
                value.value = ""
        else:
            snapshot = sim.snapshot()
            for tag in sim.watches:
                watch_values[tag.path].value = format_value(snapshot.get(tag.path))
        page.update()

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
        )
        if isinstance(result, Err):
            simulation["value"] = None
            sim_inputs.controls.clear()
            watch_values.clear()
            sim_watch.rows.clear()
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
        path: Path,
    ) -> None:
        try:
            written = export_project(
                rungs, path, data_files=data_files, database_csv=database_csv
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
        except RockwellError as exc:
            set_status(str(exc), ft.Colors.RED_400)
            return
        raw = (rss_path.value or "").strip()
        path = Path(raw) if raw else default_rss_path(Path(outdir.value or "out"), translation)
        if path.suffix.lower() != ".rss":
            path = path.with_suffix(".RSS")
        rss_path.value = str(path)
        set_busy(True)
        set_status(f"Entering {len(rungs)} rungs in Starter Lite...", ft.Colors.BLUE_400)
        page.run_thread(export_worker, rungs, data_files, database_csv, path)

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

    export_button.on_click = on_export
    emulate_button.on_click = on_emulate
    sim_start_button.on_click = on_sim_start
    sim_step_button.on_click = on_sim_step
    sim_run_button.on_click = on_sim_run
    sim_reset_button.on_click = on_sim_reset
    page.on_disconnect = lambda _: running.clear()

    translate_view = ft.Column(
        [
            ft.Row([target, project, processor, outdir, io_map], wrap=True, spacing=12),
            ft.Row(
                [
                    rss_path,
                    station,
                    export_button,
                    emulate_button,
                    ft.Text(
                        "Starter Lite / Emulate 500 (Windows, run as administrator)",
                        color=ft.Colors.GREY_600,
                        size=12,
                    ),
                ],
                wrap=True,
                spacing=12,
                visible=sys.platform == "win32",
            ),
            ft.Row(
                [
                    ft.Column([editor], expand=3),
                    ft.Column(
                        [
                            output,
                            ft.Row(
                                [
                                    ft.FilledButton(
                                        content=ft.Text("Translate"),
                                        on_click=on_translate,
                                    ),
                                    ft.OutlinedButton(
                                        content=ft.Text("Save"),
                                        on_click=on_save,
                                    ),
                                ]
                            ),
                            ft.Text("Diagnostics", weight=ft.FontWeight.BOLD),
                            diagnostics,
                        ],
                        expand=2,
                    ),
                ],
                expand=True,
                spacing=16,
                vertical_alignment=ft.CrossAxisAlignment.START,
            ),
            status,
        ],
        expand=True,
        spacing=12,
    )

    simulate_view = ft.Column(
        [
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
                expand=True,
                spacing=24,
                vertical_alignment=ft.CrossAxisAlignment.START,
            ),
        ],
        expand=True,
        spacing=12,
    )

    page.add(
        ft.Column(
            [
                ft.Text("Python2PLC", size=26, weight=ft.FontWeight.BOLD),
                ft.Text(
                    "Write a program, translate it, or run it in the built-in soft PLC.",
                    color=ft.Colors.GREY_600,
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
            spacing=12,
        )
    )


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
