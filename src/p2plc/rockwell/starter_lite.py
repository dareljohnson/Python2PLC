"""Drive RSLogix Micro Starter Lite: new ML1100 project, rungs, verify, .RSS."""

from __future__ import annotations

import contextlib
import os
import tempfile
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from ..targets.micrologix.ladder import DataFile, SubroutineFile
from .errors import RockwellError, StarterLiteError
from .paths import find_starter_lite
from .ui import (
    child_class,
    children,
    click,
    combo,
    connect_or_start,
    find_dialog,
    first_edit,
    list_view,
    main_edit,
    mdi_child,
    press,
    set_edit,
    status_text,
    tree_view,
    visible_dialogs,
)
from .win import exclusive_open_ok, require_elevated, require_windows, wait_for

TITLE = "RSLogix Micro Starter Lite"
_PROCESSOR = "MicroLogix 1100"
_CREATE_TYPES = {
    "B": "Binary",
    "N": "Integer",
    "T": "Timer",
    "C": "Counter",
    "R": "Control",
    "PD": "PID",
    "ST": "String",
}


def export_project(
    rungs: Sequence[str],
    rss_path: Path,
    *,
    project_name: str = "P2PLC",
    data_files: Sequence[DataFile] = (),
    database_csv: str = "",
    subroutines: Sequence[SubroutineFile] = (),
) -> Path:
    """Create a new ML1100 project, enter ``rungs``, verify, and save a compiled .RSS.

    ``data_files`` is the artifact's data-file plan; any file that is missing is
    created, and any file that is too small is grown, before the first rung is
    entered. ``database_csv`` is the RSLogix 500 13-field address/symbol CSV;
    it is imported into the project's documentation database. ``subroutines`` are
    the artifact's LAD 3-and-up program files; each is created before the main
    rungs so that their ``JSR`` targets exist, then its ``SBR``/body/``RET`` rungs
    are entered after LAD 2. The save must come *after* Verify Project: Emulate 500
    rejects a project whose compiled image was never written. Starter Lite is left
    on a blank workspace when the step succeeds.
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
    names = [_program_file_name(subroutine.name) for subroutine in subroutines]
    if len(set(names)) != len(names):
        raise StarterLiteError(
            "Two subroutine names shorten to the same eight-character "
            f"program-file name: {', '.join(names)}. Rename one."
        )

    executable = find_starter_lite()
    app, window = connect_or_start(executable, r".*RSLogix Micro Starter Lite.*")
    _dismiss_search_prompt(app)
    _require_blank_workspace(window)
    _new_project(app, window, project_name)
    _ensure_data_files(app, window, data_files)
    for subroutine in subroutines:
        _create_program_file(app, window, subroutine)
    _import_database(app, window, database_csv)
    _dismiss_search_prompt(app)
    _enter_rungs(app, window, entered)
    for subroutine in subroutines:
        _enter_rungs(
            app,
            window,
            subroutine.rungs,
            file_title=f"LAD {subroutine.number}",
        )
    _verify(app, window)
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
    dialog = None
    for _attempt in range(2):
        try:
            window.menu_select("File->&New...")
        except Exception:
            press(window.handle, "^n")
        dialog = find_dialog(app, "Select Processor Type", timeout=5)
        if dialog is not None:
            break
        time.sleep(1)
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


def _ensure_data_files(app: Any, window: Any, data_files: Sequence[DataFile]) -> None:
    """Create or grow the files the rungs address, before any rung is entered."""
    if not data_files:
        return
    try:
        window.menu_select("File->Data Files...")
    except Exception as exc:
        raise StarterLiteError(f"Could not open the Data Files dialog: {exc}") from exc
    dialog = find_dialog(app, "Select Data File", timeout=10)
    if dialog is None:
        raise StarterLiteError("Starter Lite did not show the Select Data File dialog.")
    try:
        lv = _data_file_list(dialog)
        rows = _data_file_rows(lv)
        for item in data_files:
            _ensure_data_file(app, dialog, lv, rows, item)
            rows = _data_file_rows(lv)
    finally:
        click(dialog, ("close",))


def _data_file_list(dialog: Any) -> Any:
    handle = next(
        (child.handle for child in children(dialog) if child_class(child) == "SysListView32"),
        None,
    )
    if handle is None:
        raise StarterLiteError("The data-file list was not found.")
    return list_view(handle)


def _data_file_rows(lv: Any) -> dict[tuple[str, int], tuple[int, int]]:
    rows: dict[tuple[str, int], tuple[int, int]] = {}
    for index in range(lv.item_count()):
        letter = _cell(lv, index, 3).strip().upper()
        number = _cell(lv, index, 2).strip()
        elements = _cell(lv, index, 6).strip()
        if not letter or not number.isdigit():
            continue
        rows[(letter, int(number))] = (index, int(elements) if elements.isdigit() else 0)
    return rows


def _cell(lv: Any, row: int, column: int) -> str:
    try:
        return str(lv.get_item(row, column).text())
    except Exception:
        return ""


def _ensure_data_file(
    app: Any,
    dialog: Any,
    lv: Any,
    rows: dict[tuple[str, int], tuple[int, int]],
    item: DataFile,
) -> None:
    address = item.address.upper()
    letter = "PD" if address.startswith("PD") else "ST" if address.startswith("ST") else address[:1]
    number_text = item.address[len(letter) :]
    if letter not in _CREATE_TYPES or not number_text.isdigit():
        raise StarterLiteError(f"Unsupported data file {item.address!r}.")
    number = int(number_text)

    existing = rows.get((letter, number))
    if existing is not None:
        row_index, elements = existing
        if elements >= item.size:
            return
        lv.get_item(row_index).select()
        if not click(dialog, ("properties",)):
            raise StarterLiteError(f"Could not open the properties for {item.address}.")
        prop = find_dialog(app, "Data File Properties", timeout=5)
        if prop is None:
            raise StarterLiteError(
                f"Starter Lite did not show properties for {item.address}."
            )
        _set_elements(prop, item.size)
        if not click(prop, ("ok",)):
            raise StarterLiteError(f"Could not resize {item.address}.")
        _wait_dialog_closed(app, "Data File Properties")
        return

    if not click(dialog, ("create new",)):
        raise StarterLiteError("Could not open Create Data File.")
    create = find_dialog(app, "Create Data File", timeout=5)
    if create is None:
        raise StarterLiteError("Starter Lite did not show the Create Data File dialog.")
    _fill_create(create, number, letter, item.size)
    if not click(create, ("ok",)):
        raise StarterLiteError(f"Could not create {item.address}.")
    _wait_dialog_closed(app, "Create Data File")


def _set_elements(control: Any, size: int) -> None:
    edit = _edit_for_label(control, "Elements:")
    if edit is None:
        raise StarterLiteError("The Elements field was not found.")
    set_edit(edit, str(size))


def _edit_for_label(control: Any, label: str) -> Any | None:
    wanted = label.replace(":", "").replace("&", "").strip().lower()
    statics: list[tuple[str, Any]] = []
    edits: list[Any] = []
    for child in children(control):
        klass = child_class(child)
        try:
            if klass == "Static":
                text = str(child.window_text())
                if text:
                    statics.append((text, child.rectangle()))
            elif klass == "Edit":
                edits.append(child)
        except Exception:
            continue

    best: tuple[int, Any] | None = None
    for edit in edits:
        rect = edit.rectangle()
        for text, static_rect in statics:
            if wanted not in text.replace("&", "").lower():
                continue
            same_row = static_rect.top - 12 <= rect.top <= static_rect.bottom + 12
            if not same_row or static_rect.right > rect.left + 8:
                continue
            distance = rect.left - static_rect.right
            if distance >= 0 and (best is None or distance < best[0]):
                best = (distance, edit)
    return best[1] if best is not None else None


def _fill_create(create: Any, number: int, letter: str, size: int) -> None:
    combos = [child for child in children(create) if child_class(child) == "ComboBox"]
    if not combos:
        raise StarterLiteError("The data-file type list was not found.")
    type_combo = min(combos, key=lambda item: item.rectangle().top)
    combo(type_combo.handle).select(_CREATE_TYPES[letter])
    time.sleep(0.2)

    file_edit = _edit_for_label(create, "File:")
    if file_edit is None:
        raise StarterLiteError("The File field was not found in Create Data File.")
    set_edit(file_edit, str(number))
    _set_elements(create, size)


def _wait_dialog_closed(app: Any, needle: str, *, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if find_dialog(app, needle, timeout=0) is None:
            return
        time.sleep(0.25)
    dialog = find_dialog(app, needle, timeout=0)
    texts = _static_texts(dialog) if dialog is not None else []
    raise StarterLiteError(f"{needle} did not close: {' '.join(texts) or '<no message>'}")


def _create_program_file(app: Any, window: Any, subroutine: SubroutineFile) -> None:
    """Create one LAD 3+ program file through File -> Program Files..."""
    try:
        window.menu_select("File->Program Files...")
    except Exception as exc:
        raise StarterLiteError(f"Could not open the Program Files dialog: {exc}") from exc
    dialog = find_dialog(app, "Select Program File", timeout=10)
    if dialog is None:
        raise StarterLiteError("Starter Lite did not show the Select Program File dialog.")
    try:
        if not click(dialog, ("create new",)):
            raise StarterLiteError("Could not open Create Program File.")
        create = find_dialog(app, "Create Program File", timeout=10)
        if create is None:
            raise StarterLiteError("Starter Lite did not show the Create Program File dialog.")
        _fill_program_file(create, subroutine)
        if not click(create, ("ok",)):
            raise StarterLiteError(f"Could not create program file LAD {subroutine.number}.")
        _wait_dialog_closed(app, "Create Program File")
    finally:
        click(dialog, ("close",))
    _open_program_file(window, subroutine.number)


def _fill_program_file(create: Any, subroutine: SubroutineFile) -> None:
    number_edit = _edit_for_label(create, "Number:")
    if number_edit is None:
        number_edit = _edit_by_id(create, 1036)
    if number_edit is None:
        raise StarterLiteError("The Number field was not found in Create Program File.")
    set_edit(number_edit, str(subroutine.number))
    actual = str(number_edit.window_text()).strip()
    if actual != str(subroutine.number):
        raise StarterLiteError(
            f"The Number field shows {actual!r}, not {subroutine.number}; "
            "refusing to create the wrong program file."
        )

    name_edit = _edit_for_label(create, "Name:")
    if name_edit is None:
        name_edit = _edit_by_id(create, 1037)
    if name_edit is None:
        raise StarterLiteError("The Name field was not found in Create Program File.")
    name = _program_file_name(subroutine.name)
    set_edit(name_edit, name)
    actual = str(name_edit.window_text()).strip()
    if actual.upper() != name.upper():
        raise StarterLiteError(
            f"The Name field shows {actual!r}, not {name!r}; "
            "refusing to create the wrong program file."
        )


def _program_file_name(raw: str) -> str:
    """A program-file name Starter Lite accepts: 8 characters, letters/digits/_."""
    text = "".join(ch for ch in raw.upper() if ch.isalnum() or ch == "_")
    return (text or "SUB")[:8]


def _edit_by_id(control: Any, control_id: int) -> Any | None:
    for child in children(control):
        try:
            if child_class(child) == "Edit" and child.control_id() == control_id:
                return child
        except Exception:
            continue
    return None


def _open_program_file(window: Any, number: int) -> Any:
    """Bring the new program file's ladder editor up, from the tree if needed."""
    title = f"LAD {number}"
    ladder = _ladder_editor(window, title, timeout=3)
    if ladder is not None:
        return ladder
    item = _tree_item(window, title)
    if item is None:
        raise StarterLiteError(
            f"Program file {title} was created but its tree item was not found."
        )
    try:
        item.click_input(double=True)
    except Exception as exc:
        raise StarterLiteError(f"Could not open the {title} editor: {exc}") from exc
    ladder = _ladder_editor(window, title, timeout=10)
    if ladder is None:
        raise StarterLiteError(f"The {title} editor did not open.")
    return ladder


