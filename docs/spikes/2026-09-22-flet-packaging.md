# Spike: PyInstaller + Flet packaging on Windows 11

**Date:** 2026-09-23
**Task:** Risk spike A, cycle 7 packaging decision
**Machine:** Windows 11 Pro 10.0.26200, Python 3.14.7, uv 0.7.19, PyInstaller 6.22.3, Flet 1.0.1
**Throwaway app under test:** `spikes/flet_hello/main.py` (a `ft.Page` with one `ft.Text`, since deleted)

---

## Answer

**`flet pack` works, and it is the route to use.** It produces a self-contained Windows
executable that launches on a machine with no Flet client cache and no source tree present.
One-folder (`-D`) is the recommended mode: it starts faster than one-file and was also the
cheaper of the two to build in the recorded runs (25 s against 90 s; see Step 4). Every warm
one-file launch measured (1875, 2050, 2096, 2203 ms; n=4) exceeded every warm one-folder launch
(539, 542 ms; n=2) by at least 1.3 s. The samples are recorded in full under Step 5 and
summarised in the startup table.

No route failed outright. The two things that *did* break were the brief's sample code and the
brief's implied non-interactive usage — both are recorded below, because both would have bitten
cycle 7 in CI.

---

## Evidence standard for this spike (read first)

**Startup was verified by bounded liveness only.** A human never looked at the screen. Each
probe launched the process under a hard 20 s (or 15 s) timeout and recorded whether it stayed
alive and whether Flet's Flutter client process spawned. The timeout used was GNU `timeout`
from Git Bash, and `timeout`'s exit code 124 means "still running when killed".

Exit 124 with no traceback on stdout/stderr means *the app started and stayed alive*; a crash
exits before the timeout and prints a traceback, which is a real failure. **It does not prove a
window was rendered, was visible, was correctly laid out, or was interactive.** See
"What remains unverified" at the end.

These probes did launch real GUI processes on the developer's desktop, which may briefly have
taken focus. No one observed what they displayed.

---

## Step 1 — Install Flet into the gui extra

```
$ uv sync --extra gui
Resolved 52 packages in 1ms
Installed 11 packages in 286ms
 + flet==1.0.1
 ...
$ uv run python -c "import flet; print(flet.__version__)"
1.0.1
```

`flet` 1.0.1 resolved on Python 3.14.7. **`uv.lock` was not modified** — `git status` was clean
after the sync.

## Step 2 — Minimal Flet app

Written exactly as the brief specified. See Step 3 for the one correction that was required.

## Step 3 — Running from source: the brief's sample does not work with Flet 1.0

The brief's sample ends with `ft.app(main)`. That call no longer exists in Flet 1.0.1:

```
$ timeout 20 uv run python spikes/flet_hello/main.py
exit=1, elapsed=0s
---STDERR---
Traceback (most recent call last):
  File "...\spikes\flet_hello\main.py", line 9, in <module>
    ft.app(main)
    ^^^^^^
  File "...\.venv\Lib\site-packages\flet\__init__.py", line 1818, in __getattr__
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
AttributeError: module 'flet' has no attribute 'app'
```

`ft.app` is now a *submodule* (`flet.app`), not a callable. Flet 1.0 renamed the entry point to
`ft.run`. The module's own lazy-import table confirms it:

```
"run": "flet.app",
"run_async": "flet.app",
```

and the signature is:

```
run(main, before_main=None, name='', host=None, port=0,
    view=AppView.FLET_APP, assets_dir='assets', upload_dir=None,
    web_renderer=WebRenderer.AUTO, route_url_strategy=RouteUrlStrategy.PATH,
    no_cdn=False, export_asgi_app=False)
```

**This is a finding in its own right for cycle 7**: any code, doc, or example written against
Flet 0.x that calls `ft.app(...)` will fail at import time under Flet 1.0. The rename is
undocumented in the brief and is a silent trap.

