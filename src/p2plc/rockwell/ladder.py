"""The bridge from a MicroLogix ladder artifact to the rung list Starter Lite gets."""

from __future__ import annotations

from .errors import StarterLiteError

ASCII_HEADING = "ASCII Edit Mode (paste one line per rung):"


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
