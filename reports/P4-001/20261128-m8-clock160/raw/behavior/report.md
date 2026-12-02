# M8 result-coordinate counter regression

Task: P4-001 / M8 result-counter timing follow-up  
Status: **PASS**  
Verified: 2026-11-28 (Europe/Berlin)  
Scope: behavioral Icarus regression only. Synthesis and board checks were not run here.

## Locked snapshot and references

- Base commit: `caa2be75ad100b649bf1adc4e7013982e204c8c3`.
- The RTL/TB/script working-tree patch is `w4a8_16x32/patch_snapshot.diff`; its SHA-256 is recorded in `execution.json`.
- `snapshot.json` records SHA-256 for the modified compute RTL and testbench, runner, and reused real-model stimulus file. It also identifies the untracked W4 helper RTL by hash.
- Frozen behavioral sources: `docs/spec/implementation/08_COMPUTE_ENGINE_IMPL.md` v0.2 §2, `docs/spec/implementation/M8_SYSTOLIC_PROTOTYPE.md` §Top Signals and §Transactions, `docs/spec/00_INTERFACE_CONTRACT.md` M00-IF-014/M00-TM-007, and `docs/verification/TEST_PLAN.md` T-COMPUTE-03. Their current hashes are in `snapshot.json`.
- Independent real-model reference: previous W4A8 run's frozen original-model activation capture, model weights, and 16×32 first-tile Golden vectors at `reports/P4-001/20261128-w4a8-16x32-verify/`. The full four-work stimulus SHA-256 is in `snapshot.json`; this run reuses only work 0 (`/out/MatMul_quant`) and work 2 (`/feed_forward3/out_proj/MatMul_quant`). The previous run's runner manifest is `reports/P4-001/20261128-w4a8-16x32-verify/result.json`.

## Acceptance status

| Check | Result | Evidence |
|---|---|---|
| Default synthetic Icarus matrix | PASS, 13/13 variants | `default/manifest.json`, `default/raw/*.log` |
| Row/column ordering, `last`, result stall stability, response ordering, reset/fault | PASS | Per-shape `tb_systolic` checks in the matrix logs |
| Non-power-of-two geometry and partial valid tile | PASS | 2×3 variants; each `tb_systolic` run sets `m_valid=M_ROWS-1` and `n_valid=N_COLS-1` in the partial-tile scenario |
| Real OUT 16×32 W4 mode 2 | PASS, all 512 outputs match the existing integer Golden | `w4a8_16x32/simulation.log` |
| Real FFN3 16×32 W4 mode 2 | PASS, all 512 outputs match the existing integer Golden | `w4a8_16x32/simulation.log` |
| Fixed steady-mode cycle counts | PASS: OUT 3247; FFN3 1232, matching the prior baseline | `w4a8_16x32/simulation.log` |
| Synthesis / board | NOT_RUN | Outside behavioral scope |

The W4 replay used 38 K slices for OUT (`K=2432`) and 10 for FFN3 (`K=640`). The existing replay testbench checks row-major coordinates, exact values, final-result `last`, output handshakes, and held payload stability. The two observed cycle counts match the accepted prior baseline exactly.

## Commands and exits

- Default matrix: `python scripts/verification/run_m8_systolic_tests.py --output-dir build/tests/reports/P4-001-20261128-m8-counter-verify/default` — exit 0; 13 configurations (1×1, 2×2, 2×3, 4×4 with seeds 17/73/341, plus K-budget case).
- W4 mode 2 compile and simulation: exact argument arrays and exit codes are in `w4a8_16x32/execution.json`; simulation was `vvp <projection_w4_mode2.vvp> +STIM=<vectors_first_out_ffn3.txt> +STEADY` — compile exit 0, simulation exit 0.

Full tool output, generated executable, selected stimulus, source hashes, and manifests are retained under `build/tests/reports/P4-001-20261128-m8-counter-verify/`. No RTL or test source was changed by this verification owner.
