# T4 M7 implementation record

- Frozen contract: `reports/P4-003/20261129-throughput-t4-20261128T235649Z/contract.md` at `65048e44204a50f95cd0ffebe012c4041f1e1d87`.
- Worktree/branch: `ASR_Accelerator-throughput-20261128T235649Z-t4` / `codex/throughput-t4-20261128T235649Z`.
- Scope: overlap feeder and shared operand reader. `tile_ram.sv` is unchanged; the dual-bank overlap RAM handles the compact B mapping.

## RTL changes

- Added `W4_COMPACT` parameter, default `0`, to the overlap feeder, its private dual-bank RAM, and `operand_reader`. W8 8x8 remains the default; T3 W8 16x16 retains two 64-bit B groups per q and byte forwarding.
- For compact 16x32, A remains 128 beats per K64 slice. B uses two 64-bit beats per q, or 128 beats per slice. Two groups store 16 compact bytes/q across both banks, totaling 2,048 B of B storage; A also uses 2,048 B across two banks.
- The reader maps low/even then high/odd nibbles to columns 0..31 and sign-extends each 4-bit two's-complement value to the existing 8-bit M8 lane. Existing `m_valid`/`n_valid` masking remains in effect; compact mode with any geometry other than 16x32 faults on work acceptance.
- Existing ports and W8 packet behavior remain unchanged. `m7_projection_work` selects the mode with its existing `W4_COMPACT` parameter and passes it into the overlap feeder.

## Checks

Icarus Verilog 12.0 compile-only elaboration returned exit code 0 for default W8 8x8, T3 W8 16x16, W4 compact 16x32, and serial W8 reader compatibility. Logs are `raw/m7-compile-*.log`; exact commands, fixture identity and SHA-256 values are recorded in `raw/m7-compile-manifest.json`. The constants fixture is `raw/m7_compile_constants_stub.sv` and fixes `TILE_K=64`; it is not a generated T4 model package. Icarus emitted existing `constant selects in always_*` notices from the reader, with no elaboration errors. `git diff --check` passed.

No functional replay, synthesis, or timing run was performed by the implementation agent. The independent verifier owns full packet/nibble/Golden, fault/cancel, and W8 regression checks on the bound snapshot.

Compact B nibble indexing uses the 128-bit concatenated read word directly (i*4), so columns 15 and 16 naturally cross from the low 64-bit group to the high group. RAM and reader derived widths are localparams in their parameter-port lists; only M_ROWS, N_COLS, and W4_COMPACT remain configurable.
