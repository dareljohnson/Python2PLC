# The editor GUI

`p2plc gui` opens a desktop window with a program editor, a target selector, a
generated-file preview, the compiler's diagnostics, and the soft PLC from
`p2plc sim`. It is the first slice of the Flet sub-project the roadmap lists as
cycle 6; the window is deliberately thin over the pieces that already exist.

## The Translate tab

- **Write or paste** a program in Flet's `CodeEditor` (`flet-code-editor`):
  line-number gutter, Python syntax highlighting, folding, and completion for
  the DSL vocabulary (`plc_program`, `routine`, `TON`, `CTU`, the types and the
  rest). It opens with the README's conveyor program, which exercises `R_TRIG`
  and `CTU`.
- **Open…**, **Save program** and **Save as…** use the native file dialog with a
  `.py` filter. A program is read as UTF-8 and written atomically with LF line
  endings; a name without `.py` gets the suffix. The title bar shows the file
  name and a `*` while the editor differs from what was last saved. Opening a
  file over unsaved changes asks first.
- **Recent programs** is the last five opened or saved paths; the list survives
  a restart in Flet's shared preferences. Choosing one opens it.
- **Choose a target**: IEC 61131-3 Structured Text, Studio 5000 `.L5X`, or the
  MicroLogix 1100/1400 rung listing for RSLogix Micro. A program with
  subroutine files lists its LAD 3+ files in the artifact; the Starter Lite
  export creates those program files in the project and enters their rungs
  after LAD 2.
- **Capabilities** beside the selector shows what the current target can write:
  its languages, blocks, functions and file instructions, plus every construct
  it refuses and the reason. The one-line hint above the button gives the counts and the first few
  refusal names; the dialog shortens the registry's manual evidence to the first
  sentence. IEC is a generator rather than a controller pack, and the report
  says so instead of inventing a refusal table.
- **Translate** runs `compile_source`, then `emit_project` for IEC or
  `build_target` for a controller target. The preview shows exactly the bytes a
  save would write.
- **Diagnostics** lists every error and warning from the frontend and the
  target, with the source span and the help line. A refusal is a diagnostic, never
  a traceback. Clicking a diagnostic selects its span in the editor and focuses
  it; the span positions are converted to the UTF-16 offsets Flet's
  `TextSelection` counts. The same diagnostics also appear as error and warning
  markers in the gutter, with the help line attached as the issue suggestion.
  The package's `Issue` model is line-granular, so a mid-line span marks its
  line.
- **Write files** writes the artifact into the directory shown in the window,
  through the same atomic `write_artifact` the command line uses.
- **Controller name** and **processor type** are optional inputs; the processor
  is used only by the L5X target, and leaving it blank omits `ProcessorType`
  rather than inventing hardware.
