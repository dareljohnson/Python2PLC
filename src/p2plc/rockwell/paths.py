"""Where the installed Rockwell tools live."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from .errors import EmulateError, StarterLiteError

_STARTER_LITE = "Rs500.exe"
_EMULATE = "We032.exe"
_RSLINX = "RSLINX.EXE"


def _registry_value(key: str, value: str) -> str | None:
    """One value from the 32-bit HKLM view, or None when it is not there."""
    if sys.platform != "win32":
        return None
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as handle:
            data, _kind = winreg.QueryValueEx(handle, value)
    except OSError:
        return None
    return str(data)


def _program_files() -> tuple[Path, ...]:
    roots = [os.environ.get("PROGRAMFILES(X86)"), os.environ.get("PROGRAMFILES")]
    return tuple(Path(root) for root in roots if root)


def _first(candidates: list[Path]) -> Path | None:
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def find_starter_lite() -> Path:
    """``Rs500.exe``, or a message telling the user it is not installed."""
    release_notes = _registry_value(
        r"SOFTWARE\WOW6432Node\Rockwell Software\RSLogix 500 English\Support",
        "ProductRN",
    )
    candidates: list[Path] = []
    if release_notes:
        candidates.append(Path(release_notes).parent / _STARTER_LITE)
    candidates.extend(
        root / "Rockwell Software" / "RSLogix Micro English" / _STARTER_LITE
        for root in _program_files()
    )
    found = _first(candidates)
    if found is None:
        raise StarterLiteError(
            "RSLogix Micro Starter Lite (Rs500.exe) was not found. Install Starter Lite first."
        )
    return found


def find_emulate() -> Path:
    """``We032.exe``, or a message telling the user it is not installed."""
    folder = _registry_value(
        r"SOFTWARE\WOW6432Node\Rockwell Software\RSLogix Emulate 500\Install",
        "Program Folder",
    )
    candidates: list[Path] = []
    if folder:
        candidates.append(Path(folder) / _EMULATE)
    candidates.extend(
        root / "Rockwell Software" / "RSLogix Emulate 500" / _EMULATE
        for root in _program_files()
    )
    found = _first(candidates)
    if found is None:
        raise EmulateError(
            "RSLogix Emulate 500 (We032.exe) was not found. Install Emulate 500 first."
        )
    return found


def find_rslinx() -> Path:
    """``RSLINX.EXE``. Emulate needs it running to expose its processor."""
    candidates = [
        root / "Rockwell Software" / "RSLinx" / _RSLINX for root in _program_files()
    ]
    found = _first(candidates)
    if found is None:
        raise EmulateError(
            "RSLinx Classic (RSLINX.EXE) was not found. "
            "Emulate 500 needs RSLinx installed to serve its processor."
        )
    return found
