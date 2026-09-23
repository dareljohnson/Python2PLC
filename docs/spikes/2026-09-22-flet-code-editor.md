# Spike: code editor for the PLC-Python DSL in Flet (cycle 6 decision)

**Date:** 2026-09-23
**Task:** Risk spike B, cycle 1 — which editor component the GUI uses in cycle 6
**Machine:** Windows 11 Pro 10.0.26200, Python 3.14.7, uv 0.7.19, Flet 1.0.1
**Throwaway probes under test:** `spikes/editor_probe/{main,scale_probe,fallback_probe}.py` (since deleted)

---

## Answer

**Use `flet-code-editor`'s `CodeEditor`.** It installs cleanly, imports against Flet 1.0.1, and —
the decisive fact — **its Flutter widget is already compiled into the Flet desktop client that
1.0.1 ships**, so no Flutter toolchain and no custom client build are needed. It renders Python
syntax highlighting for the spec's own worked example, and it has the things a PLC editor wants:
a line-number gutter, folding, a `read_only` mode, autocomplete seeded from your own word list,
and — the best fit — a first-class `Issue` model whose severity levels map onto this project's
`E-*`/`W-*` diagnostic codes.

`flet-code-editor` is **not a community package**. It is published by the Flet project itself
(`Flet contributors <hello@flet.dev>`, repo `flet-dev/flet`, docs `flet.dev/docs/controls/codeeditor`)
and it pins `flet==1.0.1` exactly.

No first-party Flet control offers a code editor. The fallback the brief names works and was
render-verified, but it is a strictly worse editor: `ft.Markdown` colourises a Python code fence
correctly yet has **no line-number gutter**, and it must be driven from a separate `ft.TextField`.

**The fallback is therefore not needed, but it is recorded below as a real, evidenced option.**

---

## Evidence standard for this spike (read first)

Two deviations from the brief, both deliberate, both stated because the brief's Step 4 cannot be
answered as written by an agent that cannot see the screen:

1. **Step 4 is a bounded liveness probe**, as in the sibling spike. "Still alive with no traceback
   on stdout/stderr", or a clean self-terminated exit, means *started successfully*. It does not
   prove a human found it pleasant.
2. **"Felt usable", "responds without lag", and "looks right" are reported as unverified**
   (see the final section). No impression is recorded as a measurement. Where something *could* be
   measured, it was measured and the raw output is pasted.

**Stronger than the sibling spike: rendering was verified from an artifact, not assumed.**
`ft.Screenshot` captured the running editor to PNG, and those PNGs were opened and examined. That
converts "does it highlight Python?" and "is there a gutter?" from impressions into observations of
a file. It is still **not** a human looking at a live window, and nothing here establishes
*interactivity* — no keystroke was ever typed (see "What remains unverified", items 1 and 2).

---

## Step 1 — What Flet ships natively: nothing, and that is the honest answer

The brief's command, verbatim:

```
$ uv run python -c "import flet as ft; print([n for n in dir(ft) if 'Text' in n or 'Code' in n or 'Markdown' in n])"
['CupertinoTextField', 'Markdown', 'MarkdownCodeTheme', 'MarkdownCustomCodeTheme', 'MarkdownExtensionSet', 'MarkdownStyleSheet', 'ShareText', 'Text', 'TextAffinity', 'TextAlign', 'TextBaseline', 'TextButton', 'TextButtonTheme', 'TextCapitalization', 'TextDecoration', 'TextDecorationStyle', 'TextField', 'TextOnlyInputFilter', 'TextOverflow', 'TextSelection', 'TextSelectionChangeCause', 'TextSelectionChangeEvent', 'TextSpan', 'TextStyle', 'TextTheme', 'TextThemeStyle']
```

A keyword sweep for editor-shaped names, to check the obvious names were not missed:

