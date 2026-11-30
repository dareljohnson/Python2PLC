# The conformance corpus

Each directory holds one program written in the DSL (`program.py`) and the
artifacts it must produce (`expected/`). `test_corpus.py` checks two different
kinds of thing about every case, and the difference matters:

- **What the program does.** It is compiled, loaded into the simulator and run
  for the case's scans, driving inputs and comparing every value against the
  table in `cases.py`. A wrong value here is a bug in the frontend, the
  simulator or the generator, and no edit to an expectation can make it pass.
- **What the program says.** The emitted Structured Text is compared byte for
  byte against `expected/`. This is the output contract — the thing a reviewer
  reads before the file goes to a controller.

## `expected/` is approved, not derived

The files are generated:

    uv run python tests/golden/approve.py

Run that only when the diff is the change you meant to make, and read the diff
before committing it. `approve.py` cannot tell an intentional change from a
regression: it writes down whatever the generator emits now. That is exactly
why the corpus does not rely on the goldens alone. A baseline can be
re-approved; a trace cannot be argued with.

A stale entry — an `expected/` file for a POU that no longer exists, or one whose
case was renamed — is a test failure, and `approve.py` will not delete it for
you. Whether a file is stale or newly intentional is a judgement, so make it by
hand.

## Adding a case

1. `tests/golden/<case>/program.py`, written in the DSL.
2. A `Case(...)` row in `cases.py`, with the scans, the drives, and what the run
   is supposed to do.
3. `uv run python tests/golden/approve.py` to write the goldens, and read them.