def _ladder_editor(window: Any, title: str, *, timeout: float = 10.0) -> Any | None:
    """The MDI ladder editor titled ``title``.

    A program file with a name (a subroutine) is titled ``LAD 3 -- INC``, not just
    ``LAD 3``, so the title is matched as a prefix rather than exactly.
    """
    deadline = time.monotonic() + timeout
    while True:
        for child in children(window):
            try:
                text = str(child.window_text())
            except Exception:
                continue
            if text == title or text.startswith(title + " "):
                return child
        if time.monotonic() >= deadline:
            return None
        time.sleep(0.25)


def _tree_item(window: Any, prefix: str) -> Any | None:
    handle = next(
        (
            child.handle
            for child in children(window)
            if child_class(child) == "SysTreeView32"
        ),
        None,
    )
    if handle is None:
        try:
            descendants = window.descendants(class_name="SysTreeView32")
        except Exception:
            descendants = []
        handle = descendants[0].handle if descendants else None
    if handle is None:
        return None
    tree = tree_view(handle)
    pending = list(tree.roots())
    while pending:
        item = pending.pop(0)
        try:
            text = str(item.text())
            if text == prefix or text.startswith(prefix + " "):
                return item
            pending.extend(item.children())
        except Exception:
            continue
    return None


def _import_database(app: Any, window: Any, csv_text: str) -> None:
    """Import the artifact's address/symbol rows into the project database."""
    if not csv_text.strip():
        return
    handle, name = tempfile.mkstemp(prefix="p2plc_db_", suffix=".CSV")
    os.close(handle)
    path = Path(name)
    try:
        path.write_text(csv_text, encoding="ascii", errors="replace", newline="")
        try:
            window.menu_select("Tools->Database->ASCII Import")
        except Exception as exc:
            raise StarterLiteError(f"Could not open the ASCII database import: {exc}") from exc
        directives = find_dialog(app, "ASCII Import Directives", timeout=10)
        if directives is None:
            raise StarterLiteError(
                "Starter Lite did not show the ASCII Import Directives dialog."
            )
        if not click(directives, ("csv",)):
            raise StarterLiteError("Could not select the CSV import format.")
        time.sleep(0.3)
        if not click(directives, ("ok",)):
            raise StarterLiteError("Could not confirm the ASCII import directives.")

        file_dialog = find_dialog(
            app, "Select Address/Symbol ASCII Source File", timeout=10
        )
        if file_dialog is None:
            raise StarterLiteError("Starter Lite did not show the ASCII source file dialog.")
        name_edit = first_edit(file_dialog)
        if name_edit is None:
            raise StarterLiteError("The ASCII source file dialog has no file-name field.")
        set_edit(name_edit, str(path))
        if not click(file_dialog, ("open",)):
            raise StarterLiteError("Could not open the ASCII source file.")

        deadline = time.monotonic() + 10
        finished = False
        while time.monotonic() < deadline:
            error = find_dialog(app, "RSLogix Micro Error", timeout=0)
            if error is not None:
                texts = " ".join(_static_texts(error))
                click(error, ("ok",))
                raise StarterLiteError(
                    "Starter Lite could not import the address/symbol database: " + texts
                )
            results = find_dialog(app, "Import Results", timeout=0)
            if results is not None:
                click(results, ("ok",))
                finished = True
                break
            time.sleep(0.25)
        if not finished:
            raise StarterLiteError("The address/symbol database import did not finish.")
        error = find_dialog(app, "RSLogix Micro Error", timeout=1)
        if error is not None:
            texts = " ".join(_static_texts(error))
            click(error, ("ok",))
            raise StarterLiteError(
                "Starter Lite could not import the address/symbol database: " + texts
            )
    finally:
        path.unlink(missing_ok=True)


