# MicroLogix 1100/1400 target

The target is **MicroLogix 1100 and 1400**, programmed through RSLogix Micro. The
two processors do not have the same tooling:

- **MicroLogix 1100** is covered by the free **RSLogix Micro Starter Lite**
  (MicroLogix 1000/1100, up to 40 I/O points; no activation required). Starter Lite
  is a separate install from the paid full RSLogix Micro, and the copy-protection
  error belongs to the full product when it is unlicensed, not to Starter Lite.
- **MicroLogix 1400** is **not** supported by Starter Lite. It needs the paid
  RSLogix Micro (FactoryTalk activation) or a licensed machine elsewhere.

This note records the constraint that shapes the work, the routes to a controller
file for each edition, and the order the pieces have to be built in.

## The constraint: MicroLogix is ladder-only

The IR and the existing generators emit Structured Text. The MicroLogix 1100/1400
do not accept ST: the installed RSLogix Micro help has no Structured Text page,
and the design spec's target table says `LD: yes, ST: no`. So a MicroLogix target
cannot be a file writer over the existing ST text. It needs an **LD/net-view
generator**: linearise the IR's expressions into rungs, allocate data-table
addresses, and emit the controller's ladder.

That generator is the roadmap's sub-project 3 (`ir/net.py` plus an LD generator).
The MicroLogix target is sub-project 5 and depends on it. This is the honest
sequence; skipping it would only rename the problem.

## Two routes to a controller project

### Starter Lite route (MicroLogix 1100)

Starter Lite is free and is the only route available for the 1100 on this machine.
It has no supported external automation interface in the free edition, so the
target produces **text a person imports/pastes**:

- a rung-ASCII listing, one rung per line, in the form the ASCII editor accepts
  (`SOR … EOR`; the exact timer/counter forms are taken from Starter Lite's own
  ASCII editor or the installed sample, not guessed);
- an RSLogix 500 address/symbol CSV for the documentation database (13 quoted
  fields per row: address, scope, symbol, five description lines, device code,
  device descriptions, cross-reference flag, symbol group);
- a short import/paste procedure for a new ML1100 project.

That is a real translation, but it is deliberately not a one-click `.RSS`.
Starter Lite has no vendor automation API; the optional GUI buttons
(`docs/gui.md`) drive its own windows instead: enter the rungs, Verify Project,
and Save As a compiled `.RSS`. That is Windows-only UI automation and refuses to
start over an open project or overwrite an existing `.RSS`.

### Full RSLogix Micro route (MicroLogix 1100 and 1400)

The paid full edition exposes RSLogix Micro's COM automation interface; the
*RSLogix Automation Interface Reference Manual* (LOGIX-RM001B-EN-P) documents the
methods. Writing `.RSS` bytes directly is reverse engineering, which the EULA
prohibits and this project does not do; the COM API is the supported route.

```vbscript
Set app = CreateObject("RSLogix500.Application")
Set project = app.FileNew(processorType, True, False)
Set ladder = project.ProgramFiles.Item(1)
ladder.InsertRungAsAscii 1, "SOR XIC B3/0 OTE B3/1 EOR"
project.SaveAs True, True, 0, "C:\path\Program.RSS"
app.Quit
```

- `Application.FileNew(ProcessorType, IgnorePrompts, SaveChanges)`
- `Application.GetProcessorTypes(TypesArray, DescArray)` — the installed version's
  enum, which is newer than the 2002 manual's.
- `LadderFile.InsertRungAsAscii(RungNumber, RungString)` — one or more rungs, each
  wrapped in `SOR` … `EOR`.
- `LogixProject.SaveAs(IgnorePrompts, AcceptDefaultActions, DBAction, PathName)`.

