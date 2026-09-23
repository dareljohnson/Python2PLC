"""Shared strategies, and the settings every property in this directory uses.

``deadline`` is raised from hypothesis's 200 ms default. Two of these
properties compile or run a program, which is milliseconds of work but can cross
200 ms on a loaded machine, and a property that fails for being slow teaches the
reader to distrust it. Two seconds still catches a genuine hang.
"""

from __future__ import annotations

from datetime import timedelta

from hypothesis import settings

PROPERTIES = settings(max_examples=200, deadline=timedelta(seconds=2))
