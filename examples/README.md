# Industrial examples

Five controller programs written in the Python2PLC dialect, each chosen for a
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

Every example uses only instructions the MicroLogix target claims: bit logic
and branches, `TON`, `CTU`, `R_TRIG`, comparisons, integer arithmetic,
`MAX`/`MIN`/`LIMIT`/`SEL` and first-scan tag seeding. Analog inputs, TIME
tags, `%`, block calls inside branches and unrolled loops are deliberately
absent; the target refuses those by name.

PID is the next block on the roadmap. The installed RSLogix Micro help fixes
its interface: an integer-only instruction with a 23-word control block, a
PV word and a CV word (0–16383), reading the setpoint from word 2 and the
gains from words 3–5. A water-treatment level loop is the target's first PID
use case once that block lands.