def _open_rung_editor(app: Any, window: Any, ladder: Any) -> Any:
    """Enter on the selected rung opens its editor; retry if focus was lost."""
    for _attempt in range(3):
        _dismiss_search_prompt(app)
        with contextlib.suppress(Exception):
            ladder.set_focus()
        ladder.type_keys("{ENTER}")
        time.sleep(0.6)
        try:
            return main_edit(ladder)
        except RockwellError:
            try:
                return main_edit(window)
            except RockwellError:
                press(window.handle, "{ESC}")
                time.sleep(0.3)
                with contextlib.suppress(Exception):
                    ladder.click_input()
                time.sleep(0.3)
    raise StarterLiteError("Starter Lite did not open the rung editor.")


def _enter_rungs(
    app: Any,
    window: Any,
    rungs: Sequence[str],
    *,
    file_title: str = "LAD 2",
) -> None:
    # RSLogix keeps one program-file editor open at a time: opening the new
    # subroutine file closes LAD 2, so the main editor must be reopened from the
    # project tree before its rungs can be typed.
    ladder = _open_program_file(window, int(file_title.split()[1]))
    try:
        ladder.set_focus()
    except Exception as exc:
        raise StarterLiteError("Could not focus the ladder editor.") from exc
    time.sleep(0.3)

    for index, rung in enumerate(rungs):
        if index:
            ladder.type_keys("{DOWN}")
            time.sleep(0.3)
        edit = _open_rung_editor(app, window, ladder)
        edit.type_keys(rung, with_spaces=True, pause=0.01)
        time.sleep(0.4)
        actual = str(edit.window_text()).strip()
        if actual != rung:
            raise StarterLiteError(
                "Starter Lite did not accept a rung. Expected "
                f"{rung!r}, the editor shows {actual!r}. "
                "The project is left open so the rung can be inspected."
            )
        edit.type_keys("{ENTER}")
        time.sleep(0.6)