- **I/O aliases** is the window's `--io-map`: `DI0=Local:1:I.Data.0,
  DO0=Local:1:O.Data.0`. Mapped channels become alias tags and stop warning;
  unmapped ones keep `W-CAP-013`.

## The Simulate tab

**Simulate** compiles the Program source shown in the Translate tab into the same
`ScanRuntime` the `p2plc sim` command runs (`gui/simulator.py`, tested without a
window). It is a soft PLC in the window, not a connection to RSLogix Emulate.

- **Scan time** is milliseconds per scan. **Start simulation** compiles the
  source and builds the runtime; a refused program shows its diagnostics and
  leaves the controls disabled.
- **Inputs** lists every `INPUT` tag: a checkbox for a `BOOL` (DI), a text field
  for a numeric type (AI). A driven value is the outside world's value; the
  runtime latches it at the top of the next scan, exactly as the scan model does
  on a controller. These are the only tags the panel writes.
- **Outputs** lists every `OUTPUT` tag read-only: a BOOL turns green when true,
  a numeric output shows its value. The program is the only writer, so these
  have no controls; they are a machine-interface view of the same values in the
  Tags table.
- **Trace** records the machine interface once per scan — every `INPUT` and
  `OUTPUT`. It is on by default. **Record trace** stops or resumes recording
  without discarding frames, and **Clear trace** drops them. A run keeps at
  most 1000 frames while the panel shows the last 100; a program with no I/O
  falls back to every watchable tag.
- The trace has two views. **Table** is an aligned text table with the newest
  scan first. **Waveform** draws one lane per traced tag, inputs in blue,
  outputs in green and other tags in amber; BOOL lanes step at their
  transitions and numeric lanes are scaled to their own min..max, so mixed
  units stay readable. The waveform runs oldest on the left to newest on the
  right. Every traced tag gets a lane: there is no ten-lane cap, and when the
  lanes do not fit the waveform pane scrolls vertically at a minimum lane
  height instead of squeezing the labels together.
- **Playback** replays the recorded window without touching the controller:
  **Play**/**Pause**, a speed from 0.25x to 4x, and **Live** to return to the
  newest scan. A playhead marks the current frame and each lane's label shows
  its value at that frame. Playback is available once the simulation is paused
  and the waveform is selected; stepping, running or resetting returns to live.
- **Detach** opens the waveform in a separate OS window that can be moved
  anywhere on the desktop, resized, and played back independently. Flet 1.0
  supports one window per process, so the window is a second process showing a
  snapshot of the last 100 frames; its **Snap back** button (or the window's
  close button) returns to the embedded waveform, whose state is unchanged.
- **Save trace…** writes the whole recording — every frame kept, not just the
  100 on screen — as CSV through the native file dialog. The header uses
  qualified tag paths (`Conveyor.start_btn`) so two POUs with the same tag name
  stay distinct, and the file is written atomically with LF line endings.
- **Step** runs one scan. **Run** scans continuously on the page's event loop
  and shows the scan count; **Pause** stops after the current scan. **Reset**
  power-cycles the program but keeps the inputs an operator is holding, which is
  `TagStore.reset`'s rule.
- **Tags** is the watch table: every scalar in declaration order, including
  function-block members such as `parts.CV`, `parts.Q` and `edge.Q`. Values are
  the latched image, so an input the operator just changed appears on the table
  after the next scan.
- A runtime fault (division by zero is `E-RUN-001`, a math domain error is
  `E-RUN-002`) stops the scan, shows the code and source span, and holds the
  outputs at their last values. Reset clears it.

## The Chassis tab

The third tab has a quick isometric view of the simulated I/O and an **Open 3D
window** button for the full interactive view.

- The tab itself draws the same I/O as an isometric quick view: a clicked BOOL
  input pad drives the input image and updates the Simulate tab's checkbox;
  Step or Run makes the program see it; output pads light from the scanned
  image.
- **Open 3D window** starts a separate native Tk process
  (`gui/chassis_window.py`) with its own movable, resizable OS window. The
  chassis is a real perspective scene: drag to orbit, wheel to zoom, click an
  input pad to drive it, and use the window's Start, Step, Run/Pause and Reset
  buttons. Its status line shows the same scan/fault status as the main window.
- The two processes share a temporary directory: the Flet app atomically writes
  `state.json` after every refresh, and the 3D window writes one JSON file per
  command. There is no socket, no HTTP server and no external network exposure.
- The 3D window is software-rendered with Tk's canvas (flat-shaded faces and a
  painter's-algorithm camera), not a game engine. It is the same simulation as
  the main window, with an independent camera; closing it leaves the simulation
  and the quick view untouched.
- The in-window quick view scales its canvas by
  `page.media.device_pixel_ratio` so the isometric drawing lines up on high-DPI
  displays. The native 3D window marks its process DPI-aware before creating Tk.

## The Ladder tab

The fourth tab is an editable view of the MicroLogix 1100 ladder the translate
step generated. It reads the main-file and subroutine `SOR … EOR` rungs from
the translation artifact. It is not a second source of truth: edits here change
what **Send to Starter Lite** enters, not the Python program.

- **Reload from translation** re-reads the current ML1100 artifact's rungs. The
  tab loads automatically after a successful translate. If the ladder has local
  edits, reload asks before discarding them.
- **Program file** lists `LAD 2 (main)` and every subroutine file in the
  artifact (`LAD 3 (INC)`, …). Selecting one switches the rung list, canvas and
  instruction editor to that file; each file keeps its own edits. A subroutine
  keeps its generated `SBR`/body/`RET` rungs, and the palette includes `SBR` and
  `RET` for building one by hand. Selecting a `JSR` names the program file its
  operand addresses, and **Go to subroutine** switches to that file.
- LAD 2 ends with the fixed `END` rung the controller supplies. It appears in
  the rung list and the full ladder window but is not editable, saved or sent.
- The rung list on the left selects a rung; the canvas preview and instruction
  editor follow it. **Add rung** appends a starter rung; **Delete rung** removes
  the selected one.
- The preview draws RSLogix-style ladder symbols on a light canvas: both power
  rails, `XIC`/`XIO` contacts, `OTE`/`OTL`/`OTU` coils (`L`/`U` inside the
  coil), white instruction boxes with the mnemonic and operands, and real
  `BST`/`NXB`/`BND` branch rails. The selected instruction gets a blue outline;
  clicking an element selects it.
- The instruction editor shows the mnemonic and space-separated operands, with
  **Apply**, **Delete instruction**, and the arrow buttons to move the
  instruction within the rung. The palette groups contacts, coils, compare,
  timers/counters, math/move and program-control templates; clicking one appends
  it to the selected rung.
- **Save ladder…** writes the header and every edited file to a `.LAD.txt` file
  through the native file dialog: the main rungs first, then a `Subroutine
  program files` section with one `LAD n (NAME):` heading per subroutine.
  **Send to Starter Lite** creates each subroutine program file, enters its
  edited rungs, then enters the main file, with the artifact's data-file plan
  and address/symbol CSV. A rung edit does not drop the files the translation
  planned.
- **Open ladder window** starts a separate native Tk process
  (`gui/ladder_window.py`) showing the selected program file in a movable,
  resizable OS window that opens at 88% of the screen; its status line names
  that file. The main window atomically rewrites a JSON snapshot after every
  edit (`ladder.json` in the same temporary directory as the chassis state);
  the window polls that file every 120 ms and redraws. It is view-only, with
  wheel/scrollbar navigation and a 55–180% zoom. There is no socket or HTTP
  server.
- The preview is drawn in logical pixels, so it matches the rest of the Flet
  window at every display scale. Its width follows the page's resize event
  rather than a startup `page.width`, which can be stale before the client has
  mapped the window.

## Starter Lite and Emulate 500 (Windows, optional)

With the `rockwell` extra installed, and `p2plc gui` started from an **elevated**
terminal, two buttons close the loop for the MicroLogix 1100 target:

- **Send to Starter Lite** takes the edited main rungs and each edited
  subroutine file, creates the project, creates or grows the data files the
  rungs need, imports the address/symbol CSV, enters each subroutine and then
  the main rungs, runs **Edit → Verify Project**, and saves the `.RSS` with
  **Save As**. The save must follow verification:
  Emulate 500 rejects a project without a compiled image. The step refuses to
  start if Starter Lite already has a project open (the new project would discard
  it) and will not overwrite an existing `.RSS`.
- **Run in Emulate 500** starts RSLinx first when needed, halts and closes the
  file Emulate already has open (its station would collide with the new one),
  opens the compiled `.RSS` with Main File #2 and the station from the window,
  and presses Run. RSLinx must start before Emulate; when the order was wrong,
  the status bar reports the driver's `EMU500X.DLL` failure and the recovery
  step.

The two steps are the workflow `docs/micrologix.md` records. They do not
simulate I/O or read tags: RSLinx Classic Lite has no DDE/OPC, so a run is
"loads and scans", not "inputs exercised". The MicroLogix 1400 needs the full
RSLogix Micro, so the export button refuses that target.

The automation lives in `src/p2plc/rockwell/`, imports pywinauto only when a
button is pressed, and raises `RockwellError` with the message the status bar
shows. It is deliberately outside the translation pipeline: the compiler and
targets stay platform independent.

The translation logic lives in `src/p2plc/gui/controller.py`, which imports no
GUI toolkit, so it is tested without a window (`tests/gui/test_controller.py`).
`src/p2plc/gui/app.py` is only the Flet control tree.

## Running it

```console
uv sync --extra gui --extra rockwell
uv run p2plc gui
```

The `gui` extra is `flet[desktop]` plus Flet's `flet-code-editor`; Flet 1.0 split
the desktop client out of the core package, and without it the window fails to
start. The window opens maximized so the full tab layout fits the display; its
minimum is 1120×700 logical pixels. `flet-code-editor` pins `flet==1.0.1`
exactly, and its Flutter widget is
compiled into that version's full desktop client, so no Flutter build is needed.
The `rockwell` extra is `pywinauto`; it is only needed for the two MicroLogix
buttons, and those buttons need the window to be started from an elevated
terminal because both Rockwell applications run elevated. Translation and
simulation work without either extra.

## What is next

Ordered by value, and each is a separate decision rather than a promise:

1. **Packaging.** The spike (`docs/spikes/2026-09-22-flet-packaging.md`) found
   `flet pack -D` works and starts faster than one-file. Packaging follows the
   GUI being useful from source.

## What it is not

- It does not validate the generated file with Studio 5000 or CCW; no such
  product is installed. The window shows the document the pack produced, not a
  vendor-accepted document.
- It does not read or write tags in RSLogix Emulate. The Simulate tab runs
  Python2PLC's own `ScanRuntime`; the optional Windows buttons only load and run
  the generated `.RSS`. RSLinx Classic Lite has no DDE/OPC, so there is no data
  path between the window and Emulate 500.
- It does not replace RSLogix Micro or RSLogix Emulate: the buttons drive the
  installed programs' own windows, and those programs must already be installed.
- It is not an IEC-aware IDE. The editor highlights the DSL as Python because
  `flet-code-editor` has no IEC 61131-3 grammar; its issues are line-granular;
  and one program is open at a time, without find/replace.
- Ladder edits do not round-trip into Python. The Ladder tab edits the generated
  MicroLogix listing for sending; the `.py` program remains the source of truth,
  and a later Translate regenerates the rungs from it.
