# P7-003 FFN batch verification

Task status: DONE (offline host reference + Icarus RTL scope)

Verified code commit: `4567f8445b740a1f478ff5e1fb00f9f2467aa7fc`
Source model SHA-256: `68c9c943840f7d9cf3e8a4970ba50f404feb5277f611fa82b7e72267786fa84a`
Candidate manifest SHA-256: `911ee72243606b2c3542f74b2018d118022406638478d8be034d874ec5d4c7f4`
Independent INT64 / packet / M6 work-table check: **PASS** (37 nodes, 2016 work records, 24,985,344 TX payload bytes, 25,098,240 TX staging bytes)
M6/M7/M8 Icarus representatives: **PASS** (14 cases; each of the 13 distinct M/K/N shapes, same-shape distinct IDs, M=4 if present, and invalid ID)
Host full graph ORT comparison: NOT_RUN by this verification task; separately owned by main Agent.
Board DMA, Vivado synthesis and end-to-end performance: NOT_RUN.
Icarus emitted benign `$readmemh` short-file range warnings because the TB arrays are statically sized; every referenced fixture index was in range and all 14 cases passed.
Earlier attempt evidence: `../20261126-ffn-batch-verify-r2/compile.log` records the first compile omitting the P1-006 reference package; corrected source order/package inclusion is in the passing run. The default Python environment probe is `../20261126-ffn-batch-verify-default-python.log`.

Full evidence is in `result.json`, `compile.log`, `simulation.log`, `profile_generation.log`, `packet.hex`, `gold.hex` and `cases.txt`. Exact tool commands, exit codes, stdout and source/spec hashes are recorded in `result.json`.