def _verify(app: Any, window: Any) -> None:
    for _attempt in range(4):
        try:
            window.menu_select("Edit->Verify Project")
        except Exception as exc:
            # A stray modal prompt (for example the search "continue from the
            # beginning?" box) disables the menu; close it and try once more.
            _close_modal(app)
            try:
                window.menu_select("Edit->Verify Project")
            except Exception:
                raise StarterLiteError(f"Could not run Verify Project: {exc}") from exc
        time.sleep(5)
        status = status_text(window)
        if "no errors found" in status:
            return
        if "errors have been found" not in status:
            raise StarterLiteError(f"Unexpected Verify Project result: {status or '<no status>'}")

        press(window.handle, "{F4}")
        time.sleep(1)
        detail = status_text(window)
        if "no instructions" not in detail.lower():
            raise StarterLiteError(f"Starter Lite Verify Project found errors: {detail}")

        # The only accepted error is the editor's own empty rung; F4 selected
        # it. Remove it and verify again.
        press(window.handle, "{ESC}")
        time.sleep(0.3)
        press(window.handle, "{DELETE}")
        time.sleep(1)

    raise StarterLiteError("Verify Project still reports an empty rung after cleanup.")


def _close_modal(app: Any) -> bool:
    for dialog in visible_dialogs(app):
        for labels in (("no",), ("cancel",), ("ok",)):
            if click(dialog, labels):
                time.sleep(0.5)
                return True
    return False


