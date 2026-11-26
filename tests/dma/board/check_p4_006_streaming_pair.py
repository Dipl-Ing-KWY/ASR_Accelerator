#!/usr/bin/env python3
"""Independently check CPU, 8x8, and 16x16 streaming runs for Issue #9."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts/benchmark"))
from summarize_navigator_cpu_backlog import summarize

SAMPLES = 305835
PCM_SHA256 = "638c4e0da29fdb68b4acf4a89cf2fcb8cf6f823d9e0b567c33bedec103793607"
MODEL_SHA256 = "82328cc4f12a4c19752b44ea1c466558b0bc209ba8d1aa7c078078ad4d71eca6"
INPUT_PATHS = {
    "/run/media/mmcblk0p1/p1-003-smoke/model.int8.onnx",
    "/run/media/mmcblk0p1/p1-003-smoke/tokens.txt",
    "/run/media/mmcblk0p1/p1-003-smoke/runtime/libonnxruntime.so",
    "/tmp/asr_fixed_hal03/model.offline.onnx",
    "/tmp/asr_cpu_trace01/microphone.pcm32le",
    "/lib/firmware/asr/asr-navigator-joint-probe.bin",
    "/lib/firmware/asr/asr-navigator-16x16-projection.bin",
}
GIC_IRQS = {61, 62, 63}
BUNDLE_FILES = {"array16.dtbo", "asr-stream16", "asr-stream8", "exec16.ko", "exec8.ko",
                "joint.dtbo", "mic-live-stream", "mic.dtbo", "run.sh"}


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def fields(line: str, prefix: str) -> dict[str, str]:
    return dict(token.split("=", 1) for token in line[len(prefix):].split())


def load_markers(path: Path, prefix: str) -> list[dict[str, str]]:
    return [fields(line, prefix) for line in path.read_text(encoding="utf-8").splitlines()
            if line.startswith(prefix)]


def keyed(rows: list[dict[str, str]], identity: str = "job_id") -> dict[int, dict[str, str]]:
    result = {}
    for row in rows:
        key = int(row[identity])
        require(key > 0 and key not in result, f"invalid or duplicate {identity} {key}")
        result[key] = row
    return result


def stream(path: Path) -> list[dict]:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()]
    require(rows, f"{path}: empty stream")
    require(all(row.get("type") in ("partial", "final") for row in rows),
            f"{path}: unexpected stream event")
    require(sum(row["type"] == "final" for row in rows) == 1 and rows[-1]["type"] == "final",
            f"{path}: expected exactly one final as last event")
    require(any(row["type"] == "partial" and row["text"] for row in rows),
            f"{path}: no nonempty intermediate result")
    previous_observed = -1
    previous_samples = -1
    for row in rows:
        for key in ("observed_ns", "epoch", "generation", "chunk", "samples", "last_sample_index", "text"):
            require(key in row, f"{path}: event missing {key}")
        require(type(row["observed_ns"]) is int and row["observed_ns"] > previous_observed,
                f"{path}: observed timestamp did not increase")
        require(type(row["samples"]) is int and row["samples"] >= max(previous_samples, 0),
                f"{path}: sample boundary regressed")
        require(type(row["last_sample_index"]) is int and
                row["last_sample_index"] == row["samples"] - 1,
                f"{path}: invalid last_sample_index")
        require(isinstance(row["text"], str), f"{path}: text must be a string")
        previous_observed = row["observed_ns"]
        previous_samples = row["samples"]
    require(rows[-1]["text"] and rows[-1]["samples"] == SAMPLES,
            f"{path}: final does not cover the locked {SAMPLES}-sample PCM")
    require(len({(row["epoch"], row["generation"]) for row in rows}) == 1,
            f"{path}: stream epoch or generation changed")
    require([row["chunk"] for row in rows] == sorted(row["chunk"] for row in rows),
            f"{path}: chunk order regressed")
    return rows


def verify_input_identity(root: Path) -> None:
    for name, expected in (("input-checks.log", INPUT_PATHS), ("bundle-checks.log", BUNDLE_FILES)):
        lines = (root / name).read_text(encoding="utf-8").splitlines()
        require(len(lines) == len(expected) and set(lines) == {f"{path}: OK" for path in expected},
                f"{name}: board identity checks differ from the locked inputs")


def verify_replay_source(run: Path) -> dict[str, int]:
    rows = load_markers(run / "ingest.log", "MIC_REPLAY ")
    require(len(rows) == 1, f"{run.name}: expected one MIC_REPLAY source identity")
    source = rows[0]
    start = int(source["start_ns"])
    close = int(source["nominal_close_ns"])
    periods = int(source["periods"])
    require(start > 0 and close > start and periods == 224,
            f"{run.name}: invalid replay timing window or period count")
    eof_rows = load_markers(run / "ingest.log", "MIC_EOF ")
    require(len(eof_rows) == 1 and int(eof_rows[0]["total_output_frames"]) == SAMPLES,
            f"{run.name}: input EOF does not match locked sample count")
    return {"start_ns": start, "nominal_close_ns": close, "periods": periods}


def verify_thread_and_exit(run: Path) -> None:
    require((run / "adapter.exit").read_text(encoding="ascii").strip() == "0",
            f"{run.name}: process exit status is not 0")
    config = load_markers(run / "recognizer.log", "ASR_ORT_CONFIG ")
    expected_backend = "0" if run.name == "cpu" else "1"
    require(config == [{"intra_op_threads": "2", "fixed_backend": expected_backend}],
            f"{run.name}: actual ORT thread/backend config differs from requested mode")


def verify_ready(run: Path, mode: str) -> None:
    ready = load_markers(run / "kernel.log", "ASR_HYBRID M5_READY ")
    require(len(ready) == 1, f"{mode}: expected exactly one M5_READY identity")
    row = ready[0]
    if mode == "array8":
        expected = {"ip": "4d365359", "abi": "80000001", "build": "f6000004",
                    "config": "f6000304", "tx_bytes_out": "3736320",
                    "tx_bytes_ffn3": "983808", "rx_bytes": "24576", "works": "96"}
    else:
        expected = {"ip": "4d365359", "abi": "80000001", "build": "f6000010",
                    "config": "f6000310", "works": "24", "fixture": "f6001000",
                    "tx_bytes_out": "1867968", "tx_bytes_ffn3": "491712", "rx_bytes": "24576",
                    "array_side": "16", "tile_bytes": "1024"}
    require(all(row.get(key) == value for key, value in expected.items()),
            f"{mode}: M5_READY does not identify the expected fixture/build/config/work profile")


def verify_jobs(run: Path, mode: str, decode_calls: int,
                events: list[dict]) -> int:
    works = 96 if mode == "array8" else 24
    user = keyed(load_markers(run / "recognizer.log", "ASR_HYBRID_HAL "))
    kernel_rows = load_markers(run / "kernel.log", "ASR_HYBRID M5 ")
    kernel = keyed(kernel_rows)
    require(list(user) == list(kernel) and list(user) == sorted(user),
            f"{mode}: HAL/M5 job IDs or order differ")
    require(len(user) == 2 * decode_calls and decode_calls > 0,
            f"{mode}: expected two physical projection jobs per Decode")
    chunks: dict[int, list[int]] = {}
    invocations = set()
    for job, call in user.items():
        kern = kernel[job]
        projection = int(call["projection"])
        chunk = int(call["chunk"])
        invocation = int(call["invocation"])
        require(projection in (1, 2) and projection == int(kern["projection"]),
                f"{mode}: projection identity mismatch for job {job}")
        require(all(int(row[key]) == works for row in (call, kern)
                    for key in ("works",)), f"{mode}: incorrect work count for job {job}")
        require(all(int(kern[key]) == works for key in ("tx", "rx", "m6", "irq_done")) and
                int(kern["irq_error"]) == 0,
                f"{mode}: M5 work/IRQ completion mismatch for job {job}")
        require(invocation > 0 and invocation not in invocations,
                f"{mode}: invalid or duplicate ORT invocation")
        invocations.add(invocation)
        chunks.setdefault(chunk, []).append(projection)
    require(list(chunks) == list(range(1, decode_calls + 1)),
            f"{mode}: missing or out-of-order Decode chunk")
    require(all(sorted(pair) == [1, 2] for pair in chunks.values()),
            f"{mode}: expected OUT and FFN3 once in each Decode")
    for prefix in ("ASR_HYBRID M5_OFFLINE ", "ASR_HYBRID M5_STOP_FAIL "):
        require(not load_markers(run / "kernel.log", prefix),
                f"{mode}: M5 did not remain in a healthy state")
    timing = keyed(load_markers(run / "recognizer.log", "ASR_HYBRID_HAL_TIMING "))
    require(list(timing) == list(user), f"{mode}: missing or reordered HAL timing records")
    event_by_chunk: dict[int, list[int]] = {}
    for row in events:
        event_by_chunk.setdefault(int(row["chunk"]), []).append(int(row["observed_ns"]))
    for job, call in user.items():
        tick = timing[job]
        require(int(tick["projection"]) == int(call["projection"]),
                f"{mode}: HAL timing projection mismatch for job {job}")
        elapsed = int(tick["complete_ns"]) - int(tick["submit_ns"])
        require(elapsed > 0 and elapsed == int(tick["elapsed_ns"]),
                f"{mode}: invalid HAL timing interval for job {job}")
        later_publications = [observed for chunk, observed_rows in event_by_chunk.items()
                              if chunk >= int(call["chunk"]) for observed in observed_rows]
        require(later_publications and int(tick["complete_ns"]) < min(later_publications),
                f"{mode}: Decode output preceded PL completion for job {job}")
    return len(user) * works


def projection_timing(run: Path) -> dict:
    hal = keyed(load_markers(run / "recognizer.log", "ASR_HYBRID_HAL_TIMING "))
    kernel = keyed(load_markers(run / "kernel.log", "ASR_HYBRID M5_TIMING "))
    require(list(hal) == list(kernel), f"{run.name}: missing per-job M5 timing")
    elapsed_keys = ("ioctl_ns", "snapshot_ns", "work_loop_ns", "copy_and_aggregate_ns",
                    "dma_prepare_ns", "m6_start_tx_submit_ns", "wait_status_ns",
                    "full_buffer_verify_ns", "work_ack_sync_ns", "stop_ns", "copyout_ns")
    for job, tick in kernel.items():
        require(tick["projection"] == hal[job]["projection"] and
                0 < int(tick["ioctl_ns"]) <= int(hal[job]["elapsed_ns"]) and
                int(tick["m6_elapsed_cycles"]) > 0 and all(int(tick[key]) >= 0 for key in elapsed_keys),
                f"{run.name}: invalid M5 timing for job {job}")
    result = {}
    for name, ident in (("OUT", "1"), ("FFN3", "2")):
        jobs = [job for job, row in kernel.items() if row["projection"] == ident]
        result[name] = {
            "jobs": len(jobs),
            "hal_ns": sum(int(hal[job]["elapsed_ns"]) for job in jobs),
            "m6_elapsed_cycles": sum(int(kernel[job]["m6_elapsed_cycles"]) for job in jobs),
            **{key: sum(int(kernel[job][key]) for job in jobs) for key in elapsed_keys},
        }
    return result


def irq_counts(path: Path) -> dict[int, int]:
    totals = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        match = re.search(r"^\s*\d+:\s+([0-9 ]+?)\s+GIC-0\s+(61|62|63)\s+", line)
        if match:
            irq = int(match[2])
            require(irq not in totals, f"{path.name}: duplicate GIC interrupt {irq}")
            totals[irq] = sum(int(value) for value in match[1].split())
    require(totals.keys() == GIC_IRQS, f"{path.name}: missing accelerator IRQ identities")
    return totals


def verify_irq_delta(run: Path, physical_works: int) -> dict[int, int]:
    before = irq_counts(run / "irq-before.txt")
    after = irq_counts(run / "irq-after.txt")
    delta = {irq: after[irq] - count for irq, count in before.items()}
    require(all(count >= physical_works for count in delta.values()),
            f"{run.name}: physical IRQ counters do not cover completed TX/RX/M6 works")
    return delta


def verify(root: Path) -> dict:
    require((root / "thread-config.txt").read_text(encoding="ascii").strip() == "threads=2",
            "all three modes must use exactly two ORT threads")
    verify_input_identity(root)
    runs = {mode: root / mode for mode in ("cpu", "array8", "array16")}
    streams = {}
    sources = {}
    for mode, run in runs.items():
        verify_thread_and_exit(run)
        streams[mode] = stream(run / "results.jsonl")
        sources[mode] = verify_replay_source(run)
        require(not load_markers(run / "recognizer.log", "ASR_HYBRID_HAL ") if mode == "cpu" else True,
                "CPU_ONLY unexpectedly submitted PL work")
    baseline = streams["cpu"]
    signature = lambda rows: [(row["type"], row["chunk"], row["samples"],
                               row["last_sample_index"], row["text"]) for row in rows]
    expected = signature(baseline)
    require(all(signature(rows) == expected for rows in streams.values()),
            "CPU_ONLY, 8x8, and 16x16 differ in any intermediate/final text or sample boundary")
    require(len({(row["epoch"], row["generation"]) for rows in streams.values() for row in rows}) == 1,
            "mode changed the common epoch/generation identity")
    require(all(source["periods"] == 224 for source in sources.values()),
            "mode did not consume the complete locked paced replay")
    for mode in ("array8", "array16"):
        verify_ready(runs[mode], mode)
    decode_calls = int(baseline[-1]["chunk"])
    physical_works = {}
    irq_deltas = {}
    metrics = {}
    for mode in ("cpu", "array8", "array16"):
        if mode == "cpu":
            physical_works[mode] = 0
            irq_deltas[mode] = None
        else:
            physical_works[mode] = verify_jobs(runs[mode], mode, decode_calls, streams[mode])
            irq_deltas[mode] = verify_irq_delta(runs[mode], physical_works[mode])
        metrics[mode] = summarize(runs[mode], replay=True)
        first = next(row for row in streams[mode] if row["type"] == "partial" and row["text"])
        require(sources[mode]["start_ns"] < first["observed_ns"] < sources[mode]["nominal_close_ns"],
                f"{mode}: no nonempty result while input was still arriving")
        require(streams[mode][-1]["observed_ns"] > sources[mode]["nominal_close_ns"],
                f"{mode}: final does not measure tail drain after nominal input close")
    return {
        "threads": 2,
        "input_sha256": {"pcm32le": PCM_SHA256, "model.offline.onnx": MODEL_SHA256},
        "samples": SAMPLES,
        "decode_calls": decode_calls,
        "final_text": baseline[-1]["text"],
        "stream_event_count": len(baseline),
        "physical_works": physical_works,
        "gic_irq_delta": irq_deltas,
        "all_partial_and_final_texts_and_sample_boundaries_equal": True,
        "projection_timing": {mode: projection_timing(runs[mode]) for mode in ("array8", "array16")},
        "timing": {mode: {"first_nonempty_s": metrics[mode]["first_nonempty_s"],
                           "tail_after_nominal_close_s": metrics[mode]["final_after_capture_s"],
                           "nominal_input_window_s": metrics[mode]["capture_s"],
                           "nonempty_partials_during_input": metrics[mode]["nonempty_partials_during_capture"],
                           "samples_pending_at_close": metrics[mode]["samples_not_yet_in_result_at_capture_stop"],
                           "recognizer_stages": metrics[mode]["recognizer_main_thread_stages"]}
                   for mode in runs},
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board_evidence", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.board_evidence), indent=2, ensure_ascii=False))
    except (AssertionError, OSError, ValueError, KeyError, json.JSONDecodeError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
