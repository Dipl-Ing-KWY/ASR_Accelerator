#!/usr/bin/env python3
"""Independent paired checker for T5 M5 DMA submission timing runs.

A campaign has 01..04-{baseline,candidate}-{out,ffn3} run directories.
The checker separates M6 cycles, Linux START-to-TX_ISSUE latency, and
per-projection CASE-to-last-M6-completion elapsed time.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

PREFIX = "ASR_P6_002_FULL_REPLAY_TRACE"
PROJECTIONS = ("out", "ffn3")
GOLDEN = {
    "out": (1011904, "8c57825ce509ba9c142662fcc1e82ecfa6342996702629a348ff5a9cd71aaab6"),
    "ffn3": (266432, "7a43e98330d44143f1725f88043c0c5b6a7670f2d8865105b8aefef1bf81ddcb"),
}
NUM = re.compile(r"(?:^|\s)([A-Za-z_][A-Za-z0-9_]*)=([^\s]+)")


def fail(message: str) -> None:
    raise ValueError(message)


def fields(line: str) -> dict[str, str]:
    return dict(NUM.findall(line))


def read_hash(path: Path) -> str:
    if not path.is_file():
        fail(f"missing identity file: {path}")
    m = re.match(r"\s*([0-9a-fA-F]{64})\s+", path.read_text(encoding="utf-8"))
    if not m:
        fail(f"malformed SHA-256 identity file: {path}")
    return m.group(1).lower()


def parse_run(run_dir: Path, projection: str) -> dict:
    key = run_dir.name
    full_path = run_dir / "full.log"
    terminal_path = run_dir / "terminal.log"
    if not full_path.is_file() or not terminal_path.is_file():
        fail(f"{root}: missing complete {key} full.log/terminal.log snapshot")
    full = full_path.read_text(encoding="utf-8", errors="strict")
    terminal = terminal_path.read_text(encoding="utf-8", errors="strict")
    lines = [line for line in full.splitlines() if PREFIX in line]
    if not lines:
        fail(f"{key}: no trace records")
    vector_rows = [fields(x) for x in lines if " VECTOR " in x]
    if len(vector_rows) != 1:
        fail(f"{key}: expected exactly one VECTOR identity")
    vector = vector_rows[0]
    trace_labels = {line.split(PREFIX, 1)[1].strip().split()[0] for line in lines}
    if len(trace_labels) != 1:
        fail(f"{key}: mixed trace labels: {sorted(trace_labels)}")
    if vector.get("projection") != projection or vector.get("works") != "24":
        fail(f"{key}: wrong projection or work count in VECTOR")
    # These immutable firmware/profile inputs define that both campaigns drove
    # the same fixed input and trace-capable diagnostic image configuration.
    identity_keys = ("firmware", "bytes", "sha256", "manifest_sha256",
                     "validation_sha256", "control_profile_sha256", "array_side",
                     "tx_bytes_out", "tx_bytes_ffn3", "tile_bytes", "works")
    identity = {k: vector.get(k) for k in identity_keys}
    if any(v is None for v in identity.values()):
        fail(f"{key}: VECTOR is incomplete")
    starts: dict[int, int] = {}
    tx_issue: dict[int, int] = {}
    arm: dict[int, int] = {}
    tx_begin: dict[int, int] = {}
    cases: dict[int, int] = {}
    m6_cycles: dict[int, tuple[int, int]] = {}
    work_ok: set[int] = set()
    complete: set[int] = set()
    work_complete_count = 0
    complete_count = 0
    job_gen = []
    reset_job_gen = []
    tables = {}
    aggregates = []
    for line in lines:
        f = fields(line)
        if " ARM " in line:
            if f.get("projection") not in (None, projection):
                continue
            if "tag" in f and "ns" in f:
                arm[int(f["tag"])] = int(f["ns"])
        elif " START " in line and "ns" in f:
            starts[int(f["tag"])] = int(f["ns"])
        elif " TX_BEGIN " in line and "ns" in f:
            tx_begin[int(f["tag"])] = int(f["ns"])
        elif " TX_ISSUE " in line and "ns" in f:
            tx_issue[int(f["tag"])] = int(f["ns"])
        elif " CASE " in line and "begin_ns" in f:
            cases[int(f["tag"])] = int(f["begin_ns"])
        elif " M6_CYCLES " in line:
            tag, cycles, ns = int(f["tag"]), int(f["cycles"]), int(f["complete_ns"])
            if tag in m6_cycles:
                fail(f"{key}: duplicate M6_CYCLES for tag {tag}")
            if int(f["lo"], 16) + (int(f["hi"], 16) << 32) != cycles:
                fail(f"{key}: M6_CYCLES counter/readback mismatch for tag {tag}")
            m6_cycles[tag] = (cycles, ns)
        elif " JOB_GEN " in line and f.get("pass") == "1":
            job_gen.append((int(f["value"], 16), int(f["readback"]), int(f["writes"])))
        elif " RESET_JOB_GEN " in line:
            reset_job_gen.append((int(f["lo"], 16), int(f["hi"], 16)))
        elif " TABLE " in line:
            if int(f["index"]) in tables:
                fail(f"{key}: duplicate TABLE index {f['index']}")
            tables[int(f["index"])] = f
        elif " WORK_COMPLETE " in line:
            work_complete_count += 1
            if (f.get("projection"), f.get("out"), f.get("actual"), f.get("armed"),
                f.get("start"), f.get("tx"), f.get("rx"), f.get("m6"),
                f.get("golden"), f.get("guards"), f.get("pass")) != (
                    projection, "1024", "1024", "1", "1", "1", "1", "1", "1", "1", "1"):
                fail(f"{key}: failed/incomplete per-work completion record: {f}")
            work_ok.add(int(f["tag"]))
        elif " COMPLETE " in line:
            complete_count += 1
            tag = int(f["tag"])
            expected_in = ((77832 if tag in (1, 13) else 38920) if projection == "out"
                           else (20488 if tag in (1, 13) else 10248))
            if (f.get("tx_sr"), f.get("rx_sr"), f.get("actual"), f.get("irq"),
                f.get("irq_state"), f.get("status"), int(f.get("in", "-1")),
                f.get("out")) != (
                "00000002", "00000002", "1024", "00000001", "00000002", "00000002",
                expected_in, "1024"):
                fail(f"{key}: three-way DMA/M6 COMPLETE status/length failure: {f}")
            complete.add(tag)
    aggregates = [fields(line) for line in full.splitlines() if " AGGREGATE " in line]
    expected_tags = set(range(1, 25))
    for name, values in (("ARM", arm), ("START", starts), ("TX_ISSUE", tx_issue),
                         ("TX_BEGIN", tx_begin), ("CASE", cases), ("M6_CYCLES", m6_cycles)):
        if set(values) != expected_tags:
            fail(f"{key}: {name} tags incomplete/extra: {sorted(set(values) ^ expected_tags)}")
    if work_ok != expected_tags or complete != expected_tags or work_complete_count != 24 or complete_count != 24:
        fail(f"{key}: incomplete WORK_COMPLETE/three-way COMPLETE evidence")
    if len(tables) != 24 or set(tables) != set(range(24)):
        fail(f"{key}: fixed T5 table does not have exactly 24 ordered rows")
    full_bytes, hit_bytes = (77832, 38920) if projection == "out" else (20488, 10248)
    for i in range(24):
        row = tables[i]
        expected_in = full_bytes if i in (0, 12) else hit_bytes
        expected_cmd = "1" if i in (0, 12) else "2"
        if (row.get("work"), row.get("in"), row.get("out"), row.get("cache_cmd"), row.get("pass")) != (
                str(i), str(expected_in), "1024", expected_cmd, "1"):
            fail(f"{key}: table row {i} violates frozen FILL/HIT packet contract")
    expected_tx, expected_sha = GOLDEN[projection]
    if len(job_gen) != 1 or job_gen[0][0] == 0 or job_gen[0][1:] != (1, 1):
        fail(f"{key}: missing/nonzero T5 job-generation assignment and readback")
    if len(reset_job_gen) != 2 or any(x != (0, 0) for x in reset_job_gen):
        fail(f"{key}: expected initial/final JOB_GEN reset readbacks of zero")
    if len(aggregates) != 1 or (int(aggregates[0].get("works", "-1")),
            int(aggregates[0].get("bytes", "-1")), aggregates[0].get("sha256"),
            aggregates[0].get("golden_sha256"), aggregates[0].get("golden"),
            aggregates[0].get("pass")) != (24, 24576, expected_sha, expected_sha, "1", "1"):
        fail(f"{key}: aggregate/GOLDEN output differs from independent frozen reference")
    if sum(int(fields(x).get("in", "0")) for x in lines if " WORK_COMPLETE " in x) != expected_tx:
        fail(f"{key}: total input bytes differ from fixed T5 table")
    issue_gaps = []
    case_start = []
    for tag in range(1, 25):
        if not arm[tag] < starts[tag] < tx_begin[tag] < tx_issue[tag]:
            fail(f"{key}: tag {tag} violates S2MM ARM < M6 START < TX_BEGIN < physical TX_ISSUE")
        issue_gaps.append(tx_issue[tag] - starts[tag])
        case_start.append(starts[tag] - cases[tag])
        if cases[tag] > starts[tag] or m6_cycles[tag][1] <= starts[tag]:
            fail(f"{key}: tag {tag} has inconsistent CASE/START/M6 completion timestamps")
    for logfile in (full, terminal):
        if f"FINAL_STOP projection={projection} works=24 mm2s_halted=1 s2mm_halted=1 callbacks_drained=1 irq_drained=1 m6_reset=1 buffers_freed=1 channels_released=1 firmware_released=1 pass=1" not in logfile:
            fail(f"{key}: missing safe FINAL_STOP in both logs")
    total_m6 = sum(v[0] for v in m6_cycles.values())
    elapsed = max(v[1] for v in m6_cycles.values()) - min(cases.values())
    if elapsed <= 0:
        fail(f"{key}: nonpositive full projection window")
    return {
        "run": key, "run_id": next(iter(trace_labels)), "identity": identity,
        "trace_mode": "T5_panel_trace_v1" if all(x in full for x in (" ARM ", " START ", " TX_ISSUE ", " M6_CYCLES ")) else "incomplete",
        "issue_gap_ns": {"samples": issue_gaps, "mean": sum(issue_gaps) / 24,
                         "median": sorted(issue_gaps)[11] + (sorted(issue_gaps)[12] - sorted(issue_gaps)[11]) / 2,
                         "p95": sorted(issue_gaps)[22]},
        "case_to_start_ns": {"samples": case_start, "mean": sum(case_start) / 24,
                             "median": (sorted(case_start)[11] + sorted(case_start)[12]) / 2,
                             "p95": sorted(case_start)[22]},
        "m6_cycles": {"per_work": [m6_cycles[t][0] for t in range(1, 25)], "sum": total_m6},
        "projection_elapsed_ns": {"start": min(cases.values()), "end": max(v[1] for v in m6_cycles.values()), "duration": elapsed},
        "ordering_status": "PASS", "functional_completion_status": "PASS",
    }


def load_campaign(root: Path) -> dict:
    if not root.is_dir():
        fail(f"campaign directory not found: {root}")
    image_hash = read_hash(root / "panel.image.sha256")
    software_hashes = {"baseline": read_hash(root / "baseline.software.sha256"),
                       "candidate": read_hash(root / "candidate.software.sha256")}
    if software_hashes["baseline"] == software_hashes["candidate"]:
        fail("baseline and candidate module SHA-256 values are identical")
    runs = {}
    for i in range(1, 5):
        expected_order = ("baseline", "candidate") if i in (1, 3) else ("candidate", "baseline")
        for mode in expected_order:
            for p in PROJECTIONS:
                key = f"{i:02d}-{mode}-{p}"
                item = parse_run(root / key, p)
                expected_run = f"M5_{i:02d}_{mode}_{p}"
                if item["run_id"] != expected_run:
                    fail(f"{key}: trace run ID differs from required paired schedule")
                item["image_sha256"] = image_hash
                item["software_sha256"] = software_hashes[mode]
                item["mode"] = mode
                runs[key] = item
    # Preserve the input/package manifest as evidence; it may contain several
    # sha256sum rows, so its exact file digest is the pairing identity.
    assets = root / "assets.sha256"
    if not assets.is_file():
        fail("missing common assets.sha256 campaign identity")
    return {"image_sha256": image_hash, "software_sha256": software_hashes,
            "assets_sha256": hashlib.sha256(assets.read_bytes()).hexdigest(),
            "runs": runs, "restoration": verify_restoration(root)}


def verify_restoration(root: Path) -> dict:
    result_file = root / "restore.result"
    if not result_file.is_file() or result_file.read_text(encoding="utf-8").strip() != "RESTORED_JOINT_IDLE":
        fail("campaign missing exact RESTORED_JOINT_IDLE recovery record")
    states = []
    for name in ("initial.txt", "panel-before.txt", "panel-after.txt", "restored.txt"):
        path = root / name
        if not path.is_file():
            fail(f"campaign missing lifecycle state: {name}")
        state_text = path.read_text(encoding="utf-8")
        matches = re.findall(r"(?im)^boot_id\s*[:=]\s*([0-9a-f-]{36})\s*$", state_text)
        if not matches:
            matches = re.findall(r"(?im)^([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\s*$", state_text)
        if len(matches) != 1:
            fail(f"{name}: expected one boot_id UUID")
        states.extend(matches)
    if len(set(states)) != 1:
        fail("campaign lifecycle snapshots cross boot IDs")
    return {"status": "PASS", "boot_id": states[0], "restore_result": "RESTORED_JOINT_IDLE"}


def compare(campaign: dict) -> dict:
    old_items, new_items = [], []
    for i in range(1, 5):
        for p in PROJECTIONS:
            a = campaign["runs"][f"{i:02d}-baseline-{p}"]
            b = campaign["runs"][f"{i:02d}-candidate-{p}"]
            for key in ("identity", "image_sha256", "trace_mode"):
                if a[key] != b[key]:
                    fail(f"pair {i} panel-{p}: baseline/candidate differ in {key}")
            if a["software_sha256"] == b["software_sha256"]:
                fail(f"pair {i} panel-{p}: driver software hashes are identical")
            old_items.append(a); new_items.append(b)
    old_cycles = sum(x["m6_cycles"]["sum"] for x in old_items) / 4
    new_cycles = sum(x["m6_cycles"]["sum"] for x in new_items) / 4
    old_issue = sum(x["issue_gap_ns"]["mean"] for x in old_items) / len(old_items)
    new_issue = sum(x["issue_gap_ns"]["mean"] for x in new_items) / len(new_items)
    old_case_start = sum(x["case_to_start_ns"]["mean"] for x in old_items) / len(old_items)
    new_case_start = sum(x["case_to_start_ns"]["mean"] for x in new_items) / len(new_items)
    old_elapsed = sum(x["projection_elapsed_ns"]["duration"] for x in old_items) / 4
    new_elapsed = sum(x["projection_elapsed_ns"]["duration"] for x in new_items) / 4
    def delta(before: float, after: float) -> dict:
        return {"old": before, "new": after, "delta": after - before,
                "improvement_percent": 100.0 * (before - after) / before if before else None}
    return {
        "status": "PASS_PAIR_INTEGRITY",
        "metrics": {
            "m6_cycles_both_projections_mean_per_pair": delta(old_cycles, new_cycles),
            "case_begin_to_start_mean_ns_all_works": delta(old_case_start, new_case_start),
            "start_to_tx_issue_mean_ns_all_works": delta(old_issue, new_issue),
            "full_projection_elapsed_ns_sum_out_plus_ffn3_mean_per_pair": delta(old_elapsed, new_elapsed),
        },
        "scope": "M6 cycles, diagnostic Linux wall timestamps, and per-projection elapsed are reported separately",
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--campaign-dir", type=Path, required=True, help="single interleaved 4-pair campaign root")
    ap.add_argument("--result-json", type=Path, required=True)
    args = ap.parse_args()
    try:
        campaign = load_campaign(args.campaign_dir)
        result = {"campaign": campaign, "pair": compare(campaign)}
        args.result_json.parent.mkdir(parents=True, exist_ok=True)
        args.result_json.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    except (OSError, KeyError, TypeError, ValueError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    print("PASS: four interleaved pairs matched image/input/profile/trace mode; distinct M5 software hashes; same-boot recovery")
    for metric, values in result["pair"]["metrics"].items():
        print(f"{metric}: old={values['old']:.1f} new={values['new']:.1f} delta={values['delta']:.1f} improvement={values['improvement_percent']:.2f}%")
    print(f"result: {args.result_json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