```
Edit     -> []
Editor   -> []
Highlight-> []
Syntax   -> []
Monaco   -> []
Code     -> ['MarkdownCodeTheme', 'MarkdownCustomCodeTheme']
Python   -> []
Input    -> ['InputBorder', 'InputFilter', 'NoInputBorder', 'NumbersOnlyInputFilter', 'OutlineInputBorder', 'TextOnlyInputFilter', 'UnderlineInputBorder']
Field    -> ['CupertinoTextField', 'FormFieldControl', 'TextField']
```

That is a name check, so the whole shipped control inventory was enumerated as well — every module
under `flet/controls/`: **118 control modules, material (55) + cupertino (26) + core (37)**. There
is no `Code`, `CodeEditor`, `SyntaxHighlighter` or equivalent anywhere in it.

**Conclusion: no first-party Flet control is a code editor, and none offers syntax highlighting for
editable text.**

The one first-party control that *does* highlight code is `ft.Markdown`, and only for **fenced code
blocks in rendered markdown** — it is a renderer, not an editor:

```
$ uv run python -c "import flet as ft; print([e.name for e in ft.MarkdownExtensionSet]); print(len(list(ft.MarkdownCodeTheme)))"
['NONE=none', 'COMMON_MARK=commonMark', 'GITHUB_WEB=gitHubWeb', 'GITHUB_FLAVORED=gitHubFlavored']
89
```

`ft.Markdown` takes `code_theme` (one of **89** `MarkdownCodeTheme` values — highlight.js theme
names, e.g. `ATOM_ONE_DARK`, `AGATE`, `A11Y_DARK`) plus `code_style_sheet`. Its docstring:

```
Built-in code highlighting themes for markdown code blocks.
Use with :attr:`flet.Markdown.code_theme` to choose
a predefined syntax highlighting palette by name.
```

This is what makes the fallback viable, and it is why the fallback's preview arm was worth
render-testing (see the fallback probe below).

## Step 2 — The candidate: `flet-code-editor`

```
$ uv pip install flet-code-editor
Resolved 13 packages in 426ms
Prepared 1 package in 38ms
Installed 1 package in 16ms
 + flet-code-editor==1.0.1
```

**Exact version installed: `flet-code-editor==1.0.1`.** It does not disturb the rest of the venv:

```
$ uv pip freeze | grep -i flet
flet==1.0.1
flet-cli==1.0.1
flet-code-editor==1.0.1
flet-desktop==1.0.1
flet-platform-assets==1.0.1
```

It imports against Flet 1.x, per the brief's command:

```
$ uv run python -c "import flet_code_editor; print(flet_code_editor.__file__)"
C:\development\python_apps\Python2PLC\.venv\Lib\site-packages\flet_code_editor\__init__.py
```

Its public surface:

```
package attrs: ['CodeEditor', 'CodeLanguage', 'CodeTheme', 'CustomCodeTheme', 'GutterStyle', 'Issue', 'IssueType', 'code_editor', 'types']
```

### It is first-party, not community — a correction to the brief's framing

PyPI metadata for the package:

```
name: flet-code-editor
version: 1.0.1
author_email: Flet contributors <hello@flet.dev>
project_urls: {'Documentation': 'https://flet.dev/docs/controls/codeeditor', 'Homepage': 'https://flet.dev', 'Issues': 'https://github.com/flet-dev/flet/issues', 'Repository': 'https://github.com/flet-dev/flet/tree/main/sdk/python/packages/flet-code-editor'}
requires_dist: ['flet==1.0.1']
```

It is a Flet project package, versioned in lockstep with Flet, and it **pins `flet==1.0.1` exactly**.
That pin is a real constraint for cycle 6: the editor package version must move with the Flet
version, so a Flet upgrade cannot be done one side at a time.

The METADATA also records the lineage:

