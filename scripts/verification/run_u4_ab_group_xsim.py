"""Run the real fixed dual-projection U4 feeder-to-M8 replay in XSim."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[2]
SOURCES = (
    "pl/rtl/dataflow/m7_a_panel_cache.sv",
    "pl/rtl/dataflow/m7_u4_ab_group_feed.sv",
    "pl/rtl/compute/m8_w4_broadcast_array.sv",
    "pl/rtl/compute/systolic_array.sv",
    "pl/rtl/compute/compute_engine_top.sv",
    "pl/tb/integration/tb_u4_ab_group_feed.sv",
)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(command, cwd, logfile):
    cmd = command
    if sys.platform == "win32":
        executable = shutil.which(command[0] + ".bat")
        if not executable:
            raise FileNotFoundError(command[0] + ".bat")
        cmd = ["cmd.exe", "/d", "/c", subprocess.list2cmdline([executable, *command[1:]])]
    with (cwd / logfile).open("wb") as stream:
        return subprocess.run(cmd, cwd=cwd, stdout=stream, stderr=subprocess.STDOUT).returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture-dir", type=Path, required=True)
    parser.add_argument("--profile-dir", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--no-test-stalls", action="store_true")
    parser.add_argument("--continuous-k", action="store_true", help="compare one full K request per tile")
    args = parser.parse_args()
    out = args.out_dir.resolve()
    fixture = args.fixture_dir.resolve()
    package = args.profile_dir.resolve() / "m7_u4_ab_group_pkg.sv"
    profile = json.loads((package.parent / "manifest.json").read_bytes())
    contract = ROOT / "docs/spec/implementation/M7_U4_AB_GROUP_V1.md"
    if (profile["deployable"] is not False or
            profile["generated"][package.name] != digest(package) or
            profile["contract_sha256"] != digest(contract)):
        raise ValueError("U4 profile does not bind the generated package and contract")
    out.mkdir(parents=True, exist_ok=False)
    sources = [package, *(ROOT / name for name in SOURCES)]
    for name in ("packet.hex", "golden.hex"):
        shutil.copyfile(fixture / name, out / name)
    top = "tb_u4_ab_group_feed_continuous" if args.continuous_k else "tb_u4_ab_group_feed"
    steps = [
        (["xvlog", "-sv", *map(str, sources)], "xvlog.log"),
        (["xelab", top, "-s", "u4_replay", "-timescale", "1ns/1ps"], "xelab.log"),
        (["xsim", "u4_replay", "-runall"], "simulation.log"),
    ]
    if args.no_test_stalls:
        steps[-1][0].extend(("--testplusarg", "NO_TEST_STALLS"))
    execution = dict(
        injected_test_stalls=not args.no_test_stalls, continuous_k=args.continuous_k,
        base_commit=subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip(),
        source_sha256={package.name: digest(package), **{name: digest(ROOT / name) for name in SOURCES}},
        fixture_sha256={**{name: digest(out / name) for name in ("packet.hex", "golden.hex")},
                        "vectors.json": digest(fixture / "vectors.json")},
        profile_sha256=digest(package.parent / "manifest.json"), contract_sha256=digest(contract),
        runner_sha256=digest(Path(__file__)), commands=[])
    for command, logfile in steps:
        status = run(command, out, logfile)
        execution["commands"].append(dict(command=command, log=logfile, exit_code=status,
                                           sha256=digest(out / logfile)))
        (out / "execution.json").write_bytes((json.dumps(execution, indent=2) + "\n").encode("utf-8"))
        if status != 0:
            return status
    execution["pre_post_identity_equal"] = (
        all(execution["source_sha256"][key] == digest(path)
            for key, path in zip((package.name, *SOURCES), sources)) and
        execution["profile_sha256"] == digest(package.parent / "manifest.json") and
        execution["contract_sha256"] == digest(contract) and
        all(execution["fixture_sha256"][name] == digest(out / name) for name in ("packet.hex", "golden.hex")))
    (out / "execution.json").write_bytes((json.dumps(execution, indent=2) + "\n").encode("utf-8"))
    if not execution["pre_post_identity_equal"]:
        return 1
    log = (out / "simulation.log").read_text(encoding="utf-8", errors="replace")
    expected = [line for line in log.splitlines() if line.startswith("PASS 48 tiles, ")]
    if len(expected) != 1 or log.count("PASS group=") != 4 or "$finish called" not in log:
        return 1
    print(expected[0])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
