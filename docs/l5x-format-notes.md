# L5X format notes

What the vendor's published reference and a real exported file establish about the `.L5X` format, as
far as this machine can reach, written for cycle 2's generator. **Nothing here has been verified
against a Rockwell product** — the machine survey (`docs/rockwell-tooling-survey.md`) establishes that
no Logix Designer, no Studio 5000 and no CCW is installed here, and no `.L5X` or `.XSD` exists to
compare against. Every claim below is labelled with where it came from, and the three classes of
evidence are not interchangeable.

**E1 — vendor documentation.** Rockwell publication **1756-RM014D-EN-P, September 2025**,
*Logix 5000 Controllers Import/Export Reference Manual* (385 pages). Its text layer was extracted with
`pypdf`; page numbers below are the manual's own.

**E2 — a real file.** A third-party example L5X, `github.com/stellentus/l5x` → `test.L5X` (22,997
bytes), exported 2020-12-10 with `SoftwareRevision="30.00"`. Read for structure only. **It must not be
vendored into this repository** — its licence is unknown, so cycle 2's fixtures are hand-authored from
the manual instead.

**E3 — nothing.** Claims marked open are unresolved here; they need a Rockwell product to settle.

## The file's component order (E1, p.37–38)

The manual lists the components an `.L5X` consists of, in this order, and says the format for each is
described in the chapters that follow. The order is what matters here — the chapter numbers are the
manual's, and it numbers them inconsistently between its own contents page and page headers (its TOC
puts the structured text routine in Chapter 11, its page header in Chapter 12), so they are left out
below where they disagree:

```
<RSLogix5000Content>          version and export information
<Controller>                  the controller
<DataTypes>                   user-defined and I/O structures
<Modules>                     modules in the controller organizer
<AddOnInstructionDefinitions> Add-On Instructions
<Tags>                        controller-scope tags
<Programs>                    programs
<Routines>                    LD, FBD, SFC and ST routines
<Tasks>                       controller tasks
<ParameterConnection>         parameter connections
<ParameterConnections>        program parameter connections
<Trends>, <QuickWatchLists>, <CommPorts>, <CST>, <WallClockTime>
```

## The root element (E1, p.37–38; E2)

The manual, describing the structure every component follows:

> Preceding the Controller component is an optional XML declaration and a **required root element tag
> (RSLogix5000Content) that includes Logix Designer application version information.**

and the component table describes `<RSLogix5000Content>` as "describes version and export information"
(p.37, p.164). The real file shows what that looks like in practice (E2, verbatim, line-broken here):

```
<RSLogix5000Content SchemaRevision="1.0" SoftwareRevision="30.00" TargetName="EXAMPLE_FACTORY"
 TargetType="Controller" ContainsContext="false" ExportDate="Thu Dec 10 12:45:25 2020"
 ExportOptions="NoRawData L5KData DecoratedData ForceProtectedEncoding AllProjDocTrans">
```

**So an L5X does declare a revision**: `SchemaRevision="1.0"` and the software revision. A web search
summary consulted while writing this said "L5X files do not have a revision number associated with
them" — the artifact contradicts it, the manual's root-element sentence contradicts it, and no such
sentence appears in the extracted text. Where the claim plausibly comes from is Appendix B (E1,
p.366–367): that appendix's history and its mapping table (38.xx → 2.29, 37.xx → 2.28, … 8.0 → 1.1) are
explicitly **L5K**'s — "a history of enhancements made to the import/export features since L5K version
1.1", under the column heading "Import/Export L5K Version". The version *series* is L5K's; the L5X root
still carries a schema revision and a software revision.

This also makes the installed SDK's `L5XContentNotSupportedNoVersion` error legible: content whose
version cannot be determined is a named, specific failure, which is consistent with the root element
being where the version lives.

## The Structured Text routine (E1, p.285–286)

The manual's L5X structure for a structured text routine, verbatim (square brackets are the manual's
notation for optional items, per p.40):

```
<Routines>
 <Routine [Routine_Attributes]>
  <Description>
   <![CDATA[
 text ]]>
  </Description>
  <STContent [StContent_Attributes]>
   <Line Number="number">
              <![CDATA[
structured_text ]]>
   </Line>
  </STContent>
 </Routine>
</Routines>
```

and the attribute table (p.286) names them: `Name` (L5X only), `Type` (L5X only) — for this routine
"Specify ST" — `OnlineEditType` (on the `<STContent>` element, one of `Original`, `PendingEdits`,
`TestEdits`, absent when there are no edits), `PermissionSet`, `TrackingGroups`. Elements: `Description`,
`STContent` ("structured text logic"), and, only for source-protected routines,
`EncryptionInfo`/`EncryptedContent`/`EncryptedSegments`.

Two consequences for the generator, both from the manual's own general rules:

- **ST bodies go in CDATA, one `<Line Number="N">` per line** (p.40–41 also gives the control-character
  escapes for descriptions: `$$`, `$'`, `$Q`, `$L`/`$l`, `$N`/`$n`, `$P`/`$p`, `$R`/`$r`, `$T`/`$t`,
  `$xxxx`).
- **Booleans are `true`/`false` in L5X where L5K writes `1`/`0`** (p.41) — a difference that would be
  silent if the two formats' writers shared a serializer without this parameter.

## The Structured Text dialect (E1)

What Logix spells differently from IEC 61131-3 inside the routine body. One row per divergence;
each is **settled** with the publication and the printed page the spelling came from, or **open**,
with what the pack refuses because of it. Mapping by inference is not permitted (cycle-2 design §8):
a row that is not settled becomes a refusal, never a guess.