> It is based on the [flutter_code_editor](https://pub.dev/packages/flutter_code_editor) Flutter package.

### No other candidate exists to test

The brief asked for a repeat against "any other candidate found (search PyPI for `flet` + editor/codemirror/monaco)". Every plausible name was queried against the PyPI JSON API. `flet-code-editor` is the only one that exists:

```
flet-monaco            -> HTTP 404
flet-codemirror        -> HTTP 404
flet-editor            -> HTTP 404
flet-ace               -> HTTP 404
flet-code-editor-fork  -> HTTP 404
flet-monaco-editor     -> HTTP 404
flet-codemirror-editor -> HTTP 404
flet-ace-editor        -> HTTP 404
flet-code-editor-plus  -> HTTP 404
flet-text-editor       -> HTTP 404
flet-src-editor        -> HTTP 404
flet-prism             -> HTTP 404
flet-syntax            -> HTTP 404
flet-editor2           -> HTTP 404
flet-code-area         -> HTTP 404
flet-highlight-editor  -> HTTP 404
flet-source-editor     -> HTTP 404
flet-python-editor     -> HTTP 404
```

**There is no second candidate to fall back to if `flet-code-editor` were rejected.** This is worth
knowing before cycle 6 commits to an editor it dislikes.

### The decisive check: does the Flutter side exist without a Flutter toolchain?

The Python wheel ships **Dart source, not a compiled widget**:

```
flet_code_editor/__init__.py, code_editor.py, types.py
flutter/flet_code_editor/lib/src/code_editor.dart          (7,932 B)
flutter/flet_code_editor/lib/src/extension.dart
flutter/flet_code_editor/lib/src/utils/code_editor.dart
flutter/flet_code_editor/lib/src/utils/flet_code_controller.dart
flutter/flet_code_editor/lib/  ...
```

There is no system `flutter` on this machine and no Flutter SDK was installed:

```
$ command -v flutter || echo "NO flutter on PATH"
NO flutter on PATH
$ command -v fvm || echo "no fvm"
no fvm
```

If a custom client build were required, this spike would have ended in the fallback. It does not, because the
**shipped Flet desktop client already contains the compiled widget**. Reading the client's AOT
snapshot (`~/.flet/client/flet-desktop-full-1.0.1/flet/data/app.so`, 20,267,920 B):

```
$ uv run python -c "... scan app.so for 'CodeEditor' ..."
--- 4614696 ---
....set:proportionalWidth...........Unknown CodeEditor method: ...
--- 6248336 ---
....................CodeEditorControl...
--- 6332256 ---
package:flutter_math_fork/src/widgets/controller.dart.....CodeEditor build: ...
--- 6843104 ---
....................CodeEditor...
--- 7627329 ---
........._CodeEditorControlState@1509418112...
--- 7660272 ---
....................CodeEditor...
```

`CodeEditorControl`, `_CodeEditorControlState`, the widget's own `"CodeEditor build: "` debug
string and its `"Unknown CodeEditor method: "` dispatch error are all present, as are 102
references to `package:flutter_code_editor` and its `code_field`/`gutter`/`search` sources.

The highlighting engine is compiled in too — the Dart `highlight` package (a highlight.js port),
with its per-language files, **190 of them**:

```
$ uv run python -c "... extract package:highlight/languages/*.dart from app.so ..."
bundled highlight languages count: 190
['1c', 'abnf', 'accesslog', 'actionscript', 'ada', 'all', 'angelscript', 'apache', ... 'python', ... 'zephir']
python present: True
```

**`flet-desktop-full` is the "full" client precisely because it carries the official extension
packages precompiled.** That is why `flet-code-editor` is usable from a plain `ft.run()` with no
build step. *Expectation, not measurement:* a third-party (non-Flet) extension package would very
likely need a custom Flutter client build and would therefore be unusable without the Flutter SDK —
that is inferred from the mechanism, and this spike did not test it (item 8 below).

### What it actually provides (the four Step-4 questions, answered from the API)

Read from `flet_code_editor/code_editor.py` and `types.py`:

| Step 4 question | Answer | Source |
|---|---|---|
| Line-number gutter? | **Yes** — `GutterStyle.show_line_numbers=True`, plus `show_errors`, `show_folding_handles`, `text_style`, `background_color`, `width`, `margin` | `types.py` |
| Language / syntax parameter? | **Yes** — `language: CodeLanguage`, **189** members, `PYTHON = "python"` present | `types.py` |
| Read-only mode? | **Yes** — `read_only: bool = False` | `code_editor.py` |
| Font / size setting? | **Yes** — `text_style: ft.TextStyle` (and `padding`) | `code_editor.py` |

Other API that matters for cycle 6:

```
value: str                    full text including folded sections and service comments
selection / on_selection_change
autocomplete: bool            autocomplete_words: list[str]
issues: list[Issue]           "List of code analysis issues to display in the editor gutter"
on_change, on_focus, on_blur
focus(), fold_imports(), fold_comment_at_line_zero(), fold_at(line_number)
```

and the diagnostics model:

```
class IssueType(Enum):  ERROR / WARNING / INFO
@ft.value
class Issue:
    line: int = 0            "0-indexed line number where the issue occurs"
    message: str = ""
    type: Optional[IssueType] = None
    suggestion: Optional[str] = None
    url: Optional[str] = None
```

**`Issue` is the strongest argument for this package.** `IssueType.ERROR/WARNING/INFO` with a line,
a message and a suggestion is a direct destination for this project's diagnostic codes (`E-SYN`,
`E-TYP`, `E-CAP`, …), so cycle 6 can surface frontend diagnostics in the gutter without inventing a
mapping layer.

