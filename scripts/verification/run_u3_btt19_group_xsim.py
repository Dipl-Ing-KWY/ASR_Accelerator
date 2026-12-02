"""Replay the current BTT19 group with or without the existing U5 K mode."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess

from run_u4_ab_group_xsim import ROOT, digest, run


SOURCES = (
    "pl/rtl/control/accelerator_control_top.sv",
    "pl/rtl/control/axil_frontend.sv",
    "pl/rtl/control/control_counters.sv",
    "pl/rtl/control/event_irq.sv",
    "pl/rtl/control/register_file.sv",
    "pl/rtl/control/work_sequencer.sv",
    "pl/rtl/control/work_validator.sv",
    "pl/rtl/dataflow/axis_tx_packer.sv",
    "pl/rtl/dataflow/m7_a_panel_cache.sv",
    "pl/rtl/dataflow/m7_projection_feed_overlap.sv",
    "pl/rtl/dataflow/m7_projection_feed.sv",
    "pl/rtl/dataflow/m7_projection_work.sv",
    "pl/rtl/dataflow/m7_u3_btt19_group_trial.sv",
    "pl/rtl/dataflow/operand_reader.sv",
    "pl/rtl/dataflow/result_store.sv",
    "pl/rtl/dataflow/tile_ram.sv",
    "pl/rtl/compute/compute_engine_top.sv",
    "pl/rtl/compute/m8_w4_broadcast_array.sv",
    "pl/rtl/compute/systolic_array.sv",
    "pl/rtl/integration/navigator_u3_btt19_group_trial.sv",
    "pl/tb/integration/tb_u3_btt19_group.sv",
)
GENERATED = ("m6_control_params_pkg.sv", "m7_u3_btt19_group_params_pkg.sv")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile-dir", type=Path, required=True)
    parser.add_argument("--fixture-dir", type=Path, required=True)
    parser.add_argument("--constants", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--continuous-k", action="store_true")
    parser.add_argument("--no-test-stalls", action="store_true")
    args = parser.parse_args()

    profile = args.profile_dir.resolve()
    manifest_path = profile / "manifest.json"
    manifest = json.loads(manifest_path.read_bytes())
    constants = args.constants.resolve()
    sources = {f"generated/{name}": profile / "control" / name for name in GENERATED}
    if (manifest["deployable"] is not False or
            digest(constants) != manifest["t5_reference_constants_sha256"] or
            any(digest(path) != manifest["generated"][path.name] for path in sources.values())):
        raise ValueError("BTT19 profile does not bind supplied HDL packages")
    sources[f"generated/{constants.name}"] = constants
    sources.update({name: ROOT / name for name in SOURCES})
    sources["profile/manifest.json"] = manifest_path
    sources["fixture/vectors.json"] = args.fixture_dir.resolve() / "vectors.json"
    out = args.out_dir.resolve()
    out.mkdir(parents=True, exist_ok=False)
    fixture_names = ("packet.hex", "golden.hex")
    for name in fixture_names:
        shutil.copyfile(args.fixture_dir.resolve() / name, out / name)
    compile_sources = [str(path) for name, path in sources.items() if name.endswith(".sv")]
    sources.update({f"fixture/{name}": out / name for name in fixture_names})
    top = "tb_u3_btt19_group" + ("_continuous" if args.continuous_k else "")
    steps = [
        (["xvlog", "-sv", *compile_sources], "xvlog.log"),
        (["xelab", top, "-s", "u3_replay", "-timescale", "1ns/1ps"], "xelab.log"),
        (["xsim", "u3_replay", "-runall"], "simulation.log"),
    ]
    if args.no_test_stalls:
        steps[-1][0].extend(("--testplusarg", "NO_TEST_STALLS"))
    hashes = {name: digest(path) for name, path in sources.items()}
    execution = dict(base_commit=subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"],
                                                         text=True).strip(),
                     deployable=False, continuous_k=args.continuous_k,
                     injected_test_stalls=not args.no_test_stalls,
                     source_sha256=hashes, runner_sha256=digest(Path(__file__)), commands=[])
    for command, logfile in steps:
        status = run(command, out, logfile)
        execution["commands"].append(dict(command=command, log=logfile, exit_code=status,
                                           sha256=digest(out / logfile)))
        if status != 0:
            break
    execution["pre_post_identity_equal"] = all(hashes[name] == digest(path) for name, path in sources.items())
    (out / "execution.json").write_bytes((json.dumps(execution, indent=2) + "\n").encode("utf-8"))
    if status or not execution["pre_post_identity_equal"]:
        return 1
    log = (out / "simulation.log").read_text(encoding="utf-8", errors="replace")
    end = "PASS BTT19_COMPLETE groups=4 works=48 tx=1278336 rx=49152 DONE=4"
    if (log.count(end) != 1 or log.count("V05_05_U3 group=") != 4 or
            "PASS BTT19_NEGATIVE bad_keep post_tlast cancel" not in log or "$finish called" not in log):
        return 1
    print(end)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
