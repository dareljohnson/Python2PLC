# Industrial examples

Eight 1100 controller programs written in the Python2PLC dialect (plus the
ml1400-only PID example), each chosen for a different plant and each
exercising its own mix of the supported instruction set. They are ordinary Python files: build one for a MicroLogix 1100 with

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
| `water_treatment_pid.py` | Water treatment | `PID` wet-well level loop, VFD interlock, high/low level cutouts — **ml1400 only** |

Every example uses only instructions the MicroLogix target claims: bit logic
and branches, `TON`, `CTU`, `R_TRIG`, comparisons, integer arithmetic
(`ADD`/`SUB`/`MUL`/`DIV`, `%` and unary minus), `MAX`/`MIN`/`LIMIT`/`SEL` and
first-scan tag seeding. Analog inputs, TIME tags, block calls inside branches
and non-literal loop bounds are deliberately absent; the target refuses those
by name.

`water_treatment_pid.py` is the one **ml1400-only** example: the installed
help lists `PID` for the 1200/1400/1500, not the 1100, so `ml1100` refuses it
and Starter Lite (an 1100 edition) cannot verify its listing. Build it with
`--target ml1400`; the text is pinned by the ml1400 unit tests. The other five
examples are verified in Starter Lite.
