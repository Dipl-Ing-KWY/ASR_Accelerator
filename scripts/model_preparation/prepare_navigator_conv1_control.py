"""Generate a test-only native K=128 pointwise Conv1 band alongside OUT/FFN3."""

import argparse
import copy
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

from compile_work_schedule import compile_schedule
from generate_hal_projection_tables import render


BLOCK = 174
BANDS = 38
CONV_BUILD = 0xF7000011
CONV_CONFIG = 0xF7000311


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, doc):
    path.write_text(json.dumps(doc, indent=2) + "\n", encoding="ascii", newline="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--vectors", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    base, out = args.base, args.output_dir
    manifest_path = base / "manifest.json"
    if sha(manifest_path) != "d4afa7c038084c2c2b71b955e566345b5a9cbb35e16668cfb4b65be5bdc4dbde":
        raise ValueError("expected the frozen 16x16 dual projection candidate")
    manifest = json.loads(manifest_path.read_bytes())
    control_source = base / "control_profile.json"
    profile_source = base / "schedule_profile.json"
    for path, key in ((control_source, "control_profile"), (profile_source, "schedule_profile")):
        if sha(path) != manifest[key]["sha256"]:
            raise ValueError(f"base {key} differs from frozen manifest")
    base_hash = sha(control_source)
    vectors = args.vectors.read_text(encoding="ascii")
    hash_field = f'#define ASR_P4_FULL_REPLAY_CONTROL_PROFILE_SHA256 "{base_hash}"'
    if vectors.count(hash_field) != 1:
        raise ValueError("base kernel vectors are not bound to frozen M6 control")

    out.mkdir(parents=True)
    profile = json.loads(profile_source.read_bytes())
    band = compile_schedule(16, 128, 384, profile=profile)
    rows = band["works"]
    if len(rows) != 24 or any((w["work_id"], w["m0"], w["n0"], w["m_valid"], w["n_valid"],
                              w["input_bytes"], w["output_bytes"]) != (i, 0, i * 16, 16, 16, 4104, 1024)
                             for i, w in enumerate(rows)):
        raise ValueError("unexpected native Conv1 band geometry")
    control = json.loads(control_source.read_bytes())
    control.update(profile_id="navigator-xc7z020-conv1-16x16-candidate-v1", task_id="P7-002",
                   purpose="Test-only 16x16 dual projection and native Conv1 band")
    for key, value in (("BUILD_ID", CONV_BUILD), ("CONFIG_ID", CONV_CONFIG)):
        control["constants"][key] = value
        control["registers"][key]["reset"] = value
    control["works"].extend(dict(name=f"CONV1_{i}", block_id=BLOCK, shape_id=1, work_id=i,
                                 expect_in_bytes=4104, expect_out_bytes=1024,
                                 k_total=128, m0=0, n0=i * 16, m_valid=16, n_valid=16)
                            for i in range(24))
    control_path = out / "control_profile.json"
    write_json(control_path, control)
    subprocess.run([sys.executable, str(Path(__file__).with_name("generate_m6_control_profile.py")),
                    "--profile", str(control_path), "--output-dir", str(out / "control")], check=True)

    vectors = vectors.replace(hash_field, hash_field.replace(base_hash, sha(control_path)))
    extra = ['#define ASR_P4_FULL_CONV1_WORK_COUNT 24u',
             'static const struct asr_full_replay_record asr_p4_full_conv1_records[] = {']
    extra.extend(f"    {{{BLOCK}u, 1u, {i}u, 4104u, 1024u, 0u, 0u, 0u, {i * 16}u, 16u, 16u}},"
                 for i in range(24))
    extra.append('};')
    extra.append('')
    if not re.search(r"#endif\s*$", vectors):
        raise ValueError("base vector header has no final include guard")
    (out / "asr_projection_full_replay_vectors_generated.h").write_text(
        re.sub(r"#endif\s*$", "\n".join(extra) + "#endif\n", vectors), encoding="ascii", newline="\n")

    expanded = copy.deepcopy(band)
    expanded["gemm"]["m"] *= BANDS
    expanded["works"] = []
    for b in range(BANDS):
        for w in rows:
            new = dict(w)
            new["m0"] += b * 16
            new["work_id"] += b * 24
            new["tx_slot_offset"] += b * band["staging"]["tx_bytes"]
            new["copy_plan"] = [dict(row, dst=row["dst"] + b * 16 * 384 * 4)
                                for row in w["copy_plan"]]
            expanded["works"].append(new)
    # rx_bytes is the single M5 scratch tile. The logical output spans all bands.
    for key in ("tx_bytes", "logical_output_bytes"):
        expanded["staging"][key] *= BANDS
    staging = expanded["staging"]
    staging["total_bytes"] = staging["tx_bytes"] + staging["rx_bytes"] + staging["logical_output_bytes"]
    staging["per_band_ceiling_bytes"] = staging.pop("ceiling_bytes")
    tables = {"blocks": [*manifest["blocks"], {"name": "conv1"}], "files": {}}
    for name in ("p1", "p2", "conv1"):
        key = f"{name}/schedule.json"
        target = out / key
        target.parent.mkdir()
        if name == "conv1":
            write_json(target, expanded)
        else:
            if sha(base / key) != manifest["generated_files"][key]["sha256"]:
                raise ValueError(f"base {key} differs from frozen manifest")
            shutil.copyfile(base / key, target)
        tables["files"][key] = {"sha256": sha(target)}
    table = render(out, tables, {"p1": "out", "p2": "ffn3", "conv1": "conv1"})
    (out / "hal_projection_tables.inc").write_text(table, encoding="ascii", newline="\n")


if __name__ == "__main__":
    main()
