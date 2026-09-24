"""The writer over generated programs, not hand-written ones.

The corpus is seven programs a person wrote to be read. This is the writer over
programs nobody wrote to be read — random shapes, random names, random types —
and it asks one question: is the document always well-formed? A writer that was
correct for the corpus and produced malformed XML for a shape the corpus happens
to lack is a bug that would reach a user as "this file will not import".

The parsing here is stdlib `ElementTree`, and deliberately so: the only string it
ever sees is the pack's own writer output, built out of values that went through
the writer's escaping. There is no untrusted input on this path — a *reader*
parsing a file a user supplies is the case that needs `defusedxml`, and
`docs/l5x-format-notes.md` carries that forward to the cycle that writes one.
"""

from __future__ import annotations

import string
import xml.etree.ElementTree as ET

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from strategies import PROPERTIES

from p2plc.build import build_target
from p2plc.diagnostics import Ok
from p2plc.frontend.compiler import compile_source
from p2plc.ir.program import Language
from p2plc.targets.base import ControllerFacts

NAME = st.text(alphabet=string.ascii_letters + string.digits + "_", min_size=1, max_size=60).filter(
    lambda text: not text[0].isdigit()
)
DOC = st.text(max_size=200)
CHANNEL = st.integers(min_value=0, max_value=15)


# Derived from the directory's shared settings rather than declared fresh, so
# `tests/property/` keeps one settings source. The inherited deadline is kept
# rather than overridden, and that is measured rather than assumed: the deadline
# is per example and is checked once an example has returned, so the number that
# matters is per example, and this file's 100 examples take 0.15-0.18 s of test
# time (five runs) — under two milliseconds each, against a budget of two
# seconds. The file was also run 15 more times under the inherited deadline and
# passed every time. So there is nothing here for which the shared guard is the
# wrong shape, and opting out of it would only hide a genuine slowdown.
@settings(
    parent=PROPERTIES,
    max_examples=100,
    suppress_health_check=[HealthCheck.too_slow],
)
@given(
    controller=NAME,
    program=NAME,
    routine=NAME,
    tag=NAME,
    doc=DOC,
    channel=CHANNEL,
    processor=st.none() | NAME,
)
def test_the_document_always_parses(
    controller: str,
    program: str,
    routine: str,
    tag: str,
    doc: str,
    channel: int,
    processor: str | None,
) -> None:
    """Every generated program either refuses with a diagnostic or produces XML
    that `ElementTree` accepts. There is no third outcome, and "the writer raised"
    is not one of them: a writer bug is a bug in this project, and a user's
    program must never reach it."""
    source = (
        "from p2plc import BOOL, INPUT, OUTPUT, plc_program, routine, ST\n\n\n"
        f"@plc_program(name={program!r}, doc={doc!r})\n"
        f"class {program}:\n"
        f"    {tag}: BOOL = INPUT(di={channel}, doc={doc!r})\n"
        "    motor: BOOL = OUTPUT(do=0)\n\n"
        "    @routine(language=ST)\n"
        "    def run(self) -> None:\n"
        "        self.motor = self." + tag + "\n"
    )
    compiled = compile_source(source, project_name=controller)
    if not isinstance(compiled, Ok):
        return
    built = build_target(compiled.value, "l5x", facts=ControllerFacts(processor=processor))
    if not isinstance(built, Ok):
        return
    assert built.value.artifact.language is Language.ST
    ET.fromstring(built.value.artifact.text)
