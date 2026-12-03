"""Optional Windows automation for RSLogix Micro Starter Lite and Emulate 500.

The translation pipeline stays platform independent. This package is imported
only by the GUI's two Rockwell buttons; pywinauto is imported inside the steps,
so a machine without it can still translate and simulate.
"""

from __future__ import annotations

from .emulate import open_in_emulate
from .errors import EmulateError, RockwellError, StarterLiteError
from .ladder import (
    SUBROUTINE_HEADING,
    artifact_data_files,
    artifact_database_csv,
    artifact_has_subroutines,
    artifact_rungs,
    artifact_subroutines,
)
from .starter_lite import export_project

__all__ = [
    "SUBROUTINE_HEADING",
    "EmulateError",
    "RockwellError",
    "StarterLiteError",
    "artifact_data_files",
    "artifact_database_csv",
    "artifact_has_subroutines",
    "artifact_rungs",
    "artifact_subroutines",
    "export_project",
    "open_in_emulate",
]
