# P7-002 M5 T5 Payload Initialization Optimization — Independent Verification

- Task ID P7-002 / T5 M5 DMA submission CPU cost
- Task status PASS (independent diagnostic board pair)
- Owner Independent verification
- Verification baseline commit `35f81735a2c7ddec330d977da98070dc8cedd48f`
Frozen behavior contract: T5 v1.0, `reports/P4-003/20261129-throughput-t5-20261128T235649Z/contract.md`, SHA-256 `124ae005dc2791a7c742a93fefdfe194149c719956cb99305cbe4918ada3f193`.

## Independent acceptance basis

The comparison holds fixed the T5 panel bitstream, input/firmware/profile hashes, output schedule, and trace mode; it requires different baseline and candidate M5 module hashes. The collection order is interleaved (baseline/candidate, candidate/baseline, baseline/candidate, candidate/baseline); the warm-up run is excluded.

For every output and FFN3 run, the checker requires 24 tags and all per-work records, checks S2MM ARM < M6 START < TX_BEGIN < physical TX_ISSUE, checks nonzero JOB_GEN write/readback, all three completions, 1,024-byte RX, Golden/guards, expected aggregate SHA-256, counter readback, and safe FINAL_STOP. Four lifecycle snapshots must carry one boot UUID and `restore.result` must be exactly `RESTORED_JOINT_IDLE`.

Metrics are deliberately separate:

- Primary optimization metric: per-work `CASE begin_ns → START ns`, including all preceding submit/packing CPU work.
- Physical issue control: `START ns → TX_ISSUE ns`; this must remain nonnegative and ordered, but the payload-init change is not expected to improve it.
- M6 hardware cycles: sum of physical `M6_CYCLES` counters, checked against low/high readback.
- Projection elapsed: first `CASE begin_ns → last M6_CYCLES complete_ns` for each projection. This Linux diagnostic window includes inter-work gaps and is not an M6 cycle count or full Custom Op wall-clock measurement.

The full frozen contract, prior verified T5 single-campaign checker and reference results define the behavior. The new comparator is independent of candidate implementation details except for the predeclared A/B layout and expected run labels.

## Baseline evidence and actual intervals

Three existing actual T5 panel campaigns were parsed independently from `reports/P7-001/20261129-t5-board-integration/raw/t5-ab-01..03/panel-{out,ffn3}/{full,terminal}.log`. All used panel image SHA-256 `64e28eedb0e558ae66a6d48c5a9778e83fdabec1742011e46df351415519988e`, input vector SHA-256 `2176c2434c8b14e48d34334aa19058d78ab954b8b1eb485df8c78f05862abc26`, and baseline driver module SHA-256 `6ab8ee26fded3bc54d8d6b6a3966d3df70689a829f497fe9cb08a63271285e6a`.

| Projection | CASE→START mean per work | START→TX_ISSUE mean per work | M6 cycles (campaigns; mean) | Projection elapsed (campaigns; mean) |
|---|---:|---:|---:|---:|
| OUT | 251,431 ns | 47,029 ns | 202,409 / 202,639 / 202,527; **202,525** | 603,728,568 / 602,664,858 / 602,553,996 ns; **602,982,474 ns** |
| FFN3 | 197,281 ns | 46,761 ns | 108,231 / 109,455 / 109,328; **109,005** | 572,086,020 / 581,027,742 / 579,496,830 ns; **577,536,864 ns** |

Each per-work issue sequence was ordered correctly. The combined projection M6 mean is 311,530 cycles per campaign; the combined projection elapsed mean is 1,180,519,338 ns. These values are diagnostic baselines and are not system-level Custom Op latency.

Raw intervals and every per-work sample are preserved in `raw/baseline-intervals.json`; exact extraction command and complete stdout are in `raw/baseline-extraction.command` and `raw/baseline-extraction.log`. Original complete logs remain in the referenced P7-001 raw evidence paths. This independent parsing confirms expected work completion/Golden/guard/stop records; the prior P7-001 host checker separately checked the same actual snapshots against the frozen 16×16 reference bundle.

## Actual interleaved diagnostic pair

