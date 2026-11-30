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

**Stronger than the sibling spike: rendering was verified from a capture, not assumed.**
`ft.Screenshot` captured the running editor to PNG, and those PNGs were opened and examined. That
converts "does it highlight Python?" and "is there a gutter?" from impressions into observations of a
file. **The images were not kept** (this commit carries exactly one file), so a reader cannot inspect
them — the basis is stated at each rendering claim below and in "What remains unverified". It is
still **not** a human looking at a live window, and nothing here establishes *interactivity* — no
keystroke was ever typed (see "What remains unverified", items 1 and 2).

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

That is a name check, so the whole shipped control inventory was counted as well — every module
under `flet/controls/`:

```
$ uv run python -c "
import flet, os
p = os.path.join(os.path.dirname(flet.__file__), 'controls')
for sub in ('material', 'cupertino', 'core'):
    d = os.path.join(p, sub)
    n = [f for f in os.listdir(d) if f.endswith('.py') and f != '__init__.py']
    print(sub, len(n))
"
material 55
cupertino 26
core 37
```

**118 control modules** in total. There is no `Code`, `CodeEditor`, `SyntaxHighlighter` or
equivalent anywhere in it.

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

Its public surface (read from the installed `flet_code_editor/__init__.py` at the path printed
above, during this spike — the wheel itself is public, so the source is re-checkable even though the
package is no longer in this venv):

```
package attrs: ['CodeEditor', 'CodeLanguage', 'CodeTheme', 'CustomCodeTheme', 'GutterStyle', 'Issue', 'IssueType', 'code_editor', 'types']
```

### It is first-party, not community — a correction to the brief's framing

PyPI metadata for the package:

```
$ curl -s https://pypi.org/pypi/flet-code-editor/json | python -c "
import sys, json
i = json.load(sys.stdin)['info']
print('name:', i['name'])
print('version:', i['version'])
print('author_email:', i['author_email'])
print('project_urls:', i['project_urls'])
print('requires_dist:', i['requires_dist'])
"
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

### No other candidate was found — backed by a search, not a guess list

A first pass guessed at 18 plausible names and queried the PyPI JSON API directly for each:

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

Absence of 18 *guessed* names is not absence of alternatives — a differently-named package would not
appear in that list. So the search the brief actually asked for was then run against PyPI's
canonical full name index, which lists every package name on PyPI:

```
$ curl -sI https://pypi.org/simple/ | grep -iE 'content-length|x-pypi-last-serial'
Content-Length: 46335599
x-pypi-last-serial: 41343992

$ curl -s https://pypi.org/simple/ | grep -oE '>[^<>]*flet[^<>]*<' | tr -d '<>' | sort -u > /tmp/flet_names.txt
$ wc -l < /tmp/flet_names.txt
276
$ grep -c '^flet-' /tmp/flet_names.txt
131
$ grep -E 'edit|code|monaco|codemirror|ace|syntax|highlight|text|src|source|prism|cm' /tmp/flet_names.txt
djangocms-leaflet
flet-code-editor
flet-gradient-text
flet-textfield-extras
fletext
tartiflette-request-context-hooks
$ grep -E 'editor' /tmp/flet_names.txt
flet-code-editor
```

**276 packages on PyPI have a name containing `flet`; 131 are in the `flet-*` extension namespace.
Exactly one of them is a code editor.**

The other matches are false positives or unrelated: `djangocms-leaflet` and
`tartiflette-request-context-hooks` merely contain the substring `flet`; `flet-gradient-text` is a
gradient-text decoration; `fletext` is a layout utility. Metadata for the latter, fetched directly:

```
$ curl -s https://pypi.org/pypi/fletext/json | python -c "import sys,json; d=json.load(sys.stdin)['info']; print(d['name'], d['version']); print(d['requires_dist'])"
fletext 0.1.6
['flet>=0.83']
```

so it is a pre-1.0-era layout helper, not an editor.

One adjacent name did warrant evaluation. `flet-textfield-extras` (0.1.2) is the only text-input
package in the namespace, so it was taken to install/import depth as the brief's Step 2 prescribes:

```
$ uv pip install flet-textfield-extras
Resolved 13 packages in 175ms
Prepared 1 package in 264ms
Installed 1 package in 12ms
 + flet-textfield-extras==0.1.2
