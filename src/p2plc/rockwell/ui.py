"""Small pywinauto helpers shared by the Starter Lite and Emulate steps."""

from __future__ import annotations

import ctypes
import importlib
import importlib.util
import re
import time
from pathlib import Path
from typing import Any

from .errors import RockwellError
from .win import launch, process_ids


def require_pywinauto() -> None:
    if importlib.util.find_spec("pywinauto") is None:
        raise RockwellError(
            "pywinauto is required for the Starter Lite/Emulate buttons: "
            "run `uv sync --extra rockwell`."
        )


def _pywinauto() -> Any:
    require_pywinauto()
    import pywinauto  # type: ignore[import-untyped]

    return pywinauto


def _application() -> Any:
    return _pywinauto().Application


def _keyboard() -> Any:
    return _pywinauto().keyboard


def list_view(handle: int) -> Any:
    """A pywinauto ListView wrapper for a control handle."""
    require_pywinauto()
    module: Any = importlib.import_module("pywinauto.controls.common_controls")
    return module.ListViewWrapper(handle)


def combo(handle: int) -> Any:
    """A pywinauto ComboBox wrapper for a control handle."""
    require_pywinauto()
    module: Any = importlib.import_module("pywinauto.controls.win32_controls")
    return module.ComboBoxWrapper(handle)


def tree_view(handle: int) -> Any:
    """A pywinauto TreeView wrapper for a control handle."""
    require_pywinauto()
    module: Any = importlib.import_module("pywinauto.controls.common_controls")
    return module.TreeViewWrapper(handle)


def is_running(executable: Path) -> bool:
    """Whether a process started from ``executable`` is already running."""
    return bool(process_ids(executable))


def _app_windows(app: Any) -> list[Any]:
    """Top-level windows, retrying when a handle dies during enumeration."""
    for _ in range(3):
        try:
            return list(app.windows())
        except Exception:
            time.sleep(0.1)
    return []


def _main_window(app: Any, title_re: str) -> Any | None:
    """The program's main frame, not a dialog that happens to share its title."""
    pattern = re.compile(title_re)
    best: Any | None = None
    best_length = -1
    for candidate in _app_windows(app):
        try:
            title = candidate.window_text()
            klass = candidate.element_info.class_name
        except Exception:
            continue
        if not title or klass == "#32770" or not pattern.match(title):
            continue
        if len(title) > best_length:
            best = candidate
            best_length = len(title)
    return best


def _attach(
    application_class: Any, pids: list[int], title_re: str
) -> tuple[Any, Any] | None:
    for pid in pids:
        try:
            app = application_class(backend="win32").connect(process=pid, timeout=1)
        except Exception:
            continue
        window = _main_window(app, title_re)
        if window is not None:
            return app, window
    return None


def _window_by_title(title_re: str) -> Any | None:
    """A main-frame window with this title, even if its PID was not enumerated."""
    module: Any = _pywinauto()
    pattern = re.compile(title_re)
    try:
        desktop = module.Desktop(backend="win32")
    except Exception:
        return None
    for candidate in _app_windows(desktop):
        try:
            title = candidate.window_text()
            klass = candidate.element_info.class_name
        except Exception:
            continue
        if title and klass != "#32770" and pattern.match(title):
            return candidate
    return None


def connect_or_start(
    executable: Path, title_re: str, *, timeout: float = 30.0
) -> tuple[Any, Any]:
    """Return ``(application, window)``, starting the program only when none is running.

    A running process is attached to by PID, never duplicated: RSLogix Emulate
    cannot have two instances at once, and a second one starts without a window.
    """
    application_class = _application()
    pids = process_ids(executable)
    if pids:
        deadline = time.monotonic() + min(timeout, 10.0)
        while time.monotonic() < deadline:
            attached = _attach(application_class, process_ids(executable), title_re)
            if attached is not None:
                return attached
            time.sleep(0.5)
        raise RockwellError(
            f"{executable.name} is running but has no matching window. "
            "Close it (or its error dialog) and try again."
        )

    existing = _window_by_title(title_re)
    if existing is not None:
        try:
            app = application_class(backend="win32").connect(
                handle=existing.handle, timeout=1
            )
            window = _main_window(app, title_re)
            if window is not None:
                return app, window
        except Exception:
            pass

    launch(executable)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        attached = _attach(application_class, process_ids(executable), title_re)
        if attached is not None:
            return attached
        time.sleep(0.5)
    raise RockwellError(f"{executable.name} did not open a window within {timeout:.0f} s.")