**No IEC 61131-3 grammar exists**, so `python` is the correct choice — which is right anyway, since
the DSL *is* a Python subset:

```
CodeLanguage member count: 189
python in langs: True
  'iec' present=False       'iecst' present=False    'st' present=False
  'structured-text' False   'plc' present=False      'ladder' present=False
  'ld' present=False        'fbd' present=False      'sfc' present=False      'il' present=False
```

## Step 3 — The probe app

`spikes/editor_probe/main.py`: two `CodeEditor`s side by side, both loaded with the spec's worked
example (design spec §5.1) — the left editable with `CodeLanguage.PYTHON`,
`CodeTheme.ATOM_ONE_DARK`, a `GutterStyle` with line numbers and errors, autocomplete seeded with
`plc_program`/`routine`/`INPUT`/`OUTPUT`/`RETAIN`/`TON`/`CTU`, and two `Issue`s carrying realistic
`E-TYP`/`W-SYN` text; the right `read_only=True`. Both sit inside an `ft.Screenshot`.

Entry point: **`ft.run(main)`** — consistent with the sibling spike, `ft.app` does not exist in
Flet 1.0.1.

## Step 4 — Running it: four failures worth recording

Reaching a working probe took four iterations, and every failure is a trap cycle 6 would otherwise
pay for. All four are recorded here because this is exactly what a spike is for.

**Run 1 — `capture(pixel_ratio=2)` (an `int`).** The app started and stayed alive (exit 124 under
`timeout 60`), but the capture failed client-side:

```
RuntimeError: type 'int' is not a subtype of type 'double?'
```

`pixel_ratio` must be a **float**. `2.0` passes.

**Run 2 — screenshot content unbounded.** With `pixel_ratio=2.0` and a `ft.Screenshot` whose inner
`ft.Row(expand=True)` had no bounded parent:

```
RuntimeError: Unsupported operation: Infinity or NaN toInt
```

`ft.Screenshot` needs a bounded size. Content that expands into an unbounded parent computes an
infinite extent and the capture dies.

**Run 3 — `ft.Screenshot(..., height=600)`.** The obvious fix does not typecheck:

```
TypeError: Screenshot.__init__() got an unexpected keyword argument 'height'
```

