"""A separate, movable waveform window.

Flet 1.0 gives one OS window per process, so the main window opens this module
in a second process. The snapshot is a JSON file: the viewer is read-only and
never touches the simulator, so the main window's state cannot be changed from
here. Closing the window is the snap back.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

import flet as ft
import flet.canvas as cv

from .simulator import PLAYBACK_SPEEDS, Playback
from .waveform import WavePane, draw_waveform, snapshot_from_payload


def main(page: ft.Page) -> None:
    if len(sys.argv) < 2:
        page.add(ft.Text("No trace snapshot was supplied."))
        return
    source = Path(sys.argv[1])
    try:
        payload = json.loads(source.read_text(encoding="utf-8"))
    finally:
        source.unlink(missing_ok=True)
    trace, labels, inputs, outputs, speed = snapshot_from_payload(payload)
    page.title = str(payload.get("title") or "Waveform")
    page.theme_mode = ft.ThemeMode.DARK
    page.bgcolor = ft.Colors.GREY_900
    page.window.width = 1100
    page.window.height = 760
    page.window.min_width = 640
    page.window.min_height = 420

    playback = Playback(trace, speed=speed)
    started = {"value": False}
    task = {"running": False}
    canvas = cv.Canvas(shapes=[])
    pane = WavePane(canvas, viewport_height=480.0)

    def render() -> None:
        draw_waveform(
            pane,
            trace,
            labels=labels,
            inputs=inputs,
            outputs=outputs,
            playback=playback if started["value"] else None,
        )
        page.update()

    def on_canvas_resize(event: cv.CanvasResizeEvent) -> None:
        pane.width = float(event.width)
        render()

    def on_viewport_size(event: ft.LayoutSizeChangeEvent[Any]) -> None:
        pane.viewport_height = float(event.height)
        render()

    viewport = ft.Container(
        content=ft.Column(
            [canvas],
            scroll=ft.ScrollMode.AUTO,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            expand=True,
        ),
        expand=True,
        clip_behavior=ft.ClipBehavior.HARD_EDGE,
        on_size_change=on_viewport_size,
    )
    canvas.on_resize = on_canvas_resize

    play_button = ft.OutlinedButton(content=ft.Text("Play"))
    speed_dropdown = ft.Dropdown(
        options=[
            ft.DropdownOption(key=f"{item:g}", text=f"{item:g}x")
            for item in PLAYBACK_SPEEDS
        ],
        value=f"{speed:g}",
        width=100,
        dense=True,
        label="Speed",
    )
    position = ft.Slider(min=0, max=1, value=0, disabled=True)
    status = ft.Text("Snapshot at the newest scan.", size=12, color=ft.Colors.GREY_400)

    def sync_controls() -> None:
        play_button.content = ft.Text("Pause" if playback.playing else "Play")
        position.disabled = not started["value"] or not trace.frames
        position.max = max(1, len(trace.frames) - 1)
        position.value = playback.index
        if started["value"] and playback.frame is not None:
            state = "Playing" if playback.playing else "Paused"
            status.value = (
                f"{state} {playback.index + 1}/{len(trace.frames)} "
                f"· scan {playback.frame.scan}"
            )
        else:
            status.value = "Snapshot at the newest scan."

    def on_speed(event: object) -> None:
        control = getattr(event, "control", None)
        try:
            chosen = float(getattr(control, "value", None) or speed)
        except ValueError:
            chosen = speed
        if chosen in PLAYBACK_SPEEDS:
            playback.speed = chosen
        sync_controls()
        page.update()

    def on_seek_start(_: object) -> None:
        playback.stop()
        sync_controls()

    def on_seek(event: object) -> None:
        control = getattr(event, "control", None)
        playback.seek(int(getattr(control, "value", 0) or 0))
        render()
        sync_controls()
        page.update()

    async def playback_loop() -> None:
        task["running"] = True
        try:
            while playback.playing:
                await asyncio.sleep(playback.delay_seconds)
                if not playback.playing:
                    break
                playback.advance()
                render()
                sync_controls()
                page.update()
        finally:
            task["running"] = False
            sync_controls()
            page.update()

    def on_play(_: object) -> None:
        if playback.playing:
            playback.stop()
            sync_controls()
            page.update()
            return
        started["value"] = True
        if not playback.start():
            return
        render()
        sync_controls()
        page.update()
        if not task["running"]:
            task["running"] = True
            page.run_task(playback_loop)

    def snap_back(_: object) -> None:
        page.run_task(page.window.close)

    play_button.on_click = on_play
    speed_dropdown.on_select = on_speed
    position.on_change_start = on_seek_start
    position.on_change = on_seek

    page.add(
        ft.Column(
            [
                ft.Row(
                    [
                        ft.Text(
                            "Waveform",
                            size=18,
                            weight=ft.FontWeight.BOLD,
                        ),
                        ft.Text(
                            "This is a separate window; close it to snap back.",
                            size=11,
                            color=ft.Colors.GREY_500,
                        ),
                        ft.Container(expand=True),
                        ft.TextButton(
                            content=ft.Text("Snap back"), on_click=snap_back
                        ),
                    ],
                    spacing=12,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                ft.Row(
                    [play_button, speed_dropdown, status],
                    spacing=12,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                viewport,
                position,
            ],
            expand=True,
            spacing=10,
        )
    )
    sync_controls()
    page.update()


if __name__ == "__main__":
    ft.run(main)
