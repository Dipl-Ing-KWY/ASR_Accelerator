# W4 packed-weight pipeline re-verification

Task: `20261128-m8-clock200-pack-verify`  
Status: **PASS**  
Frozen RTL: `reports/P4-001/20261128-m8-clock160-pipeline/raw/pack200/inputs.json`; copied RTL SHA-256 values match the manifest. Full source/spec/test hashes are in [snapshot_hashes.json](snapshot_hashes.json). Host simulator: Icarus Verilog 12.0 (devel); source HEAD is recorded in `source-head.txt`.

## Results

| Configuration / test | Result | Complete simulator log |
|---|---|---|
| WEIGHT_MODE=1, D=2 | PASS | `run-mode1_d2.log` |
| WEIGHT_MODE=1, D=3 | PASS | `run-mode1_d3.log` |
| WEIGHT_MODE=2, D=2 | PASS | `run-mode2_d2.log` |
| WEIGHT_MODE=2, D=3 | PASS | `run-mode2_d3.log` |
| `W4_TILE_PIPELINE=1`, `W4_EXTRA_PIPELINE=1` descriptor fixture | PASS | `run-tile-prefetch.log` |

The independent 3×3 test changes all weights on each accepted MAC: `[-8,7,-1]`, `[1,-2,3]`, then `[-3,4,2]`. It compares the final nine outputs exactly across the two-slice work. In pair mode this exercises the DSP-paired columns and the odd scalar tail in the DSP row, plus scalar LUT rows. Thus the packed-pair register is checked against changing per-cycle weights while the independent scalar paths use their corresponding same-cycle weights. The descriptor-prefetch fixture also passes with the new helper interface.

All five compile and five simulation commands returned exit code 0. Exact compile commands and exit records are under `evidence/compile/`; complete simulator output is in the listed `run-*.log` files. Frozen RTL, specs, and testbenches are retained in this directory. No production files were changed. No synthesis, Vivado, route, or board run was performed.
