"""Recompute the baseline diagnostic intervals from the archived board logs."""
import importlib.util
import json
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
CHECKER = ROOT / "tests/dma/board/check_t5_m5_submission_pair.py"
EVIDENCE = ROOT / "reports/P7-001/20261129-t5-board-integration/raw"
OUTPUT = Path(__file__).resolve().parent / "baseline-intervals.json"

spec = importlib.util.spec_from_file_location("m5_pair_checker", CHECKER)
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)
result = {
    "baseline_commit": "35f81735a2c7ddec330d977da98070dc8cedd48f",
    "evidence_path": str(EVIDENCE / "t5-ab-01..03/panel-{out,ffn3}/{full,terminal}.log"),
    "samples": {},
    "summary": {},
}
for rep in ("t5-ab-01", "t5-ab-02", "t5-ab-03"):
    result["samples"][rep] = {}
    for projection in ("out", "ffn3"):
        row = checker.parse_run(EVIDENCE / rep / f"panel-{projection}", projection)
        result["samples"][rep][projection] = {
            key: row[key] for key in (
                "run_id", "identity", "issue_gap_ns", "case_to_start_ns", "m6_cycles",
                "projection_elapsed_ns", "ordering_status", "functional_completion_status",
            )
        }
for projection in ("out", "ffn3"):
    rows = [result["samples"][rep][projection] for rep in result["samples"]]
    def stat(field):
        values = [row[field]["mean"] for row in rows]
        return {"per_campaign": values, "mean_ns": statistics.mean(values),
                "median_ns": statistics.median(values)}
    result["summary"][projection] = {
        "case_to_start": stat("case_to_start_ns"),
        "start_to_tx_issue": stat("issue_gap_ns"),
        "m6_cycles_per_campaign": [row["m6_cycles"]["sum"] for row in rows],
        "m6_cycles_mean": statistics.mean(row["m6_cycles"]["sum"] for row in rows),
        "projection_elapsed_ns": [row["projection_elapsed_ns"]["duration"] for row in rows],
        "projection_elapsed_mean_ns": statistics.mean(row["projection_elapsed_ns"]["duration"] for row in rows),
    }
OUTPUT.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
print(json.dumps(result["summary"], indent=2))
