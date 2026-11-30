"""The desktop editor: write a program, translate it, read what the compiler said.

The GUI is a thin layer over the same three steps the command line runs —
`compile_source`, `build_target` / `emit_project`, and an atomic write — so a
translation in the window and a translation from a shell cannot disagree. The
Flet control tree lives in `app.py`; everything that decides *what* to translate
is in `controller.py`, which imports no GUI toolkit and is tested without a
window.
"""

from .controller import (
    SAMPLE_PROGRAM,
    TARGET_IEC,
    TARGET_L5X,
    TARGET_ML1100,
    TARGET_ML1400,
    Translation,
    save,
    translate,
)

__all__ = [
    "SAMPLE_PROGRAM",
    "TARGET_IEC",
    "TARGET_L5X",
    "TARGET_ML1100",
    "TARGET_ML1400",
    "Translation",
    "save",
    "translate",
]
