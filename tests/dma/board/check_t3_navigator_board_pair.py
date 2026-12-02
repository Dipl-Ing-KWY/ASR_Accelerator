"""Verify a live T3 board pair and report timestamps from the same driver."""
import argparse
import json
from pathlib import Path
import statistics
from check_p6_002_full_projection import verify_log

PREFIX = "ASR_P6_002_FULL_REPLAY_TRACE"


def timings(path, run_id, input_bytes):
    starts, done, completed = {}, {}, set()
    for line in path.read_text(encoding="utf-8").splitlines():
        words = line.split()
        if words[:2] != [PREFIX, run_id]:
            continue
        kind = words[2]
        fields = dict(word.split("=", 1) for word in words[3:] if "=" in word)
        if kind not in ("START", "EVENT", "WORK_COMPLETE"):
            continue
        tag = int(fields["tag"])
        if kind == "START":
            if tag in starts:
                raise ValueError("duplicate M6 START")
            starts[tag] = int(fields["ns"])
        elif kind == "EVENT":
            per_work = done.setdefault(tag,{})
            event = fields["kind"]
            if event not in ("PL","TX","RX") or event in per_work:
                raise ValueError("invalid or duplicate completion event")
            if event in ("TX","RX") and tuple(fields.get(k) for k in ("valid","result","duplicate")) != ("1","0","0"):
                raise ValueError("DMA event failure")
            if event == "PL" and (fields.get("out") != "1024" or fields.get("in") != str(input_bytes)):
                raise ValueError("M6 completion length mismatch")
            per_work[event] = int(fields["ns"])
        else:
            if tag in completed or fields.get("actual") != "1024" or fields.get("in") != str(input_bytes) or fields.get("pass") != "1":
                raise ValueError("physical work length/status mismatch")
            completed.add(tag)
    if len(starts) != 24 or set(starts) != set(done) or set(starts) != completed:
        raise ValueError("missing paired work timing records")
    samples = []
    for tag, start in sorted(starts.items()):
        events = done[tag]
        if events.keys() != {"PL","TX","RX"} or min(events.values()) < start:
            raise ValueError("incomplete or inconsistent event timestamps")
        samples.append({"tag":tag,"start_to_pl_irq_ns":events["PL"]-start,
                        "start_to_all_completions_ns":max(events.values())-start})
    metrics = {metric:{"sum_ns":sum(row[metric] for row in samples),
                       "median_ns":statistics.median(row[metric] for row in samples)}
               for metric in ("start_to_pl_irq_ns","start_to_all_completions_ns")}
    return {"work_count":24,"samples":samples,"metrics":metrics}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("evidence",type=Path)
    ap.add_argument("--package",type=Path,required=True)
    args=ap.parse_args()
    metadata=json.loads((args.package/"manifest.json").read_text())
    if not metadata["candidate_ready"] or (args.evidence/"restore.result").read_text().strip() != "RESTORED_JOINT_IDLE":
        raise ValueError("candidate package or restoration evidence is incomplete")
    states = ("initial","serial-before","serial-after","overlap-before","overlap-after","restored")
    boot_ids = {(args.evidence/f"{state}.txt").read_text().splitlines()[-1] for state in states}
    if len(boot_ids) != 1 or not next(iter(boot_ids)):
        raise ValueError("paired runs were not on one uninterrupted boot")
    results={}
    for mode in ("serial","overlap"):
        image=(args.evidence/f"{mode}.image.sha256").read_text().split()[0]
        if image != metadata["files"][f"{mode}16.bin"]:
            raise ValueError(f"{mode} bitstream identity mismatch")
        for node, length in (("out",77832),("ffn3",20488)):
            directory=args.evidence/f"{mode}-{node}"
            run=verify_log(directory/"terminal.log",node,args.package/"reference",16)
            if run != f"T3_{mode}_{node}":
                raise ValueError("board run identity mismatch")
            results[f"{mode}-{node}"]=timings(directory/"full.log",run,length)
    print(json.dumps({"timing_scope":"M6 START trace to kernel IRQ/completions; no hardware cycle conversion",
                      "results":results},indent=2))


if __name__ == "__main__":
    main()
