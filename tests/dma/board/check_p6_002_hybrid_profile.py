#!/usr/bin/env python3
"""Independent accounting checks for P6-002 phase and per-job profiles.

The original paired-comparison checker remains the first gate. This extension
checks profile nesting without counting PL activity as extra wall time.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from check_p6_002_hybrid_comparison import load_markers, verify as verify_comparison

COMPUTE_HZ = 100_000_000
OP_PREFIX = "ASR_HYBRID_OP_PROFILE "
HAL_PREFIX = "ASR_HYBRID_HAL_PROFILE "


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def num(row: dict[str, str], key: str) -> int:
    value = int(row[key])
    require(value >= 0, f"negative {key}")
    return value


def parse_jobs(path: Path, prefix: str) -> list[dict[str, str]]:
    return load_markers(path, prefix)


def unique_by(rows: list[dict[str, str]], key: str, label: str) -> dict[int, dict[str, str]]:
    result: dict[int, dict[str, str]] = {}
    for row in rows:
        item = int(row[key])
        require(item > 0 and item not in result, f"invalid or duplicate {label} {item}")
        result[item] = row
    return result


def intervals_union_ns(intervals: list[tuple[int, int]]) -> int:
    if not intervals:
        return 0
    ordered = sorted(intervals)
    total = 0
    left, right = ordered[0]
    for next_left, next_right in ordered[1:]:
        if next_left <= right:
            right = max(right, next_right)
        else:
            total += right - left
            left, right = next_left, next_right
    return total + right - left


def verify_profile_rows(op_rows: list[dict[str, str]], hal_rows: list[dict[str, str]],
                         hal_jobs: list[dict[str, str]], hal_timing_rows: list[dict[str, str]],
                         m5_rows: list[dict[str, str]], m5_vectors: list[dict[str, str]]) -> dict:
    """Validate schema and nested, non-overlapping accounting.

    M5 rows carry phase durations and, once cross-layer timestamps are added,
    start_ns/end_ns. M6 raw cycles and event deltas are separate vector rows.
    The exact kernel key names are deliberately localized here for easy schema
    alignment with the in-flight probe change.
    """
    require(op_rows and hal_rows, "missing OP or HAL phase-profile rows")
    jobs = unique_by(hal_jobs, "job_id", "HAL job")
    hal = unique_by(hal_rows, "job_id", "HAL profile job")
    hal_timing = unique_by(hal_timing_rows, "job_id", "HAL timing job")
    require(jobs.keys() == hal.keys(), "HAL phase profiles do not cover exact job IDs")
    require(jobs.keys() == hal_timing.keys(), "HAL timing does not cover exact job IDs")
    m5 = unique_by(m5_rows, "job_id", "M5 profile job")
    require(jobs.keys() == m5.keys(), "M5 per-job profiles do not cover exact job IDs")
    vector_chunks: dict[int, dict[str, dict[int, list[int]]]] = {}
    for row in m5_vectors:
        job_id = int(row["job_id"])
        metric = row["metric"]
        first = int(row["first"])
        values = [int(value) for value in row["values"].split(",")]
        chunks = vector_chunks.setdefault(job_id, {}).setdefault(metric, {})
        require(job_id in jobs and first not in chunks and 0 <= first < 96,
                f"invalid, duplicate or unknown M5 profile vector {job_id}/{metric}/{first}")
        chunks[first] = values
    require(vector_chunks.keys() == jobs.keys(), "M5 profile vectors do not cover exact job IDs")
    vectors: dict[int, dict[str, list[int]]] = {}
    for job_id, metrics in vector_chunks.items():
        vectors[job_id] = {}
        for metric, chunks in metrics.items():
            samples = []
            for first, values in sorted(chunks.items()):
                require(first == len(samples), f"gap or overlap in M5 profile vector {job_id}/{metric}")
                samples.extend(values)
            require(len(samples) == 96, f"incomplete M5 profile vector {job_id}/{metric}")
            vectors[job_id][metric] = samples

    op_by_invocation = unique_by(op_rows, "invocation", "OP profile invocation")
    require(op_by_invocation.keys() == {int(row["invocation"]) for row in jobs.values()},
            "OP profiles do not cover exact HAL invocation IDs")
    job_rows_by_chunk: dict[int, list[dict[str, str]]] = {}
    for row in jobs.values():
        job_rows_by_chunk.setdefault(int(row["chunk"]), []).append(row)
    require(set(job_rows_by_chunk) == {int(row["chunk"]) for row in op_rows},
            "OP profile chunks differ from HAL job chunks")

    components = {"OP": ("pack_ns", "backend_ns", "validate_ns", "output_ns"),
                  "HAL": ("pack_ns", "ioctl_ns", "assemble_ns")}
    op_residuals: dict[int, int] = {}
    hal_residuals: dict[int, int] = {}
    backend_gaps: dict[int, int] = {}
    ioctl_kernel_gaps: dict[int, int] = {}
    kernel_intervals: list[tuple[int, int]] = []
    kernel_ns_sum = 0
    m6_cycles_sum = 0
    m6_cycle_ns_sum = 0
    m5_phase_totals = {key: 0 for key in ("snapshot_ns", "work_loop_ns", "stop_reset_reacquire_ns", "copyout_ns")}
    m5_work_child_totals: dict[str, int] = {}
    m6_start_to_status_wall_ns = 0
    event_delta_sums = {key: 0 for key in ("tx_callback_delta_ns_from_start",
                                           "rx_callback_delta_ns_from_start",
                                           "pl_irq_delta_ns_from_start")}
    per_work_latest_event_deltas: list[int] = []
    op_phase_totals = {key: 0 for key in components["OP"]}
    hal_phase_totals = {key: 0 for key in components["HAL"]}
    host_submit_times: list[int] = []
    host_complete_times: list[int] = []

    for invocation, op in op_by_invocation.items():
        chunk = int(op["chunk"])
        op_total = num(op, "total_ns")
        op_parts = sum(num(op, key) for key in components["OP"])
        require(op_total > 0 and op_parts <= op_total,
                f"OP phase sum exceeds total for invocation {invocation}")
        for key in components["OP"]:
            op_phase_totals[key] += num(op, key)
        op_residuals[invocation] = op_total - op_parts
        call = next(row for row in jobs.values() if int(row["invocation"]) == invocation)
        require(int(call["chunk"]) == chunk, f"OP/HAL chunk mismatch for invocation {invocation}")
        job_id = int(call["job_id"])
        prof = hal[job_id]
        require(int(prof["projection"]) == int(call["projection"]),
                f"HAL profile projection mismatch for job {job_id}")
        total = num(prof, "total_ns")
        parts = sum(num(prof, key) for key in components["HAL"])
        require(total > 0 and parts <= total, f"HAL phase sum exceeds total for job {job_id}")
        for key in components["HAL"]:
            hal_phase_totals[key] += num(prof, key)
        require(total >= num(hal_timing[job_id], "elapsed_ns") and
                num(prof, "ioctl_ns") <= num(hal_timing[job_id], "elapsed_ns"),
                f"HAL profile does not enclose submit-to-complete timing for job {job_id}")
        hal_residuals[job_id] = total - parts
        require(total <= num(op, "backend_ns"),
                f"HAL call exceeds OP backend wall for invocation {invocation}")
        backend_gaps[invocation] = num(op, "backend_ns") - total
        ioctl = num(prof, "ioctl_ns")
        kernel = m5[job_id]
        start_ns, end_ns = int(kernel["start_ns"]), int(kernel["end_ns"])
        require(start_ns >= 0 and end_ns > start_ns, f"invalid M5 interval for job {job_id}")
        timing = hal_timing[job_id]
        require(int(timing["submit_ns"]) <= start_ns and end_ns <= int(timing["complete_ns"]),
                f"M5 interval escapes HAL ioctl wall bounds for job {job_id}")
        host_submit_times.append(int(timing["submit_ns"]))
        host_complete_times.append(int(timing["complete_ns"]))
        require(end_ns - start_ns <= ioctl, f"M5 interval exceeds ioctl wall for job {job_id}")
        kernel_intervals.append((start_ns, end_ns))
        kernel_duration = end_ns - start_ns
        kernel_ns_sum += kernel_duration
        ioctl_kernel_gaps[job_id] = ioctl - kernel_duration
        m5_phase_keys = ("snapshot_ns", "work_loop_ns", "stop_reset_reacquire_ns", "copyout_ns")
        m5_phases = {key: num(kernel, key) for key in m5_phase_keys}
        require(sum(m5_phases.values()) <= kernel_duration,
                f"exclusive M5 phase sum exceeds ioctl interval for job {job_id}")
        m5_phase_totals = {key: m5_phase_totals[key] + value for key, value in m5_phases.items()}
        work_children = ("copy_and_aggregate_ns", "dma_prepare_ns", "m6_start_tx_submit_ns",
                         "wait_status_ns", "full_buffer_verify_ns", "work_ack_sync_ns")
        work_sum = sum(num(kernel, key) for key in work_children)
        require(work_sum <= m5_phases["work_loop_ns"],
                f"M5 work subphases exceed work loop for job {job_id}")
        for key in work_children:
            m5_work_child_totals[key] = m5_work_child_totals.get(key, 0) + num(kernel, key)
        m5_work_child_totals["work_loop_residual_ns"] = m5_work_child_totals.get("work_loop_residual_ns", 0) + m5_phases["work_loop_ns"] - work_sum
        m5_work_child_totals["ioctl_phase_residual_ns"] = m5_work_child_totals.get("ioctl_phase_residual_ns", 0) + kernel_duration - sum(m5_phases.values())
        values = vectors[job_id]
        required_metrics = {"m6_elapsed_cycles_raw", "tx_callback_delta_ns_from_start",
                            "rx_callback_delta_ns_from_start", "pl_irq_delta_ns_from_start"}
        require(values.keys() == required_metrics, f"incomplete M5 vectors for job {job_id}")
        for metric, samples in values.items():
            require(len(samples) == 96 and all(value >= 0 for value in samples),
                    f"invalid {metric} vector length/value for job {job_id}")
        for metric in event_delta_sums:
            samples = values[metric]
            require(all(value > 0 for value in samples), f"missing {metric} event for job {job_id}")
            event_delta_sums[metric] += sum(samples)
        latest_deltas = [max(values[metric][index] for metric in event_delta_sums) for index in range(96)]
        per_work_latest_event_deltas.extend(latest_deltas)
        cycles = sum(values["m6_elapsed_cycles_raw"])
        require(cycles > 0, f"missing active M6 cycles for job {job_id}")
        cycles_ns = (cycles * 1_000_000_000 + COMPUTE_HZ - 1) // COMPUTE_HZ
        start_to_done_wall = num(kernel, "m6_start_tx_submit_ns") + num(kernel, "wait_status_ns")
        require(cycles_ns <= start_to_done_wall,
                f"M6 busy-cycle equivalent exceeds START-to-status wall for job {job_id}")
        m6_cycles_sum += cycles
        m6_cycle_ns_sum += cycles_ns
        m6_start_to_status_wall_ns += start_to_done_wall
        for metric in ("tx_callback_delta_ns_from_start", "rx_callback_delta_ns_from_start",
                       "pl_irq_delta_ns_from_start"):
            require(all(value <= start_to_done_wall for value in values[metric]),
                    f"{metric} lies outside M5 START-to-status wall for job {job_id}")

    # The single inference worker serializes these jobs. Any overlap indicates
    # a timestamp/schema defect or an unaccounted concurrent submission.
    ordered = sorted(kernel_intervals)
    require(all(a[1] <= b[0] for a, b in zip(ordered, ordered[1:])),
            "M5 job intervals overlap in the single-worker replay")
    kernel_union_ns = intervals_union_ns(kernel_intervals)
    require(kernel_union_ns == kernel_ns_sum, "M5 interval union differs from summed non-overlapping wall")
    child_phase_names = ("copy_and_aggregate_ns", "dma_prepare_ns", "m6_start_tx_submit_ns",
                         "wait_status_ns", "full_buffer_verify_ns", "work_ack_sync_ns")
    largest_child_phase = max(child_phase_names, key=lambda key: m5_work_child_totals.get(key, 0))
    work_loop_total = m5_phase_totals["work_loop_ns"]

    # The hierarchy is additive only at each owner: OP phases; then HAL calls
    # inside backend; then M5 inside ioctl. M6 is reported as overlapping PL
    # activity and is never added to CPU or DMA wall time.
    return {
        "op_chunks": len(job_rows_by_chunk), "op_invocations": len(op_by_invocation), "hal_jobs": len(jobs),
        "op_unaccounted_ns": sum(op_residuals.values()),
        "op_unaccounted_max_ns": max(op_residuals.values()),
        "op_phase_totals_ns": op_phase_totals,
        "backend_gap_ns": sum(backend_gaps.values()),
        "hal_phase_totals_ns": hal_phase_totals,
        "hal_unaccounted_ns": sum(hal_residuals.values()),
        "ioctl_minus_m5_wall_ns": sum(ioctl_kernel_gaps.values()),
        "m5_job_wall_sum_ns": kernel_ns_sum,
        "m5_job_wall_union_ns": kernel_union_ns,
        "m5_exclusive_phases_ns": m5_phase_totals,
        "m5_work_child_phase_totals_ns": m5_work_child_totals,
        "largest_m5_work_child_phase": largest_child_phase,
        "largest_m5_work_child_phase_ns": m5_work_child_totals.get(largest_child_phase, 0),
        "largest_m5_work_child_share_of_work_loop": (
            m5_work_child_totals.get(largest_child_phase, 0) / work_loop_total if work_loop_total else 0.0),
        "m6_cycles_sum": m6_cycles_sum,
        "m6_active_cycle_equivalent_ns_overlapping": m6_cycle_ns_sum,
        "m6_start_to_status_wall_ns_overlapping": m6_start_to_status_wall_ns,
        "earliest_hal_submit_to_last_complete_wall_ns": max(host_complete_times) - min(host_submit_times),
        "per_work_latest_tx_rx_pl_event_delta_ns_max": max(per_work_latest_event_deltas),
        "per_work_latest_tx_rx_pl_event_delta_ns_raw_sum_overlapping": sum(per_work_latest_event_deltas),
        "event_delta_raw_sums_ns_overlapping": event_delta_sums,
        "activity_semantics": {
            "m6_cycles": "100 MHz M6 START-to-output-handshake busy-cycle equivalent; overlaps DMA/GEMM wall",
            "dma_callbacks": "TX/RX callback deltas from M6 START; DMA submit-to-callback is not observable in this schema",
            "pl_irq": "PL IRQ delta from M6 START; diagnostic event timestamp, not additive wall",
        },
        "accounting": "nested exclusive wall; M6 cycles and callback/IRQ deltas are separate overlapping activity",
    }


def verify(root: Path) -> dict:
    base = verify_comparison(root)
    hybrid = root / "hybrid"
    op_rows = parse_jobs(hybrid / "recognizer.log", OP_PREFIX)
    hal_rows = parse_jobs(hybrid / "recognizer.log", HAL_PREFIX)
    user_jobs = load_markers(hybrid / "recognizer.log", "ASR_HYBRID_HAL ")
    hal_timing = load_markers(hybrid / "recognizer.log", "ASR_HYBRID_HAL_TIMING ")
    m5_rows = load_markers(hybrid / "kernel.log", "ASR_HYBRID PROFILE ")
    m5_vectors = load_markers(hybrid / "kernel.log", "ASR_HYBRID PROFILE_VECTOR ")
    profile = verify_profile_rows(op_rows, hal_rows, user_jobs, hal_timing, m5_rows, m5_vectors)
    return {"comparison": base, "phase_profile": profile}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board_evidence", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.board_evidence), indent=2, ensure_ascii=False))
    except (AssertionError, OSError, ValueError, KeyError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
