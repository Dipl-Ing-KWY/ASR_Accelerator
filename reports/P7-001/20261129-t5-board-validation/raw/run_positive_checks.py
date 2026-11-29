"""Run the recorded checker commands and retain complete stdout/stderr."""
from __future__ import annotations
import json
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
CAMPAIGN = HERE / "campaign-fixtures"
CHECKER = REPO / "tests/dma/board/check_t5_navigator_board_pair.py"
BUNDLE = Path(r"D:\Github_Project\ASR_Accelerator\build\tests\navigator-16x16-candidate")
RESULT = HERE / "checker-result.json"
commands = [
    ["python", "-m", "py_compile", str(CHECKER)],
    ["python", str(CHECKER), "--campaign-dir", str(CAMPAIGN), "--bundle", str(BUNDLE), "--result-json", str(RESULT)],
]
records = []
sections = []
for command in commands:
    proc = subprocess.run(command, cwd=REPO, text=True, capture_output=True, check=False)
    records.append({"cwd": str(REPO), "argv": command, "exit_code": proc.returncode,
                    "stdout": proc.stdout, "stderr": proc.stderr})
    sections.extend([f"$ ({REPO}) {' '.join(command)}", f"exit_code={proc.returncode}"])
    if proc.stdout:
        sections.append(proc.stdout.rstrip())
    if proc.stderr:
        sections.append(proc.stderr.rstrip())
    if proc.returncode:
        break
(HERE / "commands.json").write_text(json.dumps(records, indent=2) + "\n", encoding="utf-8")
(HERE / "checker-positive.log").write_text("\n".join(sections) + "\n", encoding="utf-8")
print("\n".join(sections))
if len(records) != len(commands) or any(row["exit_code"] for row in records):
    raise SystemExit(1)