def visible_dialogs(app: Any) -> list[Any]:
    """The program's top-level dialogs, in the order Windows returned them."""
    found: list[Any] = []
    for candidate in _app_windows(app):
        try:
            if candidate.element_info.class_name != "#32770":
                continue
            if not candidate.window_text():
                continue
            if not candidate.is_visible():
                continue
        except Exception:
            continue
        found.append(candidate)
    return found


def find_dialog(app: Any, needle: str, *, timeout: float = 0.0) -> Any | None:
    """A visible dialog whose title contains ``needle``, or None."""

    def search() -> Any | None:
        for dialog in visible_dialogs(app):
            try:
                if needle.lower() in dialog.window_text().lower():
                    return dialog
            except Exception:
                continue
        return None

    if timeout <= 0:
        return search()
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        dialog = search()
        if dialog is not None:
            return dialog
        time.sleep(0.25)
    return search()


def child_class(control: Any) -> str:
    try:
        return str(control.element_info.class_name)
    except Exception:
        return ""


def children(control: Any) -> list[Any]:
    try:
        return list(control.children())
    except Exception:
        return []


def edit_children(control: Any) -> list[Any]:
    return [child for child in children(control) if child_class(child) == "Edit"]


def first_edit(control: Any) -> Any | None:
    edits = edit_children(control)
    return edits[0] if edits else None


def button(control: Any, labels: tuple[str, ...]) -> Any | None:
    wanted = {label.replace("&", "").strip().lower() for label in labels}
    for child in children(control):
        if child_class(child) != "Button":
            continue
        try:
            if child.window_text().replace("&", "").strip().lower() in wanted:
                return child
        except Exception:
            continue
    return None


def click(control: Any, labels: tuple[str, ...]) -> bool:
    """Click the first button whose label matches, if one exists."""
    target = button(control, labels)
    if target is None:
        return False
    try:
        target.click_input()
        return True
    except Exception:
        return False


def set_edit(edit: Any, text: str) -> None:
    edit.set_focus()
    edit.set_edit_text(text)


def activate(hwnd: int) -> None:
    ctypes.windll.user32.SetForegroundWindow(hwnd)
    time.sleep(0.2)


def press(hwnd: int, keys: str) -> None:
    """Send keys to the focused window after bringing it to the foreground."""
    activate(hwnd)
    _keyboard().send_keys(keys)


def send_global(keys: str) -> None:
    _keyboard().send_keys(keys)


def click_at(x: int, y: int) -> None:
    _pywinauto().mouse.click(button="left", coords=(x, y))


def status_text(window: Any) -> str:
    """The text in the main status bar, or an empty string."""
    for child in children(window):
        if child_class(child) == "msctls_statusbar32":
            try:
                return str(child.window_text())
            except Exception:
                break
    try:
        return str(window.child_window(class_name="msctls_statusbar32").window_text())
    except Exception:
        return ""


def mdi_child(window: Any, title: str, *, timeout: float = 10.0) -> Any | None:
    """The MDI child (the ladder editor) titled ``title``."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for child in children(window):
            try:
                if child.window_text() == title:
                    return child
            except Exception:
                continue
        try:
            candidate = window.child_window(title=title)
            if candidate.exists(timeout=0.2):
                return candidate
        except Exception:
            pass
        time.sleep(0.25)
    return None


def main_edit(window: Any) -> Any:
    """The ladder editor's instruction edit, not the instruction combo.

    A fresh project exposes only the instruction ComboBox; the rung editor
    appears when an edit session is open. Choosing the largest non-combo Edit
    is stable across both states.
    """
    try:
        edits = window.descendants(class_name="Edit")
    except Exception as exc:
        raise RockwellError("The ladder editor's edit control was not found.") from exc
    best: Any | None = None
    best_area = -1
    for edit in edits:
        try:
            if child_class(edit.parent()) == "ComboBox":
                continue
        except Exception:
            pass
        try:
            rect = edit.rectangle()
            area = max(0, rect.right - rect.left) * max(0, rect.bottom - rect.top)
        except Exception:
            area = 0
        if area > best_area:
            best = edit
            best_area = area
    if best is None:
        raise RockwellError("The ladder editor's edit control was not found.")
    return best