`ft.Screenshot` extends `Control`, **not** `LayoutControl`: it has no `width`/`height`, only
`expand`. `expand=True` is the working fix (confirmed by the successful captures below).

**Run 4 — `value` mutation that proved nothing.** The first run that captured successfully reported:

```
PROBE_RESULT capture1_ms=129
PROBE_RESULT capture1_png_bytes=293591
PROBE_RESULT capture2_png_bytes=293591
PROBE_RESULT value_change_altered_render=False
```

Byte-identical PNGs. **This is a probe defect, not a widget defect**, and it is recorded because
the first draft of this document was about to read it as a finding. The mutation appended a line to
the **end** of a 30-line sample, and the capture shows only the viewport's first ~25 lines — so the
change was off-screen and the render was legitimately unchanged. The mutation was replaced with a
short replacement document that lands inside the viewport.

**Also:** `page.window.destroy()` is a coroutine. Called without `await` it leaves the app running
(`RuntimeWarning: coroutine 'Window.destroy' was never awaited`, process killed at the timeout);
awaited, the window does close but the call itself raises `RuntimeError: Session closed` because
the session tears down mid-call. Both the clean exit and the spurious error are visible in the final
run below. Cycle 6 should `await` it and swallow that specific error.

### Run 5 — the working probe

```
$ timeout 90 uv run python spikes/editor_probe/main.py
exit=0 elapsed=7s
---STDOUT---
PROBE_RESULT capture1_ms=598
PROBE_RESULT capture1_png_bytes=293591
PROBE_RESULT capture2_png_bytes=196985
PROBE_RESULT value_change_altered_render=True
PROBE_RESULT alive_at_end=True
---STDERR---
RuntimeError: Session closed        (from the awaited destroy(); see above)
```

Exit 0 in 7 s: the app built the editors, captured twice, and terminated itself. `capture1_ms` was
129 ms in Run 4 and 598 ms in Run 5 — two observations, not a characterisation.

### What the captured PNGs showed

Both PNGs were opened and examined. **This is the rendering evidence, and it is deliberately
summarised in text because the commit carries exactly one file — the images were throwaway.**

From `editor_initial.png` (2123×1218, `pixel_ratio=2.0`; two 50%-width panes, 1100×700 window):

- **Python syntax highlighting renders correctly** on the spec's own worked example: `from`,
  `import`, `class`, `def` as keywords; string literals in a distinct string colour; numeric
  literals (`100`, `5`, `0`, `1`, `2`) in a numeric colour; `#` comments in italic; `@plc_program`
  and `@routine` decorators coloured as decorators.
- **Line-number gutter present** on both panes, numbered from 1.
- **Folding chevrons present** in the gutter at the foldable block starts (lines 1, 9, 22).
- **`CodeTheme.ATOM_ONE_DARK` applied** — dark background, light text.
- **`Issue` markers render in the gutter**: a red error badge at gutter row **5** and gutter row
  **25**. The `Issue`s were constructed with `line=4` and `line=24`, so the marker for `line=N`
  appears on the row the human numbers `N+1`.
  **This empirically confirms the documented 0-indexed semantics of `Issue.line`** — a
  one-off-by-one that would otherwise be discovered the hard way when cycle 6 wires `E-SYN` codes
  to line numbers.
- **Both panes rendered identically** though the right one is `read_only=True` — consistent with a
  preview pane, though read-only *behaviour* was not exercised (no typing, see item 2).

From `editor_after_edit.png`: after setting `editor.value` to a short replacement document in a
live session, the **left pane re-rendered with the new 4-line document, renumbered 1–4 and
highlighted**, while the **right pane still showed the original sample**. This is evidence for two
things: the control re-renders when `value` changes from Python, and the two `CodeEditor` instances
hold independent state.

**Both of these are programmatic mutations, not keystrokes. They say nothing about typing latency.**

### Large documents — measured, with the measurement's shape stated

