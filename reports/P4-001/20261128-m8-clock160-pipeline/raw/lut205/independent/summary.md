# LUT205 W4 compare and prefetch verification

Task: `20261128-m8-clock205-lut-verify`  
Status: **PASS**  
Frozen RTL manifest: `reports/P4-001/20261128-m8-clock160-pipeline/raw/lut205/inputs.json`; copied hashes match and are recorded in [snapshot_hashes.json](snapshot_hashes.json). Source HEAD and simulator version are in adjacent files.

| Check | Status | Full simulator output |
|---|---|---|
| WEIGHT_MODE=2, W4_EXTRA_PIPELINE=1 (D=3) independent changing-weight Golden | PASS | `run-mode2_d3.log` |
| Parameter-aware W4_TILE_PIPELINE=1 descriptor prefetch fixture | PASS | `run-tile-prefetch.log` |
| Bad `mac_q=16'h0100` while ready: low counter-width bits match `accepted_q=0`, upper bits nonzero; fault masks outputs and counts stay zero | PASS | `run-mac-q-full.log` |
| Reset after bad MAC, then valid work computes exact `-18` and commits at D=3 | PASS | `run-mac-q-full.log` |

The packed-weight Golden changes all weight columns on each accepted vector and checks the DSP pair, odd scalar tail and LUT rows against exact scalar output values. The new bad-q case uses `MAX_SLICE_K=8` (four-bit internal count), verifies that the incoming high bits are nonzero despite matching low bits, and presents the invalid MAC on a ready handshake edge.

All three compile and three simulation commands returned exit code 0. Exact compile commands and exit records are under `evidence/compile/`; full simulator logs are retained in `run-*.log`. This was host simulation only; no production files or synthesis flow were changed.
