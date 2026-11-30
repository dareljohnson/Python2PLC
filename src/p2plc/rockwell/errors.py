"""User-facing failures from the optional Rockwell automation."""

from __future__ import annotations


class RockwellError(Exception):
    """A Starter Lite or Emulate step could not be completed.

    The message is written for the person at the keyboard: it says what blocked
    the step and what to do about it, because the GUI shows it verbatim.
    """


class StarterLiteError(RockwellError):
    """RSLogix Micro Starter Lite could not finish the requested step."""


class EmulateError(RockwellError):
    """RSLogix Emulate 500 could not finish the requested step."""