`spikes/editor_probe/scale_probe.py` was run at four document sizes. The probe sleeps 4 s after
mounting, then `await`s `Screenshot.capture()`, which cannot complete until the client has a frame
to give.

```
=== lines=500 ===
PROBE_RESULT doc_lines=500
PROBE_RESULT doc_chars=20670
PROBE_RESULT mount_ms=1017
PROBE_RESULT construct_ms=0
PROBE_RESULT page_add_ms=6
PROBE_RESULT capture_ms=50
PROBE_RESULT png_bytes=69966
PROBE_RESULT alive_at_end=True
exit=0 wall_ms=5893

=== lines=5000 ===
PROBE_RESULT doc_lines=5000
PROBE_RESULT doc_chars=210420
PROBE_RESULT capture_ms=50
PROBE_RESULT png_bytes=69966
PROBE_RESULT alive_at_end=True

=== lines=10000 ===
PROBE_RESULT doc_lines=10000
PROBE_RESULT capture_ms=2116
PROBE_RESULT alive_at_end=True

=== lines=20000 ===
PROBE_RESULT doc_lines=20000
PROBE_RESULT doc_chars=851670
PROBE_RESULT capture_ms=30230
PROBE_RESULT png_bytes=69966
PROBE_RESULT alive_at_end=True

=== lines=20000 (repeat) ===
PROBE_RESULT doc_lines=20000
PROBE_RESULT capture_ms=28373
PROBE_RESULT alive_at_end=True
```

| Doc lines | Doc chars | `capture_ms` | Approx. time from mount to a rendered frame |
|---|---|---|---|
| 500 | 20,670 | 50 | ≤ ~4.1 s |
| 5,000 | 210,420 | 50 | ≤ ~4.1 s |
| 10,000 | — | 2,116 | ~6.1 s |
| 20,000 | 851,670 | 30,230 / 28,373 (n=2) | ~34.2 s / ~32.4 s |
| fallback probe (short doc) | — | 46 | ≤ ~4.05 s |

How to read this, precisely:

- **The second column is derived, and it is approximate.** Because the probe sleeps a fixed 4 s
  before capturing, `capture_ms` is (roughly) the time the client still needed *beyond* those 4 s.
  Adding 4 s back gives the figure in the last column. It is an approximation, not a stopwatch on
  first paint, and the 4 s sleep start is not exactly the mount instant.
- **500 and 5,000 lines were ready before the capture was even attempted.** The identical
  `capture_ms=50` at both sizes means the measurement is saturated at the sleep, not that the two
  sizes cost the same.
- **There is a real, reproducible cliff between 10k and 20k lines.** 20,000 lines cost ~29 s of
  client work (n=2, 30,230 and 28,373 ms), reproducible across runs.
- **The Python side is free.** `construct_ms=0` everywhere it was recorded, and `page_add_ms` of 6, 7
  and 8 ms in the three runs that printed it, up to 851,670 characters — the cost is entirely in the
  Flutter client.
- **The render was correct at 20,000 lines, not an error state.** `scale_20000.png` was examined: the
  top of the document rendered with full highlighting, gutter and folding chevrons.
- **`png_bytes=69966` is identical at 500 / 5,000 and 20,000 lines** because the capture covers
  only the visible viewport (~27 lines), and the probe's generated document is identical in its
  first lines at every size. So the captures prove the *top* of a 20k-line document renders
  correctly; **they say nothing about the rest of it** (item 3).
- **This is not keystroke latency.** It measures layout/render work pending at capture time.

For calibration: a PLC routine in this DSL is tens of lines, and even a large generated program is
unlikely to approach 10,000. At realistic sizes the editor is not the bottleneck.

## Step 5 — The fallback, render-verified