**On page numbers.** Every page number in this section and the next is the manual's own **printed**
page number. In both extracted files the printed number equals the PDF page index — verified page by
page against the footers and against PM007's contents list (which gives "Components: Instructions …
19", and p.19 is where that heading is).

The footers are worth quoting exactly, because **both manuals alternate the shape by page parity**, so
a single sampled page describes only half the pages:

| Manual | Even page — number first | Odd page — number last |
|---|---|---|
| RM014D, always one line, 383 numbered pages | `40Publication1756-RM014D-EN-P-September2025RockwellAutomation,Inc.` | `RockwellAutomation,Inc.Publication1756-RM014D-EN-P-September202555` |
| PM007, two lines on pp.9–36, breaking after `1756-` | `10PublicationNumber-` `1756-` ⏎ `PM007L-EN-P-September2024RockwellAutomation,Inc.` | `RockwellAutomation,Inc.PublicationNumber-` `1756-` ⏎ `PM007L-EN-P-September202419` |

Counted rather than sampled: of RM014D's 384 pages whose footer carries the publication, **192 are even
and number-first, 191 are odd and number-last**, and the single page matching neither is p.385, the back
cover, which carries no page number at all. PM007's 28 numbered body pages (pp.9–36) split the same way,
14 and 14; its front matter (pp.2–8) prints the same footer on a single line instead of breaking it, in
the same parity order. In the extract a `/uni00A0` inside the publication string is a non-breaking
space, not literal text. The conclusion this paragraph exists for is untouched by any of it:
**printed page number equals PDF page index holds on both parities**, which is why every citation in
these sections is unambiguous. Where the two numberings differ anywhere, this document says which it
used; here they do not differ.

| Divergence | IEC 61131-3 | Logix | Source | State |
|---|---|---|---|---|
| FB invocation | `jam(IN:=x, PT:=t)` | positional: `instruction();`, `instruction(operand);`, `instruction(operand1, operand2, operand3);`. There is no `name := value` argument form for a built-in instruction, and `TON(timer,preset,accum);` is the timer's operand list | PM007 p.9 (the "Instruction" row of the components table, and the three statement forms), p.10; RM014D p.221 | **settled** |
| FB enable | the `IN` operand | **settled for the mapped blocks.** The structured-text instruction takes the structure tag alone; the enable is a *member assigned before the call*: `TONR_01.TimerEnable := limit_switch1; TONR(TONR_01);` (p.119), `CTUD_01.CUEnable := limit_switch1; CTUD(CTUD_01);` (p.139), `OSRI_01.InputBit := limit_switch1; OSRI(OSRI_01);` (p.98). A cleared `TimerEnable`/`InputBit` is the not-enabled state; the TONR description calls it a non-retentive timer that "accumulates time when TimerEnable is set" (p.116) | **1756-RM003K**, pp.96–139; supersedes the earlier open verdict, which was taken without RM003 in hand | **settled** for TON→TONR, TOF→TOFR, CTU→CTUD, R_TRIG→OSRI, F_TRIG→OSFI |
| FB member assigned | `jam.IN := x` | `instance.Member := x`, the member named by the instruction's own operand names — not IEC's `IN`/`Q` | PM007 p.20 (`osri_1.InputBit := tag_xic;` then `OSRI(osri_1);` then `IF(osri_1.OutputBit)THEN`); RM003K p.119 and p.139 for the timer and counter form | **settled** |
| Timer members | `jam.Q`, `jam.ET` | the `FBD_TIMER` members are `EnableIn`, `TimerEnable`, `PRE`, `Reset` (inputs) and `EnableOut`, `ACC`, `EN`, `TT`, `DN` (outputs). `DN` is the done bit "set when .ACC ≥ .PRE" (p.104), which is what `Q` means; `ACC` is a `DINT` in milliseconds, not the IEC `TIME` our `ET` carries (p.104) | RM003K p.104, pp.116–117, pp.42–46 of RM014D for the decorated `TIMER` | **settled for `Q`→`DN` and `PRE`; `ET` remains open** |
| Counter members | `c.Q`, `c.CV` | the `FBD_COUNTER` members are `EnableIn`, `CUEnable`, `CDEnable`, `PRE`, `Reset` (inputs) and `EnableOut`, `ACC`, `CU`, `CD`, `DN`, `OV`, `UN` (outputs). `ACC` is the accumulated count and `DN` is set when it reaches `PRE`, so `CV`→`ACC` and `Q`→`DN`. `QU`/`QD` are comparisons in IEC but `CU`/`CD` are "count enabled" pins here, so they do not map | RM003K pp.136–137 | **settled for `CV`→`ACC` and `Q`→`DN`; `QU`/`QD` remain open** |
| TIME literal | `T#5s` | no TIME literal is documented. The literal sections cover character strings and integer suffixes only; the manual's own word for a timer's preset value is "a structured text expression … in milliseconds", and that sentence is about SFC step and action timers, not the `TIMER` structure | PM007 pp.12–14 (literal sections); RM014D pp.262–263 (the step's `Preset`/`LimitHigh`/`LimitLow` rows and the `PresetUsesExpression` attribute), 264–265 (the same clause restated on the `Preset`, `LimitHigh` and `LimitLow` component pages), 267 (the action's `PresetUsesExpression`, "a structured text expression" without the unit) | **open** |
| BOOL literal | `TRUE` / `FALSE` | `1` / `0` | PM007 p.14 ("an expression that produces the BOOL value of 1 (true) or 0 (false)"), p.16 ("True → 1", "False → 0"); RM014D p.298 ST table (`data_bit:=1;`, `data_bit:=0;`) | **settled** |
| Conversion function | `TO_INT(x)` | **no conversion function is documented.** PM007's function table is arithmetic only | PM007 p.15 (ABS, ACOS, ASIN, ATAN, COS, DEG, LN, LOG, RAD, SIN, SQRT, TAN, TRUNC); `TO_INT`, `INT(` and `REAL(` are 0 despaced occurrences and the word "convert" does not occur in PM007 at all | **open** |
| Comment | `(* … *)` | `(* … *)` is available; so are `//` and `/* … */`, on a line of their own, at the end of a line, inside a line, and spanning lines | PM007 p.10 (comment row of the components table), p.33 (the Comments section and its examples) | **settled** |
| FOR loop | `FOR i := a TO b BY s DO` | `FOR count := initial_value TO final_value BY increment DO <statement>; END_FOR;` — `BY` is optional and defaults to 1; the counter and both bounds are `SINT`/`INT`/`DINT`, never `REAL` | PM007 pp.25–26; RM014D p.293 | **settled** |
| Identifier rules | Annex A: letters, digits and `_`, not case-sensitive, no leading digit | **no general rule is stated.** No character set and no first-character rule appears in either manual, and no general maximum length. The only name lengths the manual states are for specific names, not for identifiers: a program's `MainRoutineName` and `Fault` routine names are "40 characters maximum". **There is also no reserved-word list for identifiers** — PM007 p.20's `GOTO`/`REPEAT` list is of language *constructs*, not of names a user may not use, and it is cited in the last row of this table rather than here | measured: no general rule sentence in either text; RM014D p.196 for the routine-name limit, p.99 for the AOI `Vendor` (40) and `RevisionNote` (128) fields; PM007 p.20 for the only reserved list, which is constructs | **open** — *no refusal*; the pack applies a conservative rule of this project's own choosing and says so (below) |
| Construct absent on the target | — | `REPEAT` and `GOTO` are reserved and not available | PM007 p.20 ("Some Key Words are Reserved — These constructs are not available: GOTO, REPEAT") | **settled** |

