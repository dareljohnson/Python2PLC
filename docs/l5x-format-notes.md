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

## References

- 1756-RM014D-EN-P, September 2025 — `literature.rockwellautomation.com` (the manual; primary source)
- 1756-PM019L-EN-P, September 2025 — *Logix 5000 Controller Import/Export Project Components*
- `github.com/stellentus/l5x` — the example file used for E2, read only, not vendored
- `github.com/tnunnink/L5Sharp` — a .NET object model of the format, cited as a cross-check only
