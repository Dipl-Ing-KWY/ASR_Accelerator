"""Assemble the gated T5 diagnostic delta to the frozen Navigator T3 bundle."""
import argparse
import hashlib
import json
from pathlib import Path
import runpy
import shutil
import struct
import subprocess

ROOT = Path(__file__).resolve().parents[3]
BASELINE_OVERLAP = "04aed241621cb9c13f2697ad2a67845859efc59c13c6f109815f77810dc6c712"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("candidate", "implementation-run", "arm", "vectors", "t3-root", "t3-kit", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--bootgen", default="bootgen")
    args = parser.parse_args()
    run, folder = args.implementation_run, args.candidate.resolve()
    execution = read_json(run / "execution.json")
    if ((run / "exit.txt").read_text().strip() != "0" or
            "PASS: NAVIGATOR_PROJECTION_SYSTEM_IMPLEMENTED" not in
            (run / "console.log").read_text(encoding="utf-8", errors="replace") or
            not any("t5-board-profile" in str(item) for item in execution["files"])):
        raise ValueError("successful T5 board implementation record is required")
    gate = runpy.run_path(str(args.t3_root / "tests/dma/board/package_t3_navigator_board_pair.py"))
    timing = gate["timing_gate"](folder)
    if digest(args.t3_kit / "overlap16.bin") != BASELINE_OVERLAP:
        raise ValueError("T3 comparison image identity changed")
    baseline = read_json(args.t3_kit / "manifest.json")["files"]
    for name, sha in baseline.items():
        if digest(args.t3_kit / name) != sha:
            raise ValueError(f"T3 kit hash mismatch: {name}")
    module = args.arm / "asr_projection_full_replay.ko"
    ko = module.read_bytes()
    if (ko[:6] != b"\x7fELF\x01\x01" or struct.unpack_from("<H", ko, 18)[0] != 40 or
            b"vermagic=6.12.40-xilinx-g31626ef92ff1 " not in ko or b"RESET_JOB_GEN" not in ko):
        raise ValueError("candidate diagnostic module identity mismatch")
    dtbo = args.arm / "panel16.dtbo"
    if digest(dtbo) != baseline["array16.dtbo"]:
        raise ValueError("candidate DT differs from the frozen compatible AXI DMA overlay")
    vectors = args.vectors / "navigator_t5_projection_full_replay_v1.bin"
    vector_manifest = read_json(args.vectors / "projection_full_replay_vectors.json")
    if digest(vectors) != vector_manifest["sha256"]:
        raise ValueError("T5 diagnostic vectors identity mismatch")
    bit = folder / "navigator_projection_system.bit"
    image = bit.with_suffix(".bit.bin")
    if image.exists():
        raise ValueError("candidate folder already contains a converted bitstream")
    bif = folder / "panel-only.bif"
    bif.write_text(f"all: {{ {bit.as_posix()} }}\n", encoding="ascii", newline="\n")
    proc = subprocess.run([args.bootgen, "-arch", "zynq", "-image", str(bif),
                           "-process_bitstream", "bin"], cwd=folder, capture_output=True, text=True)
    (folder / "bootgen-console.log").write_text(proc.stdout + proc.stderr, encoding="utf-8")
    proc.check_returncode()
    if not image.is_file() or image.stat().st_size == 0 or digest(image) == BASELINE_OVERLAP:
        raise ValueError("missing or indistinguishable candidate image")

    args.out.mkdir(parents=True, exist_ok=False)
    inputs = {"panel16.bin": image, "panel16.dtbo": dtbo,
              module.name: module, vectors.name: vectors}
    for name, path in inputs.items():
        shutil.copyfile(path, args.out / name)
    script_paths = {
        "run_t5_navigator_board_pair.sh": ROOT / "tests/dma/board/run_t5_navigator_board_pair.sh",
        "run_p6_002_full_projection.sh": args.t3_kit / "run_p6_002_full_projection.sh",
    }
    for name, path in script_paths.items():
        data = path.read_text(encoding="utf-8")
        (args.out / name).write_text(data, encoding="utf-8", newline="\n")
    files = {name: digest(args.out / name) for name in sorted(inputs | script_paths)}
    manifest = {
        "deployable": False, "board_status": "NOT_RUN", "baseline_image_sha256": BASELINE_OVERLAP,
        "candidate_source": execution["commit"], "candidate_timing_ns": timing,
        "candidate_bit_sha256": digest(bit), "candidate_userid": "0xF6051000",
        "arm_build": read_json(args.arm / "identity.json"), "files": files,
    }
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (args.out / "SHA256SUMS").write_text(
        "".join(f"{digest(args.out / name)}  {name}\n" for name in [*files, "manifest.json"]),
        encoding="ascii", newline="\n")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
