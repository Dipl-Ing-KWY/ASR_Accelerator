# P7-002 linear-pos GEMM candidate r1

- Result: generated offline reference candidate; `deployable=false`; board and RTL not run here.
- Frozen specification: `docs/spec/implementation/M3_FFN_BATCH_CANDIDATE.md`, “173 节点位置投影追加”.
- Source model SHA-256: `68c9c943840f7d9cf3e8a4970ba50f404feb5277f611fa82b7e72267786fa84a`.
- Inventory SHA-256: `0a2e498cda580b5c0a6a3f48b2dbb70d5c2f330bd43c09f47401721a92347f06`.
- Generator SHA-256: `065173cf59f92acf4bb838332ecf430ecec81bf252ed242bb4ade6f62f2ee429`.
- Candidate: `build/tests/linear-pos-gemm-candidate-r1/manifest.json` (SHA-256 `f0e53587959d425fa9147d675a119dda007b7cab4a70ec51dffb975550ecddda`).
- Scope/mode: `opt_in_linear_pos_gemm_candidate` / `linear_pos`; projections `173`; work rows `8696`; control profile rows `8696`.
- M6 BUILD_ID/CONFIG_ID: `0xF600000A` / `0xF600030A`.
- Added IDs 162–173: /linear_pos/MatMul_quant, /linear_pos_1/MatMul_quant, /linear_pos_10/MatMul_quant, /linear_pos_11/MatMul_quant, /linear_pos_2/MatMul_quant, /linear_pos_3/MatMul_quant, /linear_pos_4/MatMul_quant, /linear_pos_5/MatMul_quant, /linear_pos_6/MatMul_quant, /linear_pos_7/MatMul_quant, /linear_pos_8/MatMul_quant, /linear_pos_9/MatMul_quant.
- Added shape tuples (A M×K, N): `M319/K48/N16, M319/K48/N16, M159/K48/N16, M159/K48/N16, M159/K48/N16, M159/K48/N16, M79/K48/N16, M79/K48/N16, M39/K48/N32, M39/K48/N32, M79/K48/N16, M79/K48/N16`.
- First 161 equality against `build/tests/expanded-gemm-candidate-r2`: `True`. Equality compares manifest block records, all schedules, input packet files, output packet files and capture arrays. Details: `reports/P7-002/20261126-linear-pos-gemm-candidate-r1/prefix_161_equality.json`.
- Generation command exited 0. Full command logs: `generation-attempt-2.log`; initial invalid-path attempt preserved in `generation.log`. The first attempt used a non-existent model directory and stopped before output creation.
- Generation log path: `reports/P7-002/20261126-linear-pos-gemm-candidate-r1/`.
- Not run: independent checker, host ORT integration, RTL and board tests; parent owns the checker/host-test handoff.