With `ft.run(main)` substituted, the app runs:

```
$ timeout 20 uv run python spikes/flet_hello/main.py
exit=124
elapsed=20s
---STDOUT---
Installing flet-desktop 1.0.1 package...OK
Preparing Flet v1.0.1 for the first use. This is a one-time operation...
```

Exit 124 = survived the full 20 s. The first run performed a one-time `flet-desktop` install
inside the probe window, so it was re-run warm:

```
$ timeout 20 uv run python spikes/flet_hello/main.py
exit=124
elapsed=21s
---STDOUT--- (empty)
---STDERR--- (empty)
```

Clean liveness. No leftover `flet.exe` or `python.exe` processes afterwards.

**Dev client location (from source runs):** `%USERPROFILE%\.flet\client\flet-desktop-full-1.0.1\`
— 96.65 MiB, 65 files, containing `flet\flet.exe` (83,456 B), `flutter_windows.dll` (21,284,864 B
≈ 20.3 MiB), `libmpv-2.dll` (29,764,622 B ≈ 28.4 MiB).

## Step 4 — Packaging

### Route 1: `flet pack` — WORKS (default mode = one-file)

```
$ uv run flet pack spikes/flet_hello/main.py --name flet_hello --distpath spikes/dist
exit=0
elapsed=90s
...
Running PyInstaller: ['spikes/flet_hello/main.py', '--noconfirm', '--noconsole',
  '--name', 'flet_hello', '--distpath', 'spikes/dist', '--onefile', ...]
INFO: Build complete!
---dist---
flet_hello.exe   67,402,893 bytes
```

`flet pack` exists in 1.0.1 with the exact flags the brief uses. It defaults to `--onefile`
and `--noconsole`.

### Route 1b: `flet pack -D` — WORKS (one-folder, recommended)

```
$ uv run flet pack spikes/flet_hello/main.py --name flet_hello --distpath spikes/dist_onedir -D -y
exit=0
elapsed=25s
Running PyInstaller: [..., '--onedir', ...]
---dist_onedir---
flet_hello/            (88 files, 89,407,127 bytes)
  flet_hello.exe       10,346,842 bytes
  _internal/
```

Each mode was built once, and the one-file build was the first `flet pack` run in that checkout,
so the two `elapsed` figures (90 s and 25 s) are single observations rather than a controlled
comparison: any one-time cost absorbed by the first build is included in its 90 s and is not
separated out here.

### Deviation found: `flet pack` is not non-interactive on a second run

The first `flet pack` invocation succeeded unattended. The **second** one, in the same
checkout, died:

```
$ uv run flet pack spikes/flet_hello/main.py --name flet_hello --distpath spikes/dist_onedir -D
exit=1, elapsed=1s
  File "...\flet_cli\commands\pack.py", line 399, in handle
    delete_dir_prompt = input(
        'Do you want to delete "build" directory? (y/n) '
    )
EOFError: EOF when reading a line
```

Source (`flet_cli/commands/pack.py`):

```python
build_dir = os.path.join(os.getcwd(), "build")
if is_dir_not_empty(build_dir):
    if options.non_interactive:
        shutil.rmtree(build_dir, ignore_errors=True)
    else:
        delete_dir_prompt = input('Do you want to delete "build" directory? (y/n) ')
```

**`-y`/`--yes` is mandatory for any unattended second build.** Without it, a leftover
`build/` directory turns the build into an `EOFError`. Cycle 7's build script or CI step must
pass `-y`.

### Route 2: `flet build windows` — not attempted

Route 1 worked, so per the brief's ordered fallback this route was not exercised. It builds a
full Flutter application bundle and would require the Flutter toolchain; it is a materially
different (and heavier) artifact than a PyInstaller executable.

### Route 3: raw PyInstaller — WORKS, but is the worse fallback

Not required (route 1 succeeded), but run anyway so the fallback recommendation rests on a
measurement rather than a guess. The brief's raw command, unchanged:

```
$ uv run pyinstaller --noconfirm --windowed --name flet_hello \
    --distpath spikes/dist_raw --workpath spikes/build_raw --specpath spikes \
    spikes/flet_hello/main.py
