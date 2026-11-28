# P9-T03 TX wrapper independent verification

**Result: PASS** for the functional FIFO stand-in integration snapshot. `deployable=false`; the stand-in does not model vendor XPM timing or metastability and cannot replace the joint Vivado/XPM run.

## Bound snapshot

- Git `HEAD`: `cf90696c73876d43f8353c0809c93a6776dab7bd`
- `origin/main`: `68fedf9817bde693e6ac3b7ded8fa589ce3e2e50`
- The shared tree contained uncommitted work. Exact RTL, testbench, oracle, runner, and specification SHA-256 values are recorded in [summary.json](summary.json).
- Binding: `navigator-tx-wav-v1`, `deployable=false`; 4-byte complete stereo frames, `TKEEP=F`, TLAST only on target frame 4, min(N,64) prefill.

## Acceptance results

| Check | Result | Evidence |
|---|---|---|
| Prefill gates playback | PASS; no play before the 4th accepted frame | [simulation log](simulation.stdout.log) |
| Muted prefill | PASS; `dac_play` armed while muted, public sent count stayed 0, serial output did not start | [simulation log](simulation.stdout.log) |
| Valid full packet and TLAST | PASS; exactly four frames accepted and all four decoded from I²S pins | [serial trace](wrapper_serial.csv) |
| Serial format and drain boundary | PASS; independent oracle decoded 256 payload samples and the next-left boundary sample | [serial trace](wrapper_serial.csv), [summary.json](summary.json) |
| CDC frame count | PASS; public synchronized frame count reached 4 | [simulation log](simulation.stdout.log) |
| Mute-gated terminal | PASS; drained status remained low while unmuted; asserted after mute with frame count 4 | [simulation log](simulation.stdout.log) |
| Invalid early TLAST | PASS; fault before play or sent-count advance | [simulation log](simulation.stdout.log) |

## Reproduction

```powershell
python scripts/verification/run_navigator_audio_tx_tests.py --run-id 20261128-wrapper-r3 --evidence-dir reports/P9-T03/20261128-wrapper-r3 --build-dir build/verification/P9-T03/20261128-wrapper-r3
```

The exact Icarus compile/run commands, exit codes, checked hashes, and independent serial decode result are in [summary.json](summary.json). Full compile and simulation stdout/stderr plus the raw pin trace are retained in this directory.