$ uv run python -c "import flet_textfield_extras"
Traceback (most recent call last):
  File "...\site-packages\flet_textfield_extras\flet_textfield_extras.py", line 4, in <module>
    from flet.core.constrained_control import ConstrainedControl
ModuleNotFoundError: No module named 'flet.core'
```

**It does not import against Flet 1.x** — it targets the pre-1.0 `flet.core` module layout. Its
metadata is also a template artefact, which the registry confirms:

```
$ curl -s https://pypi.org/pypi/flet-textfield-extras/json | python -c "import sys,json; d=json.load(sys.stdin)['info']; print('author_email:', d['author_email']); print('project_urls:', d.get('project_urls'))"
author_email: Flet contributors <you@example.com>
project_urls: {'Documentation': 'https://github.com/MyGithubAccount/flet-textfield-extras', 'Homepage': 'https://mydomain.dev', 'Issues': 'https://github.com/MyGithubAccount/flet-textfield-extras/issues', 'Repository': 'https://github.com/MyGithubAccount/flet-textfield-extras'}
```

so it is not a maintained Flet package.

**Scoped conclusion.** No alternative code-editor component was found by (a) the 18-name guess
list, (b) an exhaustive scan of all 276 `flet`-containing names on PyPI, or (c) taking the one
adjacent text-input package to install/import depth. This is **not** proof that no alternative
exists anywhere: PyPI's own search endpoint is a JS shell that returned no parseable results, so the
scan above is **name-based**, and a package whose name does not contain `flet` would not be found by
it:

```
$ curl -s "https://pypi.org/search/?q=flet+editor" -o /tmp/pypi_search.html -w "http_code=%{http_code} size=%{size_download}\n"
http_code=200 size=3038
$ grep -c '/project/' /tmp/pypi_search.html || echo "0 /project/ links"
0
0 /project/ links
```

A 200 response with 3,038 bytes and **zero** `/project/` links is the search shell rendering
nothing server-side; there was no result list to parse, which is why the name index was used instead.
What cycle 6 can rely on is narrower and still useful:
**nothing is discoverable under a flet-like name, so plan for the fallback to be first-party
controls rather than a package swap.**

### The decisive check: does the Flutter side exist without a Flutter toolchain?

The Python wheel ships **Dart source, not a compiled widget** — verified by listing the published
wheel, which needs no install and can be re-run against the same artifact:

```
$ curl -sL -o fce.whl "$(curl -s https://pypi.org/pypi/flet-code-editor/json | python -c "import sys,json;d=json.load(sys.stdin);print([u['url'] for u in d['urls'] if u['packagetype']=='bdist_wheel'][0])")"
$ python -c "
import zipfile
z = zipfile.ZipFile('fce.whl')
for i in sorted(z.infolist(), key=lambda x: -x.file_size)[:12]:
    print(f'{i.file_size:>9}  {i.filename}')
print('...')
print('total entries:', len(z.infolist()))
print('any .so/.dll in wheel:', [i.filename for i in z.infolist() if i.filename.endswith(('.so','.dll','.dylib'))])
"
    11357  flet_code_editor-1.0.1.dist-info/licenses/LICENSE
    11220  flet_code_editor/types.py
     7932  flutter/flet_code_editor/lib/src/code_editor.dart
     2801  flet_code_editor/code_editor.py
     2677  flutter/flet_code_editor/lib/src/utils/code_editor.dart
     2097  flet_code_editor-1.0.1.dist-info/METADATA
     1572  flutter/flet_code_editor/lib/src/utils/flet_code_controller.dart
     1336  flet_code_editor-1.0.1.dist-info/RECORD
      488  flutter/flet_code_editor/pubspec.yaml
      358  flutter/flet_code_editor/lib/src/extension.dart
      330  flet_code_editor/__init__.py
       91  flet_code_editor-1.0.1.dist-info/WHEEL
