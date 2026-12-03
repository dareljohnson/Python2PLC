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
  including nested expressions and arithmetic in comparisons. SLC integer
  `DIV` rounds its quotient, while the DSL's `/` truncates toward zero, so every
  generated divide is the pair `DIV …` then `MOV S:14 …` — the math register's
  unrounded quotient. `%` is a software `DIV`/`MUL`/`SUB` sequence using that
  same truncated quotient, because the instruction set has no MOD; unary minus
  is the `NEG` instruction, and nested/modulo values are computed in temporary
  `N7` words, which the data-file plan includes,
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
- `MEQ` for masked equality, one input instruction on the rung; its arguments
  must all be `INT`. A negated `MEQ` latches the comparison into a helper bit
  and examines that bit open, because the processor has no negated `MEQ`,
- `SCL` and `SCP` for word scaling. `SCL` emits its source, rate, offset and
  destination; `SCP` emits its five parameters and destination. Rate, offset
  and SCP's four range parameters may be literals or tags; Starter Lite accepted
  the literal forms. Both were verified with the compare rungs,
- `MVM` and the one-word form of `SWP` for `INT` values. `MVM(source, mask,
  destination)` copies the source where the mask is 1 and keeps the
  destination's bits where it is 0; when the assignment target is that same
  destination tag the instruction writes in place, and otherwise a `MOV` first
  loads the third argument. `SWP` copies its operand into the destination and
  swaps that word's two bytes. Starter Lite verified both,
- one-dimensional `ARRAY[INT, n]` and `ARRAY[BOOL, n]` tags. An integer array
  is a contiguous `N`-file run; a `BOOL` array is a `B`-file bit run starting on
  a 16-bit boundary, with the array's unused bits in its last word left alone.
  A literal element index compiles to the element's address; an integer-array
  tag or expression index emits the controller's `N7:[N7:0]` indirect form,
  with the array's base offset added into a temp word. A bit array takes only
  literal bit indices. The data-file plan includes each run's length, and the
  symbol database names the base address. The first scan seeds each element.
  Starter Lite verified an integer-array listing (`ARRAYPROBE.RSS`) and the
  hand-written indirect form `N7:[N7:5]`; the generated dynamic-index listing is
  awaiting the same re-entry,
- `COP`, `CPW` and `FLL` over `ARRAY[INT, n]`, plus the file form of `SWP`.
  `COP`/`CPW` emit `#N7:0` source and destination file addresses, `FLL` a
  scalar source and a `#` destination, and `SWP` a `#` base and length. The
  builder requires a literal length, two different copy arrays and matching
  element types; the ST and L5X targets refuse the same instructions by name.
  Starter Lite verified the batch (`FILEPROBE.RSS`),
- `FFL`, `FFU`, `LFL` and `LFU` over `ARRAY[INT, n]`. The load form is
  `FFL(value, stack)` or `LFL(value, stack)`; the unload form is
  `FFU(stack, destination)` or `LFU(stack, destination)`. The optional length
  defaults to the array's length and must match across a pair. The compiler
  allocates one `R6` control element per stack pair, shares it between the load
  and unload, adds `R6` to the data-file plan, and emits the instruction's
  position operand as 0. The installed help's control block is word 0 status
  bits (`EM` 12, `DN` 13, `EU` 14, `EN`/`OV` 15), word 1 length, word 2
  position; those status bits are not exposed to the DSL. Starter Lite verified
  the FIFO/LIFO listing (`STACKPROBE.RSS`),
- `SQC`, `SQO` and `SQL` over `ARRAY[INT, n]`. The file's element 0 is the
  startup position; the length counts the steps after it and defaults to
  `n - 1`. `SQO` writes the current step through the mask to a scalar `INT`
  destination, `SQL` loads its source into the current step, and `SQC` compares
  the current step through the mask with its source and writes the control
  block's found bit (`R6:n/8`) into a `BOOL` tag. Each instruction gets its own
  `R6` control element; the control-block status bits are word 0 (`FD` 8,
  `ER` 11, `DN` 13, `EN` 15 for SQC), word 1 length, word 2 position. Starter
  Lite verified the sequencer listing (`SEQUENCERPROBE.RSS`),