exit=0
elapsed=23s
```

That build's `dist` listing was not preserved, so the same command was re-run on 2026-09-23
against the same locked dependencies to record one. The re-run reproduced the earlier totals:

```
$ uv run python -c "import flet, PyInstaller; print('flet', flet.__version__, '| pyinstaller', PyInstaller.__version__)"
flet 1.0.1 | pyinstaller 6.22.3
$ uv run pyinstaller --noconfirm --windowed --name flet_hello \
    --distpath spikes/dist_raw --workpath spikes/build_raw --specpath spikes \
    spikes/flet_hello/main.py
exit=0
elapsed=45s
INFO: Build complete! The results are available in: ...\spikes\dist_raw
---dist_raw---
flet_hello/            (175 files, 219,219,085 bytes)
  flet_hello.exe       10,346,330 bytes
  _internal/

$ powershell -NoProfile -Command "$f=Get-ChildItem -Recurse -File spikes\dist_raw\flet_hello; @($f.Count,(($f|Measure-Object Length -Sum).Sum),(Get-Item spikes\dist_raw\flet_hello\flet_hello.exe).Length)"
175
219219085
10346330
```

Build time was not being benchmarked on the re-run, so its `elapsed` is not compared with the
23 s above anywhere in this document.

It builds and it runs — **no `--collect-all flet` was needed**, contrary to the expectation that
raw PyInstaller would need it. Flet ships its own PyInstaller hooks
(`flet_cli/__pyinstaller/rthooks/pyi_rth_localhost_fletd.py`, seen in the build log), so the
client is pulled in automatically.

But the result is markedly worse: **209.06 MiB** across 175 files, versus 85.27 MiB for
`flet pack -D`. Raw PyInstaller copies the Flutter client **unpacked** out of the developer's
`~/.flet/client` cache and duplicates the large DLLs at two paths:

```
29,764,622  _internal\libmpv-2.dll
29,764,622  _internal\flet_desktop\app\flet\libmpv-2.dll     <- duplicate
21,284,864  _internal\flutter_windows.dll
21,284,864  _internal\flet_desktop\app\flet\flutter_windows.dll  <- duplicate
20,267,920  _internal\flet_desktop\app\flet\data\app.so
```

**Recommendation: do not hand-roll PyInstaller.** It works but ships 2.5× the bytes, and
`flet pack` additionally handles version info, icon, and the client's version stamping.

## Step 5 — Running the packaged artifacts

All probes used the bounded-liveness method described at the top.

### One-file, launched from `dist/`

```
PROBE_RESULT launch_ms=343
PROBE_RESULT flutter_client_first_seen_ms=2189
PROBE_RESULT held_ms=20023
PROBE_RESULT alive_at_end=True
PROBE_RESULT leftover_flet_procs=0
PROBE_RESULT leftover_app_procs=0
```

This was the **first launch** of the packaged app on this machine: Flet's client cache did not
yet hold the packaged client, so it had to be extracted before the client process could start.
Later launches of the same exe are warm — see below.

### One-file, copied outside the repo

The whole output (a single `.exe`) was copied to
`%TEMP%\p2plc_spike_outside\` — provably not under the repo — and launched there. By now the
client cache was populated by the launch above, so this is a **warm** launch:

```
PROBE_RESULT exe=C:\Users\darel\AppData\Local\Temp\p2plc_spike_outside\flet_hello.exe
PROBE_RESULT flutter_client_first_seen_ms=2096
PROBE_RESULT held_ms=20009
PROBE_RESULT alive_at_end=True
```

**It launches outside the repo.** There is no dependence on the source tree's `site-packages`.

### One-file, with the developer's Flet cache deleted

The strongest test of self-containment: `%USERPROFILE%\.flet` was moved aside so the machine
looked like a fresh user's, then the same outside-the-repo exe was launched. With the cache gone
this is an **extracting first launch** again, so it belongs with the 2189 ms sample above, not
with the warm ones.

```
PROBE_RESULT flutter_client_first_seen_ms=2028
PROBE_RESULT held_ms=20004
PROBE_RESULT alive_at_end=True
CACHE_RECREATED=True
  C:\Users\darel\.flet\client\flet-desktop-full-1.0.1-79ef34ffb8a5\flet\data