...
total entries: 14
any .so/.dll in wheel: []
```

There is no compiled artifact of any kind in the wheel — no `.so`, `.dll` or `.dylib` — so the
Flutter widget it declares **cannot** be coming from the Python side.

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
$ uv run python -c "
import os, re
p = os.path.expanduser('~/.flet/client/flet-desktop-full-1.0.1/flet/data/app.so')
d = open(p, 'rb').read()
print('app.so size:', len(d))
for m in re.finditer(rb'CodeEditor', d):
    s = max(0, m.start() - 80); e = min(len(d), m.end() + 80)
    txt = ''.join(chr(c) if 32 <= c < 127 else '.' for c in d[s:e])
    print('---', m.start(), '---')
    print(txt)
"
app.so size: 20267920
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
string and its `"Unknown CodeEditor method: "` dispatch error are all present. So are the
`flutter_code_editor` sources (`code_field`, `gutter`, `search`) and the highlighting engine — the
Dart `highlight` package, a highlight.js port, compiled in with its per-language files:

```
$ uv run python -c "
import os, re
d = open(os.path.expanduser('~/.flet/client/flet-desktop-full-1.0.1/flet/data/app.so'), 'rb').read()
for pat in ('CodeEditor', 'flutter_code_editor', 'package:highlight/languages/'):
    print(pat, len(re.findall(re.escape(pat).encode(), d)))
"
CodeEditor 6
flutter_code_editor 102
package:highlight/languages/ 190
```

and the languages themselves, extracted by name:

```
$ uv run python -c "
import os, re
d = open(os.path.expanduser('~/.flet/client/flet-desktop-full-1.0.1/flet/data/app.so'), 'rb').read()
langs = sorted(set(m.group(1).decode() for m in re.finditer(rb'package:highlight/languages/([a-z0-9_\-]+)\.dart', d)))
print('bundled highlight languages count:', len(langs))
print(langs)
print('python present:', 'python' in langs)
"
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

Read from the wheel's `flet_code_editor/code_editor.py` and `types.py` (both shipped as plain source
files — see the wheel listing above — so every field below is re-checkable from the published
artifact):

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
$ uv run python -c "
import sys
sys.path.insert(0, r'<dir with the extracted wheel>')
from flet_code_editor.types import CodeLanguage
vals = [m.value for m in CodeLanguage]
print('CodeLanguage member count:', len(vals))
print('PYTHON value:', CodeLanguage.PYTHON.value)
for name in ('iec','iecst','st','structured-text','plc','ladder','ld','fbd','sfc','il'):
    print(f'  {name!r} present={name in vals}')
"
CodeLanguage member count: 189
PYTHON value: python
  'iec' present=False
  'iecst' present=False
  'st' present=False
  'structured-text' present=False
  'plc' present=False
  'ladder' present=False
  'ld' present=False
  'fbd' present=False
  'sfc' present=False
  'il' present=False
