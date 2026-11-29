"""Create explicitly synthetic T5 log fixtures from the archived T3 traces.

These fixtures exercise the host checker only. They are not board runs and do
not claim T5 hardware results. The source T3 logs are copied unchanged.
"""
from __future__ import annotations
import hashlib
import json
import re
import shutil
from pathlib import Path

T3 = Path(r"D:\Github_Project\ASR_Accelerator-throughput-20261128T235649Z-t3\reports\P7-001\20261129-t3-board-validation\raw\t3-ab-01")
OUT = Path(__file__).resolve().parent / "campaign-fixtures"
SOURCES = {"out": T3 / "overlap-out", "ffn3": T3 / "overlap-ffn3"}

def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()

def input_bytes(projection: str, index: int) -> int:
    full = 77832 if projection == "out" else 20488
    if index in (0, 12):
        return full
    k_slices = 38 if projection == "out" else 10
    return 8 + k_slices * 1024

def rewrite(source: Path, dest: Path, projection: str, filename: str) -> None:
    lines = source.read_text(encoding="utf-8").splitlines()
    name = f"T5_panel_{projection}"
    output = []
    for line in lines:
        line = line.replace(f"T3_overlap_{projection}", name)
        if " IDENTITY " in line:
            line = re.sub(r"fixture=\w+ ip=\w+ abi=\w+ build=\w+ config=\w+",
                          "fixture=f6051000 ip=4d365359 abi=80000002 build=f6050001 config=f6050301", line)
        if "RESET_STATE " in line:
            line = re.sub(r"ip=\w+ abi=\w+ build=\w+ config=\w+",
                          "ip=4d365359 abi=80000002 build=f6050001 config=f6050301", line)
        if filename == "full.log" and " IDENTITY " in line:
            output.append("ASR_P6_002_FULL_REPLAY_TRACE T5_panel_" + projection +
                          " JOB_GEN job_id=1 value=0000000000000001 lo=00000001 hi=00000000 writes=1 readback=1 pass=1")
        if filename == "full.log" and " CASE " in line:
            tag = int(re.search(r"\btag=(\d+)\b", line).group(1))
            idx = tag - 1
            block = 1 if projection == "out" else 2
            row_m0, row_n0 = 16 * (idx // 12), 16 * (idx % 12)
            action = 1 if idx in (0, 12) else 2
            nbytes = input_bytes(projection, idx)
            output.append(f"ASR_P6_002_FULL_REPLAY_TRACE T5_panel_{projection} TABLE projection={projection} index={idx} block={block} shape=1 work={idx} cache_cmd={action} job_last={1 if idx == 23 else 0} m0={row_m0} n0={row_n0} in={nbytes} out=1024 pass=1")
        summary = re.search(r" WORK projection=(out|ffn3) index=(\d+) block=", line)
        if summary:
            idx = int(summary.group(2))
            nbytes = input_bytes(projection, idx)
            line = re.sub(r" in=\d+ out=1024 ", f" in={nbytes} out=1024 ", line)
        if "_FULL_REPLAY_TRACE " in line and " WORK " not in line:
            tag_match = re.search(r"\btag=(\d+)\b", line)
            if tag_match:
                idx = int(tag_match.group(1)) - 1
                if 0 <= idx < 24:
                    line = re.sub(r"\bin=\d+\b", f"in={input_bytes(projection, idx)}", line)
        output.append(line)
        if filename == "full.log" and " COMPLETE " in line:
            tag = int(re.search(r"\btag=(\d+)\b", line).group(1))
            output.append(f"ASR_P6_002_FULL_REPLAY_TRACE T5_panel_{projection} M6_CYCLES tag={tag} cycles=6500 complete_ns={1000000000000 + tag} lo=00001964 hi=00000000")
        if filename == "full.log" and " RESET_STATE " in line:
            output.append("ASR_P6_002_FULL_REPLAY_TRACE T5_panel_" + projection + " RESET_JOB_GEN lo=00000000 hi=00000000")
    dest.mkdir(parents=True, exist_ok=True)
    (dest / filename).write_text("\n".join(output) + "\n", encoding="utf-8", newline="\n")

manifest = {"classification": "SYNTHETIC_FIXTURE_NOT_BOARD_EVIDENCE", "source_t3_root": str(T3), "runs": {}}
if OUT.exists():
    if OUT.parent != Path(__file__).resolve().parent:
        raise SystemExit(f"refusing to clear fixture directory outside report raw: {OUT}")
    shutil.rmtree(OUT)
for projection, source in SOURCES.items():
    overlap_key = f"overlap-{projection}"
    overlap_dest = OUT / overlap_key
    overlap_dest.mkdir(parents=True, exist_ok=True)
    for name in ("terminal.log", "full.log"):
        shutil.copyfile(source / name, overlap_dest / name)
    panel_key = f"panel-{projection}"
    panel_dest = OUT / panel_key
    rewrite(source / "terminal.log", panel_dest, projection, "terminal.log")
    rewrite(source / "full.log", panel_dest, projection, "full.log")
    manifest["runs"][overlap_key] = {name: sha(overlap_dest / name) for name in ("terminal.log", "full.log")}
    manifest["runs"][panel_key] = {"derived_from": overlap_key, "classification": "synthetic T5 substitutions",
                                   **{name: sha(panel_dest / name) for name in ("terminal.log", "full.log")}}
(OUT / "fixture-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
print(json.dumps({"fixture_root": str(OUT), "classification": manifest["classification"], "runs": manifest["runs"]}, indent=2))
