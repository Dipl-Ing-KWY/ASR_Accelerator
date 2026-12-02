"""Assemble the isolated Navigator T3/serial replay and rollback package."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct

ROOT = Path(__file__).resolve().parents[3]
FROZEN = {
    "serial16.bin": ("build/board/navigator-16x16-system/navigator_projection_system.bit.bin",
                     "053e0d7e096ac79e47f9104e0d9b311219f9c8e5187738f6756f9bc36d427827"),
    "asr-navigator-joint-probe.bin": ("build/navigator-p4006-board-campaign/joint-runtime/asr-navigator-joint-probe.bin",
                                     "f616a2b52135d875be356db1a5cf1928319753c403fb689971910a10bd1b26ce"),
    "navigator_16x16_projection_full_replay_v1.bin": (
        "build/navigator-p4006-board-campaign/full16-vectors-current/navigator_16x16_projection_full_replay_v1.bin",
        "be91dc143589a837f4fd23f03531213f88f51ef8ff1024f2f9d164c7d421a27d"),
    "asr_projection_full_replay.ko": ("build/navigator-p4006-board-campaign/asr_projection_full_replay.ko",
                                      "f4371f72ff8c59e1a3872c4086121082f2aac0fbb9fe633e7cfcb5f6d12b8df2"),
    "array16.dtbo": ("build/issue9-streaming/bundle/array16.dtbo",
                     "9845402913d659962934ddd46b1f5dcb0c88288997f048c6d540e42c17b50c3e"),
    "joint.dtbo": ("build/issue9-streaming/bundle/joint.dtbo",
                   "697f77bdeb92537469cd45a55dc930efc74bc5d94db30e8a7579e354f93e9572"),
    "mic.dtbo": ("build/issue9-streaming/bundle/mic.dtbo",
                 "367d38b8af479664ccc9f38ef1e33fd0b26a05cb4dafcb421809728e517f81de"),
}
BOARD_FILES = Path("tests/dma/board")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def timing_gate(folder):
    metrics = {}
    report = (folder / "implemented_timing.rpt").read_text(encoding="utf-8", errors="replace")
    for kind in ("Setup", "Hold", "PW"):
        paths = re.findall(rf"^{kind}\s*:\s*(\d+)\s+Failing Endpoints,\s+Worst Slack\s+(-?[\d.]+)ns,\s+Total Violation\s+(-?[\d.]+)ns", report, re.M)
        if not paths or any(int(n) or float(slack) < 0 or float(total) != 0 for n, slack, total in paths):
            raise ValueError(f"{kind} timing gate did not pass")
        metrics[kind] = min(float(slack) for _, slack, _ in paths)
    route = (folder / "route_status.rpt").read_text()
    def nets(label):
        match = re.search(rf"# of {label}\.*\s*:\s*(\d+)", route)
        if not match:
            raise ValueError(f"missing route status: {label}")
        return int(match[1])
    if nets("routable nets") <= 0 or nets("fully routed nets") != nets("routable nets") or nets("nets with routing errors"):
        raise ValueError("route is incomplete")
    checks = (folder / "check_timing.rpt").read_text()
    for key in ("no_clock","unconstrained_internal_endpoints","generated_clocks","loops","latch_loops"):
        if not re.search(rf"checking {key} \(0\)", checks):
            raise ValueError(f"timing constraint gate: {key}")
    clocks = (folder / "clocks.rpt").read_text()
    if not re.search(r"^clk_fpga_0\s+10\.000\b", clocks, re.M):
        raise ValueError("100 MHz FCLK identity mismatch")
    drc = (folder / "drc.rpt").read_text()
    if re.search(r"\|\s*(?:Error|Critical Warning)\s*\|", drc, re.I):
        raise ValueError("physical DRC has an error or critical warning")
    return metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("original","out"):
        parser.add_argument("--" + name,type=Path,required=True)
    parser.add_argument("--candidate",type=Path)
    args = parser.parse_args()
    source, out = args.original, args.out
    frozen = {name:source / row[0] for name,row in FROZEN.items()}
    for name, path in frozen.items():
        if digest(path) != FROZEN[name][1]:
            raise ValueError(f"frozen board input mismatch: {path}")
    ko = frozen["asr_projection_full_replay.ko"].read_bytes()
    if (ko[:6] != b"\x7fELF\x01\x01" or struct.unpack_from("<H",ko,18)[0] != 40
            or b"vermagic=6.12.40-xilinx-g31626ef92ff1 " not in ko):
        raise ValueError("driver is not the frozen ARM32 Linux module")
    schedules = source / "build/tests/navigator-16x16-candidate"
    if digest(schedules / "manifest.json") != "d4afa7c038084c2c2b71b955e566345b5a9cbb35e16668cfb4b65be5bdc4dbde":
        raise ValueError("schedule identity mismatch")
    manifest = json.loads((schedules / "manifest.json").read_text())
    reference = ["manifest.json"]
    for block in ("p1","p2"):
        for leaf in ("schedule.json","output_packets.bin"):
            name = f"{block}/{leaf}"
            if digest(schedules / name) != manifest["generated_files"][name]["sha256"]:
                raise ValueError(f"Golden input mismatch: {name}")
            reference.append(name)
    metadata = {"deployable":False,"board_status":"NOT_RUN","profile":"W8 16x16 BTT17, 100 MHz",
                "candidate_ready":bool(args.candidate),"candidate_bitstream_userid":"0xF6031000"}
    if args.candidate:
        folder = args.candidate
        run = folder.with_name(folder.name + "-run")
        if (run/"exit.txt").read_text().strip() != "0" or "PASS: NAVIGATOR_PROJECTION_SYSTEM_IMPLEMENTED" not in (run/"console.log").read_text(errors="replace"):
            raise ValueError("candidate Vivado build is incomplete")
        execution = json.loads((run/"execution.json").read_text(encoding="utf-8-sig"))
        if execution["command"][-1] != "--overlap-load":
            raise ValueError("candidate build did not select overlap")
        metadata["candidate_source"] = execution["commit"]
        metadata["candidate_timing_ns"] = timing_gate(folder)
        image = folder / "navigator_projection_system.bit.bin"
        bit = folder / "navigator_projection_system.bit"
        conversion = json.loads((folder/"bootgen-result.json").read_text(encoding="utf-8-sig"))
        if conversion["bit_sha256"].lower() != digest(bit) or conversion["bin_sha256"].lower() != digest(image):
            raise ValueError("candidate converter record disagrees with artifacts")
        if digest(image) == FROZEN["serial16.bin"][1]:
            raise ValueError("overlap image is byte-identical to the serial baseline")
        frozen["overlap16.bin"] = image
    out.mkdir(parents=True,exist_ok=False)
    files = dict(frozen)
    run_scripts = ["run_p6_002_full_projection.sh","check_p6_002_full_projection.py"]
    if args.candidate:
        run_scripts.extend(("run_t3_navigator_board_pair.sh", "check_t3_navigator_board_pair.py"))
    files.update({name:ROOT / BOARD_FILES / name for name in run_scripts})
    files.update({f"reference/{name}":schedules/name for name in reference})
    for name, path in files.items():
        dest = out / name
        dest.parent.mkdir(parents=True,exist_ok=True)
        if path.suffix in (".sh",".py"):
            dest.write_text(path.read_text(encoding="utf-8"),encoding="utf-8",newline="\n")
        else:
            shutil.copyfile(path,dest)
    if args.candidate:
        readme = (
            "Navigator T3 W8 16x16 diagnostic pair. Use this bundle in an idle board session.\n"
            "Starting image: 8x8 joint with mic overlay. Kernel: 6.12.40-xilinx-g31626ef92ff1.\n"
            "From the bundle directory in the board root shell:\n"
            "  sh ./run_t3_navigator_board_pair.sh /tmp/t3-ab-01 --run-t3-board-pair\n"
            "Return the entire evidence directory. Run on the host:\n"
            "  python check_t3_navigator_board_pair.py EVIDENCE --package .\n"
            "On STOP, save the serial log, preserve the live state, and use coordinated recovery.\n"
        )
        (out/"README.txt").write_text(readme,encoding="ascii",newline="\n")
        files["README.txt"] = out/"README.txt"
    metadata["files"] = {name:digest(out/name) for name in sorted(files)}
    (out/"manifest.json").write_text(json.dumps(metadata,indent=2)+"\n",encoding="utf-8")
    names = sorted(files) + ["manifest.json"]
    (out/"SHA256SUMS").write_text("".join(f"{digest(out/n)}  {n}\n" for n in names),encoding="ascii",newline="\n")
    print(json.dumps({k:v for k,v in metadata.items() if k!="files"}))


if __name__ == "__main__":
    main()
