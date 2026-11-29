"""Exercise timing/restoration checker predicates with synthetic host-only inputs."""
from __future__ import annotations
import importlib.util
import json
from pathlib import Path
import tempfile

HERE = Path(__file__).resolve().parent
WORKTREE = HERE.parents[3]
CHECKER = WORKTREE / "tests/dma/board/check_t5_navigator_board_pair.py"
spec = importlib.util.spec_from_file_location("check_t5_pair", CHECKER)
checker = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(checker)

source = HERE / "campaign-fixtures/panel-out/full.log"
lines = source.read_text(encoding="utf-8").splitlines()
run = "T5_panel_out"
lengths = {tag: (77832 if tag in (1, 13) else 38920) for tag in range(1, 25)}

def expected_reject(name: str, action) -> str:
    try:
        action()
    except ValueError as exc:
        return f"CASE {name} expected=REJECT actual=REJECT reason={exc}"
    raise SystemExit(f"{name}: expected rejection")

records = [line for line in lines if f" {run} " in line and (" START " in line or " EVENT " in line)]
valid = checker.parse_timings(records, run, lengths)
if valid["work_count"] != 24 or len(valid["samples"]) != 24:
    raise SystemExit("valid timing control did not cover 24 works")
report = ["Synthetic timing/restoration predicate checks; no board access.",
          "CASE valid_timing expected=ACCEPT actual=ACCEPT work_count=24"]

mutations = {
    "missing_rx": lambda rows: [row for row in rows if not (" EVENT kind=RX " in row and " tag=1 " in row)],
    "pl_length_mismatch": lambda rows: [row.replace("kind=PL epoch=1 tag=1", "kind=PL epoch=1 tag=1", 1).replace("in=77832", "in=20488", 1) if " EVENT kind=PL " in row and " tag=1 " in row else row for row in rows],
    "completion_before_start": lambda rows: [row.replace("ns=411380538178", "ns=1") if " EVENT kind=PL " in row and " tag=1 " in row else row for row in rows],
    "event_wrong_epoch": lambda rows: [row.replace("EVENT kind=RX epoch=1 tag=1", "EVENT kind=RX epoch=2 tag=1") if " EVENT kind=RX " in row and " tag=1 " in row else row for row in rows],
}
for name, mutate in mutations.items():
    report.append(expected_reject(name, lambda mutate=mutate: checker.parse_timings(mutate(records), run, lengths)))

boot = "01234567-89ab-cdef-0123-456789abcdef"
with tempfile.TemporaryDirectory(prefix="t5-lifecycle-check-") as tmp:
    root = Path(tmp)
    for state in checker.LIFECYCLE_STATES:
        (root / f"{state}.txt").write_text(f"kernel boot snapshot\n{boot}\n", encoding="utf-8")
    (root / "restore.result").write_text("RESTORED_JOINT_IDLE\n", encoding="utf-8")
    ok = checker.verify_lifecycle(root)
    if ok["status"] != "PASS":
        raise SystemExit("valid restoration control did not pass")
    report.append("CASE valid_same_boot_restore expected=ACCEPT actual=ACCEPT")
    (root / "panel-after.txt").write_text("kernel boot snapshot\n11111111-89ab-cdef-0123-456789abcdef\n", encoding="utf-8")
    report.append(expected_reject("different_boot_id", lambda: checker.verify_lifecycle(root)))
    (root / "panel-after.txt").write_text(f"kernel boot snapshot\n{boot}\n", encoding="utf-8")
    (root / "restore.result").write_text("RESTORE_FAILED\n", encoding="utf-8")
    report.append(expected_reject("restore_not_joint_idle", lambda: checker.verify_lifecycle(root)))

(HERE / "timing-restoration-negative-tests.log").write_text("\n".join(report) + "\n", encoding="utf-8")
print("\n".join(report))