- `BSL` and `BSR` over `ARRAY[BOOL, n]`. The bit array is a `B`-file run
  starting on a 16-bit boundary; the instruction's file operand is `#B3:0` and
  its bit-address operand is a `BOOL` tag or member. `BSL`/`BSR` act on the
  instruction's false-to-true rung transition, enter the input bit at the
  shifted end, and discard the bit that leaves the array. Each instruction gets
  an `R6` control element; the unload, error and done bits are not exposed.
  Starter Lite verified the bit-shift listing (`SHIFTPROBE.RSS`),
- `TND` and `SUS`. `TND()` stops the rest of the current scan's program file and
  resumes at the main program on the next scan. `SUS(id)` enters the
  controller's Suspend Idle mode, records the suspend ID, and de-energizes all
  outputs; the simulator holds the controller idle until a reset. Both are
  ordinary conditional output instructions, so they belong under an `if`.
  Starter Lite verified the control listing (`CONTROLPROBE.RSS`),
- `JMP` and `LBL` with a label from 0 to 999. Only forward jumps are accepted,
  so every scan stays bounded; a label is unique in the merged ladder, belongs
  to the same routine as its jump, and must be a top-level statement. Starter Lite rejected a rung containing only
  `LBL n`, so the compiler adds a dummy `OTE` bit to that rung; the generated
  `LBL n OTE B3:…` rung verified. The jump listing was verified as
  `JUMPPROBE.RSS`,
- `MCR`. `MCR(enable)` starts a top-level zone and `MCR()` ends it; the pair
  cannot nest. While the enable is false, the ladder disables non-retentive
  outputs in the zone. The simulator skips the zone body and de-energizes the
  `OUTPUT` tags it writes; timer and counter state holds. Starter Lite verified
  the zone listing (`MCRPROBE.RSS`),
- subroutines. `@routine(language=ST, subroutine=True)` marks a routine and
  `JSR("name")` calls it. The main routines go to LAD 2; each subroutine gets a
  LAD 3+ file with `SBR` at its start and `RET` at its end, and the call rung is
  `JSR <file>`. Subroutine names are global and recursive call graphs are
  refused. The ST and L5X targets refuse subroutine routines. The Starter Lite
  automation creates the LAD 3+ program files and enters their rungs as well as
  LAD 2. RSLogix 500 treats `SBR` as an input instruction, so the generated SBR
  rung carries a spare-bit `OTE`; without it, Verify Project reports "Output
  missing on rung!". The subroutine listing was verified in Starter Lite
  (`SUBSJSR.RSS`),
- `STRING` tags and the string instructions `ACI`, `AIC`, `ACN`, `AEX`, `ASC`
  and `ASR`. A string tag is an ST element: 42 words, the length in `.LEN` and
  82 characters in 41 `.DATA` words, allocated in file 9 and up. Initial text
  and every distinct string literal are written by first-scan `MOV` rungs, the
  literal data words as their signed 16-bit patterns. An assignment emits
  `ACN source empty destination`, because the ladder has no word copy across an
  ST element; `==` and `!=` emit `ASR`, and the negated comparison latches the
  contact into a helper bit. AEX's index and number and ASC's index are
  literals from 1 to 82. The pack refuses a string longer than 82 characters or
  one holding a character above U+00FF. Starter Lite verified the string
  listing (`STRPROBE.RSS`), including its ST data file, the `.LEN`/`.DATA[n]`
  seeds and all six instructions,
