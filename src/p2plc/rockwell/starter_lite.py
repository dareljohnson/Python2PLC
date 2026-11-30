"""Drive RSLogix Micro Starter Lite: new ML1100 project, rungs, verify, .RSS."""

from __future__ import annotations

import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .errors import StarterLiteError
from .paths import find_starter_lite
from .ui import (
    children,
    click,
    click_at,
    connect_or_start,
    find_dialog,
    first_edit,
    main_edit,
    mdi_child,
    press,
    send_global,
    set_edit,
    status_text,
)
from .win import exclusive_open_ok, require_elevated, require_windows, wait_for

TITLE = "RSLogix Micro Starter Lite"
_PROCESSOR = "MicroLogix 1100"


def export_project(
    rungs: Sequence[str], rss_path: Path, *, project_name: str = "P2PLC"
) -> Path:
    """Create a new ML1100 project, enter ``rungs``, verify, and save a compiled .RSS.

    The save must come *after* Verify Project: Emulate 500 rejects a project
    whose compiled image was never written. Starter Lite is left on a blank
    workspace when the step succeeds.
    """
    require_windows()
    require_elevated()
    entered = tuple(rung.strip() for rung in rungs if rung.strip())
    if not entered:
        raise StarterLiteError("There are no rungs to enter.")
    target = rss_path if rss_path.suffix.lower() == ".rss" else rss_path.with_suffix(".RSS")
    if target.exists():
        raise StarterLiteError(
            f"{target} already exists. Delete it or choose another path; "
            "the export does not overwrite a controller project."
        )

    executable = find_starter_lite()
    app, window = connect_or_start(executable, r".*RSLogix Micro Starter Lite.*")
    _require_blank_workspace(window)
    _new_project(app, window, project_name)
    _enter_rungs(window, entered)
    _verify(window)
    _save_as(app, window, target)
    _close_project(app, window)
    if not exclusive_open_ok(target):
        raise StarterLiteError(
            f"{target} was saved but Starter Lite still holds it open. "
            "Close the project in Starter Lite before loading it in Emulate."
        )
    return target


def _require_blank_workspace(window: Any) -> None:
    def settled() -> bool:
        title = window.window_text().strip()
        return title == TITLE or " - " in title

    if not wait_for(settled, timeout=10):
        raise StarterLiteError("Starter Lite's window did not settle.")
    if window.window_text().strip() != TITLE:
        raise StarterLiteError(
            "Starter Lite already has a project open. Save or close it first: "
            "the export starts a new project, and Starter Lite would prompt to discard it."
        )


def _new_project(app: Any, window: Any, project_name: str) -> None:
    press(window.handle, "^n")
    dialog = find_dialog(app, "Select Processor Type", timeout=10)
    if dialog is None:
        raise StarterLiteError("Starter Lite did not show the Select Processor Type dialog.")
    name_edit = first_edit(dialog)
    if name_edit is not None:
        set_edit(name_edit, project_name)

    listbox = next(
        (child for child in children(dialog) if child.element_info.class_name == "ListBox"),
        None,
    )
    if listbox is None:
        raise StarterLiteError("The processor list was not found in the new-project dialog.")
    items = [str(item) for item in listbox.item_texts()]
    index = next((number for number, text in enumerate(items) if _PROCESSOR in text), None)
    if index is None:
        raise StarterLiteError(
            "Starter Lite has no MicroLogix 1100 processor type in its list: "
            + ", ".join(items)
        )
    listbox.select(index)
    if not click(dialog, ("ok",)):
        raise StarterLiteError("Could not confirm the processor type.")

    if not wait_for(lambda: " - " in window.window_text(), timeout=20):
        raise StarterLiteError("Starter Lite did not open the new project.")
    if mdi_child(window, "LAD 2", timeout=10) is None:
        raise StarterLiteError("The new project has no LAD 2 editor.")


def _enter_rungs(window: Any, rungs: Sequence[str]) -> None:
    ladder = mdi_child(window, "LAD 2", timeout=10)
    if ladder is None:
        raise StarterLiteError("The LAD 2 editor was not found.")
    rect = ladder.rectangle()
    click_at(rect.left + 200, rect.top + 60)
    time.sleep(0.5)

    edit = main_edit(window)
    for index, rung in enumerate(rungs):
        if index:
            press(window.handle, "{DOWN}")
            time.sleep(0.3)
        press(window.handle, "^a")
        time.sleep(0.5)
        edit.click_input()
        edit.set_focus()
        edit.type_keys("^a")
        edit.type_keys(rung, with_spaces=True, pause=0.01)
        edit.type_keys("{ENTER}")
        time.sleep(0.8)
        actual = _read_rung(window, edit)
        if actual.strip() != rung:
            raise StarterLiteError(
                "Starter Lite did not accept a rung. Expected "
                f"{rung!r}, the editor shows {actual.strip()!r}. "
                "The project is left open so the rung can be inspected."
            )


def _read_rung(window: Any, edit: Any) -> str:
    press(window.handle, "^a")
    time.sleep(0.5)
    text = str(edit.window_text())
    send_global("{ESC}")
    time.sleep(0.2)
    return text


def _verify(window: Any) -> None:
    try:
        window.menu_select("Edit->Verify Project")
    except Exception as exc:
        raise StarterLiteError(f"Could not run Verify Project: {exc}") from exc
    time.sleep(5)
    status = status_text(window)
    if "no errors found" in status:
        return
    if "errors have been found" in status:
        press(window.handle, "{F4}")
        time.sleep(1)
        detail = status_text(window)
        raise StarterLiteError(f"Starter Lite Verify Project found errors: {detail}")
    raise StarterLiteError(f"Unexpected Verify Project result: {status or '<no status>'}")


def _save_as(app: Any, window: Any, target: Path) -> None:
    try:
        window.menu_select("File->Save As...")
    except Exception as exc:
        raise StarterLiteError(f"Could not open Save As: {exc}") from exc
    dialog = find_dialog(app, "Save Program As", timeout=10)
    if dialog is None:
        raise StarterLiteError("Starter Lite did not show the Save Program As dialog.")
    name_edit = first_edit(dialog)
    if name_edit is None:
        raise StarterLiteError("The Save As dialog has no file-name field.")
    set_edit(name_edit, str(target.resolve()))
    if not click(dialog, ("save",)):
        raise StarterLiteError("Could not press Save in the Save As dialog.")

    def written() -> bool:
        return target.exists() and target.stat().st_size > 0

    if not wait_for(written, timeout=15):
        revision = find_dialog(app, "Revision Note", timeout=1)
        if revision is not None:
            click(revision, ("ok",))
    if not wait_for(written, timeout=15):
        raise StarterLiteError(f"Save As did not create {target}.")
    revision = find_dialog(app, "Revision Note", timeout=1)
    if revision is not None:
        click(revision, ("ok",))
        time.sleep(2)


def _close_project(app: Any, window: Any) -> None:
    try:
        window.menu_select("File->Close")
    except Exception:
        return
    time.sleep(2)
    prompt = find_dialog(app, "Save", timeout=1)
    if prompt is not None:
        click(prompt, ("no",))
        time.sleep(1)
