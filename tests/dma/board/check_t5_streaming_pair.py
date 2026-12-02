#!/usr/bin/env python3
"""Independently check CPU_ONLY, T3 16x16, and T5 streaming replays."""
from __future__ import annotations

import argparse
import hashlib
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
GIC_IRQS = {61, 62, 63}
MODES = ("cpu", "t3", "t5")
PROFILE = {
    "t3": {"ip": "4d365359", "abi": "80000001", "build": "f6000010",
           "config": "f6000310", "fixture": "f6001000", "works": "24",
           "tx_bytes_out": "1867968", "tx_bytes_ffn3": "491712",
           "rx_bytes": "24576", "array_side": "16", "tile_bytes": "1024"},
    "t5": {"ip": "4d365359", "abi": "80000002", "build": "f6050001",
           "config": "f6050301", "fixture": "f6051000", "works": "24",
           "tx_bytes_out": "1011904", "tx_bytes_ffn3": "266432",
           "rx_bytes": "24576", "array_side": "16", "tile_bytes": "1024"},
}
INPUTS_RE = re.compile(r"^([0-9a-fA-F]{64})\s+[* ]?(.+)$")


class EvidenceError(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise EvidenceError(message)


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
    previous_observed = previous_samples = -1
    for row in rows:
        for key in ("observed_ns", "epoch", "generation", "chunk", "samples",
                    "last_sample_index", "text"):
            require(key in row, f"{path}: event missing {key}")
        require(type(row["observed_ns"]) is int and row["observed_ns"] > previous_observed,
                f"{path}: observed timestamp did not increase")
        require(type(row["samples"]) is int and row["samples"] >= max(previous_samples, 0),
                f"{path}: sample boundary regressed")
        require(type(row["last_sample_index"]) is int and
                row["last_sample_index"] == row["samples"] - 1,
                f"{path}: invalid last_sample_index")
        require(isinstance(row["text"], str), f"{path}: text must be a string")
        previous_observed, previous_samples = row["observed_ns"], row["samples"]
    require(rows[-1]["text"] and rows[-1]["samples"] == SAMPLES,
            f"{path}: final does not cover the locked {SAMPLES}-sample PCM")
    require(len({(row["epoch"], row["generation"]) for row in rows}) == 1,
            f"{path}: stream epoch or generation changed")
    require([row["chunk"] for row in rows] == sorted(row["chunk"] for row in rows),
            f"{path}: chunk order regressed")
    return rows


def compare_text_events(baseline: list[dict], candidate: list[dict]) -> None:
    signature = lambda rows: [(e["type"], e["chunk"], e["samples"],
                               e["last_sample_index"], e["text"]) for e in rows]
    require(signature(candidate) == signature(baseline),
            "CPU_ONLY, T3 and T5 differ in a partial/final text or sample boundary")


def verify_identity(root: Path) -> None:
    require((root / "thread-config.txt").read_text(encoding="ascii").strip() == "threads=2",
            "all modes must use exactly two ORT threads")
    hash_rows = [INPUTS_RE.fullmatch(line) for line in
                 (root / "inputs.sha256").read_text(encoding="utf-8").splitlines()]
    require(all(hash_rows) and hash_rows, "inputs.sha256 is incomplete or malformed")
    hashes = {Path(m.group(2)).name: m.group(1).lower() for m in hash_rows if m}
    require(len(hashes) == len(hash_rows), "inputs.sha256 has duplicate asset basenames")
    expected_inputs = {
        "model.int8.onnx": "68c9c943840f7d9cf3e8a4970ba50f404feb5277f611fa82b7e72267786fa84a",
        "model.offline.onnx": MODEL_SHA256,
        "tokens.txt": "6fed8c6c248516f38e7faa19404b57413e8ce259f1cbc1fa4aebc86eac32fdfd",
        "libonnxruntime.so": "33961681750ef47caf94aeb877a28891de0feefa36857d7ce299aeec6999f4b2",
        "microphone.pcm32le": PCM_SHA256,
        "asr-navigator-joint-probe.bin": "f616a2b52135d875be356db1a5cf1928319753c403fb689971910a10bd1b26ce",
        "asr-t3-overlap16.bin": "04aed241621cb9c13f2697ad2a67845859efc59c13c6f109815f77810dc6c712",
        "asr-t5-panel16.bin": "64e28eedb0e558ae66a6d48c5a9778e83fdabec1742011e46df351415519988e",
    }
    require(hashes == expected_inputs, "inputs.sha256 differs from frozen model/audio/runtime/firmware identities")
    checks = (root / "input-checks.log").read_text(encoding="utf-8").splitlines()
    require(checks and all(line.endswith(": OK") for line in checks),
            "input-checks.log contains missing/failed asset checks")
    bundle = (root / "bundle.sha256").read_text(encoding="utf-8").splitlines()
    bundle_names = {Path(m.group(2)).name for line in bundle if (m := INPUTS_RE.fullmatch(line))}
    require({"asr-t3", "asr-t5", "exec-t3.ko", "exec-t5.ko", "mic-live-stream", "run.sh"}
            <= bundle_names, "bundle.sha256 does not bind both profiles and common runner")
    bundle_checks = (root / "bundle-checks.log").read_text(encoding="utf-8").splitlines()
    require(len(bundle_checks) == 6 and all(line.endswith(": OK") for line in bundle_checks),
            "bundle-checks.log does not show successful verification for every package asset")
    profile = (root / "profile-config.txt").read_text(encoding="ascii")
    require(all(item in profile.split() for item in
                ("fabric_clock_hz=100000000", "dma_btt_bits=17",
                 "profile_stream=1", "profile_projection=1")),
            "profile-config.txt differs from frozen T3/T5 stream setup")
    boot = (root / "boot-id.txt").read_text(encoding="ascii").strip()
    require(bool(re.fullmatch(r"[0-9a-fA-F-]{36}", boot)), "boot-id.txt is not one UUID")
    for state in ("initial.txt", "t3-before.txt", "t3-after.txt", "t5-before.txt",
                  "t5-after.txt", "restored.txt"):
        require(boot in (root / state).read_text(encoding="utf-8"),
                f"{state} does not prove the same board boot")
    require((root / "restore.result").read_text(encoding="ascii").strip() == "RESTORED_JOINT_IDLE",
            "campaign did not record restoration to joint idle")


def verify_replay_source(run: Path) -> dict[str, int]:
    rows = load_markers(run / "ingest.log", "MIC_REPLAY ")
    require(len(rows) == 1, f"{run.name}: expected one MIC_REPLAY source identity")
    source = rows[0]
    start, close, periods = int(source["start_ns"]), int(source["nominal_close_ns"]), int(source["periods"])
    require(start > 0 and close > start and periods == 224,
            f"{run.name}: invalid replay timing window or period count")
    eof = load_markers(run / "ingest.log", "MIC_EOF ")
    require(len(eof) == 1 and int(eof[0]["total_output_frames"]) == SAMPLES,
            f"{run.name}: input EOF does not match locked sample count")
    return {"start_ns": start, "nominal_close_ns": close, "periods": periods}


def verify_process(run: Path, mode: str) -> None:
    require((run / "adapter.exit").read_text(encoding="ascii").strip() == "0",
            f"{mode}: process exit status is not 0")
    config = load_markers(run / "recognizer.log", "ASR_ORT_CONFIG ")
    expected_backend = "0" if mode == "cpu" else "1"
    require(config == [{"intra_op_threads": "2", "fixed_backend": expected_backend}],
            f"{mode}: actual ORT thread/backend config differs from requested mode")


def verify_ready(run: Path, mode: str) -> None:
    ready = load_markers(run / "kernel.log", "ASR_HYBRID M5_READY ")
    require(len(ready) == 1, f"{mode}: expected exactly one M5_READY profile identity")
    row = ready[0]
    expected = PROFILE[mode]
    require(all(row.get(key) == value for key, value in expected.items()),
            f"{mode}: M5_READY does not identify expected fixture/build/config or TX/RX packet totals")


def verify_jobs(run: Path, mode: str, decode_calls: int, events: list[dict]) -> int:
    user = keyed(load_markers(run / "recognizer.log", "ASR_HYBRID_HAL "))
    kernel = keyed(load_markers(run / "kernel.log", "ASR_HYBRID M5 "))
    require(list(user) == list(kernel) == sorted(user), f"{mode}: HAL/M5 job IDs or order differ")
    require(len(user) == 2 * decode_calls and decode_calls > 0,
            f"{mode}: expected OUT and FFN3 jobs for every Decode invocation")
    chunks: dict[int, list[int]] = {}
    invocations = set()
    for job, call in user.items():
        kern = kernel[job]
        projection, chunk, invocation = int(call["projection"]), int(call["chunk"]), int(call["invocation"])
        require(projection in (1, 2) and projection == int(kern["projection"]),
                f"{mode}: projection identity mismatch for job {job}")
        require(all(int(row["works"]) == 24 for row in (call, kern)),
                f"{mode}: incorrect work count for job {job}")
        require(all(int(kern[key]) == 24 for key in ("tx", "rx", "m6", "irq_done")) and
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
        require(not load_markers(run / "kernel.log", prefix), f"{mode}: M5 did not remain healthy")
    timing = keyed(load_markers(run / "recognizer.log", "ASR_HYBRID_HAL_TIMING "))
    require(list(timing) == list(user), f"{mode}: missing or reordered HAL timing records")
    profile_rows = keyed(load_markers(run / "recognizer.log", "ASR_HYBRID_HAL_PROFILE "))
    if mode == "t5":
        require(list(profile_rows) == list(user),
                "t5: every streamed M5 invocation needs an opt-in HAL_PROFILE byte record")
    elif profile_rows:
        require(list(profile_rows) == list(user),
                f"{mode}: partial/reordered opt-in HAL_PROFILE records")
    expected_tx = {1: int(PROFILE[mode]["tx_bytes_out"]),
                   2: int(PROFILE[mode]["tx_bytes_ffn3"])} if mode in PROFILE else {}
    event_by_chunk: dict[int, list[int]] = {}
    for event in events:
        event_by_chunk.setdefault(int(event["chunk"]), []).append(int(event["observed_ns"]))
    for job, call in user.items():
        tick = timing[job]
        require(int(tick["projection"]) == int(call["projection"]),
                f"{mode}: HAL timing projection mismatch for job {job}")
        elapsed = int(tick["complete_ns"]) - int(tick["submit_ns"])
        require(elapsed > 0 and elapsed == int(tick["elapsed_ns"]),
                f"{mode}: invalid HAL submit-to-complete timing interval for job {job}")
        if profile_rows:
            profile = profile_rows[job]
            projection = int(call["projection"])
            require(int(profile["projection"]) == projection,
                    f"{mode}: HAL_PROFILE projection differs from its invocation")
            if mode == "t5" or "tx_bytes" in profile or "rx_bytes" in profile:
                require(int(profile["tx_bytes"]) == expected_tx[projection] and
                        int(profile["rx_bytes"]) == 24576,
                        f"{mode}: per-invocation HAL TX/RX byte totals differ from its frozen profile")
        later = [ns for chunk, observed in event_by_chunk.items()
                 if chunk >= int(call["chunk"]) for ns in observed]
        require(later and int(tick["complete_ns"]) < min(later),
                f"{mode}: Decode output preceded PL completion for job {job}")
    return len(user) * 24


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
    before, after = irq_counts(run / "irq-before.txt"), irq_counts(run / "irq-after.txt")
    delta = {irq: after[irq] - count for irq, count in before.items()}
    require(all(count == physical_works for count in delta.values()),
            f"{run.name}: physical IRQ counters differ from exact successful TX/RX/M6 work count")
    return delta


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
                int(tick["m6_elapsed_cycles"]) > 0 and
                all(int(tick[key]) >= 0 for key in elapsed_keys),
                f"{run.name}: invalid M5 timing for job {job}")
    calls = keyed(load_markers(run / "recognizer.log", "ASR_HYBRID_HAL "))
    op_rows = keyed(load_markers(run / "recognizer.log", "ASR_HYBRID_OP_PROFILE "), "invocation")
    require(set(op_rows) == {int(row["invocation"]) for row in calls.values()},
            f"{run.name}: Custom Op profiles do not cover every HAL invocation exactly once")
    hal_profiles = keyed(load_markers(run / "recognizer.log", "ASR_HYBRID_HAL_PROFILE "))
    require(set(hal_profiles) == set(hal), f"{run.name}: HAL_PROFILE does not cover every M5 job")
    for job, call in calls.items():
        invocation = int(call["invocation"])
        op = op_rows[invocation]
        require(int(op["chunk"]) == int(call["chunk"]),
                f"{run.name}: OP_PROFILE chunk differs from its HAL invocation")
        op_numeric = {key: int(op[key]) for key in
                      ("total_ns", "pack_ns", "lookup_ns", "init_ns", "weight_ns",
                       "dynamic_ns", "backend_ns", "validate_ns", "output_ns")}
        require(op_numeric["total_ns"] > 0 and all(value >= 0 for value in op_numeric.values()) and
                op_numeric["pack_ns"] >= op_numeric["init_ns"] + op_numeric["weight_ns"] +
                op_numeric["dynamic_ns"] and
                op_numeric["total_ns"] >= op_numeric["pack_ns"] + op_numeric["backend_ns"] +
                op_numeric["validate_ns"] + op_numeric["output_ns"],
                f"{run.name}: invalid nested Custom Op profile boundaries")
    result = {}
    op_keys = ("total_ns", "pack_ns", "lookup_ns", "init_ns", "weight_ns", "dynamic_ns",
               "backend_ns", "validate_ns", "output_ns")
    hal_keys = ("total_ns", "pack_ns", "ioctl_ns", "assemble_ns")
    kernel_keys = elapsed_keys + ("m6_elapsed_cycles",)
    for name, ident in (("OUT", "1"), ("FFN3", "2")):
        jobs = [job for job, row in kernel.items() if row["projection"] == ident]
        invocations = [int(call["invocation"]) for call in calls.values()
                       if int(call["projection"]) == int(ident)]
        op_values = {key: 0 for key in op_keys}
        for invocation in invocations:
            op = op_rows[invocation]
            for key in op_keys:
                op_values[key] += int(op[key])
        hal_values = {key: 0 for key in hal_keys}
        for job in jobs:
            profile = hal_profiles[job]
            require(int(profile["projection"]) == int(ident),
                    f"{run.name}: HAL_PROFILE projection differs from M5 job")
            require(int(profile["total_ns"]) >= int(profile["pack_ns"]) +
                    int(profile["ioctl_ns"]) + int(profile["assemble_ns"]),
                    f"{run.name}: HAL_PROFILE total does not cover its pack/ioctl/assemble intervals")
            for key in hal_keys:
                hal_values[key] += int(profile[key])
        packet_profiles = [hal_profiles[job] for job in jobs]
        tx_per_call = sorted({int(profile["tx_bytes"]) for profile in packet_profiles
                              if "tx_bytes" in profile})
        rx_per_call = sorted({int(profile["rx_bytes"]) for profile in packet_profiles
                              if "rx_bytes" in profile})
        packet_totals = {
            "tx_bytes_per_invocation": tx_per_call[0] if len(tx_per_call) == 1 else tx_per_call or None,
            "rx_bytes_per_invocation": rx_per_call[0] if len(rx_per_call) == 1 else rx_per_call or None,
            "tx_bytes_cumulative": sum(int(profile["tx_bytes"]) for profile in packet_profiles
                                        if "tx_bytes" in profile),
        }
        kernel_values = {key: sum(int(kernel[job][key]) for job in jobs) for key in kernel_keys}
        result[name] = {"jobs": len(jobs), "invocations": len(invocations),
                        "custom_op_profile_ns": op_values,
                        "hal_profile_ns": hal_values,
                        "hal_profile_packet_bytes": packet_totals,
                        "m5_kernel_profile_ns_and_cycles": kernel_values,
                        "hal_timing_elapsed_ns": sum(int(hal[job]["elapsed_ns"]) for job in jobs)}
    return result


def verify(root: Path) -> dict:
    verify_identity(root)
    runs = {mode: root / mode for mode in MODES}
    streams, sources = {}, {}
    boot = (root / "boot-id.txt").read_text(encoding="ascii").strip()
    for mode, run in runs.items():
        verify_process(run, mode)
        streams[mode] = stream(run / "results.jsonl")
        sources[mode] = verify_replay_source(run)
        require(not load_markers(run / "recognizer.log", "ASR_HYBRID_HAL ") if mode == "cpu" else True,
                "CPU_ONLY unexpectedly submitted PL work")
        if mode != "cpu":
            verify_ready(run, mode)
        require(all(source["periods"] == 224 for source in sources.values()),
                "mode did not consume the complete locked paced replay")
    # All text events are compared as a full signature, including partial ordering,
    # sample watermarks and final text; timing itself is evaluated separately.
    for mode in ("t3", "t5"):
        compare_text_events(streams["cpu"], streams[mode])
    require(len({(e["epoch"], e["generation"]) for rows in streams.values() for e in rows}) == 1,
            "mode changed the common stream epoch/generation")
    decode_calls = int(streams["cpu"][-1]["chunk"])
    physical_works, irq_deltas, metrics = {"cpu": 0}, {"cpu": None}, {}
    for mode, run in runs.items():
        if mode != "cpu":
            physical_works[mode] = verify_jobs(run, mode, decode_calls, streams[mode])
            irq_deltas[mode] = verify_irq_delta(run, physical_works[mode])
        metrics[mode] = summarize(run, replay=True)
        first = next(e for e in streams[mode] if e["type"] == "partial" and e["text"])
        require(sources[mode]["start_ns"] < first["observed_ns"] < sources[mode]["nominal_close_ns"],
                f"{mode}: no nonempty result while input was still arriving")
        require(streams[mode][-1]["observed_ns"] > sources[mode]["nominal_close_ns"],
                f"{mode}: final does not measure tail drain after nominal input close")
    return {
        "status": "PASS", "threads": 2,
        "input_sha256": {"pcm32le": PCM_SHA256, "model.offline.onnx": MODEL_SHA256},
        "samples": SAMPLES, "decode_calls": decode_calls,
        "final_text": streams["cpu"][-1]["text"],
        "stream_event_count": len(streams["cpu"]),
        "physical_works": physical_works, "gic_irq_delta": irq_deltas,
        "all_partial_and_final_texts_and_sample_boundaries_equal": True,
        "projection_timing": {mode: projection_timing(runs[mode]) for mode in ("t3", "t5")},
        "timing": {mode: {"first_nonempty_s": metrics[mode]["first_nonempty_s"],
                           "tail_after_nominal_close_s": metrics[mode]["final_after_capture_s"],
                           "nominal_input_window_s": metrics[mode]["capture_s"],
                           "nonempty_partials_during_input": metrics[mode]["nonempty_partials_during_capture"],
                           "samples_pending_at_close": metrics[mode]["samples_not_yet_in_result_at_capture_stop"],
                           "recognizer_stages": metrics[mode]["recognizer_main_thread_stages"]}
                   for mode in runs},
        "packet_scope": "M5_READY profile totals are checked here; the separately frozen T5 per-work table is checked by check_t5_m5_submission_pair.py",
        "restoration": "RESTORED_JOINT_IDLE", "boot_id": boot,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board_evidence", type=Path)
    parser.add_argument("--result-json", type=Path)
    args = parser.parse_args()
    try:
        result = verify(args.board_evidence)
        rendered = json.dumps(result, indent=2, ensure_ascii=False)
        if args.result_json:
            args.result_json.parent.mkdir(parents=True, exist_ok=True)
            args.result_json.write_text(rendered + "\n", encoding="utf-8")
        print(rendered)
    except (AssertionError, OSError, ValueError, KeyError, json.JSONDecodeError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
