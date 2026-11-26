#!/usr/bin/env python3
"""Check that a bounded live reader pause preserves the complete MIC stream."""
import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

from check_p6_002_mic_hybrid import (
    EvidenceError,
    compare_streams,
    require,
    stream_rows,
    verify_capture,
    verify_irq_delta,
    verify_live_hybrid_jobs,
    verify_replay_ingest,
    verify_runner,
    verify_stream_identity,
)


def verify(root: Path) -> dict:
    live = root / "live"
    capture = verify_capture(live, 224, True)
    hybrid = stream_rows(live / "results.jsonl")
    jobs = verify_live_hybrid_jobs(live, capture, hybrid)
    irq = verify_irq_delta(live, jobs["m5_jobs"] * 96)
    require(irq[64] == 224, "HP1 IRQ count differs from the 224-capture period fixture")
    replay = live / "cpu-replay"
    pcm_hash = (live / "capture.sha256").read_text(encoding="ascii").strip()
    require(re.fullmatch(r"[0-9a-f]{64}", pcm_hash) is not None, "invalid live PCM digest")
    require((root / "pcm-recheck.txt").read_text(encoding="ascii").split() ==
            ["3670016", pcm_hash], "board PCM length or pre/post CPU replay identity differs")
    verify_runner(replay / "runner.json", "CPU_ONLY", 0, pcm_hash)
    verify_stream_identity(replay / "recognizer.log", 0)
    verify_replay_ingest(live / "ingest.log", replay / "ingest.log", capture["final_samples"])
    comparison = compare_streams(hybrid, stream_rows(replay / "results.jsonl"))

    records = (live / "kmsg.txt").read_text(encoding="utf-8").splitlines()
    anchor = max(i for i, line in enumerate(records) if ";ASR_P6003_READER_PAUSE " in line)
    target = re.search(r";ASR_P6003_READER_PAUSE out=(/tmp/[a-z0-9_]+) ", records[anchor])
    require(target is not None, "invalid board reader-pause output identity")
    begin_marker = f";ASR_P6002_MIC_BEGIN out={target[1]}/live"
    end_marker = f";ASR_P6002_MIC_END out={target[1]}/live"
    begin = max(i for i, row in enumerate(records[:anchor]) if row.endswith(begin_marker))
    end = min(i for i in range(anchor, len(records)) if records[i].endswith(end_marker))
    records = records[begin:end + 1]

    def event(key):
        indices = [i for i, line in enumerate(records) if line.split(";", 1)[-1].startswith(key)]
        require(len(indices) == 1, f"expected exactly one {key}")
        return indices[0]

    start, closed = event("ASR_MIC START "), event("ASR_MIC SOURCE_CLOSED ")
    pause, resume = event("ASR_P6003_READER_PAUSE "), event("ASR_P6003_READER_RESUME ")
    require(start < pause < resume < closed, "reader pause escaped the live capture window")
    require(any(";ASR_HYBRID M5 job_id=" in row for row in records[start:pause]),
            "pause did not follow a real HP0 GEMM completion")
    require(re.search(r"^State:\s+T", (root / "reader-state-during.txt").read_text()) is not None,
            "Linux did not observe the feeder stopped")
    window = records[pause + 1:resume]
    period_callbacks = sum(";ASR_MIC PERIOD " in row for row in window)
    require(period_callbacks > 0, "no HP1 period callback while userspace reader was stopped")
    snapshots = [root / f"vmalloc-{name}.txt" for name in ("before", "paused", "after")]
    mappings = None
    if all(path.is_file() for path in snapshots):
        def coherent(path):
            return Counter(row.strip() for row in path.read_text(encoding="utf-8").splitlines()
                           if "dma-coherent" in row.split())

        old, active, end = map(coherent, snapshots)
        require(old == end and sum(active.values()) > sum(old.values()),
                "DMA coherent virtual mappings did not return to the same baseline")
        mappings = {"before": sum(old.values()), "paused": sum(active.values()),
                    "after": sum(end.values()), "baseline_mappings_restored": True}
    return {"status": "PASS", "scope": "finite physical MIC capture, two-second userspace backpressure",
            "paused_s": (int(records[resume].split(",")[2]) -
                         int(records[pause].split(",")[2])) / 1e6,
            "hp1_period_callbacks_while_reader_stopped": period_callbacks,
            "m5_jobs_completed_while_reader_stopped": sum(";ASR_HYBRID M5 job_id=" in row for row in window),
            "live": jobs, "irq_delta": irq, "cpu_replay": comparison,
            "pcm_verified_on_board": pcm_hash, "coherent_virtual_mappings": mappings}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.evidence), indent=2))
    except (EvidenceError, OSError, ValueError, KeyError, TypeError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