**Notes on the settled rows, where the manuals disagree or are thinner than the row looks.**

- The `TON(timer,preset,accum);` spelling is in RM014D's **ladder** chapter (Chapter 9, "Define a ladder
  logic routine", pp.209–221), not its structured text chapter. Its operand names are the only operand
  information on the page: the table is two columns, "Instruction" and "Neutral Text Format", and gives
  no operand kinds. The phrase "a structured text expression" that the cycle-2 plan attributes to these
  pages is real but is about SFC timers, not about `TON`: measured whitespace-insensitively it occurs on
  RM014D **pp.262 (three times), 263, 264 (twice), 265 and 267**, and with the verb "uses" on pp.269 and
  311 (a transition condition and a sequence tag's expression, neither a timer) — every one of them
  outside the ladder chapter and outside the ST instruction table.
  Chapter 12's structured text table (pp.291–300) has **no `TON`, `TOF`, `CTU`, `CTD` or `RES` row at
  all** — it lists `CTUD(CTUD_tag)`, `TONR(TONR_tag)`, `TOFR(TOFR_tag)` and `RESD(RESD_tag)` and shows
  the rung-style instructions converted to constructs (`XIC` → `IF data_bit THEN`, `OTL` → `IF … THEN
  data_bit := 1; END_IF;`). So the timer row we can cite is a ladder neutral-text row, which is a second
  reason the enable question is not settled by it.
- Named arguments are **not** an ST spelling, and L5K component statements are full of them: `TASK
  Task1(Description:="HelloWorld", Type:=PERIODIC, Rate:=1000, Priority:=10, Watchdog:=500,
  DisableUpdateOutputs:=No)` (RM014D pp.40 and 50), `CONTROLLER <controller_name> [(Description:="text",
  Controller_Attributes)]` and `PRIMARY_ACTION_SET <permission_set_name>(IsPermissionSet:=Yes)` (p.55),
  `PRESET(LanguageType:=ST)` (p.264). The claim that matters here is narrower, and is separately cited
  from PM007 p.9–10 and RM014D pp.220–221: **no ST _statement_ takes a named argument** — an ST call is
  positional. The one `name := value` form that looks like a statement and is not one is L5K **tag
  data**, `myHMIBC:HMIBC(EnableIn:="false", ProgFB:="false");` inside a `TAG … END_TAG` block (RM014D
  p.170), whose L5X equivalent is `<Data Format="HMIBC"><HMIBCParameters EnableIn="false" …/></Data>`:
  a data form for a structure instance, which must not be mistaken for a call.
- The **dot-member syntax** `instance.Member` is itself documented (PM007 p.20, `osri_1.InputBit`), so it
  is the member *names* that are open, not the way a member is written.
- PM007 has no `TON`, `TOF`, `TONR`, `CTU`, `CTD` or `CTUD` anywhere, and the only three occurrences of
  the string "timer" in it are "the watchdog timer for the task" (pp.26, 28, 31). **PM007 cannot answer
  the instruction-level questions at all**; that is a measurement, not an assumption.

### The enable question before RM003K: why the verdict was open

**This subsection records the reasoning that stood before 1756-RM003K was in
hand; the next subsection supersedes it.** It is kept because the distinction it
draws — a conditioned statement is not the instruction's own enable — is still
true and is why the pack assigns a member rather than wrapping the call in an
`IF`.

The plan asks for one of three verdicts on `jam(IN=x, PT=t)` against `TON(timer,preset,accum)`. The
verdict is **open**, and the reason is worth recording precisely, because the near-miss argument is
tempting and wrong.

PM007 p.19 does say how to condition a statement, and p.20 works an example:

> In structured text, instructions execute when they are scanned unless pre-conditioning the execution
> of the structured text instruction.

> If you want the ABL instruction to execute only when tag_xic transitions from cleared to set, you have
> to condition the structured text instruction. Use a one-shot to trigger execution.
> ```
> osri_1.InputBit := tag_xic;
> OSRI(osri_1);
> IF(osri_1.OutputBit)THEN
> ABL(0,serial_control);
> END_IF;
> ```
>
> (Spacing is normalised for readability wherever the text came through the despacing read — the extract
> has none, because the despacing removed it. That applies to prose quotes and equally to the XML and ST
> blocks in these notes, which are re-spaced from the despaced text: the extract has
> `<TagName="aDINTTag"TagType="Produced"` where these notes print `<Tag Name="aDINTTag"
> TagType="Produced"`, and `InstructionNeutralTextFormat` where they print `Instruction` and `Neutral
> Text Format`. Quoted material is never silently reworded, but its whitespace is not the file's.)

So `IF cond THEN Instr(…); END_IF;` exists as a mechanism, and that is why the row is not a flat
"inexpressible". But the same page shows why the mechanism does **not** settle the enable: it says the
conditioned `ABL` "will execute every scan that tag_xic is set, not just when tag_xic transitions from
cleared to set" — i.e. a condition on an ST statement is *not* the instruction's own rung / `EnableIn`
condition, and PM007's remedy is a one-shot, not the condition itself. IEC's `TON` with `IN := FALSE`
does not merely skip the timer; it clears `ET` and `Q`. Whether a Logix `TON` that is skipped by an `IF`
clears `ACC` and `DN` — or holds them — is a `TIMER`-semantics question that neither manual in hand
answers, and RM014D's operands (`timer`, `preset`, `accum`) contain no enable to inspect.

Per the ruling for this cycle, an open verdict is a correct outcome and is not to be papered over: a
document whose XML is right and whose routine silently mis-times is worse than a refusal that says so.

### The enable question: settled by 1756-RM003K

The manual that answers it is **1756-RM003K-EN-P, July 2008**, *Logix5000
Controllers General Instructions* (the copy supplied 2026-11-29). It is older than
RM014D (September 2025) and must not be treated as the current edition; the
instruction forms below are what it prints, and a newer edition could differ.
Its Chapter 3 is the timer and counter chapter, and each instruction's
"Operands" block gives a concrete structured-text line:

- **TONR** (the ST form of TON; p.104 names TON's ST form as TONR, p.116 is TONR):

  ```
  TONR_01.Preset := 500;
  TONR_01.Reset := reset;
  TONR_O1.TimerEnable := limit_switch1;
  TONR(TONR_01);
  timer_state := TONR_01.DN;
  ```

  (p.119; the extract's `TONR_O1` is a digit/letter confusion in the text layer,
  not a second name.) The inputs are `EnableIn`, `TimerEnable`, `PRE`, `Reset`;
  the outputs are `EnableOut`, `ACC`, `EN`, `TT`, `DN` (pp.116–117).

- **TOFR** (the ST form of TOF; p.108 → p.120): the same shape, with
  `TOFR_01.TimerEnable := limit_switch1; TOFR(TOFR_01);` and `DN` read afterwards
  (p.123).

- **CTUD** (the ST form of CTU; p.128 → p.136):

  ```
  CTUD_01.Preset := 500;
  CTUD_01.Reset := Restart;
  CTUD_O1.CUEnable := limit_switch1;
  CTUD(CTUD_01);
  counter_state := CTUD_01.DN;
  ```

  (p.139). The inputs are `EnableIn`, `CUEnable`, `CDEnable`, `PRE`, `Reset`; the
  outputs are `EnableOut`, `ACC`, `CU`, `CD`, `DN`, `OV`, `UN` (pp.136–137).

- **OSRI** (the ST form of OSR; p.91 → p.96) and **OSFI** (p.94 → p.99):

  ```
  OSRI_01.InputBit := limit_switch1;
  OSRI(OSRI_01);
  State := OSRI_01.OutputBit;
  ```

  (p.98; OSFI is the same with `OSFI`/`OSFI_01`, p.101). The inputs are
  `EnableIn` and `InputBit`; the outputs are `EnableOut` and `OutputBit`
  (pp.96–97).

**What this settles, and what it does not.** The enable is a member assignment
and the instruction is called unconditionally with the structure tag; a cleared
`TimerEnable`/`InputBit` is the disabled state. That is the mapping the pack uses
for `TON`→`TONR`, `TOF`→`TOFR`, `CTU`→`CTUD`, `R_TRIG`→`OSRI` and `F_TRIG`→`OSFI`.
It does **not** settle:

- **`ET`.** The timer's `ACC` is a `DINT` in milliseconds; our `ET` is an IEC
  `TIME`. The pack maps `Q` (`DN`) and leaves `ET` refused.
- **`CTD` and `CTUD`.** The only ST form is `CTUD`, which has no `LD` load and
  whose outputs are `CU`/`CD` (count enabled), not IEC's `QU`/`QD` (comparisons).
  Both are refused, and so are `QU`/`QD` and `CV` on a CTUD.
- **The preset's member spelling.** The input-parameter table calls it `PRE`
  (p.116, p.136), while the examples write `.Preset` (p.119, p.139). The pack
  follows the table and records the conflict here: if a controller rejects
  `.PRE`, this is the one row to change. The same value is written in the tag's
  `<Data>` as `PRE`, so the two cannot state different numbers.
- **The L5X data form of an `FBD_TIMER`/`FBD_COUNTER`/`FBD_ONESHOT` tag.** The
  manuals in hand document the `<Data>` structure form for a `TIMER` (RM014D
  pp.42–46), not for an FBD instruction's `FBD_*` structure. The pack writes the
  same generic `<Structure DataType="FBD_TIMER">` with a single `PRE` member; this
  is the cycle's largest unverified assumption and is recorded in "What is still
  open".
- **SR and RS.** Neither manual has either bistable, so both stay refused.
- **The conversion and standard-function spellings.** RM003K documents
  instructions, not `TO_INT`-style conversion functions, and its `LIM`/`SEL` rows
  are ladder/FBD instructions rather than ST expressions. They stay refused.

### What the open rows force the pack to refuse (Task 8)

By name, in the pack's `refusals` table:

- **Instructions:** `TP`, `CTD`, `CTUD`, `SR`, `RS`. Our IR's instances are
  `TON`, `TOF`, `TP`, `CTU`, `CTD`, `CTUD` (`src/p2plc/dsl/stdlib.py`,
  `FB_PARAMS`); RM003K maps TON, TOF and CTU to TONR, TOFR and CTUD, and the pack's
  `INVOCATIONS` does the same. **`TP` has no Logix instruction at all** (`TP(` has
  no real occurrence in RM014D — the three despaced hits are inside `MCTP(` and
  `SRTP(` — and RM003K's timer chapter has TON, TOF, RTO, TONR, TOFR and RTOR but
  no TP). **CTD and CTUD** are refused because the only ST form is CTUD, whose
  missing `LD` and `CU`/`CD` outputs are not IEC's `LD`/`QU`/`QD`. `R_TRIG` and
  `F_TRIG` are no longer refused: RM003K pp.96–101 map them to OSRI/OSFI.
- **Members:** `ET` on both timer blocks, `Q`/`CV` on CTD, and `ctud.QU`,
  `ctud.QD` and `ctud.CV`. `Q` and `CV` on the mapped blocks are spelled `DN` and
  `ACC`; `ET` remains refused because `.ACC` is a `DINT` in milliseconds while our
  `ET` is an IEC `TIME`, and `QU`/`QD` are comparisons where the FBD_COUNTER's
  `CU`/`CD` are "count enabled" pins.
- **Literals and values:** `T#…` TIME literals (`T#5s`, `T#1s500ms`). A timer
  *preset* is not this: it is a `DINT` count, written as `PRE` before the call.
- **Conversions:** `TO_INT`, `TO_DINT`, `TO_LINT`, `TO_SINT`, `TO_REAL`, `TO_LREAL`. PM007 documents
  arithmetic functions only; a conversion is not among them, and IEC's `TO_*` names do not occur.
- **The two bistables:** `SR` and `RS` appear in neither manual's tables. RM003K's
  edge instructions are the one-shots (`OSRI`/`OSFI`, mapped) and the latch
  instructions (`OTL`/`OTU`), which are a different shape from a bistable block
  with `S1`/`R`/`Q1` or `S`/`R1`/`Q1` members.
- **Also measured as absent from ST, and used by the corpus:** the standard functions `MIN`, `MAX`,
  `LIMIT` and `SEL` (`src/p2plc/dsl/stdlib.py`, `STD_FUNCTIONS`; `tests/golden/functions/program.py`
  calls all four). `MIN(`, `MAX(` and `LIMIT(` are **0 occurrences raw and despaced in both manuals**,
  and PM007 has no bare `MIN`, `MAX`, `LIMIT` or `SEL` at all. RM014D's bare hits are all other
  identifiers: `MINC` (pp.252 and 297) and `MAXC` (pp.252 and 295) are instruction names — the two are
  *not* on the same pages — `LIMIT_HIGH`/`LIMIT_LOW` are the SFC step-declaration rows on **p.262**
  while `LIMITHIGH`/`LIMITLOW` are the component *sections* on **p.265**, and p.12 is only the table of
  contents, whose dotted-leader entries point at those two pages. `SEL(`'s single despaced hit is inside
  `ESEL(ESEL_tag)` (p.293) — a different instruction, the same substring trap as `TP(` inside `MCTP(` —
  and `LIM(`'s two hits are `LIM(low_limit,test,high_limit);` (p.216, a real ladder neutral-text row)
  and a substring of `RLIM(RLIM_tag);` (p.299).
- **What is absent is the _ST_ spelling, not the name.** Both `SEL` and `LIM` are documented Logix
  instructions elsewhere: `SEL` is a row of Chapter 10's **FBD** instruction table (pp.249–255, headed
  "Instruction / Default Operand and VisiblePins formats"), sitting in alphabetical order between `SCRV`
  and `SETD` on p.254 as `SEL` / `Operand := SEL_01, VisiblePins := "In1, In2, SelectorIn, Out"` — an
  FBD block, not a function with a return value — and `LIM(low_limit,test,high_limit);` is a ladder
  neutral-text row on p.216. So the claim is narrower than "no page evidences this spelling": **no page
  evidences an ST spelling**, and RM014D's ST table (pp.291–300) has no `MIN`, `MAX`, `LIMIT` or `SEL`
  row at all. That table's alphabetical order corroborates two of them — p.294 jumps `LES`→`LN` where
  `LIMIT` would fall, and p.297 jumps `MID`→`MINC` where `MIN` would fall. Task 8 must refuse all four
  by name; emitting any of them inside an ST body would be a spelling no page evidences.
- **No refusal, declared as ours:** the identifier rule. Both manuals state none in general (the row
  above), so the pack applies a conservative rule — ASCII letters, digits and `_`, not starting with a
  digit, and a length the pack states. Its anchor for the length is the one documented number that is
  about a name a controller must accept: 40 characters, the stated maximum for a program's
  `MainRoutineName` and `Fault` routine names (RM014D p.196). The docstring must say which parts are
  documented and which are this project's own choice, so a reader can tell the two apart.

## The `<Tags>` data forms (E1)

The exact markup for one scalar tag with an initial value, one array tag, one `TIMER` instance with its
preset, and one array of `TIMER` instances, quoted from the manual with page numbers. The `COUNTER`
instance is **not** in the manual and is recorded as open below.

### The three `<Data>` forms, and the rules that bind them (RM014D pp.42–46)

The manual (p.42) says a `<Data>` element has three forms, indicated by a `Format` attribute, and:

> **Raw data format is the default format. A `Format` attribute is not present if the `<Data>` element
> is in raw format.**

> If multiple formats are present in the `.L5X` file, they **must appear in the order of raw, L5K (if
> present), and decorated format.** The data overwrites previous values if different. For example, if
> the decorated data is manipulated in the `.L5X` file, the decorated data values overwrite the raw data
> on import.

and of the decorated form (p.43):

> Decorated data format is verbose and provides a human readable format of the data. It was added to the
> L5X format in version 17 of the application … and is **recommended over the L5K format**.

Three consequences the generator must obey, all stated on those pages rather than inferred: the
**order** raw → L5K → decorated is mandatory; the decorated values win on import, so a file that writes
both must write them consistently; and the L5K form is **not exported** by the product (p.42) even
though it is imported, so it is the one form we are free to omit. One more, p.46:

> If the decorated data for a tag exceeds 100KB, the decorated data format will not be exported. In this
> case, the raw data format will preserve the data values of the tag.

so raw data is not merely an alternative to decorated — for a large tag it is the form that survives.

### One scalar tag with an initial value

RM014D p.342, quoted with the custom-properties block elided (a `DINT` with the value 42; p.342 is the
page that carries a complete `<Tag>` with both a `Data` child and the attribute set):

```
<Tag Name="MyTag" TagType="Base" DataType="DINT" Radix="Decimal"
 Constant="false" ExternalAccess="Read/Write">
      <CustomProperties>
            …
      </CustomProperties>
      <Data Format="L5K">
            <![CDATA[42]]>
```

and the same form for a produced tag, p.46:

```
<Tag Name="aDINTTag" TagType="Produced"
  DataType="DINT" Radix="Decimal">
  <ProduceInfo ProduceCount="1"
    ProgrammaticallySendEventTrigger="false"
    UnicastPermitted="false"/>
```

The attributes and their documented values (RM014D pp.128–129): `TagType` is `Base`, `Alias`, `Produce`
or `Consumed` (p.127); `ExternalAccess` is `Read/Write`, `ReadOnly` or `None`; `Constant` is `true` or
`false` in L5X and `yes`/`no` in L5K; `Dimensions` is "the number of elements within the array
dimension. For example `[5,10,2]`"; `AliasFor` is "name of the base tag that the alias tag references".

**How the pack uses them.** A tag bound to a logical I/O channel (`INPUT(di=0)`) is emitted as
`TagType="Base"` with `W-CAP-013`, because the module and slot cannot be derived from `di=0`. If the
user supplies the chassis address — `--io-map DI0=Local:1:I.Data.0` on the command line, or the I/O
alias field in the GUI — the tag is emitted as `TagType="Alias" AliasFor="Local:1:I.Data.0"`, with no
`<Data>` of its own, and `W-CAP-013` is not raised for that channel. The address is a fact only the
user knows; the pack never invents one.

**One literal the two evidence classes disagree on, and it is the same shape as the task type in
"Additions read from the real file (E2)" below:** the attribute table (p.127) lists the `TagType`
values as "`Base`, `Alias`, `Produce`, or `Consumed`", but the manual's own example on p.46 writes
`TagType="Produced"` — measured, `TagType="Produce"` occurs 0 times in the manual and
`TagType="Produced"` once. A generator that writes the table's spelling for a produced tag is writing a
value the manual never shows in a file. The E2 artifact contains no produced tag (measured), so it
cannot break the tie; the row is recorded here as a disagreement rather than resolved.

### One array tag

RM014D pp.43–44, all three forms for an array of four `INT`:

```
<Data>02000300040005 00</Data>
```
```
<Data Format="L5K">
  <![CDATA[[2,3,4,5]]]>
</Data>
```
```
<Data Format="Decorated">
  <Array DataType="INT"
 Dimensions="4"
 Radix="Decimal">
    <Element Index="[0]"
 Value="2"/>
    … Element Index="[3]" Value="5" …
  </Array>
</Data>
```

(The raw dump is shown split across two printed lines; the `Element` lines are the manual's, elided here
only in the middle.)

### One `TIMER` instance with its preset, and an array of them

RM014D pp.42–46, the four forms for a `TIMER`. Raw (p.42), for `PRE`=1, `ACC`=5:

```
<Data>0000000001000000 05000000</Data>
```

L5K (p.43):

```
<Data Format="L5K">
  <![CDATA[[0,1,5]]]>
</Data>
```

Decorated (p.44) — and this is the row the dialect table needs, because it is the only page in either
manual that lists a `TIMER`'s members, their order and their types:

```
<Data Format="Decorated">
  <Structure DataType="TIMER">
    <DataValueMember
 Name="PRE" DataType="DINT"
 Radix="Decimal"
      Value="1"/>
    <DataValueMember
 Name="ACC" DataType="DINT"
 Radix="Decimal"
      Value="5"/>
    <DataValueMember Name="EN"
 DataType="BOOL" Value="0"/>
    <DataValueMember Name="TT"
 DataType="BOOL" Value="0"/>
    <DataValueMember Name="DN"
 DataType="BOOL" Value="0"/>
  </Structure>
</Data>
```

**The order is `PRE`, `ACC`, `EN`, `TT`, `DN`; `Radix="Decimal"` is on the two `DINT` members only; the
three `BOOL` members carry no `Radix`.** The array of three (pp.44–46) wraps the same `<Structure>` in
`<Array DataType="TIMER" Dimensions="3">` with `<Element Index="[n]">` children, each `Structure`
repeating all five members; its three presets are 1, 2 and 5 and its three accumulators 5, 7 and 9.

**The decorated form is the one to emit, and not only because p.43 recommends it.** It is the only form
on pp.42–46 that names every member: the L5K form for the same single `TIMER` is `[0,1,5]` (p.43) — three
values against the decorated form's five members — and no page on that range states the L5K element order,
or which members its values are. The raw form is a hex dump the manual says "is not intended to be
readable" (p.42). So the decorated member order printed above is the only member order the manual gives,
and emitting L5K instead would mean inventing the order those three values are in.

### The `COUNTER` instance is open (RM014D)

The plan expected "the `COUNTER` structure has the same shape with its own members, and the page it is
on". Measured, it does not: `COUNTER` occurs **twice** in the whole 385-page manual, and neither is a
member list. p.73 names it only as an example of a non-bit member datatype ("a member that is defined as
another datatype, such as SINT, INT, DINT, and COUNTER"), and p.127 lists it among tag datatypes. There
is no decorated example, no L5K form, and no member list for `COUNTER` anywhere in the manual.

So the counter's members are **open**, and the pack refuses `c.Q`, `c.CV`, `ctud.QU`, `ctud.QD` and
`ctud.CV` by name, exactly as the timer's members are refused. What the manual *does* show for counters
is only their operand lists — `CTU(counter,preset,accum);` and `CTD(counter,preset,accum);` (p.213,
ladder table), `CTUD(CTUD_tag);` (p.293, ST table) — which carry no member names at all. The FBD
chapter's `VisiblePins` for these (`CUEnable,CDEnable,PRE,Reset,ACC,DN` for `CTUD`, p.250) are *pins*, a
different thing from structure members, and are not evidence for a member list.

### Measurement notes: how the counts above were taken, and the two ways they lie

Every count in this section comes from the despaced text — `re.sub(r"(?<=\S) (?=\S)", "", text)` over the
`pypdf` extraction, as the E1 warning above says. Two failure modes were found and are recorded because a
later task will search these files again:

1. **Kerning makes a plain search return a false zero.** The text layer splits words on kerning
   (`S tr u c tu r e d  T e x t`), so raw `grep` for `TON` misses it. Despacing fixes this: the double
   spaces that separate words survive, single spaces inside words do not.
2. **Despacing merges a table's two columns**, so an instruction name is concatenated with the start of
   its format — `TONTON(timer,preset,accum);`, `CTUCTU(counter,preset,accum);`. A word-boundary search
   for `\bTON\b` therefore returns **zero** even on the page where `TON(` is present, because the
   following character is the `T` of `TON(`. Search for the *spelling* (`TON(`) or for a pattern anchored
   at the line start without a trailing boundary, never for the bare word.

The counts, despaced over the whole of each manual:

| PM007 term | raw | despaced | RM014D term | raw | despaced |
|---|---:|---:|---|---:|---:|
| `TO_INT` | 0 | 0 | `DataValue` | 24 | 26 |
| `INT(` | 0 | 0 | `DataValueMember` | 20 | 20 |
| `REAL(` | 0 | 0 | `<Structure` | 4 | 4 |
| `TRUE` | 0 | 0 | `ArrayMember` | 0 | 0 |
| `FALSE` | 0 | 0 | `Dimensions` | 6 | 6 |
| `//` | 7 | 7 | `AliasFor` | 3 | 4 |
| `(*` | 10 | 10 | `TagType` | 5 | 7 |
| `TIME` | 0 | 0 | `ExternalAccess` | 13 | 16 |
| `T#` | 0 | 0 | `Constant=` | 1 | 2 |
| `comment` | 20 | 24 | `Retentive` | 0 | 0 |
| `literal` | 11 | 14 | `TON(` | 1 | 1 |
| `TON` | 0 | 0 | `TOF(` | 1 | 1 |
| `TOF` / `TONR` | 0 | 0 | `CTU(` | 1 | 1 |
| `CTU` / `CTD` / `CTUD` | 0 | 0 | `CTD(` | 1 | 1 |
| `Timer` | 0 | 0 | `CTUD(` | 1 | 1 |
| `timer` | 3 | 3 | `RES(` | 1 | 1 |
| `Preset` / `preset` | 0 | 0 | `TONR(` | 1 | 1 |
| `ACC` | 0 | 0 | `.PRE` | 1 | 1 |
| `EnableIn` | 2 | 2 | `.ACC` / `.DN` | 0 | 0 |
| `MIN` / `MAX` / `LIMIT` / `SEL` | 0 | 0 | `MIN(` / `MAX(` / `LIMIT(` | 0 | 0 |
| | | | `SEL(` | 1 | 1 |
| | | | `ESEL(` | 1 | 1 |
| | | | `LIM(` | 2 | 2 |
| | | | `ScheduledPrograms` | 1 | 1 |
| | | | `MainRoutineName` | 1 | 1 |
| | | | `CONTINUOUS` | 3 | 3 |

The three "timer" hits in PM007 are the watchdog timer on pp.26, 28 and 31, and PM007's two `EnableIn`
hits are both on p.19. `TP(`'s three despaced hits in RM014D are all false positives inside `MCTP(` and
`SRTP(`, so a `TP(` search needs the line start; RM014D's single `TONR(`, `TOFR(`, `CTUD(`, `RESD(`,
`OSRI(`, `OSFI(`, `ONS(`, `OSR(`, `OSF(`, `TRN(`, and its two `DTOS(` and `STOD(` are all real table
rows. `SEL(`'s single despaced hit is the same trap as `TP(` — it is inside `ESEL(ESEL_tag)` on p.293 —
so a function name that is the suffix of an instruction name always needs the line start, or the longer
name counted alongside it. `MIN(`, `MAX(` and `LIMIT(` have no such shelter: they are genuinely 0 in
both manuals, raw and despaced, and their absence is the absence the refusal in the previous section
rests on.

## No published schema (E1)

The whole 385-page manual contains **no occurrence of `XSD`, `XML schema` or `schema definition`** in
the extracted text — it documents the format narratively, component by component. (Weak evidence by
itself: the text layer splits words on kerning, so a term can hide as `X S D`. The stronger point is
that no schema ships with the tools either, per the machine survey.)

**Consequence for cycle 2:** there is nothing to validate a generated file *against*. Validation has to
be structural tests written from the manual's own tables plus the simulator as the behavioural oracle —
and the machine survey's conclusion stands, that no Rockwell product can confirm a generated `.L5X`
here. Community schemas exist (a GitHub `l5x-schema` project, and the L5Sharp .NET library, which cites
this same manual) but they are unofficial, version-dependent, and not what Logix Designer uses.

## Additions read from the real file (E2), 2026-09-23

Found while reviewing cycle 2's design, when the generator's skeleton needed the controller,
program and task elements named. Not previously recorded here because nothing had needed them.

- **`<Controller Use="Target" Name="EXAMPLE_FACTORY" ProcessorType="1769-L33ER" MajorRev="30"
  MinorRev="1" TimeSlice="20" …>`.** So the manual's `Use` attribute (E1, "Specify context or
  target") is real, spelled with capitals, and carries **`Target`** for the component being
  exported — not `Context`. `ProcessorType` is a hardware fact, and the firmware revisions pair
  with the root's `SoftwareRevision="30.00"`.
- **`<Program Name="dancer" TestEdits="false" MainRoutineName="MainRoutine" Disabled="false"
  UseAsFolder="false">`.** A program names its **main routine** — the routine its task actually
  runs — as an attribute. A generated program without it would import and execute nothing.
  `Use` does not appear on `<Program>`; it is the controller that carries it.
- **`<Task Name="MainTask" Type="CONTINUOUS" Priority="10" Watchdog="500"
  DisableUpdateOutputs="false" InhibitTask="false">`.** The task type is **uppercase** here, where
  the manual's prose writes "Continuous" (E1). One of the few places the two evidence classes
  disagree on a literal, and the file — an artifact a product wrote — is the one to follow.

## What is still open (E3)

1. Whether a *minimal* file imports. The manual documents every component you can export and import; it
   does not document the smallest set Logix Designer accepts.
2. Which `SchemaRevision`/`SoftwareRevision` values a given Logix Designer accepts, and how it reacts to
   a value it does not know. The SDK's `L5XContentNotSupportedNoVersion` names the failure but not the
   rule.
3. Whether the `<Line Number="N">` numbers must be contiguous, zero-based, or dense — the manual's
   examples show both `Number="0"` and a `Number="number"` placeholder.
4. Everything about how the real product reads what we write, which needs the install decision recorded
   at the end of `docs/rockwell-tooling-survey.md`.
5. **The L5X data form of an `FBD_TIMER`/`FBD_COUNTER`/`FBD_ONESHOT` tag.** RM014D documents the decorated
   `<Structure>` form for a `TIMER` (pp.42–46), not for an FBD instruction's structure. The pack writes a
   single `PRE` member in the same generic shape, and no source in hand confirms that a Logix import
   reads it. The preset is also assigned in the routine, so the routine text alone is complete; if the
   tag data is wrong, deleting the `<Data>` element is the first thing to try.
6. **The timer/counter preset member's spelling.** The RM003K parameter table says `PRE` (pp.116, 136);
   its examples write `.Preset` (pp.119, 139). The pack follows the table. If a controller rejects
   `.PRE`, this one row changes.

## References

- 1756-RM014D-EN-P, September 2025 — `literature.rockwellautomation.com` (the manual; primary source)
- 1756-RM003K-EN-P, July 2008 — *Logix5000 Controllers General Instructions* (the copy supplied
  2026-11-29). Its Chapter 3 gives the structured-text forms for TONR/TOFR/CTUD and its Chapter 2 for
  OSRI/OSFI, which is what the enable, member and edge rows above now cite. **It is older than RM014D
  and is not the current edition**; a later edition may have changed a member name or an instruction,
  and the pack's tables are written from this copy.
- 1756-PM004K-EN-P, November 2022 — *Logix 5000 Controllers I/O and Tag Data* (also supplied
  2026-11-29). Read for the tag-data and I/O chapters; it does not settle an FBD instruction's L5X
  structure, which is open item 5.
- 1756-PM007L-EN-P, September 2024 — *Logix 5000 Controllers Structured Text Programming Manual*
  (the ST language surface: literals, comments, operators, conversion functions). **The cycle-2
  design spec's §8 and §15 item 1 cite "1756-PM003", which is wrong**; this is the publication, and
  its own cover says so. It settles the ST language surface only — it contains no `TON(`, `CTU(`,
  counter, preset or `.ACC`/`.DN` content, so the instruction-level evidence comes from 1756-RM014D
  and 1756-RM003K. Its own 37 pages carry the printed page number in the footer, so its
  printed and PDF page numbers coincide.
- 1756-PM019L-EN-P, September 2025 — *Logix 5000 Controller Import/Export Project Components*
- `github.com/stellentus/l5x` — the example file used for E2, read only, not vendored
- `github.com/tnunnink/L5Sharp` — a .NET object model of the format, cited as a cross-check only