```

(Run against the extracted wheel rather than the installed package, so it reproduces without adding
anything to the venv.)

### What it does not provide (the consolidated gaps)

The brief's Step 5 asks for what the editor *lacks*, not only what it offers. Collected in one place
so cycle 6 can plan against it rather than rediscovering it:

| Gap | Basis |
|---|---|
| **No IEC 61131-3 grammar.** No `iec`, `iecst`, `st`, `structured-text`, `plc`, `ladder`, `ld`, `fbd`, `sfc` or `il` member exists among the 189 `CodeLanguage` values, so PLC keywords in the DSL are highlighted as ordinary Python identifiers, not as keywords. | `types.py`, counted above |
| **No diagnostics engine.** `issues: list[Issue]` is a *display* list — the package renders what you hand it and computes nothing. Cycle 6 must produce the `Issue` objects from this project's own analysis. | `code_editor.py` field docstring |
| **No completion engine.** `autocomplete` is a bool over a static `autocomplete_words: list[str]`. There is no context-aware suggestion, so DSL-aware completion is out of scope for this package. | `code_editor.py` |
| **Folding is one-way and narrow.** `fold_imports()`, `fold_comment_at_line_zero()` and `fold_at(line_number)` exist; no unfold counterpart and no fold-all was found in the inspected surface. | `code_editor.py` |
| **Issues are line-granular only.** `Issue.line: int` — there is no column or range, so a diagnostic that points mid-line degrades to its line. | `types.py` |
| **Hard coupling to one Flet version.** The package pins `flet==1.0.1` exactly, so it cannot be upgraded independently of Flet, and a Flet bump is blocked until the editor follows. | package metadata |
| **Typing was never exercised.** No keystroke was sent in any probe; typing latency, undo/redo, selection handling and autocomplete-popup behaviour are all unmeasured. | probe design (see items 1–2) |
| **Large-document cost is real.** 20,000 lines cost ~29.2 s of client render work before a frame was available; the visible-viewport captures say nothing about scrolling behaviour deep into such a document. | Run A/B table |

Two further gaps are *absences in the surface inspected* rather than proven omissions, and are
recorded as such: no find/replace API and no export/print API were found in `code_editor.py` or
`types.py`. Absence of evidence in the surface this spike read is not proof the package lacks them —
the Flutter widget behind it may expose more than the Flet wrapper forwards.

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

**Basis of every claim in this section, stated plainly.** Each observation below was made by the
implementer examining the PNG that the probe wrote during Run 5, on the machine that ran it. Those
images were **not retained**: this commit carries exactly one file, so no image is in the repository
and none exists elsewhere for a reader to consult. These rendering claims therefore rest on the
implementer's observation of the images and **not on an artifact a reader can re-examine** — they
cannot be independently checked from this document, and should be weighted accordingly. What *is*
reproducible is the probe source and the API facts; the pixels are not. (Also listed under "What
remains unverified".)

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
  **This is consistent with the documented 0-indexed semantics of `Issue.line`** — a
  one-off-by-one that would otherwise be discovered the hard way when cycle 6 wires `E-SYN` codes
  to line numbers. It is one observation from one image that has since been deleted, not a
  controlled test; a second image would have made it stronger.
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

**Run A** — three sizes, the probe's full output:

```
=== lines=500 ===
PROBE_RESULT lines_requested=500
PROBE_RESULT doc_lines=500
PROBE_RESULT doc_chars=20670
PROBE_RESULT mount_ms=1017
PROBE_RESULT construct_ms=0
PROBE_RESULT page_add_ms=6
PROBE_RESULT capture_ms=50
PROBE_RESULT png_bytes=69966
PROBE_RESULT total_to_capture_ms=5076
PROBE_RESULT alive_at_end=True
exit=0 wall_ms=5893

=== lines=5000 ===
PROBE_RESULT lines_requested=5000
PROBE_RESULT doc_lines=5000
PROBE_RESULT doc_chars=210420
PROBE_RESULT mount_ms=820
PROBE_RESULT construct_ms=0
PROBE_RESULT page_add_ms=7
PROBE_RESULT capture_ms=50
PROBE_RESULT png_bytes=69966
PROBE_RESULT total_to_capture_ms=4880
PROBE_RESULT alive_at_end=True
exit=0 wall_ms=5535

=== lines=20000 ===
PROBE_RESULT lines_requested=20000
PROBE_RESULT doc_lines=20000
PROBE_RESULT doc_chars=851670
PROBE_RESULT mount_ms=517
PROBE_RESULT construct_ms=0
PROBE_RESULT page_add_ms=8
PROBE_RESULT capture_ms=28950
PROBE_RESULT png_bytes=69966
PROBE_RESULT total_to_capture_ms=33480
PROBE_RESULT alive_at_end=True
exit=0 wall_ms=34267
```

**Run B** — 10,000 lines and two further 20,000-line runs. These were piped through a filter that
selected only the fields shown, so `construct_ms`, `page_add_ms`, `mount_ms` and `png_bytes` are
**not recorded** for these three runs (which is why every `construct_ms`/`page_add_ms` figure quoted
in this document comes from Run A):

```
=== lines=10000 ===
PROBE_RESULT doc_lines=10000
PROBE_RESULT capture_ms=2116
PROBE_RESULT total_to_capture_ms=7558
PROBE_RESULT alive_at_end=True

=== lines=20000 ===
PROBE_RESULT doc_lines=20000
PROBE_RESULT capture_ms=30230
PROBE_RESULT total_to_capture_ms=34997
PROBE_RESULT alive_at_end=True