```

**The packaged app is genuinely self-contained.** It carries its own Flutter client and
self-extracts it to `%USERPROFILE%\.flet\client\flet-desktop-full-1.0.1-<hash>\` on first
launch — 96.7 MiB, 65 files, `flet\flet.exe` (82,944 B).

The `<hash>` is not arbitrary: it is the first 12 hex characters of the sha256 of the bundled
client archive, which ships alongside it as a sidecar:

```
$ cat _internal\flet_desktop\app\flet-windows.zip.sha256
79ef34ffb8a5d7a29a1e230443cf686568348aca856776b987fecd78927e2bcc 42516764
```

`79ef34ffb8a5` — exactly the cache directory suffix. Both the one-file and one-folder builds
produced the same suffix, so the cache is keyed to the client build, not to our app.

The cache was restored to its original state after this test.

### One-file, warm repeat launches

Three further launches of the same outside-the-repo exe, with Flet's client cache already
populated (so no client extraction was needed). The probe was invoked with `-HoldSeconds 15` and
its output filtered to the liveness fields, so these blocks record four fields each rather than
the full `launch_ms`/`held_ms` set shown above. **These are the warm one-file samples the
headline comparison rests on.**

```
=== ONEFILE WARM RUN 1 ===
PROBE_RESULT flutter_client_first_seen_ms=2203
PROBE_RESULT alive_at_end=True
PROBE_RESULT leftover_flet_procs=0
PROBE_RESULT leftover_app_procs=0
=== ONEFILE WARM RUN 2 ===
PROBE_RESULT flutter_client_first_seen_ms=2050
PROBE_RESULT alive_at_end=True
PROBE_RESULT leftover_flet_procs=0
PROBE_RESULT leftover_app_procs=0
=== ONEFILE WARM RUN 3 ===
PROBE_RESULT flutter_client_first_seen_ms=1875
PROBE_RESULT alive_at_end=True
PROBE_RESULT leftover_flet_procs=0
PROBE_RESULT leftover_app_procs=0
```

All three survived the full 15 s and left no processes behind.

### One-folder, copied outside the repo

The whole `flet_hello` folder (exe + `_internal`) was copied to
`%TEMP%\p2plc_spike_onedir\`. First launch extracted the client (1816 ms); later launches were
warm:

```
PROBE_RESULT flutter_client_first_seen_ms=1816   (first, extracting)
PROBE_RESULT flutter_client_first_seen_ms=542    (warm)
PROBE_RESULT flutter_client_first_seen_ms=539    (warm)
PROBE_RESULT alive_at_end=True (all runs)
```

It also self-extracts to the same `-79ef34ffb8a5` cache directory, and also launches outside
the repo.

### Startup time summary

Measured as **time from process launch until Flet's Flutter client process appears**. This is a
*lower bound* on time-to-visible-window, not the same thing.

| Build | Mode | Warm launches | First launch (client extraction) |
|---|---|---|---|
| `flet pack` | one-file | 1875, 2050, 2096, 2203 ms (n=4) | 2189 ms (from `dist/`), 2028 ms (cache deleted) |
| `flet pack -D` | one-folder | **539, 542 ms (n=2)** | 1816 ms |
| raw PyInstaller | one-folder | not recorded (item 9) | not recorded (item 9) |

Warm one-file launches are consistently slower than warm one-folder launches: every one of the
four one-file samples exceeds every one of the two one-folder samples, by at least 1.3 s
(1875 − 542 ms), with medians of 2073 ms and 540.5 ms. PyInstaller's *documented* behaviour for
one-file builds is to unpack the bundle before running, which is the likely explanation for that
gap — but this spike did not measure where or how the unpacking happens (item 5 under "What
remains unverified"), so the cause is an expectation here, not a measurement. First launches are
much closer to each other (2189 vs 1816 ms) because client extraction dominates both.

---

## Sizes

| Build | Mode | Total on disk | File count | Main exe |
|---|---|---|---|---|
| `flet pack` | one-file | **67,402,893 B (64.28 MiB)** | 1 | 67,402,893 B |
| `flet pack -D` | one-folder | **89,407,127 B (85.27 MiB)** | 88 | 10,346,842 B |
| raw PyInstaller | one-folder | 219,219,085 B (209.06 MiB) | 175 | 10,346,330 B |

`dist/` for the one-file build contains exactly one file, the exe. `dist_onedir/` contains one
folder, `flet_hello/`.

## What is bundled, and where the Flutter client sits

**One-folder** ships the client as a compressed archive, not as loose files:

```
_internal\flet_desktop\app\flet-windows.zip          42,516,764 B (40.55 MiB)
_internal\flet_desktop\app\flet-windows.zip.sha256           73 B
```

That 40.55 MiB zip is the single largest item in the bundle. Everything else is the Python
runtime and libraries: `libcrypto-3-x64.dll` (7,987,712 B), `PIL\_avif.cp314-win_amd64.pyd`
(7,890,432 B), `python314.dll` (6,587,904 B), `libssl-3-x64.dll` (1,583,616 B),
`base_library.zip` (1,394,319 B), and 85 further runtime files (88 total files, less the exe,
the zip, and its `.sha256` sidecar).

**One-file** embeds the same payload inside the exe; it is not visible as a separate file until
first launch, when it is unpacked to
`%USERPROFILE%\.flet\client\flet-desktop-full-1.0.1-79ef34ffb8a5\` (96.7 MiB, 65 files). The
unpacked size is larger than the zip because it is decompressed.

## Warnings observed

PyInstaller wrote a standard missing-modules report (`build/flet_hello/warn-flet_hello.txt`).
Nothing in it prevented the app from running, and no warning appeared on stdout/stderr of the
build itself. The categories:

- `missing module named 'collections.abc'` — a known PyInstaller false positive; `collections.abc`
  is frozen into the bootloader, not importable at analysis time. Every stdlib and Flet module
  trips it.
- POSIX-only modules on Windows: `fcntl`, `pwd`, `grp`, `posix`, `resource`, `_scproxy`,
  `_posixsubprocess`, `_posixshmem`. Expected and harmless.
- Three Flet transport modules: `flet.messaging.flet_socket_server`,
  `flet.messaging.flet_dart_bridge_server`, `flet.messaging.pyodide_connection`. These are the
  non-desktop transports (web/dart-bridge/pyodide); desktop mode does not use them, and the
  probes confirm the app runs without them. **Not verified:** whether any *future* feature
  (e.g. running the app in a browser) would need them.
- A large `setuptools` / `packaging` subtree, pulled in transitively by `cookiecutter` via
  `flet-cli`'s build tooling. Dead weight in a packaged app but not removable without
  `--exclude-module` tuning, which was out of scope here.

`flet pack` also left a `flet_hello.spec` at the repo root (`.gitignore` deliberately does not
ignore `.spec` files). It was deleted with the rest of the throwaway output; cycle 7 should
decide whether a committed `.spec` is wanted as a build input.

---

## Recommendation for Task 7 of cycle 7

**Use `flet pack` in one-folder mode.** The exact command:

```bash
uv run flet pack path/to/app.py -D -y --name python2plc --distpath dist
```

Notes for the build script:

- `-D` (one-folder) — 539–542 ms warm start vs 1875–2203 ms for one-file, the cheaper build of
  the two in the recorded runs (25 s against 90 s; see Step 4), and a much friendlier shape for an
  installer or an MSIX/wizard. One-file buys a single tidy `.exe` at the price of a slower start
  on every launch.
- `-y` is required for any unattended build (see the `EOFError` above).
- Do **not** hand-roll PyInstaller. It works, but ships 209 MiB instead of 85 MiB.
- Pass `--product-name`, `--file-description`, `--product-version`, `--company-name`,
  `--copyright` and `-i` for a real product; the spike used none of them.
- Ship the one-folder output as-is. The target machine needs no Python, no Flet, and no
  pre-existing `~/.flet` cache: the first launch extracts ~96.7 MiB into the user's profile.
- Budget for first-launch extraction: ~1.8 s before the client process appears, on top of normal
  startup. On a slower disk this will be worse; it is a one-time cost per user, not per launch.

**Fallback:** raw PyInstaller with the brief's command does work if `flet pack` is ever
unavailable, but expect a 209 MiB bundle and duplicated client DLLs.

## What remains unverified

Stated plainly, because this spike's job is to avoid overclaiming:

1. **No human confirmed a window appeared.** Every launch claim rests on bounded liveness
   (exit 124 under `timeout`, plus the Flutter client process spawning). Whether the window
   rendered, was visible, was sized correctly, or displayed the expected text is **not
   verified**.
2. **"Startup time" is time-to-client-process, not time-to-usable-window.** The figures above
   are lower bounds. Actual time until the window is painted and interactive is unmeasured and
   somewhat longer.
3. **Nothing was tested on a machine other than this one.** All "outside the repo" and
   "no cache" tests used temp directories and a moved cache on the same host. A genuinely
   clean Windows machine, a non-admin user, a locked-down `%USERPROFILE%`, antivirus
   interference, or a long path are all untested.
4. **No installer, code signing, or SmartScreen behaviour was tested.** An unsigned 64 MiB
   executable will very likely trip SmartScreen on first run; that is an expectation, not a
   measurement.
5. **One-file mode's temp extraction was not audited.** Where PyInstaller unpacks, whether it
   cleans up, and what happens when `%TEMP%` is full or restricted were not investigated.
6. **`flet build windows` was not attempted at all** (route 1 succeeded). If cycle 7 later wants
   a Flutter-native bundle rather than a PyInstaller one, that route is entirely unmeasured.
7. **The app tested is trivial** — one `ft.Text`. Flet's heavier controls (data tables, code
   editors, `flet-code-editor`, media) may pull in additional native libraries or assets whose
   bundling behaviour differs. Task 3's editor spike may change the dependency picture.
8. **Python 3.14.7-specific behaviour.** This is a very new interpreter; PyInstaller support for
   it worked here, but that is one data point.
9. **Raw PyInstaller's startup time is not backed by any recorded output, so none is reported.**
   Those launches were probe-tested, but the probe output was not preserved, which is why the
   startup table carries no figures for that row. The case against raw PyInstaller rests on its
   bundle size and duplicated DLLs, not on its speed.

## Housekeeping

- The throwaway tree `spikes/` (app, probe script, all three build outputs, ~393 MiB) was deleted
  after the measurements above. So was the `flet_hello.spec` that `flet pack` wrote to the repo
  root, and the gitignored `build/` directory (33 MiB) the builds produced.
- The `%USERPROFILE%\.flet` client cache was moved aside twice for the self-containment tests and
  restored each time. One 96.7 MiB extracted-client directory
  (`flet-desktop-full-1.0.1-79ef34ffb8a5`) remains in the cache as a byproduct of the probes;
  it is inert and Flet-managed.
