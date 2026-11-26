"""Create the opt-in Navigator 16x16 dual-projection offline candidate."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys

import numpy as np
import onnx
from onnx import numpy_helper

from compile_work_schedule import compile_schedule, load_profile
from prepare_ffn_batch import (
    FFN3_NODE, FROZEN_MODEL_SHA256, M6_PROFILE, OUT_NODE, P1_CAPTURE_PATH,
    identify, render_generated, rewrite_batch_graph, sha256, write_json,
)
from reference_pack import pack
from validate_bundle import constants_text


SCOPE = "opt_in_navigator_16x16_candidate"
TARGETS = ((OUT_NODE, "out", "OUT", 77832), (FFN3_NODE, "ffn", "FFN3", 20488))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("model", "source-candidate", "output-dir"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    source_dir, output = args.source_candidate.resolve(), args.output_dir.resolve()
    source_manifest = source_dir / "manifest.json"
    inventory = json.loads(source_manifest.read_text(encoding="utf-8"))
    feed = source_dir / "session_inputs.npz"
    if (sha256(args.model) != FROZEN_MODEL_SHA256 or
            inventory["source_model"]["sha256"] != FROZEN_MODEL_SHA256 or
            inventory["session_inputs"]["sha256"] != sha256(feed) or
            inventory["p1_005_capture"]["sha256"] != sha256(P1_CAPTURE_PATH)):
        raise ValueError("source model, captured inputs or capture provenance differs")
    source = onnx.load(args.model, load_external_data=False)
    weights = {tensor.name: numpy_helper.to_array(tensor) for tensor in source.graph.initializer}
    profile = load_profile()
    profile.update(profile_id="navigator-xc7z020-16x16-axi-simple-candidate-v1", layout_version=2)
    profile["tile"].update(rows=16, cols=16)
    profile["transport"]["btt_bits"] = 17
    profile["capacities"].update(max_tx_packet_bytes=131071, max_rx_packet_bytes=131071,
                                 m7_slice_operand_bytes=2048, m7_output_tile_bytes=1024)
    output.mkdir(parents=True, exist_ok=False)
    profile_path = output / "schedule_profile.json"
    write_json(profile_path, profile)
    shutil.copyfile(feed, output / feed.name)
    control = json.loads(M6_PROFILE.read_text(encoding="utf-8"))
    control.pop("vectors", None)
    control.pop("verification", None)
    blocks, work_rows, capture_values = [], [], {}
    with np.load(P1_CAPTURE_PATH, allow_pickle=False) as capture:
        for projection_id, (node, prefix, work_prefix, tx_bytes) in enumerate(TARGETS, 1):
            block, = (item for item in inventory["blocks"] if item["node"] == node)
            if block["projection_id"] != projection_id:
                raise ValueError("unexpected stable projection ID")
            name = f"p{projection_id}"
            block = {key: block[key] for key in ("node", "weight_name", "a_shape", "b_shape",
                                                  "y_shape", "m", "k", "n")}
            block.update(name=name, projection_id=projection_id)
            m, k, n = (block[key] for key in ("m", "k", "n"))
            a, za, y = (capture[f"{prefix}_{key}"] for key in ("a", "za", "y"))
            b = weights[block["weight_name"]]
            if (a.dtype != np.uint8 or za.dtype != np.uint8 or za.shape != () or
                    b.dtype != np.int8 or y.dtype != np.int32 or
                    [list(value.shape) for value in (a, b, y)] !=
                    [block[key] for key in ("a_shape", "b_shape", "y_shape")]):
                raise ValueError(f"unexpected capture shape or dtype: {node}")
            a2, y2 = a.reshape(m, k), y.reshape(m, n)
            if not np.array_equal((a2.astype(np.int64) - int(za)) @ b.astype(np.int64), y2):
                raise ValueError(f"INT64 reference differs from captured ORT output: {node}")
            directory = output / name
            directory.mkdir()
            schedule = compile_schedule(m, k, n, profile=profile)
            write_json(directory / "schedule.json", schedule)
            tx, rx = bytearray(schedule["staging"]["tx_bytes"]), bytearray()
            if len(schedule["works"]) != 24:
                raise ValueError(f"unexpected work count: {node}")
            for work in schedule["works"]:
                work_id, m0, n0, mv, nv = (work[key] for key in
                    ("work_id", "m0", "n0", "m_valid", "n_valid"))
                if (work["input_bytes"], work["output_bytes"], mv, nv) != (tx_bytes, 1024, 16, 16):
                    raise ValueError(f"unexpected candidate packet geometry: {node}/{work_id}")
                packet = pack(work, a2, b, int(za))
                offset = work["tx_slot_offset"]
                tx[offset:offset + len(packet)] = packet
                rx.extend(y2[m0:m0 + mv, n0:n0 + nv].astype("<i4").tobytes())
                work_rows.append(dict(name=f"{work_prefix}_{work_id}", block_id=projection_id,
                                      shape_id=1, work_id=work_id, expect_in_bytes=tx_bytes,
                                      expect_out_bytes=1024, k_total=k, m0=m0, n0=n0,
                                      m_valid=mv, n_valid=nv))
            (directory / "input_packets.bin").write_bytes(tx)
            (directory / "output_packets.bin").write_bytes(rx)
            block.update(za=int(za), zb=0, work_count=24,
                         schedule_sha256=sha256(directory / "schedule.json"),
                         input_packets_sha256=sha256(directory / "input_packets.bin"),
                         output_packets_sha256=sha256(directory / "output_packets.bin"))
            capture_values.update({f"{name}_{key}": value for key, value in
                                   (("a", a), ("za", za), ("y", y))})
            blocks.append(block)
    np.savez(output / "capture.npz", **capture_values)
    graph_path = output / "model.ffn_batch_test_hal.onnx"
    guard = rewrite_batch_graph(source, blocks, graph_path)
    render_generated(output, blocks, identify(profile_path), identify(source_manifest),
                     identify(args.model), scope=SCOPE)
    table_sha = sha256(output / "tables_manifest.json")
    control.update(profile_id=profile["profile_id"], task_id="P4-001",
                   purpose="Navigator 16x16 dual-projection replay candidate", works=work_rows,
                   projection_candidate_manifest_sha256=table_sha,
                   projection_bundle_sha256=table_sha)
    identities = {"BUILD_ID": 0xF6000010, "CONFIG_ID": 0xF6000310}
    control["constants"].update(identities, MAX_IN_PACKET_BYTES=77832, MAX_OUT_PACKET_BYTES=1024)
    for name, value in identities.items():
        control["registers"][name]["reset"] = value
    control_path = output / "control_profile.json"
    write_json(control_path, control)
    header, sv = constants_text(profile)
    (output / "generated/p1006_reference_constants.sv").write_text(sv, encoding="ascii")
    (output / "generated/p1006_reference_constants.h").write_text(header, encoding="ascii")
    subprocess.run([sys.executable, str(Path(__file__).with_name("generate_m6_control_profile.py")),
                    "--profile", str(control_path), "--output-dir", str(output / "control")],
                   check=True)
    generated_files = {path.relative_to(output).as_posix():
                       {"sha256": sha256(path), "bytes": path.stat().st_size}
                       for path in sorted(output.rglob("*")) if path.is_file() and path.name != "manifest.json"}
    write_json(output / "manifest.json", {
        "schema_version": 1, "scope": SCOPE, "state": "REFERENCE_READY",
        "deployable": False, "hardware_validation": "NOT_RUN",
        "source_model": identify(args.model), "source_candidate": identify(source_manifest),
        "p1_005_capture": identify(P1_CAPTURE_PATH), "schedule_profile": identify(profile_path),
        "graph": identify(graph_path), "graph_guard": guard["guard"], "control_profile": identify(control_path),
        "candidate_manifest_sha256": table_sha, "projection_count": len(blocks),
        "schedule_work_rows": len(work_rows), "blocks": blocks, "generated_files": generated_files,
    })


if __name__ == "__main__":
    main()
