"""Load a compiled .RSS into RSLogix Emulate 500 and put it in Run mode."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from .errors import EmulateError
from .paths import find_emulate, find_rslinx
from .ui import (
    button,
    child_class,
    children,
    click,
    connect_or_start,
    find_dialog,
    first_edit,
    is_running,
    press,
    set_edit,
    visible_dialogs,
)
from .win import exclusive_open_ok, require_elevated, require_windows

_DRIVER_WORDS = ("can't load", "cannot be located or loaded", "emulator support dll")


def open_in_emulate(rss_path: Path, *, station: int = 1, run: bool = True) -> Path:
    """Open ``rss_path`` in Emulate 500 and start the scan.

    The file must have been saved by Starter Lite *after* Verify Project: the
    compiled image is what the emulator loads. RSLinx is started first when it is
    not running, because the EMU500 driver must load before Emulate.
    """
    require_windows()
    require_elevated()
    target = rss_path if rss_path.suffix.lower() == ".rss" else rss_path.with_suffix(".RSS")
    if not target.exists():
        raise EmulateError(
            f"{target} does not exist. Export the project from Starter Lite first."
        )
    if not exclusive_open_ok(target):
        raise EmulateError(
            f"{target} is still open in Starter Lite. Close the project, then run this step again."
        )

    _ensure_rslinx()
    app, window = connect_or_start(find_emulate(), r".*RSLogix Emulate500.*")
    _raise_driver_error(app)
    if _has_file(window) and target.stem.lower() in window.window_text().lower():
        # Emulate reloads its last file on startup; reopening it would mean
        # closing a healthy program and hitting the station/close path for no
        # reason. Just put it in Run.
        if run:
            press(window.handle, "^r")
            time.sleep(1)
        _raise_driver_error(app)
        return target
    _close_current_file(app, window)
    _open_file(app, window, target, station)
    if run:
        press(window.handle, "^r")
        time.sleep(1)
    _raise_driver_error(app)
    if target.stem.lower() not in window.window_text().lower():
        raise EmulateError(
            f"Emulate did not load {target.name}. Its window still shows {window.window_text()!r}."
        )
    return target


def _ensure_rslinx() -> None:
    executable = find_rslinx()
    if is_running(executable):
        return
    if is_running(find_emulate()):
        raise EmulateError(
            "RSLinx is not running, but RSLogix Emulate is. Close Emulate, then run this "
            "step again: RSLinx must start before Emulate, or the EMU500 driver fails to load."
        )
    app, _window = connect_or_start(executable, r".*RSLinx Classic Lite.*", timeout=40)
    time.sleep(6)
    for dialog in visible_dialogs(app):
        texts = " ".join(_static_texts(dialog))
        if any(word in texts.lower() for word in _DRIVER_WORDS):
            click(dialog, ("ok",))
            raise EmulateError(
                "RSLinx's EMU500 driver could not load its support DLL: "
                + texts
                + " Close Emulate and RSLinx, start RSLinx, then run this step again."
            )


def _has_file(window: Any) -> bool:
    """Whether Emulate has a program loaded; its empty document is 'Untitled'."""
    title = window.window_text().strip()
    if " - " not in title:
        return False
    return not title.lower().endswith("untitled")


def _close_current_file(app: Any, window: Any) -> None:
    """Halt and close the loaded program so its emulated station is free."""
    if not _has_file(window):
        return
    # Emulate refuses to close a file while the scan is running; HLT first.
    press(window.handle, "^h")
    time.sleep(1)
    try:
        window.menu_select("File->Close")
    except Exception as exc:
        raise EmulateError(
            "Emulate already has a project loaded, and it could not be closed: " + str(exc)
        ) from exc
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        for dialog in visible_dialogs(app):
            prompt = button(dialog, ("yes", "ok"))
            if prompt is not None:
                prompt.click_input()
                time.sleep(0.5)
        if not _has_file(window):
            return
        time.sleep(0.5)
    raise EmulateError(
        "Emulate still has a project open. Close it in the Emulate window, then run this "
        "step again."
    )


def _open_file(app: Any, window: Any, target: Path, station: int) -> None:
    try:
        window.menu_select("File->Open..")
    except Exception as exc:
        raise EmulateError(f"Could not open Emulate's File > Open: {exc}") from exc
    dialog = find_dialog(app, "Open", timeout=10)
    if dialog is None:
        raise EmulateError("Emulate did not show its Open dialog.")
    name_edit = first_edit(dialog)
    if name_edit is None:
        raise EmulateError("Emulate's Open dialog has no file-name field.")
    set_edit(name_edit, str(target.resolve()))
    if not click(dialog, ("open",)):
        raise EmulateError("Could not press Open in Emulate's Open dialog.")
    time.sleep(3)
    _answer_prompts(app, window, target, station)


def _answer_prompts(app: Any, window: Any, target: Path, station: int) -> None:
    deadline = time.monotonic() + 20
    saw_config = False
    while time.monotonic() < deadline:
        dialogs = visible_dialogs(app)
        if not dialogs:
            if saw_config or target.stem.lower() in window.window_text().lower():
                return
            time.sleep(0.5)
            continue

        for dialog in dialogs:
            texts = " ".join(_static_texts(dialog))
            lowered = texts.lower()
            if "must be compiled" in lowered:
                click(dialog, ("ok",))
                raise EmulateError(
                    "Emulate says this project is not compiled. Re-run the Starter Lite "
                    "export: it saves after Verify Project, which writes the compiled image."
                )
            if "duplicate" in lowered:
                click(dialog, ("ok",))
                raise EmulateError(
                    f"Emulated station {station} is already in use. Close the other file "
                    "in Emulate, or choose a different station."
                )
            if any(word in lowered for word in _DRIVER_WORDS):
                click(dialog, ("ok",))
                raise EmulateError(
                    "Emulate could not load the RSLinx EMU500 driver: "
                    + texts
                    + " Close Emulate and RSLinx, start RSLinx, then run this step again."
                )
            if any("main file #" in text.lower() for text in _static_texts(dialog)):
                _configure(dialog, station)
                saw_config = True
                break
            prompt = button(dialog, ("yes", "ok"))
            if prompt is not None:
                prompt.click_input()

    raise EmulateError(f"Emulate did not finish loading {target.name}.")


def _configure(dialog: Any, station: int) -> None:
    statics: list[tuple[str, Any]] = []
    edits: list[Any] = []
    for child in children(dialog):
        klass = child_class(child)
        try:
            if klass == "Static" and child.window_text():
                statics.append((child.window_text(), child.rectangle()))
            elif klass == "Edit":
                edits.append(child)
        except Exception:
            continue

    for edit in edits:
        rect = edit.rectangle()
        best: tuple[int, str] | None = None
        for text, static_rect in statics:
            same_row = static_rect.top - 12 <= rect.top <= static_rect.bottom + 12
            if same_row and static_rect.right <= rect.left + 8:
                distance = rect.left - static_rect.right
                if distance >= 0 and (best is None or distance < best[0]):
                    best = (distance, text)
        label = best[1] if best is not None else ""
        if "Main File #" in label:
            set_edit(edit, "2")
        elif "Debug File #" in label:
            set_edit(edit, "0")
        elif "Station #" in label:
            set_edit(edit, str(station))

    if not click(dialog, ("ok",)):
        raise EmulateError("Could not confirm Emulate's ladder-file configuration.")
    time.sleep(2)


def _raise_driver_error(app: Any) -> None:
    for dialog in visible_dialogs(app):
        texts = " ".join(_static_texts(dialog))
        if any(word in texts.lower() for word in _DRIVER_WORDS):
            click(dialog, ("ok",))
            raise EmulateError(
                "Emulate could not load the RSLinx EMU500 driver: "
                + texts
                + " Close Emulate and RSLinx, start RSLinx, then run this step again."
            )


def _static_texts(dialog: Any) -> list[str]:
    texts: list[str] = []
    for child in children(dialog):
        if child_class(child) != "Static":
            continue
        try:
            text = child.window_text()
        except Exception:
            continue
        if text:
            texts.append(text)
    return texts
