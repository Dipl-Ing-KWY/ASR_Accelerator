# P9-T03 I²S serializer independent verification

**Result: PASS** for the bound serializer leaf snapshot. This run is simulation evidence only; it does not claim board qualification.

## Bound snapshot

- Git `HEAD`: `cf90696c73876d43f8353c0809c93a6776dab7bd`
- `origin/main`: `68fedf9817bde693e6ac3b7ded8fa589ce3e2e50`
- The shared tree contained uncommitted work. Exact DUT, testbench, fixture, oracle, runner, and source spec SHA-256 values are recorded in [summary.json](summary.json).
- Frozen oracle: `i2s_tx_serializer_v1` (2026-11-28): 2 × 32-bit slots; signed 16-bit data, one I²S delay sample, 15 zero pads, SD launch falling/sample rising; final `sent`/terminal at following left boundary.

## Acceptance results

| Check | Result | Evidence |
|---|---|---|
| Independent oracle unit tests | PASS, 9/9 | [oracle-tests.log](oracle-tests.log) |
| I²S signed values, channel order, delay, padding, bit order | PASS, four distinct stereo frames including signed extrema | [normal trace](raw/normal_normal.csv) |
| AXIS valid/data/last stability through backpressure | PASS, 220 stalled cycles in normal stream | [AXIS trace](raw/normal_normal_axis.csv) |
| Full drain timing | PASS, 256 payload samples; `done` and count 4 at boundary index 256 | [normal trace](raw/normal_normal.csv) |
| Post-TLAST poison | PASS, poison not accepted after terminal | [AXIS trace](raw/normal_normal_axis.csv) and [run log](raw/normal.stdout.log) |
| Empty after nonlast frame | PASS, one complete frame then fault at boundary 64; no `done` | [underrun trace](raw/empty_before_tlast_empty_before_tlast.csv) |
| Stop wins on final frame | PASS, one complete frame then `stopped` at boundary 64; no `done` | [stop trace](raw/stop_wins_on_final_stop_wins_on_final.csv) |

## Reproduction

```powershell
python scripts/verification/run_i2s_playback_tests.py --run-id 20261128-leaf-r8 --evidence-dir reports/P9-T03/20261128-leaf-r8 --dut pl/rtl/audio/i2s_tx_serializer.sv --build-dir build/verification/P9-T03/20261128-leaf-r8
```

The exact Icarus compile and per-scenario `vvp` commands, exit codes, hashes, and checker summaries are in [summary.json](summary.json). Full compile stdout/stderr and every scenario stdout/stderr/CSV trace are retained in this directory.
