# P9-T03 ES8388 playback init and runtime mute verification

**Result: PASS** for the bound `ENABLE_PLAYBACK=1` controller snapshot using an independent open-drain I²C slave BFM. This is RTL simulation, not a board I²C or analog test.

## Bound snapshot

- Git `HEAD`: `cf90696c73876d43f8353c0809c93a6776dab7bd`
- `origin/main`: `68fedf9817bde693e6ac3b7ded8fa589ce3e2e50`
- Exact testbench, DUT, runner, and specification hashes are in [summary.json](summary.json).

## Acceptance results

| Check | Result |
|---|---|
| Playback-enabled codec initialization | PASS; all 30 register transactions, expected values, ACKs, and STOPs matched |
| Independent bus accounting | PASS; BFM observed 90 initialization ACKs and 30 STOPs |
| Unmute transaction | PASS; `dac_play=1` wrote R19=`0x32`; `dac_unmuted` changed only after write ACKs, STOP completion, and settle |
| Mute transaction | PASS; `dac_play=0` wrote R19=`0x36`; `dac_unmuted` cleared only after write ACKs, STOP completion, and settle |
| Stable request | PASS; no duplicate write while requested and acknowledged mute state matched |

The RTL `ack_count[5:0]` diagnostic saturates at 63 during the 30-write initial sequence; it cannot represent 90. The independent BFM counts every bus ACK and confirms all 90. Each runtime mute transaction resets the diagnostic and reports 3 ACKs.

## Reproduction

```powershell
python scripts/verification/run_es8388_playback_runtime_tests.py --run-id 20261128-codec-runtime-r1 --evidence-dir reports/P9-T03/20261128-codec-runtime-r1 --build-dir build/verification/P9-T03/20261128-codec-runtime-r1
```

Exact compile/run commands and exit codes are in [summary.json](summary.json); full tool stdout/stderr are retained in the run directory.
