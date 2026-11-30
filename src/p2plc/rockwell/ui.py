"""Small pywinauto helpers shared by the Starter Lite and Emulate steps."""

from __future__ import annotations

import ctypes
import importlib.util
import time
from pathlib import Path
from typing import Any

from .errors import RockwellError
from .win import launch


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


def is_running(executable: Path) -> bool:
    """Whether a process started from ``executable`` is already running."""
    try:
        _application().connect(path=str(executable), timeout=1)
        return True
    except Exception:  # pywinauto raises several types for "not found"
        return False


def connect_or_start(
    executable: Path, title_re: str, *, timeout: float = 30.0
) -> tuple[Any, Any]:
    """Return ``(application, window)``, starting the program when needed."""
    application_class = _application()
    app: Any = None
    try:
        app = application_class(backend="win32").connect(path=str(executable), timeout=1)
    except Exception:
        launch(executable)

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if app is None:
            try:
                app = application_class(backend="win32").connect(
                    path=str(executable), timeout=1
                )
            except Exception:
                app = None
        if app is not None:
            try:
                window = app.window(title_re=title_re)
                if window.exists(timeout=0.5):
                    return app, window
            except Exception:
                pass
        time.sleep(0.5)
    raise RockwellError(f"{executable.name} did not open a window within {timeout:.0f} s.")


def visible_dialogs(app: Any) -> list[Any]:
    """The program's top-level dialogs, in the order Windows returned them."""
    found: list[Any] = []
    for candidate in app.windows():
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
    """The ladder editor's instruction edit control."""
    try:
        return window.child_window(class_name="Edit", found_index=0)
    except Exception as exc:
        raise RockwellError("The ladder editor's edit control was not found.") from exc
