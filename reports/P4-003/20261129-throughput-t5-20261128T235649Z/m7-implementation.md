# T5 M7 A-panel implementation

- Frozen contract: `reports/P4-003/20261129-throughput-t5-20261128T235649Z/contract.md`, commit `20590b287765b00444b7d02b79ebb1728b05eff0`.
- Base is T3 `7bb6136512ad5eab55f2d5e1f4cc0ed5b0467b57`; implementation worktree is the T5 isolated branch.
- Owned RTL: `m7_projection_feed_overlap.sv` and new `m7_a_panel_cache.sv`. `operand_reader.sv` and `tile_ram.sv` are unchanged.

## M7 contract and behavior

The feeder has opt-in parameter `T5_PANEL_CACHE=0` by default and accepts the confirmed `panel_*` inputs: cache command, 64-bit job generation, 8-bit block/shape, job-last, retirement pulse/tag, and invalidation pulse. T5 admits only the fixed 16x16 profile rows: block 1/K2432 or block 2/K640, shape 1, m0 in {0,16}, n0 in [0,176] step 16, 16x16 valid extent, nonzero generation, FILL at n0=0, HIT elsewhere, and job-last only at m0=16/n0=176.

`m7_a_panel_cache` contains sixteen synchronous 64-bit row banks, each 304 words deep. A FILL writes accepted A beats to row `t[6:3]`, word address `8*slice_id+t[2:0]`. FILL computes from each completed panel slice while subsequent slices may write different addresses. HIT verifies the committed static key at work acceptance and checks Za on PARAM before B acceptance/read/compute. HIT consumes no A beats and never asserts A write. Both modes use the existing two-page B banks and reader credits.

The committed key covers G, block, shape, m0, m_valid, total K and Za; fixed T5 profile/layout and A arithmetic fields are compile-time identity. FILL revokes the old key at accepted start; only valid PARAM plus normal M7 response consumption and matching `panel_retire_ok/tag` can publish it. HIT retirement preserves it; matching job-last retirement clears it. Reset, cancel, fault, active invalidation and malformed input clear pending/committed metadata. `work_ready` waits for the old owner to retire, while quiescent may assert after data-path drain during that metadata wait.

The M7 wrapper must wire the confirmed `panel_*` signals to this feeder. New source dependency `m7_a_panel_cache.sv` must be included in the T5 compile/filelist. M6 remains responsible for full-width ROM validation before its 8-bit block/shape values reach M7.

## Checks and evidence

Icarus Verilog 12.0 compile-only elaboration passed (exit 0) for default W8 8x8, T3 W8 16x16, T5 panel 16x16, and serial feeder compatibility. The constants fixture is `raw/m7_compile_constants_stub.sv` and uses TILE_K=64; it is a compile fixture, not the generated T5 package. Logs and exact commands/input hashes are in `raw/m7-compile-*.log`, `raw/m7-iverilog-version.log`, and `raw/m7-compile-manifest.json`. Icarus emitted the existing constant-select notices from `operand_reader.sv`; no elaboration errors occurred. `git diff --check` passed.

The implementation agent did not run functional replay or synthesis. Main Agent reported an early integrated XSim run across 48 jobs with 1,278,336 TX bytes and 195,696 cycles; use the separately captured integration evidence for acceptance. Physical BRAM/LUT mapping and 100 MHz timing remain synthesis/implementation checks.

## Cross-module stop-edge constraint

`panel_invalidate` is the M6 independent ABORT/rebind/STOPPING cancel request, not a combinational derivative of `error_set` generated while M6 validates M7's terminal response. M6 clears its job generation on `error_set` and must suppress `done_set` on that same edge. Active M6 errors/ABORT use the independent coordinated cancel path. The M7 feeder's AXIS ready/count observation and successful response path have no dependency on an M6 response-derived error signal; M7-detected input/response faults still suppress its own writes/progress on the observed edge and invalidate locally.
