# T4 Compact W4 RTL Validation

## Snapshot and independent fixtures

- Frozen integrated product snapshot: `8d4454f262719c0b3d2c1a44793064d6aff89480`.
- Simulations ran while repository `HEAD` was `ba222d50c8497de62ddf8698d324c20c1edbaa91`, a report/evidence-only descendant. `git diff 8d4454f..ba222d5 -- pl/rtl` is empty; the compiled product RTL files are hash-bound in each `raw/xsim-w4-*/execution.json`.
- Frozen contract: `reports/P4-003/20261129-throughput-t4-20261128T235649Z/contract.md`, approved T4 compact W4 work replay.
- Independent source inputs: `build/t4-compact-oracle-r2/input.bin`, SHA-256 `5ac0154171ae112679e74d5bbb983e8389c402ac433d29d8523b1256a7b93fc7`.
- Independent INT32 output oracle: `build/t4-compact-oracle-r2/golden.bin`, SHA-256 `8951491d2d7bed6009382d3082fce97266b096d65c0d5dc55e4c70251f4aeb26`.
- Frozen work ledger: `build/t4-compact-oracle-r2/ledger.json`, SHA-256 `8473e4afcef1ec01aa7837203b2499c57899788d52b71f45093e612b1d3782e7`.
- Generated constants: `build/t4-product-final/generated/p1006_reference_constants.sv`, SHA-256 `b23a424e2861aac87b710469a9baaac994e87377374b1eda1dc45ef697462b2f`.
- The testbench instantiates `m7_projection_work` with `W4_COMPACT=1`. This exercises the actual M7 compact packet parser, overlap feeder, 16×32 M8 W4 candidate, result store, and AXIS packer. M6 AXI-Lite selection/length, malformed packet recovery, and integrated cancel checks are tracked in the parent-owned M6 evidence.

## Results

| Test | Status | Evidence |
|---|---|---|
| Independent fixture SHA/length checks | PASS | Runner verifies the frozen input and golden hashes before constructing simulator files. |
| 24 real works, steady source/sink | PASS | 12 OUT works (K=2432) and 12 FFN3 works (K=640); every output beat matched the independent golden; 180,048 cycles; TX 1,179,840 B; RX 49,152 B. |
| 24 real works, stress source/sink | PASS | Same 24 works and exact output; 198,396 cycles; 3,048 source-idle bubbles and 15,300 output-stall cycles; TX/RX totals unchanged. |
| Directed compact W4 tail | PASS | Synthetic K=65 as 64+1, M=5, N=31, Za=123; 4,104 input bytes and 620 output bytes. Covers odd effective N, the odd 155-word output tail (`TKEEP=0x0f`, final `TLAST`), and W4 codes −8/+7. All 78 output beats matched the independently generated integer golden. |
| Per-work protocol and accounting | PASS | Every real work reports exact input bytes, output bytes, K MAC handshakes, row-major golden output, and retirement/quiescent state. Output payload stability and TKEEP/TLAST are checked at every accepted output beat. |
| T4 M6 control plane / malformed packet / cancel recovery | NOT_RUN in this work package | Parent-owned XSim evidence is in `raw/m6-core/`; this bench targets the M7/M8 compact work boundary. |
| Board, route, and deployment | NOT_RUN | Outside this functional RTL run. The W4 profile remains `deployable=false`. |

## Per-work and raw evidence

The complete per-work byte/cycle/stall ledger is [per_work_ledger.csv](raw/per_work_ledger.csv) (49 rows covering steady, stress, and directed runs). XSim stdout and full compile/elaboration/simulation commands are retained in each run directory:

- [Steady 24-work run](raw/xsim-w4-normal-r6/simulation.stdout.log) · [execution manifest](raw/xsim-w4-normal-r6/execution.json)
- [Stress 24-work run](raw/xsim-w4-stress-r2/simulation.stdout.log) · [execution manifest](raw/xsim-w4-stress-r2/execution.json)
- [K65/N31 directed run](raw/xsim-w4-directed-r1/simulation.stdout.log) · [execution manifest](raw/xsim-w4-directed-r1/execution.json)

Each manifest records the exact `xvlog`, `xelab`, and `xsim` command lines, working directory, per-command exit code, fixture hash, generated constants hash, and source file hashes. All canonical commands exited 0 and each simulation log ends with `$finish`.

## Reproduction commands

Working directory: `D:\Github_Project\ASR_Accelerator-throughput-20261128T235649Z-t4`.

```powershell
python scripts/verification/run_t4_compact_xsim.py --source-root . --input build/t4-compact-oracle-r2/input.bin --golden build/t4-compact-oracle-r2/golden.bin --ledger build/t4-compact-oracle-r2/ledger.json --constants build/t4-product-final/generated/p1006_reference_constants.sv --out reports/P4-003/20261129-throughput-t4-20261128T235649Z/raw/xsim-w4-normal-r6
python scripts/verification/run_t4_compact_xsim.py --source-root . --input build/t4-compact-oracle-r2/input.bin --golden build/t4-compact-oracle-r2/golden.bin --ledger build/t4-compact-oracle-r2/ledger.json --constants build/t4-product-final/generated/p1006_reference_constants.sv --out reports/P4-003/20261129-throughput-t4-20261128T235649Z/raw/xsim-w4-stress-r2 --stress
python scripts/verification/run_t4_compact_xsim.py --source-root . --input build/t4-compact-oracle-r2/input.bin --golden build/t4-compact-oracle-r2/golden.bin --ledger build/t4-compact-oracle-r2/ledger.json --constants build/t4-product-final/generated/p1006_reference_constants.sv --out reports/P4-003/20261129-throughput-t4-20261128T235649Z/raw/xsim-w4-directed-r1 --directed-only
```

The helper invokes Vivado batch tools through `cmd.exe`; its exact command lines are stored in the manifests to avoid PowerShell argument re-interpretation.

## Scope and diagnosis

No product RTL was changed. Early discarded harness runs exposed ledger-schema assumptions, batch generic/plusarg quoting, and an XSim default-log/stdout collision; the canonical runs above use the corrected runner and clean separate stdout logs. These were runner setup issues, not DUT failures. The independent raw fixture hashes were checked before every run.
