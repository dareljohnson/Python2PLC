"""The bridge from a MicroLogix ladder artifact to the rung and data-file lists."""

from __future__ import annotations

from ..targets.micrologix.ladder import DataFile
from .errors import StarterLiteError

ASCII_HEADING = "ASCII Edit Mode (paste one line per rung):"
DATA_FILE_HEADING = "Data files (minimum element counts):"
DATABASE_HEADING = "Address/Symbol database (RSLogix 500 CSV import; 13 fields per row):"


def artifact_rungs(text: str) -> tuple[str, ...]:
    """The bare rungs out of a ``.LAD.txt`` artifact.

    The artifact has three sections: the paste-ready rungs, the same rungs
    wrapped in ``SOR``/``EOR`` for the automation API, and the symbol CSV. The
    ladder editor takes the first section, one rung per line, so that is what
    this returns. A text without that section is refused rather than guessed at.
    """
    lines = text.splitlines()
    try:
        start = lines.index(ASCII_HEADING) + 1
    except ValueError as exc:
        raise StarterLiteError(
            "This is not a MicroLogix ladder artifact: the ASCII Edit Mode section is missing."
        ) from exc

    rungs: list[str] = []
    for line in lines[start:]:
        if not line.strip():
            break
        rungs.append(line.strip())
    if not rungs:
        raise StarterLiteError("The ladder artifact has no rungs to enter.")
    return tuple(rungs)


def artifact_data_files(text: str) -> tuple[DataFile, ...]:
    """The data-file plan from a ``.LAD.txt`` artifact, or () when it has none.

    An artifact produced before the plan existed has no section; returning an
    empty plan lets it still be typed into Starter Lite.
    """
    lines = text.splitlines()
    try:
        start = lines.index(DATA_FILE_HEADING) + 1
    except ValueError:
        return ()

    files: list[DataFile] = []
    for line in lines[start:]:
        if not line.strip():
            break
        address, _, size = line.partition(" ")
        if not address or not size.isdigit():
            raise StarterLiteError(f"Unreadable data-file line: {line!r}")
        files.append(DataFile(address, int(size)))
    return tuple(files)


def artifact_database_csv(text: str) -> str:
    """The RSLogix 500 13-field address/symbol CSV rows from a .LAD.txt artifact.

    The rows are quoted and comma-separated with no header of their own; the
    heading before them is for the reader, so it is not part of the returned text.
    """
    lines = text.splitlines()
    try:
        start = lines.index(DATABASE_HEADING) + 1
    except ValueError:
        return ""

    rows: list[str] = []
    for line in lines[start:]:
        if not line.strip():
            break
        rows.append(line)
    return "\n".join(rows) + ("\n" if rows else "")
