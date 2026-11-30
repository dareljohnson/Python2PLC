# The editor GUI

`p2plc gui` opens a desktop window with a program editor, a target selector, a
generated-file preview, and the compiler's diagnostics. It is the first slice of
the Flet sub-project the roadmap lists as cycle 6; the window is deliberately
thin over the pieces that already exist.

## What the first slice does

- **Write or paste** a program in a multiline editor. It opens with the README's
  conveyor program, which exercises `R_TRIG` and `CTU`.
- **Choose a target**: IEC 61131-3 Structured Text, Studio 5000 `.L5X`, or the
  MicroLogix 1100/1400 rung listing for RSLogix Micro.
- **Translate** runs `compile_source`, then `emit_project` for IEC or
  `build_target` for a controller target. The preview shows exactly the bytes a
  save would write.
- **Diagnostics** lists every error and warning from the frontend and the
  target, with the source span and the help line. A refusal is a diagnostic, never
  a traceback.
- **Save** writes the artifact into the directory shown in the window, through
  the same atomic `write_artifact` the command line uses.
- **Controller name** and **processor type** are optional inputs; the processor
  is used only by the L5X target, and leaving it blank omits `ProcessorType`
  rather than inventing hardware.
- **I/O aliases** is the window's `--io-map`: `DI0=Local:1:I.Data.0,
  DO0=Local:1:O.Data.0`. Mapped channels become alias tags and stop warning;
  unmapped ones keep `W-CAP-013`.

The translation logic lives in `src/p2plc/gui/controller.py`, which imports no
GUI toolkit, so it is tested without a window (`tests/gui/test_controller.py`).
`src/p2plc/gui/app.py` is only the Flet control tree.

## Running it

```console
uv sync --extra gui
uv run p2plc gui
```

The `gui` extra is `flet[desktop]`; Flet 1.0 split the desktop client out of the
core package, and without it the window fails to start.

## What is next

Ordered by value, and each is a separate decision rather than a promise:

1. **A real code editor.** The spike (`docs/spikes/2026-09-22-flet-code-editor.md`)
   recommends `flet-code-editor`'s `CodeEditor`, which adds a line-number gutter,
   Python highlighting and an `Issue` model that maps onto this project's
   diagnostic codes. The first slice uses `ft.TextField` so it needs no package
   beyond Flet itself. The editor is a drop-in replacement behind `app.py`.
2. **Click a diagnostic to jump to its line.** The diagnostics already carry
   `SourceSpan` (line and column); this is the interaction the editor's gutter is
   for.
3. **Open and save `.py` programs**, with a recent-files list. The window currently
   takes text, not a path.
4. **The simulator panel.** The same `ScanRuntime` / `TraceRecorder` the `sim`
   command uses can sit beside the editor: drive inputs, step scans, and show the
   tag table or a trace. This is where the GUI becomes more than a compiler front
   end.
5. **The target's capability report in the window.** `p2plc targets` already lists
   what each pack refuses; showing it beside the target selector would explain a
   refusal before the user writes the construct.
6. **Packaging.** The spike (`docs/spikes/2026-09-22-flet-packaging.md`) found
   `flet pack -D` works and starts faster than one-file. Packaging follows the
   GUI being useful from source.

## What it is not

- It does not validate the generated file with Studio 5000 or CCW; no such
  product is installed. The window shows the document the pack produced, not a
  vendor-accepted document.
- It does not run the program live yet. Translation and simulation share a
  compiler, but the first slice stops at translation.
