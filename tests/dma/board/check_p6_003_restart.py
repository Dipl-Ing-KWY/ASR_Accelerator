#!/usr/bin/env python3
"""Independent checker for repeated short MIC + HYBRID module lifecycles.

Expected layout::

    evidence/manifest.json                 {"run_ids": ["cycle01", ...]}
    evidence/runs/<run_id>/run.json         run_id/session_id/ordinal/mode/exit_code
    evidence/runs/<run_id>/lifecycle-{before,after}.json
    evidence/runs/<run_id>/memory-{before,after}.json
    evidence/runs/<run_id>/coherent-{before,after}.txt
    evidence/runs/<run_id>/short/           P6-002 short-run evidence

Memory guardrails are probe limits for this campaign, not product release
thresholds. This checker deliberately does not claim T-E2E-02/T-DMA-03 closure.
New campaigns independently require post-unload coherent mapping restoration.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from check_p6_001_mic_live import EvidenceError
from check_p6_002_hybrid_comparison import load_markers, verify_jobs
from check_p6_002_mic_hybrid import (SHORT_PERIODS, WORKS_PER_PROJECTION,
    irq_counts_with_mic, verify_archive, verify_capture, verify_runner, stream_rows)

EXPECTED_RUNS = 6
MEMORY_FIELDS = ("mem_available_kib", "slab_kib", "s_unreclaim_kib", "cma_free_kib")


def require(condition: bool, message: str) -> None:
    if not condition:
        raise EvidenceError(message)


def read_json(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    require(isinstance(value, dict), f"{path}: expected JSON object")
    return value


def uint(obj: dict, key: str, where: str) -> int:
    value = obj.get(key)
    require(type(value) is int and value >= 0, f"{where}.{key} must be an unsigned integer")
    return value


def check_irq(run: Path, m5_jobs: int) -> dict[int, int]:
    before = irq_counts_with_mic(run / "irq-before.txt")
    after = irq_counts_with_mic(run / "irq-after.txt")
    delta = {irq: after[irq] - before[irq] for irq in before}
    require(all(delta[irq] == m5_jobs * WORKS_PER_PROJECTION for irq in (61, 62, 63)),
            "HP0/M6 IRQ counts differ from exact completed M5 work")
    require(delta[64] == SHORT_PERIODS,
            f"HP1 IRQ count must equal {SHORT_PERIODS} completed short-capture periods")
    return delta


def check_lifecycle(path: Path, where: str) -> dict:
    row = read_json(path)
    for key in ("boot_id", "uptime_ms"):
        require(key in row, f"{where}.{key} missing")
    require(isinstance(row["boot_id"], str) and row["boot_id"], f"{where}.boot_id empty")
    uint(row, "uptime_ms", where)
    for key in ("mic_module_loaded", "projection_module_loaded"):
        require(row.get(key) is False, f"{where}.{key} must be false (module unloaded)")
    for key in ("mic_device_present", "projection_device_present"):
        require(row.get(key) is False, f"{where}.{key} must be false after safe module unload")
    return row


def check_memory(path: Path, where: str) -> dict:
    row = read_json(path)
    for key in MEMORY_FIELDS:
        uint(row, key, where)
    return row


def coherent_mappings(path: Path) -> list[str]:
    require(path.is_file(), f"{path}: missing coherent mapping snapshot")
    lines = [line.strip() for line in path.read_text(encoding="ascii").splitlines()]
    require(lines and len(lines) == len(set(lines)) and
            all("dma-coherent" in line.split() for line in lines),
            f"{path}: expected unique dma-coherent mappings")
    return sorted(lines)


def check_coherent_mappings(run_dir: Path, where: str) -> None:
    require(coherent_mappings(run_dir / "coherent-before.txt") ==
            coherent_mappings(run_dir / "coherent-after.txt"),
            f"{where}: coherent mappings differ after DMA module unload")


def verify_one(root: Path, run_id: str, ordinal: int) -> dict:
    base = root / "runs" / run_id
    meta = read_json(base / "run.json")
    require(meta.get("run_id") == run_id, f"{run_id}: run_id mismatch")
    require(meta.get("ordinal") == ordinal, f"{run_id}: ordinal mismatch")
    require(meta.get("mode") == "short", f"{run_id}: mode must be short")
    require(meta.get("exit_code") == 0, f"{run_id}: capture/HYBRID command failed")
    session = meta.get("session_id")
    require(isinstance(session, str) and re.fullmatch(r"[^\s]+", session) is not None,
            f"{run_id}: session_id missing or malformed")

    before_life = check_lifecycle(base / "lifecycle-before.json", f"{run_id}.before")
    after_life = check_lifecycle(base / "lifecycle-after.json", f"{run_id}.after")
    require(before_life["boot_id"] == after_life["boot_id"], f"{run_id}: board rebooted during cycle")
    require(before_life["boot_id"] in session and run_id in session,
            f"{run_id}: session_id does not bind board boot and cycle identity")
    require(after_life["uptime_ms"] > before_life["uptime_ms"], f"{run_id}: uptime did not advance")
    before_mem = check_memory(base / "memory-before.json", f"{run_id}.memory_before")
    after_mem = check_memory(base / "memory-after.json", f"{run_id}.memory_after")

    capture_dir = base / "short"
    runner = verify_runner(capture_dir / "runner.json", "HYBRID", 1)
    require(runner.get("mic_module_unloaded") is True,
            f"{run_id}: runner did not confirm MIC module unload")
    capture = verify_capture(capture_dir, SHORT_PERIODS, False)
    digest = verify_archive(capture_dir, SHORT_PERIODS * 4096)
    require(runner.get("capture_sha256") == digest, f"{run_id}: archive identity mismatch")

    events = stream_rows(capture_dir / "results.jsonl")
    finals = [row for row in events if row.get("type") == "final"]
    require(len(finals) == 1 and events[-1]["type"] == "final", f"{run_id}: expected one terminal final")
    user = load_markers(capture_dir / "recognizer.log", "ASR_HYBRID_HAL ")
    m5 = load_markers(capture_dir / "kernel.log", "ASR_HYBRID M5 ")
    calls = sorted({int(row["chunk"]) for row in user})
    require(calls == list(range(1, len(calls) + 1)) and len(calls) > 0,
            f"{run_id}: Decode chunks are missing or out of order")
    jobs = verify_jobs(user, m5, len(calls))
    require(jobs == len(user) == len(m5), f"{run_id}: M5 job association incomplete")
    job_ids = [int(row["job_id"]) for row in user]
    require(job_ids == sorted(set(job_ids)), f"{run_id}: HAL job IDs are not strictly increasing")
    require(job_ids[0] > 0, f"{run_id}: job ID seed must be nonzero")
    irq = check_irq(capture_dir, jobs)

    return {"run_id": run_id, "session_id": session, "boot_id": before_life["boot_id"],
            "uptime_before_ms": before_life["uptime_ms"], "uptime_after_ms": after_life["uptime_ms"],
            "capture_sha256": digest, "periods": SHORT_PERIODS,
            "decode_calls": len(calls), "m5_jobs": jobs, "job_id_first": job_ids[0],
            "job_id_last": job_ids[-1], "final_samples": capture["final_samples"],
            "final_text": finals[0].get("text"), "irq_delta": irq,
            "memory_delta_kib": {key: after_mem[key] - before_mem[key] for key in MEMORY_FIELDS}}


def verify(root: Path) -> dict:
    manifest = read_json(root / "manifest.json")
    require_coherent = manifest.get("require_coherent_map_restore", False)
    require(type(require_coherent) is bool, "manifest.require_coherent_map_restore must be boolean")
    run_ids = manifest.get("run_ids")
    require(isinstance(run_ids, list) and len(run_ids) == EXPECTED_RUNS,
            f"manifest.run_ids must contain exactly {EXPECTED_RUNS} ordered sessions")
    require(all(isinstance(item, str) and re.fullmatch(r"cycle[0-9]{2}", item)
                for item in run_ids), "manifest contains malformed run ID")
    require(len(set(run_ids)) == len(run_ids), "manifest repeats a run ID")
    results = [verify_one(root, run_id, index) for index, run_id in enumerate(run_ids, 1)]
    if require_coherent:
        for run_id in run_ids:
            check_coherent_mappings(root / "runs" / run_id, run_id)
    require(len({row["session_id"] for row in results}) == EXPECTED_RUNS,
            "session_id must be unique for every restart cycle")
    require(len({row["boot_id"] for row in results}) == 1,
            "board boot_id changed during restart campaign")
    require(all(a["uptime_after_ms"] < b["uptime_before_ms"]
                for a, b in zip(results, results[1:])), "cycle lifecycle snapshots overlap or regress")
    require(all(a["job_id_last"] < b["job_id_first"] for a, b in zip(results, results[1:])),
            "M5 job IDs must increase across sessions for this frozen same-boot probe")
    first_mem = check_memory(root / "runs" / run_ids[0] / "memory-before.json", "campaign.memory_before")
    last_mem = check_memory(root / "runs" / run_ids[-1] / "memory-after.json", "campaign.memory_after")
    cma_end_deficit = max(0, first_mem["cma_free_kib"] - last_mem["cma_free_kib"])
    unreclaimable_growth = max(0, last_mem["s_unreclaim_kib"] - first_mem["s_unreclaim_kib"])
    cma_limit = uint(manifest, "cma_deficit_limit_kib", "manifest")
    unreclaim_limit = uint(manifest, "unreclaim_increase_limit_kib", "manifest")
    guardrails = {"cma_final_deficit_kib": cma_end_deficit,
                  "cma_final_deficit_limit_kib": cma_limit,
                  "unreclaimable_final_increase_kib": unreclaimable_growth,
                  "unreclaimable_increase_limit_kib": unreclaim_limit,
                  "probe_guardrails_pass": cma_end_deficit <= cma_limit and
                                           unreclaimable_growth <= unreclaim_limit}
    return {"status": "PASS" if guardrails["probe_guardrails_pass"] else "FAIL",
            "lifecycle_status": "PASS",
            "coherent_mapping_status": "PASS" if require_coherent else "NOT_RUN",
            "scope": "six repeated short MIC+HYBRID lifecycle cycles",
            "runs": results, "memory_probe_guardrails": guardrails,
            "T_E2E_02": "PARTIAL_NOT_CLOSED", "T_DMA_03": "PARTIAL_NOT_CLOSED",
            "not_covered": ["long-duration stability", "audio-SG pause/descriptor exhaustion under HP0 pressure",
                            "fault injection and bounded recovery", "queue growth under sustained load"]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence_root", type=Path)
    args = parser.parse_args()
    try:
        result = verify(args.evidence_root)
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except (EvidenceError, OSError, ValueError, KeyError, TypeError) as exc:
        print(f"FAIL: P6_003_RESTART {exc}", file=sys.stderr)
        return 1
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
