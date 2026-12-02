# T3 implementation record

- Task packet: `reports/P4-001/20261129-throughput-t0a-20261128T235649Z/T3.md`
- Frozen plan: `docs/ACCELERATOR_THROUGHPUT_OPTIMIZATION_PLAN.md` §8 at `991af3d7bc8865ea46f7a1d227a4ef09f8a557be`
- Implementation base: `736b404f9651495d10f4a63f62b5924e3900dec8` (task baseline references RTL identity `f31900ec87253cde0116c096d45abaf54305257a`)
- Branch/worktree: `codex/throughput-t3-20261128T235649Z` / `ASR_Accelerator-throughput-20261128T235649Z-t3`

## Changes

- `pl/rtl/dataflow/m7_projection_feed_overlap.sv`: added `M_ROWS`/`N_COLS` parameters (default to shared package dimensions), parameterized the A/B beat counts and write address width, widened the output vectors, and expanded the two-bank storage mapping. With 16x16, A occupies 16 rows × 8 words × 2 banks × 8 bytes = 2,048 bytes; B occupies 2 column groups × 64 words × 2 banks × 8 bytes = 2,048 bytes. AXIS stays 64-bit with the frozen W8 row-major A and K-major B bytes. Tile/MAC issue and synchronous reader activity are suppressed on a same-edge stop/error; accepted bad response or malformed input enters stop, with RAM writes gated off.
- `pl/rtl/dataflow/operand_reader.sv`: parameterized M/N vector and FIFO widths while retaining the legacy 128-bit B RAM-read port for 8x8 compatibility.
- `tile_ram.sv` remains unchanged; the overlap feeder has separate page-addressed storage to preserve serial RAM behavior.

## Checks

Icarus Verilog 12.0 compile-only checks returned exit code 0 for: default 8x8 overlap feeder, explicit 16x16 overlap feeder, and the serial feeder using the shared reader. The compile used the minimal constants package at `raw/compile_constants_stub.sv`, with `TILE_K=64`; it was only a syntax/elaboration fixture, not the frozen model package. Icarus emitted its known `constant selects in always_* processes are not currently supported` notices from the reader; there were no elaboration errors or port truncation warnings.

The complete command outputs and exact commands/input hashes are in `raw/compile-8x8.log`, `raw/compile-16x16.log`, `raw/compile-serial.log`, `raw/iverilog-version.log`, and `raw/compile_manifest.json`. `git diff --check` passed. No full 48-work simulation, synthesis, placement, or timing run was performed in this implementation task.

## Handoff

The overlap feeder defaults remain 8x8. The integration owner must select `.M_ROWS(16), .N_COLS(16)` for the 16x16 candidate; the root integration change passes `TILE_M/TILE_N`. The independent T3 replay remains the functional authority for package bytes, all 48 Golden outputs, stress behavior, and cycle comparison.

## Focused B-bank address fix

The independent T3 replay found bank 0 matched while bank 1 B reads returned X. Root cause: the quotient in `{wr_bank, wr_index / B_WORDS_PER_K}` was 32 bits, placing `wr_bank` at bit 32 instead of bit 6. The write address now uses an explicit `$clog2(TILE_K)`-bit `b_wr_k_index` before concatenation. The pre-fix failure log is `focused-run/focused-simulation.log`.

After the fix, compile-only checks again passed for overlap 8x8, overlap 16x16 and the serial feeder (exit 0 each). Icarus emitted its existing constant-select notices from `operand_reader.sv`; no elaboration errors occurred. Fresh outputs and SHA-256 values are in `raw/focused-compile-*.log` and `raw/focused-compile-manifest.json`. Functional replay was not rerun by the implementation agent; the independent verifier owns that rerun.
