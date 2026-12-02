"""Prepare the BTT17 diagnostic group and same-source software/RTL constants."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--t5-bundle", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    bundle = args.t5_bundle
    manifest = json.loads((bundle / "manifest.json").read_bytes())
    control_path = bundle / "control_profile.json"
    assert sha(control_path) == manifest["generated_files"]["control_profile.json"]["sha256"]
    control = json.loads(control_path.read_bytes())
    assert manifest["deployable"] is False
    assert control["constants"]["CONFIG_ID"] == 0xF6050301
    rows = control["works"][:2]
    assert [(r["block_id"], r["shape_id"], r["m0"], r["n0"], r["cache_cmd"]) for r in rows] == [
        (1, 1, 0, 0, 1), (1, 1, 0, 16, 2)]
    group_id = 0x80000000
    total_in = sum(r["expect_in_bytes"] for r in rows)
    total_out = sum(r["expect_out_bytes"] for r in rows)
    assert (total_in, total_out) == (116752, 2048)
    assert all(0 < n < (1 << 17) and n % 8 == 0 for n in (total_in, total_out))
    trial = {
        "deployable": False,
        "btt_bits": 17,
        "source_control_sha256": sha(control_path),
        "group": {"selector": group_id, "block": 1, "shape": 1,
                  "tx_bytes": total_in, "rx_bytes": total_out, "works": rows},
    }
    write_json(args.out / "group.json", trial)
    control.update(profile_id="navigator-int8-u3-btt17-trial", deployable=False,
                   normative_specification="U3 trial fixed group")
    keys = {"ABI_VERSION": 0x80000003, "BUILD_ID": 0xF6060001, "CONFIG_ID": 0xF6060301}
    control["constants"].update(keys, MAX_IN_PACKET_BYTES=total_in, MAX_OUT_PACKET_BYTES=total_out)
    for key, value in keys.items():
        control["registers"][key]["reset"] = value
    for i, row in enumerate(rows):
        for source, suffix in (("work_id", "WORK_ID"), ("expect_in_bytes", "TX_BYTES"),
                               ("expect_out_bytes", "RX_BYTES"), ("m0", "M0"), ("n0", "N0"),
                               ("m_valid", "MV"), ("n_valid", "NV"), ("k_total", "K"),
                               ("cache_cmd", "CACHE_CMD"), ("job_last", "JOB_LAST")):
            control["constants"][f"U3_WORK{i}_{suffix}"] = row[source]
    group_row = dict(rows[0], name="U3_TRIAL", work_id=group_id,
                     expect_in_bytes=total_in, expect_out_bytes=total_out)
    control["works"] = [group_row]
    control["projection_bundle_sha256"] = sha(args.out / "group.json")
    profile = args.out / "control_profile.json"
    write_json(profile, control)
    subprocess.run([sys.executable, "scripts/model_preparation/generate_m6_control_profile.py",
                    "--profile", str(profile), "--output-dir", str(args.out / "control")], check=True)
    (args.out / "control" / "m6_t5_cache_rom.sv").write_bytes(
        (bundle / "control" / "m6_t5_cache_rom.sv").read_bytes())
    write_json(args.out / "manifest.json", {
        "deployable": False, "source_profile_sha256": trial["source_control_sha256"],
        "trial_group_sha256": sha(args.out / "group.json"), "control_sha256": sha(profile),
        "abi": keys, "tx_bytes": total_in, "rx_bytes": total_out,
    })


if __name__ == "__main__":
    main()
