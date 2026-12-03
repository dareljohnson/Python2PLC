# Industrial examples

Nine controller programs written in the Python2PLC dialect, each chosen for a
different plant and each exercising its own mix of the supported instruction
set. They are ordinary Python files: build one for a MicroLogix 1100 with

```console
uv run p2plc build examples/water_treatment.py --target ml1100 -o out/
```

and paste `out/WaterTreatment.LAD.txt` into Starter Lite, or use the GUI's
**Send to Starter Lite** button. The listings contain real ladder branches
(`BST … NXB … BND`) wherever the program writes an `|` condition.

| Example | Plant | What it exercises |
|---|---|---|
| `water_treatment.py` | Water treatment | Lead/lag pump alternation with `R_TRIG`, one-second self-resetting `TON` runtime ticks, `CTU` runtime and start totals, fault hand-over, level-conflict alarm branch |
| `logistics_hub.py` | Logistics hub | Parcel divert with photo/bin-full branch, jam `TON`, diverted-package `CTU`, `MAX` queue load |
| `hvac.py` | HVAC | Fan seal-in branch, proof-of-flow delay, heat/cool staging, self-resetting filter `TON` + `CTU` periods, filter-service `if/else` |
| `brewery.py` | Brewery | Four-step `if/elif` brew sequence (fill, heat, drain, count), fill/boil timers, tank-full branch, batch `CTU` |
| `assembly_line.py` | Automotive line | Clamp seal-in branch, robot interlock, accept/reject edge counters, alarm branch, reject-count line stop `if/else` |
| `bottling_line.py` | Bottling | Two-head alternation with `%` (DIV/MUL/SUB), signed `NEG` offset, manual/vision reject branch |
| `flow_meter.py` | Flow meter | DP-to-flow with `TO_INT(SQRT(x))` (`SQR`), timer ET in milliseconds, high-flow branch alarm |
| `compressor.py` | Compressor | Retentive `RTO` runtime across starts, `RES` on service reset, runtime in ms, fault/service alarm branch |
| `water_treatment_pid.py` | Water treatment | `PID` wet-well level loop, VFD interlock, high/low level cutouts — **1100 and 1400** |

Every example uses only instructions the MicroLogix target claims: bit logic
and branches, `TON`, `CTU`, `R_TRIG`, comparisons, integer arithmetic
(`ADD`/`SUB`/`MUL`/`DIV`, `%` and unary minus), `MAX`/`MIN`/`LIMIT`/`SEL` and
first-scan tag seeding. Analog inputs, TIME tags, block calls inside branches
and non-literal loop bounds are deliberately absent; the target refuses those
by name.

`water_treatment_pid.py` builds for both models. The 1100 reference manual
(1763-RM001D-EN-P) documents `PID` with a 23-word PD9-PD255 file; the installed
Starter Lite help page that lists only the 1200/1400/1500 is stale, and the
earlier claim that the 1100 has no PID was wrong. Build it with
`--target ml1100` for Starter Lite or `--target ml1400` for the full edition.
