"""Run negative host-checker cases against copied synthetic fixtures only."""
from __future__ import annotations
import json
import shutil
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORKTREE = HERE.parents[3]
SOURCE = HERE / "campaign-fixtures"
BUNDLE = Path(r"D:\Github_Project\ASR_Accelerator\build\tests\navigator-16x16-candidate")
CHECKER = WORKTREE / "tests/dma/board/check_t5_navigator_board_pair.py"
OUT = HERE / "negative-cases"
if OUT.exists():
    if OUT.parent != HERE:
        raise SystemExit(f"refusing to clear test output outside report raw: {OUT}")
    shutil.rmtree(OUT)
OUT.mkdir(parents=True, exist_ok=True)
cases = {
    "unexpected_fill_on_hit": ("panel-out", "cache_cmd=2", "cache_cmd=1"),
    "aggregate_digest_corruption": ("panel-ffn3", "7a43e98330d44143f1725f88043c0c5b6a7670f2d8865105b8aefef1bf81ddcb", "0" * 64),
}
lines = ["Negative checker tests use copied SYNTHETIC fixtures; no board access."]
for name, (folder, old, new) in cases.items():
    case_root = OUT / name / "campaign"
    shutil.copytree(SOURCE, case_root)
    for filename in ("terminal.log", "full.log"):
        path = case_root / folder / filename
        path.write_text(path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8", newline="\n")
    proc = subprocess.run(["python", str(CHECKER), "--campaign-dir", str(case_root), "--bundle", str(BUNDLE)],
                          text=True, capture_output=True, check=False)
    passed = proc.returncode == 1 and proc.stdout == ""
    if not passed:
        raise SystemExit(f"{name}: expected checker exit 1; got {proc.returncode}\n{proc.stdout}\n{proc.stderr}")
    lines.extend([f"CASE {name} expected_exit=1 actual_exit={proc.returncode}", proc.stderr.rstrip()])
    (OUT / name / "result.json").write_text(json.dumps({"case": name, "expected_exit": 1,
       "actual_exit": proc.returncode, "stderr": proc.stderr}, indent=2) + "\n", encoding="utf-8")
(HERE / "negative-tests.log").write_text("\n".join(lines) + "\n", encoding="utf-8")
print("\n".join(lines))
