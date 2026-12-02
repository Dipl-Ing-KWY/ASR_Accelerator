# T1 M8 Control Localization Implementation Note

Task ID: T1 (P4-001)
Status: implementation snapshot ready; independent functional/edge replay and OOC route are not run here.

## Identity

- Plan commit: `991af3d7bc8865ea46f7a1d227a4ef09f8a557be`
- Plan blob (`docs/ACCELERATOR_THROUGHPUT_OPTIMIZATION_PLAN.md`): `d16cc80c7d20c565d41d3bc00698d5eaa04b64f8`
- Frozen RTL ancestor: `f31900ec87253cde0116c096d45abaf54305257a`
- Worktree base / task packet commit: `736b404f9651495d10f4a63f62b5924e3900dec8`
- M8 W4 spec blob at f319: `a620cf8bfdbd51c6b9332e9d5cbc1527b9cb3824`
- M8 prototype spec blob at f319: `95316850d87dac43023cc1a49203686a56fdb57a`

## Changes

- Added top-level generics `W4_CTRL_BANK_ROWS=4` and `W4_CTRL_BANK_COLS=8`, passed as array `CTRL_BANK_ROWS/COLS`.
- For the 16x32 candidate this creates a 4x4 bank grid. Each bank controls at most 32 accumulator registers (4 rows by 8 columns).
- Accumulator clear, row/column masks, valid, same-edge flush suppression, and final accumulator CE are evaluated within `m8_w4_accum_bank`. `keep_hierarchy` preserves bank boundaries, and `keep` on bank-local `accum_valid` prevents identical valid flops from being merged for the registered-contribution candidate.
- The contribution register and contribution-valid register remain one stage each, now local to the bank. This preserves the existing W4 D3 latency. Existing top-level identity/fault checks, central sticky fault and handshake behavior are retained.
- DSP mapping attributes are computed from global row/column indices in each local bank to preserve the previous DSP-row and pair-DSP mapping.
- Default generics do not change; W8/prototype array path remains separate.

## Snapshot hashes before commit

- `compute_engine_top.sv` SHA-256: `689586091e4bbb5fbda13d21f5bcc895a10a70806ff6f78f6ca016767b0c905f`
- `m8_w4_broadcast_array.sv` SHA-256: `515941f22e0cd0f6abe9089985420dbd05e91efacfacc30dc6e8bfdecd77f47`

## Checks executed

- Working directory: `D:/Github_Project/ASR_Accelerator-throughput-20261128T235649Z-t1`
- `iverilog -g2012 -s t1_elab -o NUL reports/P4-001/20261129-throughput-t1-20261128T235649Z/raw/t1_elab.sv pl/rtl/compute/compute_engine_top.sv pl/rtl/compute/systolic_array.sv pl/rtl/compute/m8_w4_broadcast_array.sv`
- Exit code: 0 (Icarus Verilog 12.0).
- Harness elaborated: 16x32, K slice 64 / total K 4096, ACC_WIDTH 32, DSP_MAPPING="yes", DSP_ROWS=12, WEIGHT_MODE=2, W4_EXTRA_PIPELINE=1, W4_TILE_PIPELINE=1, bank 4x8; also W4 mode 1, default prototype and default parameter instances.
- `git -c core.whitespace=cr-at-eol diff --check`: pass. The source files retain their baseline CRLF line endings.
- Complete compiler output: `raw/compile_iverilog.log`; harness: `raw/t1_elab.sv`.

## Not run / limitations

- No independent integer replay or boundary-edge oracle was run by the implementation owner; this remains with the separate verifier/root replay.
- No Vivado synthesis, OOC placement/routing, path replication inspection, or WNS/TNS/WHS/THS check was run here. The parent agent owns the same-constraint OOC comparison and must inspect the post-synthesis netlist to confirm bank/valid replication survived optimization.
- No board or end-to-end test was run.
- Existing Issues #17/#18 remain open; this note does not claim timing closure or close them.