- `UID`, `UIE` and `UIF` with a literal interrupt-type mask. Bit 0 selects the
  STI, bits 2-3 the EII events, bit 4 the HSC, bits 5-6 the remaining EII
  events; bits 7-15 are reserved, so the mask is 0 to 127. `UIE` is emitted as
  the only output on its rung, as the manual requires. `STS(milliseconds)`
  writes the STI setpoint: an immediate value from 0 to 65535 or an `INT` word,
  where 0 disables the STI. Starter Lite verified the mask rungs
  (`INTPROBE.RSS`) and the STS rungs (`STSPROBE.RSS`). The pack does not
  configure an interrupt source or an interrupt service routine, so the `INT`
  label remains refused; the simulator records the enabled mask and the STI
  setpoint but has no source to trigger,
- `SVC(channels)` with a literal channel select: `1` is RS-232 channel 0, `2`
  is Ethernet channel 1 and `3` is both. It interrupts the scan to service
  communications on demand and is emitted as an output instruction. Starter
  Lite verified the rung (`SVCPROBE.RSS`). The simulator counts the service
  opportunities but models no channel queue or message traffic,
- `REF`, `IIM` and `IOM`. `REF` refreshes the I/O in the middle of a scan: the
  outputs are written and the inputs read again. `IIM(mask)` and `IOM(mask)`
  address the embedded `I:0.0`/`O:0.0` word through the mask, refreshing only
  the selected channels. The simulator latches the selected images at the
  instruction. All three were included in the verified control listing
  (`CONTROLPROBE.RSS`),
- the Rockwell conversion instructions `DCD`, `ENC`, `TOD`, `FRD` and `GCD`
  for `INT` values: one instruction each, `DCD`/`ENC` for the 4-bit
  decode/encode pair, `TOD`/`FRD` for integer↔BCD, and `GCD` for Gray code to
  integer. They were verified in Starter Lite with the other conversion rungs,
- integer `&`, `|`, `^` and `~` become the SLC `AND`, `OR`, `XOR` and `NOT`
  word instructions; a BOOL `&`/`|`/`~` remains a contact or branch. BOOL
  `XOR` has no contact form in this pack and is refused; the word instructions
  were verified in Starter Lite,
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
a bare `SQRT`, and the type conversions other than `TO_INT` (`TO_DINT`,
`TO_LINT`, `TO_SINT`, `TO_REAL`, `TO_LREAL`), by name. The corpus cases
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
The PID listing was previously excluded because the installed Starter Lite help
lists PID only for the 1200/1400/1500. That page is stale: the MicroLogix 1100
reference manual (1763-RM001D-EN-P) documents PID with a PD file, and on
2026-12-01 Starter Lite accepted the generated `PID PD9:0` rung, verified the
project, and saved `PIDPROBE.RSS` (31,232 bytes). The DCD/ENC/TOD/FRD/GCD
conversion batch, the integer `AND`/`OR`/`XOR`/`NOT` word instructions, and the
`MEQ`/`SCL`/`SCP` compare-and-scaling batch were verified the same way
(`CONVPROBE.RSS`, `WORDPROBE.RSS` and `SCALEPROBE.RSS`, 31,232 bytes each).
The truncating-division pair was verified separately: Starter Lite rejected
`DIV` and `MOV S:14` on one rung as an invalid output-instruction position, so
the emitter writes them as two consecutive rungs and `MATHDIV.RSS` verified.
The regenerated `math` golden was then verified byte for byte (`MATHGOLD.RSS`),
so the pinned listing is again one Starter Lite accepted. The `MVM`/`SWP`
listing was verified as `MASKEDPROBE.RSS`, the first `ARRAY[INT, 4]` listing as
`ARRAYPROBE.RSS`, the `COP`/`CPW`/`FLL`/`SWP` batch as `FILEPROBE.RSS`, the
`FFL`/`FFU`/`LFL`/`LFU` batch as `STACKPROBE.RSS`, the sequencer batch as
`SEQUENCERPROBE.RSS`, the bit-shift batch as `SHIFTPROBE.RSS`, the `TND`/`SUS`
batch as `CONTROLPROBE.RSS`, the `JMP`/`LBL` batch as `JUMPPROBE.RSS`, and the
`MCR` zone as `MCRPROBE.RSS`.

