"""Shared strategies, and the settings every property in this directory uses.

``deadline`` is raised from hypothesis's 200 ms default. Two of these
properties compile or run a program, which is milliseconds of work but can cross
200 ms on a loaded machine, and a property that fails for being slow teaches the
reader to distrust it. Two seconds is headroom for a slow machine, not a
watchdog, and the difference is worth stating because the sentence here used to
promise the watchdog: hypothesis checks the deadline *after* an example returns.
Measured — a body that returns after 2 s under a 1 s deadline raises
``DeadlineExceeded``, and a body that never returns is not interrupted at all
(the probe ran until an external ``timeout`` killed it). So a genuine hang is
still the test run's to notice, and this setting is what stops a merely slow
example from being reported as one.
"""

from __future__ import annotations

from datetime import timedelta

from hypothesis import settings

PROPERTIES = settings(max_examples=200, deadline=timedelta(seconds=2))
