# P4-001 M8 16×32 W4A8 full-work verification

Status: **PASS with a testbench guard limitation documented**  
Verified snapshot: commit `caa2be75ad100b649bf1adc4e7013982e204c8c3`; the four RTL/build SHA-256 values match `reports/P4-001/20261128-m8-clock160/raw/optimized/inputs.json`.

## Independent reference and coverage

- Used `scripts/verification/run_m8_w4a8.py` with the existing M3 PC Python environment, frozen original ONNX, P1-005 activation capture, logical work table, and arithmetic record. Generated all four frozen corner works: work 0/1 for `/out/MatMul_quant`, work 2/3 for `/feed_forward3/out_proj/MatMul_quant`.
- All 4 works are 16×32, each has 512 output elements: 2,048 exact element comparisons total. Generated `vectors.txt` is byte-identical to the prior frozen vector file (SHA-256 `aa8aeffbadaf343ab35d11008e5625f5754486eae89a40645b29ae0dbf566071`). Nibble pack/unpack roundtrip passed. Pair helper exhaustive check passed 130,816 cases.
- DUT configuration: `WEIGHT_MODE=2`, `DSP_ROWS=12`, `MAC_PIPELINE=1`, `BROADCAST_OPERANDS=1`, `MAX_SLICE_K=64`, `MAX_TOTAL_K=4096`, `ACC_WIDTH=32`. Slice counts: 38, 38, 10, 10.
- Testbench edge checks include exact signed output value, tag, row-major coordinates, `last`, each result handshake, result payload stability under stall, and response only after final result. No RTL source changed during either replay; post-run OOC input hashes still match.

## Results

| Run | Work 0 | Work 1 | Work 2 | Work 3 | Total cycles | Result |
|---|---:|---:|---:|---:|---:|---|
| Steady (`+STEADY`) | 3,247 | 3,248 | 1,232 | 1,232 | 8,959 | PASS, matches prior baseline |
| Deterministic backpressure (ready 1/4 cycles) | 7,366 | 7,367 | 3,447 | 3,447 | 21,627 | PASS with testbench copy timeout 3,000 |

The repository testbench originally times out at `seen=500` in work 0 under the same 1/4 ready cadence: its result loop allowed 2,000 cycles, which can accept at most 500 outputs. A 16×32 result tile needs 512 handshakes, at a minimum 2,048 cycles under that cadence, plus alignment. This is a testbench guard failure, not a DUT mismatch. To retain the scenario and all assertions, the stress rerun used a build-only testbench copy with just that guard changed from 2,000 to 3,000. Original and corrected logs are retained separately.

## Commands and acceptance status

- `python scripts/verification/run_m8_w4a8.py ...` with system Python: **BLOCKED**, missing `onnx`; no source change.
- Same runner under `build/host/m3_pc_venv/Scripts/python.exe`: independent oracle, vectors, nibble roundtrip, and exhaustive helper completed; the long helper phase produced helper/vector/compile artifacts, then the runner invocation was interrupted before its own RTL run completed; simulation was run directly using its generated artifacts.
- RTL mode 2 steady: **PASS**. Periodic result backpressure: original testbench **FAIL due guard**, corrected build-only guard copy **PASS**.
- Synthesis and board: **N/A** for this behavioral run. Existing 160 MHz OOC synthesis remains a separate report.

Full compiler, exhaustive helper, steady/stress logs, generated vectors and packed weight files, executables, hashes, snapshot metadata, exact commands, and acceptance ledger are in this directory. See `result.json` for the machine-readable record.

