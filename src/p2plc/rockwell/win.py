"""Process-level facts the Rockwell steps need."""

from __future__ import annotations

import ctypes
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

from .errors import RockwellError


def require_windows() -> None:
    """The automation drives Rockwell's Windows programs only."""
    if sys.platform != "win32":
        raise RockwellError(
            "This step drives Rockwell's Windows applications, so it is Windows-only."
        )


def is_elevated() -> bool:
    require_windows()
    return bool(ctypes.windll.shell32.IsUserAnAdmin())


def require_elevated() -> None:
    """Starter Lite and Emulate run elevated; Windows blocks lower-integrity input."""
    require_windows()
    if not is_elevated():
        raise RockwellError(
            "Run p2plc from an elevated terminal (Run as administrator). "
            "RSLogix Micro and RSLogix Emulate run elevated, and Windows blocks "
            "automation of an elevated window from a normal process."
        )


def launch(executable: Path) -> None:
    """Start a GUI program with its own folder as the working directory.

    Some Rockwell components load support DLLs by bare name; starting RSLinx or
    Emulate from another directory makes those loads fail, so the folder is not
    a detail.
    """
    subprocess.Popen([str(executable)], cwd=str(executable.parent))


def wait_for(predicate: Callable[[], bool], *, timeout: float, interval: float = 0.25) -> bool:
    """Poll ``predicate`` until it is true or the timeout expires."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return predicate()


def exclusive_open_ok(path: Path) -> bool:
    """Whether no other process holds ``path`` without sharing.

    Python's own ``open`` asks for sharing, so it cannot answer this; Starter
    Lite holds a project file exclusively, and Emulate cannot open it until the
    project is closed.
    """
    require_windows()
    from ctypes import wintypes

    kernel32 = ctypes.windll.kernel32
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CreateFileW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

    handle = kernel32.CreateFileW(str(path), 0xC0000000, 0, None, 3, 0x80, None)
    if handle in (None, ctypes.c_void_p(-1).value):
        return False
    kernel32.CloseHandle(handle)
    return True