The target writes text, not `.RSS`; the optional GUI buttons drive Starter Lite
to enter the rungs, create or grow the data files, import the address/symbol
database, Verify, and Save As a compiled `.RSS`.

## Instruction coverage and PID

The MicroLogix 1100 reference manual (1763-RM001D-EN-P, ch. 3 p. 81) lists the
controller's programming instructions. The installed RSLogix Micro Starter Lite
help is **not** a reliable processor filter for the 1100: its PID page lists
only the 1200/1400/1500, yet the manual documents PID and Starter Lite verified
a generated PID rung. The same stale processor lines appear on many instruction
pages. The table below uses the 1100 manual; **Status** is what this DSL and
pack emit today.

| Group | Instructions in the 1100 manual | Status in this pack |
|---|---|---|
| Bit | `XIC`, `XIO`, `OTE`, `OTL`, `OTU`, `ONS` | emitted |
| Bit | `OSR`, `OSF` | refused by name; use `R_TRIG`/`F_TRIG` — the pack emits `ONS` and behaves the same |
| Branch | `BST`, `NXB`, `BND` | emitted for `\|`, `~(a & b)` and selection rungs |
| Timer | `TON`, `TOF`, `RTO` | emitted |
| Counter | `CTU`, `CTD`, `RES` | emitted |
| Compare | `EQU`, `NEQ`, `LES`, `LEQ`, `GRT`, `GEQ` | emitted |
| Compare | `LIM` | emitted through `LIMIT` |
| Compare | `MEQ` | emitted and Starter Lite verified |
| Math | `ADD`, `SUB`, `MUL`, `DIV`, `NEG`, `ABS`, `SQR` | emitted; `%` is software (DIV/MUL/SUB); `SQR` through `TO_INT(SQRT(x))` |
| Math | `CLR` | covered by `self.tag = 0` |
| Math | `SCL`, `SCP` | emitted and Starter Lite verified |
| Math | `SWP` | one-word function form and multi-word file form emitted and Starter Lite verified |
| Conversion | `DCD`, `ENC`, `TOD`, `FRD`, `GCD` | emitted and Starter Lite verified |
| Logical | `AND`, `OR`, `XOR`, `NOT` | word forms emitted on `INT` and Starter Lite verified; BOOL `AND`/`OR`/`NOT` are contacts, BOOL `XOR` is refused by this target |
| Move | `MOV` | emitted |
| Move | `MVM` | emitted and Starter Lite verified; the third argument supplies the destination's previous bits |
| File | `CPW`, `COP`, `FLL` | emitted over `ARRAY[INT, n]` and Starter Lite verified |
| File | `FFL`, `FFU`, `LFL`, `LFU` | emitted over `ARRAY[INT, n]` with an auto-allocated `R6` control block; Starter Lite verified |
| File | `BSL`, `BSR` | emitted over `ARRAY[BOOL, n]` with an auto-allocated `R6` control block; Starter Lite verified |
| Sequencer | `SQC`, `SQO`, `SQL` | emitted over `ARRAY[INT, n]` with an auto-allocated `R6` control block; Starter Lite verified |
| Program control | `SUS`, `TND` | emitted and Starter Lite verified |
| Program control | `JSR`, `SBR`, `RET` | emitted as LAD 2 plus LAD 3+ program files; `SBR`/`RET` are compiler-generated |
| Program control | `JMP`, `LBL` | forward-only labels, emitted and Starter Lite verified |
| Program control | `MCR` | emitted and Starter Lite verified |
| Program control | `END` | automatic and need not be written |
| I/O | `REF`, `IIM`, `IOM` | emitted and Starter Lite verified; `IIM`/`IOM` address the embedded `I:0.0`/`O:0.0` word through a mask |
| Interrupt | `UID`, `UIE`, `UIF` | emitted with a literal interrupt-type mask (0..127); Starter Lite verified |
| Interrupt | `STS` | emitted with a millisecond setpoint (0..65535 or an INT word); Starter Lite verified |
| Interrupt | `INT` | refused by name; interrupt service routines are not modeled, and `INT` shares the `INT` type's name |
| Process | `PID` | emitted on 1100 and 1400; Starter Lite verified |
| ASCII (string) | `ACI`, `AIC`, `ACN`, `AEX`, `ASC`, `ASR` | emitted over `STRING` tags and ST data files; Starter Lite verified |
| ASCII (serial) | `ABL`, `ACB`, `ACL`, `AHL`, `ARD`, `ARL`, `AWA`, `AWT` | refused by name; needs channel configuration and ASCII control blocks |
| Comms | `SVC` | emitted with a literal channel-select mask (1..3); Starter Lite verified |
| Comms | `MSG` | refused by name; needs a message file and its configuration |
| Recipe/data | `RCP`, `DLG` | refused by name; needs a configuration construct |
| LCD | `LCD` | refused by name; needs a configuration construct |
| Clock | `RTA` | refused by name; needs a configuration construct |
| Function files | `HSL`, `RAC`, `HSC`, `PTO`, `PWM`, `STI`, `EII` | refused by name; needs a function-file configuration construct |

