# P9-T03 STOP with input-discard verification

**Result: PASS** for the bound `navigator_audio_tx` snapshot with status tag E and DRAIN_INPUT control bit 29. This Icarus run uses a functional FIFO stand-in; it does not qualify vendor XPM timing or metastability behavior. The profile remains `deployable=false`.

## Bound snapshot

- Git `HEAD`: `cf90696c73876d43f8353c0809c93a6776dab7bd`
- `origin/main`: `68fedf9817bde693e6ac3b7ded8fa589ce3e2e50`
- Exact M11/board-contract and source SHA-256 values are in [summary.json](summary.json).
- The adapter's standard-mode pending word makes the effective pre-consumer occupancy 257 frames (256 XPM entries plus one held return); the bench fills to public backpressure before STOP.

## Acceptance results

| Check | Result | Evidence |
|---|---|---|
| Existing normal packet, serial decode, early-TLAST negative | PASS | [simulation log](simulation.stdout.log), [I²S trace](wrapper_serial.csv) |
| FIFO full and nonzero sent prefix | PASS; target 300, frozen output prefix 2 frames | [simulation log](simulation.stdout.log) |
| STOP+DRAIN_INPUT backpressure escape | PASS; TREADY accepted the exact remaining tail while FIFO remained stopped/full | [simulation log](simulation.stdout.log) |
| No writes after STOP | PASS; 0 FIFO write requests during tail drain | [simulation log](simulation.stdout.log) |
| Prefix freeze and STOPPED_MUTED gates | PASS; sent remained 2; status `0xea000002` appeared only after exact TLAST and codec mute completion | [simulation log](simulation.stdout.log) |
| Retry after stopped request | PASS; fresh four-frame request drained with status `0xec000004` | [simulation log](simulation.stdout.log) |
| Malformed tail | PASS; missing final TLAST faulted; STOPPED_MUTED and drained stayed low, sent stayed 0 | [simulation log](simulation.stdout.log) |

The run retained the original 4-frame pin-level serial test and its independent decode in addition to the controller scenarios.

## Reproduction

```powershell
python scripts/verification/run_navigator_audio_tx_tests.py --run-id 20261128-wrapper-stop-r6 --evidence-dir reports/P9-T03/20261128-wrapper-stop-r6 --build-dir build/verification/P9-T03/20261128-wrapper-stop-r6
```

Exact compiler/simulator commands, exit codes, all bound hashes, structured controller assertions, raw stdout/stderr and pin trace are preserved in this directory.
