#!/usr/bin/env python3
"""Independently check the P7-002 Conv1 three-mode board replay evidence."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from statistics import median
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts/benchmark"))
from summarize_navigator_cpu_backlog import summarize


ROOT = Path(__file__).resolve().parents[3]
PCM_SHA256 = "06b785192e17c92162162ab83fe444239c1389e1d559413574f92956d06ce982"
SAMPLES = 305835
CAPTURE_PERIODS = 224
RAW_SAMPLES = CAPTURE_PERIODS * 4096
PCM_BYTES = RAW_SAMPLES * 4
GIC_IRQS = {61, 62, 63}
ARRAY_WORKS = 24
CONV1_PROJECTION = 174
CONV1_BANDS = 38
CONV1_BAND_WORKS = 24
CONV1_BAND_TX = 98496
CONV1_BAND_RX = 24576
CONV1_BATCH_TX = 3742848
CONV1_BATCH_RX = 933888
CONV1_BATCH_WORKS = 912


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def fields(line: str, prefix: str) -> dict[str, str]:
    result = {}
    for token in line[len(prefix):].split():
        key, value = token.split("=", 1)
        require(key not in result, f"duplicate field {key} in {prefix.strip()} marker")
        result[key] = value
    return result


def markers(path: Path, prefix: str) -> list[dict[str, str]]:
    require(path.is_file(), f"missing evidence file: {path}")
    return [fields(line, prefix) for line in path.read_text(encoding="utf-8").splitlines()
            if line.startswith(prefix)]


def keyed(rows: list[dict[str, str]], label: str) -> dict[int, dict[str, str]]:
    result = {}
    for row in rows:
        job_id = int(row["job_id"])
        require(job_id > 0 and job_id not in result, f"{label}: invalid/duplicate job_id={job_id}")
        result[job_id] = row
    require(list(result) == sorted(result), f"{label}: job IDs are not increasing")
    return result


def verify_pcm(evidence: Path, pcm_path: Path) -> dict[str, str | int]:
    data = pcm_path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    require(len(data) == PCM_BYTES, f"PCM must contain {RAW_SAMPLES} 48 kHz samples")
    require(digest == PCM_SHA256, "archived PCM SHA-256 differs from the locked capture")
    recorded = (evidence / "pcm.sha256").read_text(encoding="ascii").split()
    require(recorded and recorded[0] == digest, "pcm.sha256 does not match archived capture")
    board_pcm = "/tmp/mic16_live_r2/live/capture.pcm32le"
    checks = (evidence / "input-checks.log").read_text(encoding="utf-8").splitlines()
    require(f"{board_pcm}: OK" in checks,
            "board input checks do not identify the locked microphone PCM source")
    return {"path": str(pcm_path), "sha256": digest, "raw_48khz_samples": RAW_SAMPLES,
            "recognizer_16khz_samples": SAMPLES, "bytes": len(data)}


def stream(run: Path) -> list[dict]:
    require((run / "adapter.exit").read_text(encoding="ascii").strip() == "0",
            f"{run.name}: recognizer/adapter exit was not zero")
    config = markers(run / "recognizer.log", "ASR_ORT_CONFIG ")
    require(config == [{"intra_op_threads": "2", "fixed_backend": "1"}],
            f"{run.name}: expected fixed_backend=1 and exactly two ORT threads")
    rows = [json.loads(line) for line in (run / "results.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()]
    require(rows and all(row.get("type") in ("partial", "final") for row in rows),
            f"{run.name}: empty stream or unexpected event type")
    require(sum(row["type"] == "final" for row in rows) == 1 and rows[-1]["type"] == "final",
            f"{run.name}: expected one final result as the last event")
    previous_time = 0
    previous_samples = 0
    for row in rows:
        for key in ("observed_ns", "epoch", "generation", "chunk", "samples",
                    "last_sample_index", "text"):
            require(key in row, f"{run.name}: event missing {key}")
        require(type(row["observed_ns"]) is int and row["observed_ns"] > previous_time,
                f"{run.name}: event timestamp did not increase")
        require(type(row["samples"]) is int and row["samples"] >= previous_samples,
                f"{run.name}: sample watermark regressed")
        require(type(row["last_sample_index"]) is int and
                row["last_sample_index"] == row["samples"] - 1,
                f"{run.name}: last_sample_index does not match sample watermark")
        require(type(row["text"]) is str, f"{run.name}: text is not a string")
        previous_time, previous_samples = row["observed_ns"], row["samples"]
    require(rows[-1]["samples"] == SAMPLES,
            f"{run.name}: final does not cover the locked PCM")
    require(len({(row["epoch"], row["generation"]) for row in rows}) == 1,
            f"{run.name}: stream epoch/generation changed")
    require([row["chunk"] for row in rows] == sorted(row["chunk"] for row in rows),
            f"{run.name}: Decode chunk order regressed")
    require(rows[-1]["chunk"] > 0, f"{run.name}: invalid final Decode count")
    return rows


def boundary_signature(rows: list[dict]) -> list[tuple]:
    return [(row["type"], row["chunk"], row["samples"], row["last_sample_index"])
            for row in rows]


def char_edit_distance(left: str, right: str) -> int:
    """Levenshtein distance over Unicode code points after ignoring spaces."""
    a, b = left.replace(" ", ""), right.replace(" ", "")
    if len(a) < len(b):
        a, b = b, a
    previous = list(range(len(b) + 1))
    for i, char_a in enumerate(a, 1):
        current = [i]
        for j, char_b in enumerate(b, 1):
            current.append(min(current[-1] + 1, previous[j] + 1,
                               previous[j - 1] + (char_a != char_b)))
        previous = current
    return previous[-1]


def text_delta(reference: list[dict], candidate: list[dict]) -> dict:
    require(boundary_signature(reference) == boundary_signature(candidate),
            "cannot compare text deltas: event/sample boundaries differ")
    partial_pairs = [(a["text"], b["text"]) for a, b in zip(reference, candidate)
                     if a["type"] == "partial"]
    ref_final, candidate_final = reference[-1]["text"], candidate[-1]["text"]
    partial_edits = sum(char_edit_distance(a, b) for a, b in partial_pairs)
    final_edits = char_edit_distance(ref_final, candidate_final)
    ref_chars = max(1, len(ref_final.replace(" ", "")))
    return {
        "partial_events": len(partial_pairs),
        "changed_partial_events": sum(a != b for a, b in partial_pairs),
        "summed_partial_char_edits": partial_edits,
        "final_changed": ref_final != candidate_final,
        "final_char_edits": final_edits,
        "final_edit_rate_vs_fp32": final_edits / ref_chars,
        "final_text": candidate_final,
    }


def decode_profile(run: Path) -> dict[str, int | float]:
    rows = [row for row in markers(run / "recognizer.log", "ASR_PROFILE ")
            if row.get("stage") == "decode"]
    require(rows, f"{run.name}: missing per-Decode mono profile")
    elapsed = [int(row["end_ns"]) - int(row["start_ns"]) for row in rows]
    require(all(value > 0 and int(row["cpu_ns"]) >= 0 for value, row in zip(elapsed, rows)),
            f"{run.name}: invalid Decode profile interval")
    return {"calls": len(rows), "wall_s": round(sum(elapsed) / 1e9, 6),
            "calling_thread_cpu_s": round(sum(int(row["cpu_ns"]) for row in rows) / 1e9, 6),
            "median_wall_s": round(median(elapsed) / 1e9, 6)}


def irq_counts(path: Path) -> dict[int, int]:
    totals = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        match = re.search(r"^\s*\d+:\s+([0-9 ]+?)\s+GIC-0\s+(61|62|63)\s+", line)
        if match:
            irq = int(match[2])
            require(irq not in totals, f"{path.name}: duplicate GIC IRQ {irq}")
            totals[irq] = sum(int(value) for value in match[1].split())
    require(totals.keys() == GIC_IRQS, f"{path.name}: missing GIC IRQ identities")
    return totals


def verify_irq_delta(run: Path, expected: int) -> dict[int, int]:
    before, after = irq_counts(run / "irq-before.txt"), irq_counts(run / "irq-after.txt")
    delta = {irq: after[irq] - count for irq, count in before.items()}
    require(all(value == expected for value in delta.values()),
            f"{run.name}: GIC IRQ delta {delta} != exact expected work count {expected}")
    return delta


def verify_ready(run: Path) -> None:
    rows = markers(run / "kernel.log", "ASR_HYBRID M5_READY ")
    require(len(rows) == 1, f"{run.name}: expected exactly one M5_READY identity")
    expected = {"ip": "4d365359", "abi": "80000001",
                "tx_bytes_conv1": str(CONV1_BAND_TX), "rx_bytes": str(CONV1_BAND_RX),
                "conv1_band_support": "1", "conv1_band_works": str(CONV1_BAND_WORKS),
                "fixture": "f7001000", "build": "f7000011", "config": "f7000311",
                "works": str(ARRAY_WORKS), "array_side": "16", "tile_bytes": "1024"}
    require(all(rows[0].get(key) == value for key, value in expected.items()),
            f"{run.name}: loaded M5 profile does not identify the Conv1 band contract")
    require(not markers(run / "kernel.log", "ASR_HYBRID M5_OFFLINE "),
            f"{run.name}: executor entered OFFLINE")
    require(not markers(run / "kernel.log", "ASR_HYBRID M5_STOP_FAIL "),
            f"{run.name}: DMA stop failed")


def verify_fixed_jobs(run: Path, rows: list[dict]) -> int:
    user = keyed(markers(run / "recognizer.log", "ASR_HYBRID_HAL "), f"{run.name} HAL")
    kernel_rows = [row for row in markers(run / "kernel.log", "ASR_HYBRID M5 ")
                   if row.get("projection") in ("1", "2")]
    kernel = keyed(kernel_rows, f"{run.name} M5 fixed projections")
    require(list(user) == list(kernel), f"{run.name}: HAL/M5 job IDs or ordering differ")
    decode_calls = rows[-1]["chunk"]
    require(len(user) == decode_calls * 2,
            f"{run.name}: expected one OUT and one FFN3 job per Decode")
    by_chunk: dict[int, list[int]] = {}
    for job_id, call in user.items():
        kern = kernel[job_id]
        projection = int(call["projection"])
        chunk = int(call["chunk"])
        require(projection in (1, 2) and projection == int(kern["projection"]),
                f"{run.name}: fixed projection identity mismatch for job {job_id}")
        require(int(call["works"]) == ARRAY_WORKS and
                all(int(kern[key]) == ARRAY_WORKS for key in ("works", "tx", "rx", "m6", "irq_done")) and
                int(kern["irq_error"]) == 0,
                f"{run.name}: fixed projection work/IRQ completion mismatch for job {job_id}")
        by_chunk.setdefault(chunk, []).append(projection)
    require(list(by_chunk) == list(range(1, decode_calls + 1)) and
            all(sorted(projections) == [1, 2] for projections in by_chunk.values()),
            f"{run.name}: OUT/FFN3 coverage is not one each for every Decode")
    return len(user) * ARRAY_WORKS


def verify_replay(run: Path) -> None:
    source = markers(run / "ingest.log", "MIC_REPLAY ")
    eof = markers(run / "ingest.log", "MIC_EOF ")
    require(len(source) == 1 and len(eof) == 1,
            f"{run.name}: missing replay source/EOF record")
    require(int(source[0]["start_ns"]) > 0 and
            int(source[0]["nominal_close_ns"]) > int(source[0]["start_ns"]) and
            int(source[0]["periods"]) == CAPTURE_PERIODS,
            f"{run.name}: replay period window differs from locked capture")
    require(int(eof[0]["total_output_frames"]) == SAMPLES,
            f"{run.name}: replay EOF does not match locked PCM sample count")


def verify_conv1_bands(run: Path, rows: list[dict]) -> int:
    user_rows = markers(run / "recognizer.log", "ASR_HYBRID_HAL_BAND ")
    kernel_rows = [row for row in markers(run / "kernel.log", "ASR_HYBRID M5 ")
                   if row.get("projection") == str(CONV1_PROJECTION)]
    user = keyed(user_rows, f"{run.name} Conv1 HAL band")
    kernel = keyed(kernel_rows, f"{run.name} Conv1 M5 band")
    decode_calls = rows[-1]["chunk"]
    require(len(user) == decode_calls * CONV1_BANDS,
            f"{run.name}: expected 38 Conv1 band submissions per Decode")
    require(list(user) == list(kernel), f"{run.name}: Conv1 HAL/M5 band jobs differ")
    by_chunk: dict[int, list[dict[str, str]]] = {}
    for job_id, call in user.items():
        kern = kernel[job_id]
        require(int(call["projection"]) == CONV1_PROJECTION and
                int(kern["projection"]) == CONV1_PROJECTION,
                f"{run.name}: Conv1 projection identity mismatch for job {job_id}")
        chunk, band = int(call["chunk"]), int(call["band"])
        require(int(call["bands"]) == CONV1_BANDS and int(call["works"]) == CONV1_BAND_WORKS and
                int(call["tx_bytes"]) == CONV1_BAND_TX and int(call["rx_bytes"]) == CONV1_BAND_RX,
                f"{run.name}: HAL band dimensions mismatch for job {job_id}")
        require(all(int(kern[key]) == value for key, value in
                    (("works", CONV1_BAND_WORKS), ("tx", CONV1_BAND_WORKS),
                     ("rx", CONV1_BAND_WORKS), ("m6", CONV1_BAND_WORKS),
                     ("irq_done", CONV1_BAND_WORKS))) and int(kern["irq_error"]) == 0,
                f"{run.name}: M5 band completion mismatch for job {job_id}")
        require(chunk > 0 and 0 <= band < CONV1_BANDS,
                f"{run.name}: invalid Conv1 chunk/band identity for job {job_id}")
        by_chunk.setdefault(chunk, []).append(call)
    require(list(by_chunk) == list(range(1, decode_calls + 1)),
            f"{run.name}: missing or out-of-order Conv1 chunk groups")
    invocation_by_chunk = {}
    for chunk, calls in by_chunk.items():
        require([int(row["band"]) for row in calls] == list(range(CONV1_BANDS)),
                f"{run.name}: Conv1 band order/coverage differs in chunk {chunk}")
        require(len({row["invocation"] for row in calls}) == 1,
                f"{run.name}: bands in chunk {chunk} do not share one ORT invocation")
        invocation_by_chunk[chunk] = calls[0]["invocation"]
    logical = markers(run / "recognizer.log", "ASR_HYBRID_HAL_LOGICAL ")
    require(len(logical) == decode_calls, f"{run.name}: missing logical Conv1 completion records")
    for index, row in enumerate(logical, 1):
        require(int(row["projection"]) == CONV1_PROJECTION and int(row["chunk"]) == index and
                row["invocation"] == invocation_by_chunk[index] and
                int(row["bands"]) == CONV1_BANDS and int(row["works"]) == CONV1_BANDS * CONV1_BAND_WORKS and
                int(row["tx_bytes"]) == 3742848 and int(row["rx_bytes"]) == 933888,
                f"{run.name}: invalid logical Conv1 completion record for chunk {index}")
    return len(user) * CONV1_BAND_WORKS


def verify_conv1_batch(run: Path, rows: list[dict]) -> int:
    """Verify one physical ioctl represents each 38-band logical Conv1 call."""
    user = keyed(markers(run / "recognizer.log", "ASR_HYBRID_HAL_BATCH "),
                 f"{run.name} Conv1 HAL batch")
    kernel = keyed(markers(run / "kernel.log", "ASR_HYBRID M5_BATCH "),
                   f"{run.name} Conv1 M5 batch")
    decode_calls = rows[-1]["chunk"]
    require(len(user) == decode_calls,
            f"{run.name}: expected exactly one Conv1 batch submission per Decode")
    require(list(user) == list(kernel), f"{run.name}: Conv1 HAL/M5 batch jobs differ")

    by_chunk: dict[int, dict[str, str]] = {}
    invocation_ids = set()
    for job_id, call in user.items():
        kern = kernel[job_id]
        chunk = int(call["chunk"])
        invocation = call["invocation"]
        require(int(call["job_id"]) == job_id and
                int(call["projection"]) == CONV1_PROJECTION and
                int(call["band"]) == 0 and int(call["bands"]) == CONV1_BANDS and
                int(call["works"]) == CONV1_BATCH_WORKS and
                int(call["tx_bytes"]) == CONV1_BATCH_TX and
                int(call["rx_bytes"]) == CONV1_BATCH_RX,
                f"{run.name}: invalid HAL batch dimensions for job {job_id}")
        require(int(kern["job_id"]) == job_id and
                int(kern["projection"]) == CONV1_PROJECTION and
                int(kern["bands"]) == CONV1_BANDS and
                int(kern["works"]) == CONV1_BATCH_WORKS and
                int(kern["tx"]) == CONV1_BATCH_WORKS and
                int(kern["rx"]) == CONV1_BATCH_WORKS and
                int(kern["m6"]) == CONV1_BATCH_WORKS and
                int(kern["irq_done"]) == CONV1_BATCH_WORKS and
                int(kern["irq_error"]) == 0 and
                int(kern["tx_bytes"]) == CONV1_BATCH_TX and
                int(kern["rx_bytes"]) == CONV1_BATCH_RX,
                f"{run.name}: M5 batch completion mismatch for job {job_id}")
        require(chunk > 0 and invocation not in invocation_ids,
                f"{run.name}: duplicate or invalid Conv1 batch chunk/invocation")
        invocation_ids.add(invocation)
        require(chunk not in by_chunk, f"{run.name}: duplicate Conv1 batch for chunk {chunk}")
        by_chunk[chunk] = call

    require(list(by_chunk) == list(range(1, decode_calls + 1)),
            f"{run.name}: missing or out-of-order Conv1 batch chunks")
    logical = markers(run / "recognizer.log", "ASR_HYBRID_HAL_LOGICAL ")
    require(len(logical) == decode_calls,
            f"{run.name}: missing logical Conv1 completion records")
    for chunk, row in enumerate(logical, 1):
        batch = by_chunk[chunk]
        require(int(row["projection"]) == CONV1_PROJECTION and
                int(row["chunk"]) == chunk and row["invocation"] == batch["invocation"] and
                int(row["bands"]) == CONV1_BANDS and
                int(row["works"]) == CONV1_BATCH_WORKS and
                int(row["tx_bytes"]) == CONV1_BATCH_TX and
                int(row["rx_bytes"]) == CONV1_BATCH_RX,
                f"{run.name}: invalid logical Conv1 batch completion at chunk {chunk}")
    return len(user) * CONV1_BATCH_WORKS


def verify_numeric(evidence: Path) -> dict:
    run = evidence / "numeric"
    require((run / "adapter.exit").read_text(encoding="ascii").strip() == "0",
            "numeric: band runner exit was not zero")
    text = (run / "numeric.log").read_text(encoding="utf-8")
    match = re.search(r"^P7_002_CONV1_BAND PASS projection=174 band=(\d+) bands=38 job_id=(\d+) "
                      r"works=24 tx_bytes=98496 rx_bytes=24576 golden_match=1 bad_length_rejected=1$",
                      text, re.MULTILINE)
    require(match is not None, "numeric: missing independent band Golden/length PASS record")
    job_id = int(match.group(2))
    kernel = [row for row in markers(run / "kernel.log", "ASR_HYBRID M5 ")
              if row.get("projection") == str(CONV1_PROJECTION)]
    require(len(kernel) == 1 and int(kernel[0]["job_id"]) == job_id and
            all(int(kernel[0][key]) == value for key, value in
                (("works", CONV1_BAND_WORKS), ("tx", CONV1_BAND_WORKS),
                 ("rx", CONV1_BAND_WORKS), ("m6", CONV1_BAND_WORKS),
                 ("irq_done", CONV1_BAND_WORKS))) and int(kernel[0]["irq_error"]) == 0,
            "numeric: kernel did not complete exactly the logged Conv1 band job")
    return {"band": int(match.group(1)), "job_id": job_id,
            "irq_delta": verify_irq_delta(run, CONV1_BAND_WORKS)}


def verify_batch_numeric(evidence: Path) -> dict:
    """Check optional batched numeric proof when the board runner archived it."""
    run = evidence / "numeric_batch"
    require((run / "adapter.exit").read_text(encoding="ascii").strip() == "0",
            "numeric_batch: batch numeric runner exit was not zero")
    text = (run / "numeric.log").read_text(encoding="utf-8")
    match = re.search(r"^P7_002_CONV1_BATCH PASS projection=174 bands=38 job_id=(\d+) "
                      r"works=912 tx_bytes=3742848 rx_bytes=933888 all_band_goldens_match=1"
                      r" guard_fault=(0|1) delayed_cancel=(0|1) bad_length_rejected=1 pre_cancel_rejected=1$",
                      text, re.MULTILINE)
    require(match is not None,
            "numeric_batch: missing full 38-band bytewise Golden PASS record")
    job_id = int(match.group(1))
    kernel = [row for row in markers(run / "kernel.log", "ASR_HYBRID M5_BATCH ")
              if int(row.get("job_id", "0")) == job_id]
    require(len(kernel) == 1 and
            int(kernel[0]["projection"]) == CONV1_PROJECTION and
            int(kernel[0]["bands"]) == CONV1_BANDS and
            int(kernel[0]["works"]) == CONV1_BATCH_WORKS and
            int(kernel[0]["tx"]) == CONV1_BATCH_WORKS and
            int(kernel[0]["rx"]) == CONV1_BATCH_WORKS and
            int(kernel[0]["m6"]) == CONV1_BATCH_WORKS and
            int(kernel[0]["irq_done"]) == CONV1_BATCH_WORKS and
            int(kernel[0]["irq_error"]) == 0 and
            int(kernel[0]["tx_bytes"]) == CONV1_BATCH_TX and
            int(kernel[0]["rx_bytes"]) == CONV1_BATCH_RX,
            "numeric_batch: kernel did not complete the exact 38-band batch job")
    guard_fault = match.group(2) == "1"
    delayed_cancel = match.group(3) == "1"
    before, after = irq_counts(run / "irq-before.txt"), irq_counts(run / "irq-after.txt")
    irq = {number: after[number] - before[number] for number in before}
    require(len(set(irq.values())) == 1,
            "numeric_batch: TX, RX and M6 IRQ counts differ")
    if not (guard_fault or delayed_cancel):
        require(all(value == CONV1_BATCH_WORKS for value in irq.values()),
                "numeric_batch: exact successful batch IRQ delta differs from 912")
    if guard_fault or delayed_cancel:
        # Failure runs add only work that really reached the PL. The fault test
        # is injected after the first work of band 19 (19*24 + 1 completions).
        extra_fault_works = 19 * CONV1_BAND_WORKS + 1 if guard_fault else 0
        observed = next(iter(irq.values()))
        require(observed >= CONV1_BATCH_WORKS + extra_fault_works,
                "numeric_batch: IRQ count omits the successful batch or injected-fault work")
        if delayed_cancel:
            cancel_works = observed - CONV1_BATCH_WORKS - extra_fault_works
            require(0 < cancel_works < CONV1_BATCH_WORKS,
                    "numeric_batch: delayed cancellation did not stop within the batch")
        else:
            require(observed == CONV1_BATCH_WORKS + extra_fault_works,
                    "numeric_batch: guard-fault IRQ delta differs from band-19 first-work injection")
    return {"job_id": job_id, "guard_fault_retry": guard_fault,
            "delayed_cancel": delayed_cancel, "irq_delta": irq}


def verify(evidence: Path, pcm_path: Path) -> dict:
    require((evidence / "thread-config.txt").read_text(encoding="ascii").strip() == "threads=2",
            "all modes must use exactly two ORT threads")
    pcm = verify_pcm(evidence, pcm_path)
    runs = {name: evidence / name for name in ("fp32", "quant_cpu", "native_pl")}
    streams = {name: stream(path) for name, path in runs.items()}
    for path in runs.values():
        verify_replay(path)
    fp32, quant, native = (streams[name] for name in ("fp32", "quant_cpu", "native_pl"))
    signature = boundary_signature(fp32)
    require(all(boundary_signature(rows) == signature for rows in (quant, native)),
            "FP32, quantized CPU, and native PL sample/event boundaries differ")
    quant_native = [(row["type"], row["chunk"], row["samples"], row["last_sample_index"], row["text"])
                    for row in quant]
    native_signature = [(row["type"], row["chunk"], row["samples"], row["last_sample_index"], row["text"])
                        for row in native]
    require(quant_native == native_signature,
            "quant_cpu and native_pl differ in partial/final text or sample boundaries")

    numeric = verify_numeric(evidence)
    physical = {}
    irq = {}
    for name, rows in streams.items():
        run = runs[name]
        verify_ready(run)
        fixed_works = verify_fixed_jobs(run, rows)
        conv_works = verify_conv1_bands(run, rows) if name == "native_pl" else 0
        physical[name] = {"decode_calls": rows[-1]["chunk"],
                          "jobs_by_projection": {"OUT": rows[-1]["chunk"],
                                                 "FFN3": rows[-1]["chunk"],
                                                 "CONV1": rows[-1]["chunk"] * CONV1_BANDS
                                                 if name == "native_pl" else 0},
                          "fixed_projection_works": fixed_works, "conv1_band_works": conv_works}
        expected_irq_work = fixed_works + conv_works
        irq[name] = verify_irq_delta(run, expected_irq_work)

    text_changes = {
        "quant_cpu_vs_fp32": text_delta(fp32, quant),
        "native_pl_vs_fp32": text_delta(fp32, native),
        "quant_cpu_vs_native_pl_exact": True,
    }
    run_summary = {}
    for name, path in runs.items():
        if any(row["type"] == "partial" and row["text"] for row in streams[name]):
            report = summarize(path, replay=True)
            stages = report["recognizer_main_thread_stages"]
            require("decode" in stages, f"{name}: existing summarizer has no Decode aggregate")
            run_summary[name] = {key: report[key] for key in
                                 ("capture_s", "first_nonempty_s", "nonempty_partials_during_capture",
                                  "final_after_capture_s", "samples_not_yet_in_result_at_capture_stop",
                                  "final_text", "recognizer_main_thread_stages")}
            run_summary[name]["decode_calls"] = streams[name][-1]["chunk"]
            run_summary[name]["decode_mono_aggregate"] = decode_profile(path)
        else:
            # Empty partials are a model-quality observation, not a numerical-check failure.
            source = markers(path / "ingest.log", "MIC_REPLAY ")[0]
            final = streams[name][-1]
            run_summary[name] = {
                "capture_s": (int(source["nominal_close_ns"]) - int(source["start_ns"])) / 1e9,
                "first_nonempty_s": None,
                "nonempty_partials_during_capture": 0,
                "final_after_capture_s": (final["observed_ns"] - int(source["nominal_close_ns"])) / 1e9,
                "samples_not_yet_in_result_at_capture_stop": None,
                "final_text": final["text"], "decode_calls": final["chunk"],
                "decode_mono_aggregate": decode_profile(path),
                "summarizer_note": "first partial unavailable because stream emitted no nonempty partial",
            }
    summary = {"status": "PASS", "threads": 2, "pcm": pcm, "numeric_band": numeric,
               "physical_jobs": physical, "gic_irq_delta": irq, "text_changes_vs_fp32": text_changes,
               "stream_timing_and_decode_summary": run_summary,
               "quant_cpu_native_pl_all_text_and_sample_boundaries_equal": True}

    # Preserve legacy acceptance exactly. The batch campaign is an optional additive mode.
    batch_run = evidence / "native_batch"
    if batch_run.is_dir():
        batch_rows = stream(batch_run)
        verify_replay(batch_run)
        require(boundary_signature(batch_rows) == signature,
                "native_batch sample/event boundaries differ from the locked legacy run")
        batch_text_signature = [(row["type"], row["chunk"], row["samples"],
                                 row["last_sample_index"], row["text"])
                                for row in batch_rows]
        require(batch_text_signature == quant_native,
                "native_batch differs from quant_cpu partial/final text or sample boundaries")
        verify_ready(batch_run)
        fixed_works = verify_fixed_jobs(batch_run, batch_rows)
        batch_works = verify_conv1_batch(batch_run, batch_rows)
        require(batch_works == batch_rows[-1]["chunk"] * CONV1_BATCH_WORKS,
                "native_batch Conv1 work count differs from Decode count × 912")
        batch_irq = verify_irq_delta(batch_run, fixed_works + batch_works)
        summary["native_batch"] = {
            "decode_calls": batch_rows[-1]["chunk"],
            "conv1_batch_works": batch_works,
            "fixed_projection_works": fixed_works,
            "gic_irq_delta": batch_irq,
            "all_text_and_sample_boundaries_equal_to_quant_cpu": True,
            "stream_timing": decode_profile(batch_run),
        }
        numeric_batch_path = evidence / "numeric_batch"
        if numeric_batch_path.is_dir():
            summary["numeric_batch"] = verify_batch_numeric(evidence)
    return summary


def main() -> int:
    default_pcm = ROOT / "reports/P4-006/20261126-mic16-hybrid/raw/live-r2/target/live/capture.pcm32le"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board_evidence", type=Path)
    parser.add_argument("--pcm", type=Path, default=default_pcm,
                        help="archived 16 kHz PCM32LE capture used by the board runner")
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.board_evidence, args.pcm), indent=2, ensure_ascii=False))
    except (KeyError, OSError, TypeError, ValueError, json.JSONDecodeError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