def _static_texts(control: Any) -> list[str]:
    texts: list[str] = []
    for child in children(control):
        if child_class(child) != "Static":
            continue
        try:
            text = str(child.window_text())
        except Exception:
            continue
        if text:
            texts.append(text)
    return texts


def _dismiss_search_prompt(app: Any) -> None:
    """Close RSLogix's "no more occurrences ... continue?" find prompt.

    It is a leftover from a search, not a project decision, and it disables the
    main window until answered. The project's own save prompt is not touched.
    """
    for dialog in visible_dialogs(app):
        lowered = " ".join(_static_texts(dialog)).lower()
        if "no more occurrences" in lowered or "continue the search" in lowered:
            click(dialog, ("no",))
            time.sleep(0.5)
            return


def _save_as(app: Any, window: Any, target: Path) -> None:
    try:
        window.menu_select("File->Save As...")
    except Exception as exc:
        raise StarterLiteError(f"Could not open Save As: {exc}") from exc
    dialog = find_dialog(app, "Save Program As", timeout=10)
    if dialog is None:
        raise StarterLiteError("Starter Lite did not show the Save Program As dialog.")
    # The dialog has several Edit controls (File name, Processor Name, Station,
    # Revision Note); select the file name by its label, never the first Edit.
    name_edit = _edit_for_label(dialog, "File name:")
    if name_edit is None:
        name_edit = first_edit(dialog)
    if name_edit is None:
        raise StarterLiteError("The Save As dialog has no file-name field.")
    set_edit(name_edit, str(target.resolve()))
    time.sleep(0.3)
    actual = str(name_edit.window_text())
    if target.name.lower() not in actual.lower():
        raise StarterLiteError(
            f"The Save As file-name field shows {actual!r}, not "
            f"{target.name!r}; refusing to save under the wrong name."
        )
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
    for dialog in visible_dialogs(app):
        if click(dialog, ("no",)):
            time.sleep(1)
            break
