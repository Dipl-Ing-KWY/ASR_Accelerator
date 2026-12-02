# W0 event window and board measurement procedure

Run the full real OUT/FFN3 fixture with the experimental 64-bit path and behavioral transport:

    python scripts/verification/run_matrix_raw_loader.py --sim verilator --private-c

Each histogram edge samples accepted read payload, M8 MAC vector and write payload (mask 4/2/1), from the edge after START through first sampled DONE inclusive. A zero bin counts edges with none of these handshakes; compute drain, command and status processing can still be active. The monitor reconciles totals to independent payload, vector and elapsed-cycle counts. A deterministic write sink stall, held vector and 32-cycle delayed final response exercise blocked counters. Status wait counts ready cycles without a response. The simulation does not model DDR.

|Node|Cycles|Read beats|MAC vectors|Write beats|Read+MAC|MAC+write|Read+write|Read/MAC/write stalled cycles|Write status wait|
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|OUT|138110|68096|58368|3072|0|72|57|0/26/393|420|
|FFN3|44728|17920|15360|3072|0|72|56|0/26/391|420|

Neither run saw triple overlap. Each used 390 S2MM commands (378 full 64 B, 12 short page fragments). The logical MAC count of 73728 across both nodes matches the archived legacy U3 replay, which took 183288 M6 cycles without injected stalls and 188518 with its fixed stalls. W0 sampled 182838 cycles with a different transport, stall pattern and terminal boundary. These observations provide a work-count cross-check. A paired latency ratio needs identical windows and pacing. [Legacy evidence](../20261202-v05-05-pipeline/summary.md)

The input OOC consumes 47 of the device's 140 equivalent BRAM tiles. The remaining 93 before integration also serve M8, DMA, audio and other logic. Duplicating the same B mapping would provision roughly 15 more equivalents, subject to synthesis. Keep single B pending integrated headroom and a measured overlap benefit.

## Paired board capture (pending integration)

1. Obtain a matched routed experimental bitstream, kernel/module and driver with validated private-C/IRQ retirement; retain a bootable legacy image. Record board/DDR, artifacts and fixture hashes, HP mapping, clock readback, audio state and routed utilization/timing. Record the exact counter capture mechanism (ILA/APM or implemented counters); this simulation monitor has no MMIO registers.
2. For each profile separately replay the same OUT/FFN3, raw inputs, Za and golden. Hold CPU governor, warmup, resident B state, clock, audio traffic and sample count fixed. Keep cold B preparation separate. If legacy splits a projection, include all packet groups and inter-group gaps in the projection window.
3. Trigger the hardware trace at first accepted START and stop after final successful input and write retirement; record software submit-to-IRQ and complete ORT wall time separately. Capture HP AR/AW length, size, R/W strobes or valid bytes, last beats, B responses, outstanding depth, idle and valid-without-ready cycles per direction. Sample MAC and write/read handshakes on the same clock or align domains by timestamps. Verify complete capture, byte ledger, terminal count and all 6144 C words for each projection before using timings.
4. Derive HP payload GB/s from observed bytes divided by measured wall seconds and 1e9. Preserve per-port read/write and overlapping windows; report repeated paired full-op and ASR measurements plus CPU_ONLY baseline. If captures or board identity are missing, leave BOARD/PERF pending. Keep W1–W3 candidates gated on this attribution.