The brief's fallback is "a multiline `ft.TextField` beside a read-only syntax-highlighted preview".
`spikes/editor_probe/fallback_probe.py` builds exactly that from first-party controls only —
`ft.TextField(multiline=True, min_lines=20)` beside `ft.Markdown` with a ```` ```python ```` fence,
`MarkdownExtensionSet.GITHUB_WEB` and `MarkdownCodeTheme.ATOM_ONE_DARK`:

```
$ timeout 90 uv run python spikes/editor_probe/fallback_probe.py
exit=0 elapsed=7s
PROBE_RESULT mount_ms=1092
PROBE_RESULT capture_ms=46
PROBE_RESULT png_bytes=33938
PROBE_RESULT alive_at_end=True
```

`fallback.png` was examined:

- **The `ft.Markdown` preview arm does highlight Python correctly** — keywords, string literals,
  numeric literals and decorators all colourised on a dark code-block background. The fallback is
  genuinely viable and needs no extra dependency.
- **The `ft.TextField` editor arm has no syntax highlighting and no line-number gutter**, as
  expected. The user types into an undifferentiated pane and reads colour in a separate pane.
- The fallback's preview has **no gutter**, which the `CodeEditor` gives for free.

## Recommendation for cycle 6

**Adopt `flet-code-editor`'s `CodeEditor` as the DSL editor.** Add it to the `gui` extra, pinned to
match the Flet version (its own metadata pins `flet==1.0.1` exactly, so the two must move together).
Exact install for the cycle-6 dependency change:

```toml
[project.optional-dependencies]
gui = ["flet>=1.0", "flet-code-editor>=1.0"]
```

Concrete guidance carried out of this spike:

- **No Flutter toolchain or build step is needed.** The widget is already in the shipped
  `flet-desktop-full` client. A plain `ft.run(main)` is enough.
- **Use `language=CodeLanguage.PYTHON`.** There is no IEC 61131-3 grammar and there does not need to
  be — the DSL is a Python subset, so Python highlighting is the correct rendering.
- **Turn on the gutter explicitly** — `GutterStyle(show_line_numbers=True, show_errors=True)`.
- **Wire frontend diagnostics through `Issue` / `IssueType`.** This is the package's best fit with
  this project: `E-SYN`/`E-TYP`/`E-CAP` map onto `ERROR`, and `W-SYN` onto `WARNING`. Remember
  `Issue.line` is **0-indexed** while the gutter numbers from 1 (verified above).
- **Feed `autocomplete_words`** with the DSL's builtins (`plc_program`, `routine`, `INPUT`, `OUTPUT`,
  `INTERNAL`, `RETAIN`, `TON`, `CTU`, `R_TRIG`, …) — the API takes a plain `list[str]`.
- **Use `read_only=True`** if a preview pane is ever wanted; it is the same widget, so it keeps the
  gutter and the highlighting.
- **Mind these three API traps**, all hit above: `capture(pixel_ratio=…)` needs a float;
  `ft.Screenshot` needs bounded size and has no `height`/`width`, only `expand`; `page.window.destroy()`
  must be awaited and raises a benign `RuntimeError: Session closed`.
- **Do not plan on a second candidate.** Every other plausible PyPI name is a 404.

**Fallback, if `flet-code-editor` is ever rejected:** multiline `ft.TextField` beside `ft.Markdown`
with a `python` fence, `MarkdownExtensionSet.GITHUB_WEB` and a `MarkdownCodeTheme`. Render-verified,
first-party, dependency-free — but no gutter, and editing and colourisation live in separate panes.
A better fallback is a read-only `CodeEditor` beside an editable one, since the same package then
supplies both; that arm was render-verified too.

**Confidence:** high on the recommendation. The package installs, imports, is first-party, has its
widget precompiled into the shipped client, and was observed rendering the project's own worked
example with Python highlighting, a line-number gutter and gutter-rendered diagnostics. It is lower
confidence on *editorial* grounds — whether editing it *feels* good is precisely what this spike
could not test.

## What remains unverified

Stated plainly, because this spike's job is to avoid overclaiming:

1. **No human ever saw the window, and no keystroke was ever typed.** Rendering was verified by
   capturing PNGs programmatically and examining those files — stronger than assuming, but it is
   not a person using an editor. Nothing here establishes that typing is responsive.
2. **Keystroke latency is entirely unmeasured.** The `value` mutation in Run 5 was a programmatic
   property set, not input. `read_only=True` was set but never exercised against a real edit
   attempt. The "does it respond to keystrokes without lag" question in the brief is **not
   answered**.
3. **Large-file behaviour is characterised only through a proxy.** The `capture_ms` figures measure
   client work pending at capture time, not time-to-first-paint or scroll performance. Only the
   *top* ~27 lines of the 20k-line document were ever rendered into a capture; whether the rest of
   a 20k document scrolls, and at what cost, is unmeasured. **No scrolling or selection performance
   was tested at any size.**
4. **No visual judgement was made about whether it looks right.** Colours, spacing and layout were
   observed to be present and plausible; whether they are *good* for this DSL is a human call.
5. **The `Issue` severity colouring was not distinguishable at capture resolution.** Both the `INFO`
   and `WARNING` markers rendered as badges; whether `IssueType` actually varies the gutter badge
   colour was not resolvable from the images. `E-TYP`-as-`INFO` may render identically to
   `W-SYN`-as-`WARNING` — **unverified**, and worth a look early in cycle 6.
6. **Themes were not compared.** Only `ATOM_ONE_DARK` was rendered. The other 88
   `MarkdownCodeTheme` values are assumed to work, not tested.
7. **Autocomplete was configured but never triggered.** `autocomplete=True` with a word list was
   passed to a control that mounted and rendered; the popup was never exercised.
8. **Third-party Flet extensions were not tested.** The inference that a non-Flet extension would
   need a custom Flutter client build is drawn from the mechanism (the prebuilt client carries the
   *official* extensions), not from an experiment. No such package was installed.
9. **The two-observation `capture_ms` (129 ms, 598 ms) is not a timing characterisation.** No
   timing in this document is a benchmark, and none was run to a repeat count.
10. **The scale figures are single observations except 20,000 lines (n=2).** Machine load, disk and
    first-run client warm-up were not controlled.
11. **Packaging interaction is untested.** The sibling spike's item 7 asked whether a heavier
    control changes the `flet pack` picture. This spike did not re-run packaging with
    `flet-code-editor` present, so whether its extension assets survive PyInstaller bundling is
    **unknown** and should be re-checked in cycle 7.

## Housekeeping

- Throwaway tree `spikes/` deleted after the measurements above (3 probe scripts, 7 PNG capture
  files). `docs/spikes/` is tracked and untouched; `uv.lock` is byte-identical to its committed
  state.
- `uv pip install flet-code-editor` was a deliberate probe of a package **not** in the project's
  dependencies. It was undone with `uv sync --extra gui`. The restore, verbatim:

  ```
  $ uv sync --extra gui
  Resolved 52 packages in 1ms
  Audited 51 packages in 0.35ms
  $ uv run python -c "import flet; print(flet.__version__)"
  1.0.1
  $ uv pip freeze | grep -i flet
  flet==1.0.1
  $ uv run python -c "import flet_code_editor; print('STILL PRESENT')"
  ModuleNotFoundError: No module named 'flet_code_editor'
  $ git diff --quiet uv.lock && echo "uv.lock UNCHANGED (byte-identical)"
  uv.lock UNCHANGED (byte-identical)
  ```

  `flet 1.0.1` is present, the probe package is gone, and `uv.lock` is unchanged by the whole spike —
  which is the check the brief asked for, and it passes.
- Side effect worth recording: that sync also pruned `flet-cli`, `flet-desktop` and
  `flet-platform-assets`, which were present in the venv but are not lock-declared dependencies.
  Flet re-installs `flet-desktop` on demand at first desktop run (the sibling spike observed exactly
  that), so no action is needed — but a future task running a GUI will pay that one-time install.