=== lines=20000 ===
PROBE_RESULT doc_lines=20000
PROBE_RESULT capture_ms=28373
PROBE_RESULT total_to_capture_ms=32899
PROBE_RESULT alive_at_end=True
```

| Doc lines | Doc chars | `capture_ms` | Approx. time from mount to a rendered frame |
|---|---|---|---|
| 500 | 20,670 | 50 | ~4.05 s |
| 5,000 | 210,420 | 50 | ~4.05 s |
| 10,000 | not recorded | 2,116 | ~6.12 s |
| 20,000 | 851,670 | 28,950 / 30,230 / 28,373 (n=3) | ~32.95 / ~34.23 / ~32.37 s |
| fallback probe (short doc) | not recorded | 46 | ~4.05 s |

All derived figures use the same rounding (2 dp).

How to read this, precisely:

- **The second column is derived, and it is approximate.** Because the probe sleeps a fixed 4 s
  before capturing, `capture_ms` is (roughly) the time the client still needed *beyond* those 4 s.
  Adding 4 s back gives the figure in the last column. It is an approximation, not a stopwatch on
  first paint, and the 4 s sleep start is not exactly the mount instant.
- **500 and 5,000 lines were ready before the capture was even attempted.** The identical
  `capture_ms=50` at both sizes means the measurement is saturated at the sleep, not that the two
  sizes cost the same.
- **There is a real, reproducible cliff between 10k and 20k lines.** 20,000 lines cost ~29.2 s of
  client work on average (n=3: 28,950 / 30,230 / 28,373 ms, a spread of 1.86 s), reproducible across
  runs.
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

**Calibration — an expectation, not a measurement.** A PLC routine in this DSL is expected to run to
tens of lines rather than thousands, and the spec defines no target program size. That expectation is
**the implementer's, unsupported by any measurement or by a figure in the spec**, and it is recorded
here only to say that the 10k/20k numbers were chosen as stress points well beyond the expected case,
not as the expected case. If cycle 6 discovers generated programs that large, this section's
conclusion does not cover them.

## The fallback (the brief's Step 3 alternative), render-verified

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

`fallback.png` was examined — same basis as the Step 4 captures: the image was observed by the
implementer and then deleted with the rest of `spikes/`, so these are observations of a file a
reader cannot reopen, not a re-checkable artifact:

- **The `ft.Markdown` preview arm does highlight Python correctly** — keywords, string literals,
  numeric literals and decorators all colourised on a dark code-block background. The fallback is
  genuinely viable and needs no extra dependency.
- **The `ft.TextField` editor arm has no syntax highlighting and no line-number gutter**, as
  expected. The user types into an undifferentiated pane and reads colour in a separate pane.
- The fallback's preview has **no gutter**, which the `CodeEditor` gives for free.

## Recommendation for cycle 6

**Adopt `flet-code-editor`'s `CodeEditor` as the DSL editor.** Add it to the `gui` extra, **pinned to
the same version as Flet** — its own metadata pins `flet==1.0.1` exactly, so the two must move
together and a loose range on either side invites a resolver fight. The dependency change for
cycle 6:

```toml
[project.optional-dependencies]
gui = ["flet==1.0.1", "flet-code-editor==1.0.1"]
```

Note this tightens the existing `flet>=1.0`. That is deliberate: the editor's exact pin means the
resolver will hold `flet` at 1.0.1 anyway, so stating it in `pyproject.toml` documents the coupling
rather than leaving it implicit in a lock file.

Concrete guidance carried out of this spike:

- **No Flutter toolchain or build step is needed.** The widget is already in the shipped
  `flet-desktop-full` client. A plain `ft.run(main)` is enough.
- **Use `language=CodeLanguage.PYTHON`.** There is no IEC 61131-3 grammar and there does not need to
  be — the DSL is a Python subset, so Python highlighting is the correct rendering.
- **Turn on the gutter explicitly** — `GutterStyle(show_line_numbers=True, show_errors=True)`.
- **Wire frontend diagnostics through `Issue` / `IssueType`.** This is the package's best fit with
  this project: `E-SYN`/`E-TYP`/`E-CAP` map onto `ERROR`, and `W-SYN` onto `WARNING`. Remember
  `Issue.line` is **0-indexed** while the gutter numbers from 1 (the gutter observation in Step 4 is
  consistent with this, but was a single deleted capture — treat the index base as a thing to
  re-check on the first wiring, not as settled).
- **Feed `autocomplete_words`** with the DSL's builtins (`plc_program`, `routine`, `INPUT`, `OUTPUT`,
  `INTERNAL`, `RETAIN`, `TON`, `CTU`, `R_TRIG`, …) — the API takes a plain `list[str]`.
- **Use `read_only=True` if a preview pane is ever wanted.** This is the preferred second-arm
  option, and it is part of *this* recommendation rather than a fallback: the same package supplies
  both panes, so a preview keeps the gutter and the highlighting. That arm was render-verified in
  the same probe (see Step 4 — the right-hand pane).
- **Mind these three API traps**, all hit above: `capture(pixel_ratio=…)` needs a float;
  `ft.Screenshot` needs bounded size and has no `height`/`width`, only `expand`; `page.window.destroy()`
  must be awaited and raises a benign `RuntimeError: Session closed`.
- **Do not plan on a second candidate.** No alternative was found by an 18-name query plus an
  exhaustive name-based scan of all 276 `flet`-containing PyPI packages (see Step 2).

**Fallback, if `flet-code-editor` is ever rejected outright** (i.e. the package cannot be used at
all, so a read-only `CodeEditor` is not available either): multiline `ft.TextField` beside
`ft.Markdown` with a `python` fence, `MarkdownExtensionSet.GITHUB_WEB` and a `MarkdownCodeTheme`.
Render-verified, first-party, dependency-free — but no gutter, and editing and colourisation live in
separate panes. This is the only fallback that survives the package being unavailable, which is why
it is the one recorded here.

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
10. **The scale figures are single observations except 20,000 lines (n=3).** Machine load, disk and
    first-run client warm-up were not controlled.
11. **The rendering observations cannot be re-examined.** Every visual claim (highlighting, gutter,
    folding chevrons, theme, `Issue` marker rows, the re-render after `value` changed) was made by
    examining PNGs the probe wrote, and those images were not retained — the commit carries exactly
    one file. The claims rest on the implementer's observation of them, not on an artifact a reader
    can reopen. The probe that produced them is described in this document; the pictures are gone.
12. **Packaging interaction is untested.** The sibling spike's item 7 asked whether a heavier
    control changes the `flet pack` picture. This spike did not re-run packaging with
    `flet-code-editor` present, so whether its extension assets survive PyInstaller bundling is
    **unknown** and should be re-checked in cycle 7.

## Housekeeping

**Section-to-brief mapping, so the numbering is not read as a gap.** The brief's Step 1 → this
document's "Step 1"; Step 2 → "Step 2"; Step 3 → "Step 3" (probe app) and "The fallback" (the
brief's Step-3 alternative, used only if no candidate worked — it did, so the fallback is recorded
as an evidenced option, not as the outcome); Step 4 → "Step 4"; **Step 5 is this document itself**
(the brief's Step 5 asks for the findings write-up); Step 6 is the deletion and commit below.

- Versions in the header, verified by output rather than asserted:

  ```
  $ uv run python -c "import platform, flet; print('python', platform.python_version()); print('flet', flet.__version__); print('os', platform.system(), platform.version())"
  python 3.14.7
  flet 1.0.1
  os Windows 10.0.26200
  $ uv --version
  uv 0.7.19 (38ee6ec80 2025-07-02)
  ```

  (`platform` reports the Windows version string as `10.0.26200`; the OS is Windows 11 Pro, build
  26200 — `platform.release()` returns the `10` that Windows 11 keeps for compatibility.)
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
- The candidate search (Step 2) installed one further package, `flet-textfield-extras==0.1.2`, purely
  to test whether it imported. It was removed the same way, and the final state was re-verified:

  ```
  $ uv pip freeze | grep -i flet
  flet==1.0.1
  $ uv run python -c "import flet_textfield_extras" 2>&1 | tail -1
  ModuleNotFoundError: No module named 'flet_textfield_extras'
  $ uv run python -c "import flet_code_editor" 2>&1 | tail -1
  ModuleNotFoundError: No module named 'flet_code_editor'
  $ git diff --quiet uv.lock && echo "uv.lock UNCHANGED (byte-identical)"
  uv.lock UNCHANGED (byte-identical)
  ```

  So `flet==1.0.1` is the only Flet-related distribution left in the venv, neither probe package
  survives, and the lock file is untouched.
- Side effect worth recording: that sync also pruned `flet-cli`, `flet-desktop` and
  `flet-platform-assets`, which were present in the venv but are not lock-declared dependencies.
  Flet re-installs `flet-desktop` on demand at first desktop run (the sibling spike observed exactly
  that), so no action is needed — but a future task running a GUI will pay that one-time install.