The automation server launches from an elevated process; it does not make an
unlicensed product usable. On this machine the installed **full RSLogix Micro
English 8.30** has no activation (`ProVersion=False`, "copy protection cannot be
found"), so every operation — including `GetProcessorTypes` and `FileOpen` of its
own sample — is refused. That is a licensing fact about the full product, not
about Starter Lite and not about elevation. A licensed full install, or a
licensed machine elsewhere, is required for the `.RSS` route.

### Evidence still needed

- **Starter Lite (1100)**: the ASCII editor's exact timer/counter/branch forms.
  These come from Starter Lite itself: open a new ML1100 project, enter a TON and
  a CTU rung, select the rung, press `Ctrl-A` (or Edit → ASCII Edit Mode), and
  copy the text. That is the syntax the generator must emit; it is not in the
  free help.

  **Captured and verified, 2026-11-29.** Starter Lite's empty-instruction palette
  gave the operand orders

  ```
  TON ? 1.0 0 0        ' timer, time base, preset, accumulated
  CTU ? 0 0            ' counter, preset, accumulated
  ```

  where `?` is the unresolved address. The generated timers listing was then
  pasted into ASCII Edit Mode and **accepted with no rejections**:

  ```
  XIC I:0.0/0 TON T4:0 0.01 3 0
  XIC I:0.0/0 TOF T4:1 0.01 2 0
  XIC T4:0/DN OTE B3:0/0
  XIC T4:1/DN OTE B3:0/1
  ```

  So the manual paste form has no `SOR`/`EOR` wrapper (those belong to the
  automation API), the timer/counter done bit is `/DN`, and the 1100 accepts the
  embedded `I:0.0/n` / `O:0.0/n` addresses. The conveyor's seven rungs were also
  pasted into a new ML1100 project, including `ONS`, `CTU` and
  `MOV C5:0.ACC N7:0`, and Starter Lite's **project verification reports no
  errors**. That is syntax and project acceptance; the Emulate run is recorded
  below. The 13-field address/symbol CSV import was exercised on 2026-11-30:
  Starter Lite imported the `Math` symbols, and its database export showed
  `C5:0 PARTS`, `N7:0 A`, and the rest. The GUI export performs that import
  automatically.

- **Full product (1100/1400)**: a licensed install for the COM probe
  (`tools/probe_rslogix_micro.cmd`) and the `.RSS` writer. It is not needed for
  Starter Lite's editor or for RSLogix Emulate 500.

### Emulate 500: verified, 2026-11-30

RSLogix Emulate 500 6.00.00.07 emulates MicroLogix 1100 Series A/B and 1400
Series A (its release notes list all three). The conveyor project was run through
the following sequence:

1. In Starter Lite, **Edit → Verify Project** (status: "Verify has completed, no
   errors found"), then **File → Save As**. A project that was only saved is
   rejected with "This SLC500 program must be compiled before it can be
   emulated"; the save *after* verification carries the compiled image.
2. Start **RSLinx Classic first**, then **RSLogix Emulate 500**, and open the
   compiled `.RSS` (File → Open; accept Main File #2 and the emulated station).
3. Press Run. The emulator showed the project path in its title and
   `Mode: Run` / `Server: RSLinx` in its status bar; RSLinx's RSWho listed
   `01, MicroLogix 1100` under `EMU500-1, DH-485`.

The start order is not cosmetic. Restarting Emulate while RSLinx's EMU500 driver
is loaded fails with `Can't load ...\RSLinx\EMU500X.DLL`; restarting RSLinx while
Emulate is running fails with `The emulator support DLL cannot be located or
loaded`. Stop both and start RSLinx, then Emulate.

**What this proves:** the generated rung listing compiles in Starter Lite, and the
compiled image loads and scans in Emulate 500. **What it does not prove:** that
the tag values match the simulator. Emulate does not simulate I/O; inputs stay in
their last state, so the conveyor needs a start signal. On this machine that
stimulus has no supported path:

- RSLinx Classic Lite has no DDE/OPC. Topic Configuration entries exist, but a
  DDE `ConnectTo` fails, and Rockwell's RSLinx documentation lists DDE/OPC as
  unsupported in Lite.
- Starter Lite's **Comms → Go Online** against `EMU500-1` fails with
  `Not able to start emulator`, even with the project path set to Processor
  `EMU500-1`, Node 1.
- The embedded RSWho control in the Communications/Who Active dialogs fails with
  `Failed to show RSWho. Need register file: ...\RSOBSERV.exe`;
  `RSOBSERV /RegServer` did not change it.

A licensed RSLinx Classic (Single Node or higher, for DDE/OPC), a full RSLogix
500 online session, or a physical MicroLogix 1100/1400 would supply the missing
stimulus and read-back. The license-free alternative is an emulator debug file:
Starter Lite can create one (a program file with the Debug attribute), but the
emulator rejected the debug-file project as uncompiled in this trial. That
remains unresolved.

The GUI exposes the two verified steps as **Send to Starter Lite** and **Run in
Emulate 500** (`docs/gui.md`); the buttons do not add a data path, so they also
stop at load-and-scan.

## Implemented so far

`--target ml1100` and `--target ml1400` exist and write
`<project>.LAD.txt`: a paste-ready rung section (no `SOR`/`EOR`), the same rungs
wrapped for the automation API, a minimum data-file size plan, and a 13-field
RSLogix 500 address/symbol CSV section. The first slice covers

- routines, `if`/`elif`/`else` over assignments, and nested branches. Each
  branch's selection is latched into its own `B3` bit before any body runs, so
  a body that writes a tag named in a later condition cannot change the
  selection. A BOOL assignment inside a branch computes its value into a bit
  and then uses `OTL`/`OTU` through the selection, which holds the tag when the
  branch is not taken; INT assignments use guarded `MOV`/arithmetic and hold
  for the same reason. A block call inside a branch is refused,
- a `for` loop over literal bounds is unrolled, one copy of the body per
  value. Each copy starts with `MOV <value> <counter>`, so the counter tag, a
  body that writes it, and a later read all see the simulator's values. A loop
  with a non-literal bound or more than 256 iterations is refused. A `return`
  records the guard under which it ran in a `B3` bit and masks the rest of the
  routine and the later loop copies; a return with no enclosing condition stops
  the listing there. A block call inside a loop, or after a return, is refused,
- BOOL assignments with `&`, `|`, `~` and comparisons,
- integer arithmetic (`ADD`, `SUB`, `MUL`, `DIV`, `%` and unary minus),
  including nested expressions and arithmetic in comparisons. `%` is a software
  `DIV`/`MUL`/`SUB` sequence because the instruction set has no MOD, unary
  minus is the `NEG` instruction, and nested/modulo values are computed in
  temporary `N7` words, which the data-file plan includes,
- `TON`, `TOF`, `TP`, `RTO`, `CTU`, `CTD`, `CTUD`, `R_TRIG`, `F_TRIG`, `SR` and `RS` calls,
- `CTD` loads its preset with `MOV <preset> C5:n.ACC` on `LD`; `SR`/`RS` become
  `OTL`/`OTU` with the IEC set/reset priority encoded in the rung order,
- `TP` is a rising-edge `ONS`/`OTL` latch around a `TON`; its `Q` is the latch,
- `RTO` is Rockwell's retentive on-delay: `IN` accumulates `ET`, a false `IN`
  holds it, and `R` emits `RES <timer>`; `Q` is `.DN`, and `TO_INT(ET)` reads
  milliseconds,
- `ABS`, `MIN`, `MAX`, `LIMIT` and `SEL` for `INT` values: `ABS` is the SLC
  instruction, `MIN`/`MAX` are a comparison and a move, `SEL` is two
  conditioned moves, and `LIMIT` composes `MIN` then `MAX` through one `N7`
  temporary. A call whose values are not `INT` is refused by name,
- `TO_INT(SQRT(x))` emits `SQR` plus a square/compare correction: SQR rounds
  to nearest while IEC truncates, so a rounded-up root loses one. A literal
  negative source is refused; at runtime the simulator faults `E-RUN-002`
  while SQR takes the absolute value, a recorded divergence.
  `TO_INT(timer.ET)` emits `MUL <timer>.ACC 10` — whole milliseconds, because
  `.ACC` counts 10 ms ticks. A bare `SQRT` and `TO_INT` of any other non-`INT`
  value are refused,
- `CTUD` is a software counter: `CV` is an `N7` word, the `CU`/`CD` edge pulses
  and the `QU`/`QD` outputs are `B3` bits. `R` wins over `LD`; the count
  saturates at the `INT` bounds; `QU` is `CV >= PV` and `QD` is `CV <= 0`, both
  refreshed every scan. `PV` may be the declaration preset or a call argument.
  The edge pulses are sampled every scan, so an edge that arrives while `R` or
  `LD` is held is consumed rather than fired later. Each edge rung ends in a
  shared discard `OTE`, because Verify rejects a rung whose only output is
  `ONS`,
- every scalar tag is seeded on the first scan: `XIC S:1/15 MOV …` for `INT`,
  `XIC S:1/15 OTL`/`OTU …` for `BOOL`; `RETAIN` tags are left to the
  controller's retained value,
- `Q`, `CV` member reads (`T4:0/DN`, `C5:0/DN`, `C5:0.ACC`), `QU`/`QD` for
  `CTUD`, and `Q1` for `SR`/`RS`,
- `I:0.0/n`, `O:0.0/n`, `B3`, `N7`, `T4`, `C5` address allocation.

BOOL `|` is a real ladder branch: `BST` opens it, `NXB` starts another path,
and `BND` closes it. A chain of ORs is flattened into one branch, and
`~(a & b)` is a branch of the two negations. The mnemonics are the ones the
installed RSLogix Micro instruction help documents (`BST`/`NXB`/`BND`), so the
rung draws as a normal parallel branch rather than a helper-bit workaround.
The `conveyor` listing with `BST XIC B3:0/2 NXB XIC B3:0/0 BND …` was verified
in Starter Lite.

It refuses a block call inside a branch or loop or after a return, a for loop
with a non-literal bound or more than 256 iterations, a division or modulo by a
literal zero, analog I/O points, TIME tags and assignments, an explicit `PT=`
on a timer or `PV=` on `CTU`/`CTD` (their presets come from the declaration),
a bare `SQRT`, and the other conversions, by name. The corpus cases
`timers`, `conveyor`, `edges` and `counters` produce listings;
`control_flow`, `fault_divide` and `functions` refuse.

**Acceptance so far:** the listings in this document were re-entered through
the GUI export on 2026-11-30 after rung entry was corrected. The earlier
automation typed rungs into the instruction ComboBox, so those Verify runs
covered an empty program; that is fixed (focus LAD 2, `Enter` to edit the
selected rung, type, `Enter` to accept, `Down` before the next). With the rungs
actually present, Starter Lite verified `timers`, `conveyor` (including its
`BST/NXB/BND` branch), `math`, nested arithmetic, `TP`,
`F_TRIG`/`CTD`/`SR`/`RS`, `CTUD`, the standard functions, `if`/`elif`/`else`,
the unrolled `for` + `return`, the 17-BOOL data-file case and the
documentation database case. The eight 1100 programs in `examples/` were
verified the same way, including the bottling line's software `%` and `NEG`
rungs, the flow meter's `SQR` and ET-to-milliseconds conversion, and the
compressor's `RTO`/`RES` pair. The empty runs had hidden two real defects that are now fixed:
CTUD's output-less `ONS` rungs, and the Save As dialog's wrong file-name field.
The PID listing is not in that list: it is an ml1400 feature, Starter Lite is
the 1100 edition, and the 1100 project rejects the instruction. Its text is
covered by the ml1400 unit tests.

The target writes text, not `.RSS`; the optional GUI buttons drive Starter Lite
to enter the rungs, create or grow the data files, import the address/symbol
database, Verify, and Save As a compiled `.RSS`.

## Instruction coverage and PID

The RSLogix Micro instruction set is much larger than this DSL. The pack
claims the instructions the DSL can express; the rest are refused by name, and
this table is the honest boundary.

| Group | Instructions | Status on this target |
|---|---|---|
| Bit | `XIC`, `XIO`, `OTE`, `OTL`, `OTU`, `ONS` | emitted |
| Branch | `BST`, `NXB`, `BND` | emitted for `\|`, `~(a & b)` and selection rungs |
| Timer | `TON`, `TOF`, `RTO` | emitted; `TP` is software; there is no retentive off-delay on the 1100 |
| Counter | `CTU`, `CTD`, `RES` | emitted; `CTUD` is software |
| Compare | `EQU`, `NEQ`, `LES`, `LEQ`, `GRT`, `GEQ` | emitted; `LIM` is covered by `LIMIT` |
| Math | `ADD`, `SUB`, `MUL`, `DIV`, `ABS`, `NEG`, `SQR` | emitted; `%` is software (DIV/MUL/SUB); `SQR` only through `TO_INT(SQRT(x))` |
| Convert | `TO_INT` | identity for `INT`, milliseconds for `TIME`, `SQR` for `SQRT`; the other conversions are refused |
| Move | `MOV` | emitted; `MVM`, `COP`, `FLL` have no DSL operation |
| Program | `JSR`, `JMP`, `LBL`, `FOR`, `NEXT` | `if`/`for`/`return` compile structurally; subroutine files are future work |
| PID | `PID` | 1400 only; the 1100 has no PID instruction |
| File/sequencer | `COP`, `FLL`, `AVE`, `STD`, `SQO`, `SQL`, `SCL`, `SCP` | no DSL construct yet |
| String/ASCII | `AEX`, `ACN`, … | no DSL string operations |
| Comms | `MSG` | no DSL construct |
| Real | `F8` arithmetic | refused: the pack has no `REAL` type |

The eight 1100 programs in `examples/` show the discrete-control half of this
table in use: branches, timers including `RTO`, counters, comparisons, `%`,
`NEG`, `SQR`, timer elapsed milliseconds and the integer standard functions.

### PID (1400 only)

The installed help lists `PID` for the MicroLogix 1200, 1400 and 1500; the
1100 has no PID instruction, so the ml1100 pack refuses it by name. On the
1400 the control block is a 23-word **PD file**, not an integer file: PV and
CV are words in the 0–16383 range, the setpoint is word 2, `Kc`/`Ti`/`Td`
are words 3–5, the loop update is word 13, and the gains are hundredths.
Word 0 holds `TM`, `AM`, `CM` and `OL`.

The DSL block passes `PV`, `SP`, the gains, the update period and the acting
direction. The target allocates `PD9:0` (23 elements), emits
`PID PD9:0 <PV> <CV>`, and records SP and the tuning in the artifact's PID
setup section for the instruction's Setup Screen; the help permits no other
ladder writes to the block, so they are literals. The note prints the
hundredths as the decimals the Setup Screen takes, and names the PD block
(`PD9:0`). The simulator runs a positional integer PID with the same units. Starter Lite is
the 1100 edition, so this rung **cannot be verified on this machine**; the
ml1400 text is pinned by the unit tests, and a licensed 1400/full product is
needed to Verify it.

## Address and data-table plan

| IR | MicroLogix |
|---|---|
| `INPUT(di=n)` | `I:0.0/n` |
| `OUTPUT(do=n)` | `O:0.0/n` |
| `INPUT(ai=n)` / `OUTPUT(ao=n)` | refused: the analog address depends on the model and expansion modules |
| `BOOL` tag | `B3:<word>/<bit>` |
| `INT` tag | `N7:<word>` |
| `DINT` tag | `L9:<word>` where the processor has L files |
| `REAL` tag | `F8:<word>` where the processor has F files |
| `TIME` tag | refused: no TIME representation is chosen yet |
| `TON`/`TOF`/`TP`/`RTO` | `T4:<n>` |
| `CTU`/`CTD` | `C5:<n>` |
| `CTUD` | software counter: `N7:<n>` for `CV`, `B3` bits for edges and `QU`/`QD` |
| `PID` | `PD<n>:0`, 23 elements, ml1400 only |
| `STRING` tag | `ST` data file, if the target supports it |

Timer presets are a 16-bit count at a per-timer base of 1.0 s or 0.01 s. The pack
must choose a base, quantize the preset, warn on precision (`W-CAP-011`), and
refuse a preset past the 16-bit limit (327.67 s at 0.01 s, 32767 s at 1.0 s).
MicroLogix data tables are retentive by default; a non-retained tag needs a
non-retentive data file or a first-scan clear, which is a target decision, not an
IR one.

A new ML1100 project has files 0–8 in use (O, I, S, B3, T4, C5, R6, N7, F8), so
B3 and N7 grow to 256 elements before another B or N file is needed. A further
file takes the next free number from 9 upward (`B9`, `N9`, …). The artifact lists
the minimum element count per used file, including the temporary `N7` words for
nested arithmetic, function composition, the two intermediate words of each
`%` and the `SQR`/elapsed-time conversions, the `N7` count word of each
`CTUD`, and the `B3` bits for branch selection, `SEL` selectors, conditional
BOOL values and return masks. The GUI's Starter Lite export creates missing
files and grows existing ones before entering any rung.

## Milestones

1. **Evidence**: Starter Lite's ASCII rung syntax for TON/TOF/CTU/CTD and branches
   (from its ASCII editor); optionally the processor enum from a licensed full
   product. The 1100 path does not require the full product.
2. **Net view**: `ir/net.py` for the ladder-friendly subset — BOOL expressions and
   assignments, FB calls, comparisons/arithmetic; `IF`/`ELSE` to branches; `FOR`
   only when statically unrollable; everything else refused with a diagnostic.
3. **LD generator**: SLC/MicroLogix rung ASCII, data-table allocation, symbol/CSV
   export, I/O addressing. Acceptance: the corpus's straight-line cases
   (`conveyor`, `timers`, `counters`, `edges`) produce rung listings; the
   `If`/`For`/arithmetic-heavy cases either map or refuse by name.
4. **MicroLogix 1100 target**: capability table (`LD` only, types, 1 s/0.01 s timer
   bases, 16-bit preset limits, `DATA_TABLE` I/O), negotiation, and a `write` that
   produces the rung listing and the symbol CSV for Starter Lite. This is the
   first end-to-end deliverable and needs no paid license.
5. **MicroLogix 1400 target**: the same generated rungs plus the COM helper that
   creates the `.RSS`; requires a licensed full RSLogix Micro or a licensed
   machine elsewhere.
6. **Oracle**: open the generated `.RSS` in RSLogix Emulate 500, run scans, and
   compare the tag values/traces with the soft-PLC simulator. The load-and-scan
   half passed on 2026-11-30; the value comparison is blocked by the missing
   stimulus path on this machine. Until it passes, the target is unproven in the
   same way the L5X target is unproven without Studio 5000.

## What is not being done

- No `.RSS` byte writer: undocumented, prohibited reverse engineering.
- No CCW/Micro800 work here; that is a different target and a different format.
- No claim that a generated `.RSS` is accepted until the Emulate check runs.
