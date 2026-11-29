# T2 implementation note

- Task/package: T2, reports/P4-001/20261129-throughput-t2-20261128T235649Z/task.md.
- Fixed plan: commit 991af3d7bc8865ea46f7a1d227a4ef09f8a557be, blob d16cc80c7d20c565d41d3bc00698d5eaa04b64f8, section 7.
- Base RTL identity: commit f31900ec87253cde0116c096d45abaf54305257a, file blob 82673356b6a3a04b68fa7794b9294a40c67e6335.
- Branch/worktree: codex/throughput-t2-20261128T235649Z, D:\Github_Project\ASR_Accelerator-throughput-20261128T235649Z-t2.
- Writable implementation scope: pl/rtl/compute/m8_w4_broadcast_array.sv; this note and raw check log are task evidence.
- Modified RTL blob: 45d5a44c030d4a7d2b84b7a39607093ce108123a; patch hash (source diff): 959a25a520346cadab2a0c81354fba1d9fdb957c.

## Change

Added NARROW_ACC (default 0) and MAX_TOTAL_K (default 4096) to the W4 leaf. The accumulator uses signed 24-bit storage only when narrowing is explicitly enabled, 0 < MAX_TOTAL_K <= 4096, and external ACC_WIDTH == 32. Otherwise the original ACC_WIDTH storage path is retained. The accumulator output assignment sign extends the internal signed value to the external bus width. Product width/precision, W4 lane count, valid pipeline, masks, reset/clear, and same-edge flush logic were not changed. No W8 module or top-level parameter plumbing was edited.

The bound follows the frozen W4 centered-A × signed-4-bit range: each contribution magnitude is at most 255 × 8 = 2040; for 4096 valid K steps the bound is 8,355,840 < 2^23.

## Checks

- Tool: Icarus Verilog 12.0 (devel).
- Default elaboration: PASS, exit 0.
- Opt-in at K bound 4096 with 32-bit external width: PASS, exit 0.
- Opt-in at K bound 4097 with 32-bit external width (fallback elaboration): PASS, exit 0.
- Opt-in at K bound 4096 with 40-bit external width (fallback elaboration): PASS, exit 0.
- Full command transcript: reports/P4-001/20261129-throughput-t2-20261128T235649Z/raw/implementation-check.log.

## Gate status

- HOST: N/A.
- RTL: NOT_RUN (elaboration sanity only; no functional simulation).
- SYNTH: NOT_RUN.
- ROUTE: NOT_RUN.
- BOARD: NOT_RUN.
- PERF: NOT_RUN.
- QUALITY: NOT_RUN.

No upgrade condition was encountered. The parent integration owner must plumb the W4 opt-in and bound to this leaf, and the independent verification/PPA work remains outstanding. This candidate is not deployment-enabled by this change.
- Whitespace validation (git diff --check): PASS, exit 0.
