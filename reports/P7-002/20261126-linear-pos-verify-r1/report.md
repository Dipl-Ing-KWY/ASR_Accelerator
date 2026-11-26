# P7-002 linear-pos verification

Task status: DONE (offline host reference + Icarus RTL scope)

Verified code commit: `4567f8445b740a1f478ff5e1fb00f9f2467aa7fc`
Source model SHA-256: `68c9c943840f7d9cf3e8a4970ba50f404feb5277f611fa82b7e72267786fa84a`
Capacity inventory SHA-256: `0a2e498cda580b5c0a6a3f48b2dbb70d5c2f330bd43c09f47401721a92347f06`
Candidate manifest SHA-256: `f0e53587959d425fa9147d675a119dda007b7cab4a70ec51dffb975550ecddda`
Independent INT64 / packet / M6 work-table check: **PASS** (173 nodes, 8696 work records, 46,100,416 TX payload bytes, 46,587,392 TX staging bytes)
M6/M7/M8 Icarus representatives: **PASS** (56 valid cases; each of the 42 distinct M/K/N shapes, same-shape distinct IDs, M=4 if present, and invalid ID)
Host full graph ORT comparison: NOT_RUN by this verification task; separately owned by main Agent.
Board DMA, Vivado synthesis and end-to-end performance: NOT_RUN.
Icarus `$readmemh` short-file warnings are recorded verbatim in `simulation.log`; the fixture arrays are fixed-size and all addressed bytes are independently range-checked before simulation. Any zero-fill warning is benign only because the initialized prefix is the complete referenced fixture range.

Full evidence is in `result.json`, `compile.log`, `simulation.log`, `profile_generation.log`, `packet.hex`, `gold.hex` and `cases.txt`. Exact tool commands, exit codes, stdout and source/spec hashes are recorded in `result.json`.

## Compatibility runs

Existing modes were replayed with the same verifier snapshot and frozen candidate inputs:

- 37-node default: `build/host/m3_pc_venv/Scripts/python.exe scripts/verification/check_ffn_batch.py --candidate-dir build/tests/ffn-batch-candidate-r2 --output-dir reports/P7-002/20261126-linear-pos-verify-r1/compat-37` — PASS, 37 nodes, 2,016 works, 14 RTL cases. Full evidence: [result.json](compat-37/result.json), [compile.log](compat-37/compile.log), [simulation.log](compat-37/simulation.log).
- 161-node expanded: `build/host/m3_pc_venv/Scripts/python.exe scripts/verification/check_ffn_batch.py --expanded --candidate-dir build/tests/expanded-gemm-candidate-r2 --output-dir reports/P7-002/20261126-linear-pos-verify-r1/compat-161` — PASS, 161 nodes, 8,256 works, 39 RTL cases. Full evidence: [result.json](compat-161/result.json), [compile.log](compat-161/compile.log), [simulation.log](compat-161/simulation.log).
