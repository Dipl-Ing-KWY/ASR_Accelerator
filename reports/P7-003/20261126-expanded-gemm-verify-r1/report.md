# P7-003 FFN batch verification

Task status: DONE (offline host reference + Icarus RTL scope)

Verified code commit: `4567f8445b740a1f478ff5e1fb00f9f2467aa7fc`
Source model SHA-256: `68c9c943840f7d9cf3e8a4970ba50f404feb5277f611fa82b7e72267786fa84a`
Capacity inventory SHA-256: `0a2e498cda580b5c0a6a3f48b2dbb70d5c2f330bd43c09f47401721a92347f06`
Candidate manifest SHA-256: `62722a9c9ad92bb53fd366ade20d16d015cfb800b13440bea7ec2b189ee24370`
Independent INT64 / packet / M6 work-table check: **PASS** (161 nodes, 8256 work records, 45,646,336 TX payload bytes, 46,108,672 TX staging bytes)
M6/M7/M8 Icarus representatives: **PASS** (39 valid cases; each of the 38 distinct M/K/N shapes, same-shape distinct IDs, M=4 if present, and invalid ID)
Host full graph ORT comparison: NOT_RUN by this verification task; separately owned by main Agent.
Board DMA, Vivado synthesis and end-to-end performance: NOT_RUN.
Icarus `$readmemh` short-file warnings are recorded verbatim in `simulation.log`; the fixture arrays are fixed-size and all addressed bytes are independently range-checked before simulation. Any zero-fill warning is benign only because the initialized prefix is the complete referenced fixture range.

Full evidence is in `result.json`, `compile.log`, `simulation.log`, `profile_generation.log`, `packet.hex`, `gold.hex` and `cases.txt`. Exact tool commands, exit codes, stdout and source/spec hashes are recorded in `result.json`.
