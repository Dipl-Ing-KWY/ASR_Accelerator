"""Archive the frozen-commit EDGE_ONLY XSim run into this task report."""
from __future__ import annotations
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORKTREE = HERE.parents[3]
BUILD = WORKTREE / "build/t5-timing-r2-verified-edge"
OUT = HERE / "edge-only"
EXPECTED_COMMIT = "f6a95ba7fa6172e9631dd98e2ebac0f52ba08540"
if subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=WORKTREE, text=True).strip() != EXPECTED_COMMIT:
    raise SystemExit("EDGE_ONLY archive must use the frozen f6a95ba source commit")
execution = json.loads((BUILD / "execution.json").read_text(encoding="utf-8-sig"))
fixture = execution["fixture"]
if fixture.get("source_commit") != EXPECTED_COMMIT or execution["exit"] != {"elab": 0, "sim": 0, "compile": 0}:
    raise SystemExit("XSim fixture metadata does not match the frozen source or clean exits")
sim = (BUILD / "sim.log").read_text(encoding="utf-8", errors="replace")
expected = "PASS T5_EDGE cold HIT, wrong Za counts PARAM only, same-low fresh generation rebuild"
if expected not in sim:
    raise SystemExit("EDGE_ONLY terminal PASS record is missing")
if OUT.exists():
    if OUT.parent != HERE:
        raise SystemExit(f"refusing to replace evidence outside report raw: {OUT}")
    shutil.rmtree(OUT)
OUT.mkdir(parents=True)
names = ("execution.json", "fixture.json", "compile.log", "elab.log", "sim.log",
         "xvlog.log", "xelab.log", "xsim.log", "dfx_runtime.txt")
manifest = {"source_commit": EXPECTED_COMMIT, "command": "pwsh -NoProfile -File reports/P4-003/20261129-throughput-t5-20261128T235649Z/raw/run_t5_xsim.ps1 -OutputDirectory build/t5-timing-r2-verified-edge -EdgeOnly",
            "worktree": str(WORKTREE), "build_dir": str(BUILD), "scenario": "EDGE_ONLY",
            "pass_record": expected, "exit": execution["exit"],
            "source_inputs": fixture["sources"], "input_sha256": fixture["input_sha256"],
            "golden_sha256": fixture["golden_sha256"], "oracle_ledger_sha256": fixture["oracle_ledger_sha256"],
            "archived_files": {}}
for name in names:
    source = BUILD / name
    if source.is_file():
        shutil.copyfile(source, OUT / name)
        manifest["archived_files"][name] = hashlib.sha256((OUT / name).read_bytes()).hexdigest()
(OUT / "snapshot.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
print(json.dumps({"report_dir": str(OUT), "source_commit": EXPECTED_COMMIT,
                  "pass_record": expected, "archived_files": manifest["archived_files"]}, indent=2))
