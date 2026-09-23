"""Rewrite every approved artifact in the corpus.

    uv run python tests/golden/approve.py

Run it only when a diff is the change you meant to make, and read the diff
before committing. This script cannot tell an intentional change from a
regression: it writes down whatever the generator emits now. That is why the
corpus also asserts behaviour through the simulator, which no approval can make
right — a wrong number in a trace is a bug, not a new baseline.

It writes only the files it derives, and deletes nothing. A golden whose case
was renamed or whose POU is gone is a test failure, and deciding whether it is
stale or newly intentional is a judgement, so it stays a human one.

It has no options and refuses every argument rather than ignoring one: a
maintainer who types ``approve.py --check`` is asking to look, and silently
rewriting the corpus instead would answer a question they did not ask.
"""

from __future__ import annotations

import sys

from cases import CASES
from harness import approve, relative

USAGE = "usage: uv run python tests/golden/approve.py   (it takes no arguments)"


def main() -> int:
    if len(sys.argv) > 1:
        print(f"approve.py takes no arguments, but got: {' '.join(sys.argv[1:])}", file=sys.stderr)
        print(f"It rewrites every golden in the corpus. {USAGE}", file=sys.stderr)
        return 2
    written = 0
    for case in CASES:
        for path in approve(case):
            print(f"wrote {relative(path)}")
            written += 1
    print(f"{written} artifact{'s' if written != 1 else ''} approved")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
