# V05-04 §7 independent acceptance criteria

## Bound source and evidence

- Tested source snapshot: detached worktree `build/v05-04-work`, commit
  `4f3025799544900022f6c38c9523c648c648a224`.
- Requirement/test scope: V05-04 §7; trace to `T-MODEL-02`, `T-DATA-01/02`,
  `T-COMPUTE-01`, and `M00-TM-007`. Host reference covers bytes/INT32. RTL
  integration must also show cancel/fault input drain with no new output,
  quiescent/reset recovery, and stale-generation/group containment. It does not
  claim synthesis, route, board, or performance portions.
- Frozen behavior: `docs/ACCELERATOR_THROUGHPUT_OPTIMIZATION_PLAN.md` §8; U4
  independent arithmetic precedent `reports/P4-003/20261201-u4-int8/summary.md`
  and `raw/ab_reuse_oracle.py`; prior A-cache retirement/invalidation contract
  `reports/P4-003/20261129-throughput-t5-20261128T235649Z/contract.md` §§4–6.
- Independent source data: U0a/U2 fixture archive
  `reports/P7-001/20261201-u2-t5-byte-02/` (`p1.a.bin`, `p1.b.bin`, `p1.za.txt`,
  `p2.*`) plus frozen `oracle/golden.bin` and `oracle/ledger.json`. The checker
  reads raw arrays and recomputes all expected tiles with NumPy INT64. It does
  not use candidate packets or RTL results to derive expected values.

## Pass conditions

1. Parse each 32-byte packet header as `<4sBBBBHHHHIIQ`; require magic `ASR4`,
   version 1, projection 1/2, group 0/1, frozen dynamic Za, K 2432/640,
   first N 0/6, N count 6, flags 1 only for group 0, selector
   `0x80000020 + (projection-1)*2 + group`, exact payload byte count, and a
   nonzero generation bound to the trusted projection job. Group 0 and group 1
   for a projection carry the same job generation.
2. Compare packet payload bytes exactly. Group 0 is the two A panels (M0 then
   M1, U8 row-major K) followed by its six B panels; group 1 has its six B
   panels only. Each B panel is K-major with 16 signed INT8 lanes per K row.
   Expected raw packet lengths: 311328, 233504, 81952, 61472 bytes; aggregate
   688256 bytes including the four headers (688128 bytes payload).
3. Independently compute `(A - Za) @ B` in INT64, prove each tile fits INT32,
   and compare every tile to the frozen U0a golden. Expected output order for
   each group is N-major, with M0 then M1 for each N tile. Compare each of 4 RX
   streams byte-for-byte, exactly 12 INT32 tiles / 12,288 bytes per stream and
   48 tiles / 49,152 bytes total. Header does not supply RX count; count follows
   the frozen fixed table.
4. Model cache publication only after successful group-0 retirement. Group 1
   may reuse A only with the same trusted generation. A different generation,
   unsuccessful group-0 retirement, job end, cancel, reset, fault, rebind, or
   cross-projection generation must not allow stale A reuse. This is a host
   lifecycle-model check, not evidence that RTL or M5 implements the guard.
5. In stalled RTL replay, an injected cancel/fault keeps external AXIS input
   ready high to consume and discard remaining accepted DMA bytes; no new
   output is created after cancellation, and terminal quiescent is delayed until
   local in-flight work is contained. Reset must recover to a fresh accepted
   group. Wrong generation, malformed KEEP, naked group 1 and repeated group 1
   must remain contained. This test is specific to the captured scenario and
   does not close the full M00-TM-007 matrix.

## Status vocabulary

The checker result reports HOST_REFERENCE as PASS or FAIL. RTL, SYNTH, ROUTE,
BOARD, and PERF remain NOT_RUN here, and all current U4 profiles are
`deployable=false`. Keep complete stdout/stderr and the generated JSON under
`reports/P4-003/20261202-v05-04-u4/raw/`.
