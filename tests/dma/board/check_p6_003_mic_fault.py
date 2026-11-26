#!/usr/bin/env python3
"""Verify bounded client-fault propagation and a fresh short board session."""
import argparse
import json
import re
import sys
from pathlib import Path

from check_p6_002_hybrid_comparison import load_markers, require
from check_p6_002_mic_hybrid import EvidenceError, verify_short


def verify(root: Path, recovery: Path, poststate: Path) -> dict:
    meta = json.loads((root / "runner.json").read_text(encoding="utf-8"))
    require(meta["fault_sent"] is True and meta["feeder_exit"] == 1
            and meta["mic_module_unloaded"] is True
            and meta["projection_module_unloaded"] is False, "fault harness result differs")
    require((root / "adapter.exit").read_text(encoding="ascii").strip() == "0",
            "fault harness reported failure")
    recognizer = root / "recognizer.log"
    require(load_markers(recognizer, "ASR_ORT_CONFIG ") ==
            [{"intra_op_threads": "2", "fixed_backend": "1"}], "fault run was not HYBRID")
    fails = load_markers(root / "ingest.log", "MIC_FAIL ")
    require(len(fails) == 1 and fails[0]["child_status"] == "15" and fails[0]["captured"] == "0",
            "feeder did not propagate SIGTERM as an explicit failure")
    rows = [json.loads(line) for line in (root / "results.jsonl").read_text(encoding="utf-8").splitlines()]
    require(all(row.get("type") == "partial" for row in rows), "failed stream published a final")

    raw = (root / "kmsg.txt").read_text(encoding="utf-8").splitlines()
    anchor = max(i for i, row in enumerate(raw) if ";ASR_P6003_FAULT " in row)
    target = re.search(r";ASR_P6003_FAULT out=(/tmp/[a-z0-9_]+/mic-recognizer-kill) ", raw[anchor])
    require(target is not None, "invalid board fault output identity")
    begin = max(i for i, row in enumerate(raw[:anchor])
                if row.endswith(f";ASR_P6003_MIC_BEGIN out={target[1]}"))
    end = min(i for i in range(anchor, len(raw))
              if raw[i].endswith(f";ASR_P6003_MIC_END out={target[1]}"))
    records = raw[begin:end + 1]
    seq = [int(row.split(",", 2)[1]) for row in records]
    require(seq == list(range(seq[0], seq[0] + len(seq))), "cannot prove complete kernel sequence")
    def location(marker):
        return next(i for i, row in enumerate(records) if ";" + marker in row)

    start = location("ASR_MIC START ")
    fault = location("ASR_P6003_FAULT ")
    closed = location("ASR_MIC SOURCE_CLOSED ")
    stopped = location("ASR_MIC STOP ")
    require(start < location("ASR_HYBRID M5 job_id=") < fault < closed < stopped,
            "fault did not follow PL execution while MIC was recording")
    require(" safe=1 result=0 " in records[stopped], "audio driver did not stop safely")
    require(not any("M5_OFFLINE" in row or "M5_STOP_FAIL" in row for row in records),
            "projection executor reported unproven shutdown")
    events = [row for row in records[fault + 1:closed] if ";ASR_MIC PERIOD " in row]
    require(events, "no further audio DMA completion observed after client fault")

    require("BOTH_MODULES_UNLOADED" in poststate.read_text(encoding="utf-8"),
            "normal projection unload after fault was not proven")
    recovered = verify_short(recovery)
    old = load_markers(root / "kernel.log", "ASR_HYBRID M5 ")
    new = load_markers(recovery / "short/kernel.log", "ASR_HYBRID M5 ")
    require(len(old) > 0 and len(new) == 2 and
            max(int(job["job_id"]) for job in old) < min(int(job["job_id"]) for job in new),
            "fresh session lacks new physical PL jobs")
    return {"status": "PASS", "scope": "bounded recognizer client fault and fresh short session",
            "fault_child_signal": 15, "feeder_exit": meta["feeder_exit"],
            "fault_s_after_start": (int(records[fault].split(",")[2]) -
                                    int(records[start].split(",")[2])) / 1e6,
            "audio_period_callbacks_after_fault_before_closed": len(events),
            "interrupted_final_count": 0, "recovery": recovered}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fault", type=Path)
    parser.add_argument("recovery", type=Path)
    parser.add_argument("poststate", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.fault, args.recovery, args.poststate), indent=2))
    except (EvidenceError, OSError, KeyError, TypeError, ValueError, StopIteration) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