Only the rows marked emitted are reachable from the DSL today. Every manual
instruction with no DSL form is named in `REFUSED_INSTRUCTIONS`; the interrupt
`INT` is refused by a dedicated check because its name is also the integer
type's. Writing one gets `E-CAP-003` with that reason, and `p2plc targets` lists
the same names. The
remaining groups need new DSL constructs, not a writer tweak: serial-channel
configuration for the remaining ASCII instructions, interrupt service routines
and STI configuration for `STS`/`INT`, and configuration blocks for MSG,
function files, recipe/data logging, LCD and RTA. Those are the next phases.

The DSL also has IEC blocks that have no single SLC instruction: `TP` is an
`ONS`/`OTL` latch around a `TON`; `CTUD` is a software counter; `SR`/`RS` use
`OTL`/`OTU`; `R_TRIG`/`F_TRIG` use `ONS`. They are capabilities of the pack,
not rows in the manual's list. The eight non-PID 1100 programs in `examples/`
show the discrete-control half in use: branches, timers including `RTO`,
counters, comparisons, `%`, `NEG`, `SQR`, timer elapsed milliseconds and the
integer standard functions.

### PID (1100 and 1400)

The 1100 reference manual documents `PID` with a **PD9–PD255 file** of 23
words per element. The installed Starter Lite help page (which lists only the
1200/1400/1500) is stale; it caused the earlier, incorrect refusal. Both
models use the same 23-word **PD control block**: PV and CV are words in the
0–16383 range, the setpoint is word 2, `Kc`/`Ti`/`Td` are words 3–5, the loop
update is word 13, and the gains are hundredths. Word 0 holds `TM`, `AM`, `CM`
and `OL`.

The DSL block passes `PV`, `SP`, the gains, the update period and the acting
direction. The target allocates `PD9:0` (23 elements), emits
`PID PD9:0 <PV> <CV>`, and records SP and the tuning in the artifact's PID
setup section for the instruction's Setup Screen; the instruction owns the
rest of the block, so the tuning is literals. The note prints the hundredths
as the decimals the Setup Screen takes and names the PD block (`PD9:0`). The
simulator runs a positional integer PID with the same units.

**Verified on 2026-12-01:** the export automation created the ML1100 project,
created PD9 with 23 elements, entered the `water_treatment_pid` listing,
**Edit → Verify Project reported no errors**, and Save As wrote
`PIDPROBE.RSS` (31,232 bytes). The conversion batch (`DCD`, `ENC`, `TOD`,
`FRD`, `GCD`) was verified the same way (`CONVPROBE.RSS`, 31,232 bytes).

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
| `PID` | `PD<n>:0`, 23 elements, both models |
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