The actual board campaign from the main Agent is at `reports/P7-002/20261129-t5-m5-tx-init/raw/t5-m5-tx-01/`. This checker follows `order.txt` for four formal interleaved baseline/candidate pairs (OUT and FFN3 per pair) and excludes `00-*` warm-up. Both versions used the same panel image SHA-256 `64e28eedb0e558ae66a6d48c5a9778e83fdabec1742011e46df351415519988e`, vector/input SHA-256 `2176c2434c8b14e48d34334aa19058d78ab954b8b1eb485df8c78f05862abc26`, profile, and trace records. Module SHA-256 values are baseline `6ab8ee26fded3bc54d8d6b6a3966d3df70689a829f497fe9cb08a63271285e6a` and candidate `f58e06bc24e396bfa3819f5be79461b27f691c3e4319c3187109e32a37608e7f`. Lifecycle snapshots share a boot UUID and `RESTORED_JOINT_IDLE` passed.

| 指标（4 组配对均值） | Baseline | Candidate | 变化 |
|---|---:|---:|---:|
| `CASE begin → START`，48 works 的每 work 平均 | 222,587 ns | 212,174 ns | **改善 4.68%（−10,413 ns）** |
| `START → physical TX_ISSUE`，每 work 平均 | 47,056 ns | 47,258 ns | +203 ns / 0.43% slower |
| M6 hardware cycles，OUT+FFN3 每 pair | 311,937 | 312,931 | +993 cycles / 0.32% |
| projection elapsed，OUT+FFN3 每 pair | 1,175,807,367 ns | 1,178,953,802 ns | +3,146,435 ns / 0.27% slower |

The targeted pre-START CPU window improved consistently at the aggregate level. The physical START-to-issue control and M6 counters did not improve; the combined projection diagnostic wall window was slightly slower. Therefore the evidence supports a local CPU submission-cost reduction only. It does not establish full projection or end-to-end performance improvement. The separate ioctl-executor A/B result and, if required, full Custom Op measurement remain outside this checker and pending.

## Validation status

| Class | Status | Evidence |
|---|---|---|
| Frozen-spec review / independent timing definitions | PASS | This report; T5 v1.0 §3, §5–6 |
| Independent baseline timing extraction | PASS | `raw/baseline-intervals.json`; three actual campaigns above |
| Candidate A/B run checker implementation | PASS | `tests/dma/board/check_t5_m5_submission_pair.py`, SHA-256 `8a82747ccdec85ee3ac6608875a13469be6703a5da2778d6dc85276636b520f3` |
| Checker Python syntax | PASS | `python -m py_compile tests/dma/board/check_t5_m5_submission_pair.py`; exit 0 |
| Interleaved diagnostic board A/B | PASS | `raw/paired-result.json` and `raw/paired-check.log`; all four pairs, identity/order/three completions/Golden/guards/job generation/final stop and recovery checks passed; command exit 0 |
| Primary local CPU metric | PASS, 4.68% better | Actual campaign values above; M6 and physical issue remain separate controls |
| Full projection elapsed benefit | NOT_MET | Candidate mean is 0.27% slower; diagnostic wall time is not full Custom Op timing |
| Formal task/system optimization conclusion | See [ioctl A/B and remaining gates](../20261129-t5-m5-tx-init/summary.md) | Executor benchmark is reported separately |

The checker writes all per-run timing samples and identities to `raw/paired-result.json`; baseline per-work samples and campaign means are in `raw/baseline-intervals.json`. Complete checker stdout and exit codes are in `raw/paired-check.log`; complete campaign logs are retained at the actual evidence path above.

## Formal command

```powershell
python -m py_compile tests/dma/board/check_t5_m5_submission_pair.py
python reports/P7-002/20261129-m5-dma-submit-opt/raw/extract_baseline.py
python tests/dma/board/check_t5_m5_submission_pair.py `
  --campaign-dir reports/P7-002/20261129-t5-m5-tx-init/raw/t5-m5-tx-01 `
  --result-json reports/P7-002/20261129-m5-dma-submit-opt/raw/paired-result.json
```

The checker requires `01..04-{baseline,candidate}-{out,ffn3}` directories, the common `panel.image.sha256`, per-version `baseline.software.sha256` and `candidate.software.sha256`, `assets.sha256`, and recovery snapshots. It excludes `00-*` warm-up data by construction.
