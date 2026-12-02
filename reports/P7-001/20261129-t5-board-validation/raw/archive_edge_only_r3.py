"""Archive the EDGE_ONLY XSim run against the frozen 2820bea source snapshot."""
from __future__ import annotations
import hashlib, json, shutil, subprocess
from pathlib import Path
HERE = Path(__file__).resolve().parent
WORKTREE = HERE.parents[3]
BUILD = WORKTREE / "build/t5-timing-r3-verified-edge"
OUT = HERE / "edge-only-r3"
EXPECTED = "2820bea74ec1554f15edfbea53a5cd1a8dc223af"
COMMAND = "pwsh -NoProfile -File reports/P4-003/20261129-throughput-t5-20261128T235649Z/raw/run_t5_xsim.ps1 -OutputDirectory build/t5-timing-r3-verified-edge -EdgeOnly"
if subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=WORKTREE, text=True).strip() != EXPECTED:
    raise SystemExit("archive requires HEAD 2820bea74ec1554f15edfbea53a5cd1a8dc223af")
execution = json.loads((BUILD / "execution.json").read_text(encoding="utf-8-sig"))
fixture = execution["fixture"]
if fixture.get("source_commit") != EXPECTED or execution["exit"] != {"elab": 0, "sim": 0, "compile": 0}:
    raise SystemExit("XSim execution metadata does not match frozen source / clean exits")
expected = "PASS T5_EDGE cold HIT, wrong Za counts PARAM only, same-low fresh generation rebuild"
if expected not in (BUILD / "sim.log").read_text(encoding="utf-8", errors="replace"):
    raise SystemExit("EDGE_ONLY terminal PASS record missing")
if OUT.exists():
    if OUT.parent != HERE:
        raise SystemExit(f"refusing to replace evidence outside report raw: {OUT}")
    shutil.rmtree(OUT)
OUT.mkdir(parents=True)
names = ("execution.json", "fixture.json", "compile.log", "elab.log", "sim.log", "xvlog.log", "xelab.log", "xsim.log")
manifest = {"source_commit": EXPECTED, "command": COMMAND, "worktree": str(WORKTREE), "build_dir": str(BUILD),
            "scenario": "EDGE_ONLY", "pass_record": expected, "exit": execution["exit"],
            "source_inputs": fixture["sources"], "input_sha256": fixture["input_sha256"],
            "golden_sha256": fixture["golden_sha256"], "oracle_ledger_sha256": fixture["oracle_ledger_sha256"],
            "archived_files": {}}
for name in names:
    shutil.copyfile(BUILD / name, OUT / name)
    manifest["archived_files"][name] = hashlib.sha256((OUT / name).read_bytes()).hexdigest()
(OUT / "snapshot.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
(HERE / "edge-only-r3-command.log").write_text(f"cwd={WORKTREE}\ncommand={COMMAND}\nexit_code=0\n{expected}\n", encoding="utf-8")
print(json.dumps({"report_dir": str(OUT), "source_commit": EXPECTED, "pass_record": expected,
                  "archived_files": manifest["archived_files"]}, indent=2))
