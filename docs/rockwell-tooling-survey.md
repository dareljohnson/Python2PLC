# Rockwell tooling survey

Measured 2026-09-23 on this machine, to close the spec's §19 items O4 and O5 and the MicroLogix
time-base question by looking at the installed software rather than assuming answers. Method:
literal strings in the installed binaries (ASCII and UTF-16), the vendor's own help decompiled from
`.chm`, the Windows registry, and the installer tree. **No product was launched and no file was
opened in any of them** — see "What this method cannot see" at the end.

## What is installed, and what is not

Registry `Uninstall` keys and the install trees, measured:

| Product | Version | Where |
|---|---|---|
| RSLogix Micro English | 8.30.00 | `C:\Program Files (x86)\Rockwell Software\RSLogix Micro English\` (`Rs500.exe`) |
| Logix Designer SDK | 2.02.00 | `C:\Program Files (x86)\Rockwell Software\Studio 5000\Logix Designer SDK\` |
| RSLogix Emulate 500 | 6.00.00 (CPR 9) | `C:\Program Files (x86)\Rockwell Software\RSLogix Emulate 500\` |
| FactoryTalk Services Platform | 2.30 (CPR 9 SR 3) | — |
| FactoryTalk Diagnostics | 2.30 (CPR 9 SR 3) | — |
| RSLinx, RSUtil, OPCTools, BOOTP-DHCP, SRMConfigTool, Rockwell Automation drivers | — | `C:\Program Files (x86)\Rockwell Software\`, `...\Rockwell Automation\` |

FactoryTalk Services Platform being present is **not** FactoryTalk activation: no product whose name
contains "Activation" appears anywhere in the uninstall registry, so activation is installed neither
under that name nor under one this survey recognized.

Two absences matter more than anything present:

- **Studio 5000 / Logix Designer (the IDE) is not installed.** The `Studio 5000` directory contains
  only `Logix Designer SDK`.
- **CCW is not installed.** Only its media: `C:\RA\22.00.00-CCW-INT-Std-DVD.*`,
  `C:\RA\23.00.00-CCW-INT-Std-DVD.part*.exe`/`.rar`, `C:\RA\22.00.00-CCW-SampleProjects.exe`,
  `C:\RA\22.00.00_CCW-ENU-UserManual.exe`.

## O5 — Starter Lite's interchange limits: it opens `.RSS`, never `.L5X`

The Open dialog's filter strings, UTF-16 resources in `RSLGX500.dll`:

```
RSLogix 500/MicroLogix Programs (*.RSS,*.ACH)   *.RSS;*.ACH; *.SLC
RSLogix 500 (*.RSS)                             *.RSS
Archive Files (*.ACH)                           *.ACH
Library Files(*.SLC)                            *.SLC
```

and the rejection string it shows for anything else: **`Not a valid RSLogix 500 file format!`**
Library import is additionally guarded by `SHOULD ONLY BE IMPORTED INTO A NEWLY CREATED PROGRAM!`
and `Perform COMPLETE import (Overwrite)?`.

`*.L5X` and `*.L5K` appear in **no** binary — `Rs500.exe` (9.2 MB), `RSLGX500.dll` (6.1 MB),
`RSLGX_CT.dll`, `rslogixmessages.dll` — in **neither** ASCII nor UTF-16, and in **none of the 814
help pages** decompiled from `RSMicro.chm` and `MicroInset.chm`. The registry agrees: `.RSS` and `.ACH` are
registered to ProgID `RSS_auto_file`, while `.L5X`, `.L5K`, `.ACD` and `.SLC` are registered by nothing at all.

The ASCII interchange the release notes do describe is the *database*, not the program: "export the
database to the ASCII CSV format", and "Binary File import/export into N Data File".

**Answer: RSLogix Micro opens `.RSS`, plus `.ACH` archives and `.SLC` library import. It cannot open
`.L5X`.** Choosing `All Files (*.*)` in its Open dialog would let a user select one, and it would be
refused with the rejection string above — the format is not parseable by this product.

## O4 — is a generated `.L5X` verifiable here? Not with what is installed

No `.L5X` file and no `.XSD` schema exists anywhere under `C:\Program Files (x86)\Rockwell
Software`, `C:\Program Files (x86)\Rockwell Automation`, or `C:\RA` — each of `*.L5X`, `*.L5K` and
`*.XSD` matches zero files in all three trees. There is therefore nothing on this machine to
validate a generated file against, not even as an example.

The Logix Designer SDK is a gRPC service (`LdSdkServer.exe`, `RockwellAutomation.LogixDesigner.
LogixProjectServices.dll`, `appsettings.json` → `"APIPort": 53204`). Its own error taxonomy, UTF-16
strings in those assemblies, names exactly what it needs:

```
ImportFailed   InvalidACDPath   L5XContentNotSupported   L5XContentNotSupportedNoVersion
LackOfLicense  LostConnectionWithLogixDesigner   FtaNotInstalled   FtLinxNotInstalled
```

`LdSdkServer.dll` also carries a `DetailedL5X` field. So the SDK does handle L5X *content* — and
`LostConnectionWithLogixDesigner`, `FtaNotInstalled` and `LackOfLicense` say what it needs: a running
Logix Designer and FactoryTalk activation. Neither is present — the Logix Designer IDE is not
installed (only the SDK), and no Activation product is installed (FactoryTalk *Services Platform*
2.30 is, and is not activation; see the table above).

**Answer: a generated `.L5X` cannot be validated with Rockwell tooling on this machine as it
stands.** The two routes to a validated `.L5X` are installing CCW from the media in `C:\RA` (whose
own L5X capability is spec O2 and is not measured here, since CCW is not installed) or installing
Studio 5000 with FactoryTalk activation. Until one of those happens, cycle 2's L5X generator can be
written but not proven against a Rockwell product.

## The MicroLogix time base: per timer, 1.0 s or 0.01 s — not a controller-wide constant

From `MicroInset.chm`, the TON (Timer On-Delay) page, headed "Use with processors: **All MicroLogix
processors**":

> This output instruction begins timing **(at either one second or one hundredth of a second
> intervals)** when its rung goes "true." … keeps track of the accumulated intervals which have
> occurred (ACCUM), and sets the DN (done) bit when the ACCUM … equals the PRESET.

> Addressing Help: Enter a TIMER address, **TIME BASE**, PRESET value, and ACCUM (accumulated)
> value.

and from the Timer and Counter Instructions page: "The timebase determines the duration of each
timebase interval", with the timing tip that "If the time base is 0.01 seconds, this limits the
preset time to 0.01 x 32767 = 327 seconds."

**Answer: the time base is a per-element choice between 1.0 s and 0.01 s, with a 16-bit preset**, so
the largest representable preset is 327.67 s at 0.01 s and 32767 s at 1.0 s. It is neither a fixed
10 ms nor a fixed 1 s. The spec's §9 sketch already assumed this — its help text reads "or select a
0.01 s time-base timer" — so `W-CAP-011` is implementable as designed, and the vendor pack must
carry both values and also warn on presets past the 16-bit limit.

**Not measured here:** the Logix Designer timer resolution (Logix 5000 `TIMER.PRE` is milliseconds
in a DINT). Studio 5000 is not installed, so nothing above asserts it.

## What this changes for cycle 2

1. **Spec O1 (the MicroLogix backend target) has no ASCII program path.** `.RSS` is a binary format
   this survey found no documentation for, `.SLC` is a library import into a fresh program, and the
   documented ASCII export is the database, not the logic. An `.RSS` writer would be reverse
   engineering, which the project's design decisions do not authorize. O1's realistic answers are
   therefore "ASCII symbol database only" or "not a program-export target".
2. **O4 needs a decision that only the user can make** — install CCW from `C:\RA`, install Studio
   5000 with activation, or accept schema-level validation of generated L5X and no product proof.
3. **O3 stays open.** No schema exists on the machine to target, but the SDK's
   `L5XContentNotSupportedNoVersion` establishes that L5X content is version-bearing: a generated
   file that declares no software revision is a specific, named failure mode. What the vendor's own
   reference manual says about the version-bearing root element, and about the ST routine's structure,
   is recorded in `docs/l5x-format-notes.md` — a different class of evidence from this survey, and
   labelled as such there.

## What this method cannot see

Literal presence and absence in binaries is not behaviour: an application could construct a filename
or filter at runtime from pieces, and this survey would miss it. What makes the O5 conclusion solid
anyway is that three independent sources agree — the dialog filters, the 814 help pages, and the
registry — and that the product's own rejection message names the formats it does accept. The
MicroLogix time-base conclusion rests on the vendor's instruction help, which is the same document
its own users read.
