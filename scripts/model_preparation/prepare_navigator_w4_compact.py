"""Generate the fixed, non-deployable Navigator 16x32 compact W4 replay bundle."""
import argparse
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
import onnx
from onnx import numpy_helper

from compile_work_schedule import align, compile_schedule, load_profile
from prepare_ffn_batch import FFN3_NODE, FROZEN_MODEL_SHA256, M6_PROFILE, OUT_NODE, identify, sha256, write_json
from reference_pack import pack
from validate_bundle import constants_text

PROFILE_ID = "navigator-xc7z020-16x32-w4-compact-v1"
LAYOUT_VERSION = 3
BUILD_ID, CONFIG_ID = 0xF6000014, 0xF6000314
BTT_MAX = (1 << 17) - 1
CAPTURE_SHA = "e5a0618bb8a59af1c7f2a669cbd18b5ed79ef47452e5e59a021c49d50ef8dc1d"
TARGETS = ((OUT_NODE, "out", 2432), (FFN3_NODE, "ffn", 640))


def make_profile():
    profile = load_profile()
    profile.update(profile_id=PROFILE_ID, layout_version=LAYOUT_VERSION, scope="offline_w4_compact_candidate")
    profile["tile"].update(rows=16, cols=32)
    profile["transport"]["btt_bits"] = 17
    profile["capacities"].update(max_tx_packet_bytes=BTT_MAX, max_rx_packet_bytes=BTT_MAX,
                                 m7_slice_operand_bytes=2048, m7_output_tile_bytes=2048)
    profile["arithmetic"].update(b_wire_dtype="int4_le", b_dtype="int8", no_bias=True)
    profile["m8"] = {"weight_mode": 2, "mac_pipeline": True, "broadcast_operands": True,
                     "w4_extra_pipeline": True, "w4_tile_pipeline": True, "dsp_rows": 12}
    return profile


def schedules(m, k, n, profile):
    # Reuse the layout-independent coordinates and output row copy plan from V1.
    # The expanded B representation is private to the packer and never sent to DMA.
    internal = deepcopy(profile)
    internal["capacities"]["max_tx_packet_bytes"] = 8 + 64 * 3072
    original = compile_schedule(m, k, n, profile=internal)
    compact = deepcopy(original)
    slot = 0
    alignment = compact["slot_alignment"]
    for work in compact["works"]:
        offset = 0
        for segment in work["segments"]:
            segment["byte_offset"] = offset
            if segment["role"] == "B":
                segment["payload_bytes"] //= 2
                segment["storage_bytes"] //= 2
                segment["element_dtype"] = "int4_le"
            offset += segment["storage_bytes"]
        if offset > profile["capacities"]["max_tx_packet_bytes"]:
            raise ValueError("compact work exceeds 17-bit DMA BTT")
        span = align(offset, alignment)
        work.update(input_bytes=offset, tx_slot_offset=slot, tx_slot_bytes=span, input_last_tkeep=255)
        slot += span
    stage = compact["staging"]
    stage.update(tx_bytes=slot, total_bytes=slot + stage["rx_bytes"] + stage["logical_output_bytes"])
    compact.update(layout_version=LAYOUT_VERSION, operand_slice_bytes=2048)
    return original, compact


def compact_packet(expanded_work, compact_work, a, b, za):
    expanded = pack(expanded_work, a, b, za)
    compact = bytearray(compact_work["input_bytes"])
    for original, target in zip(expanded_work["segments"], compact_work["segments"]):
        start = original["byte_offset"]
        values = expanded[start:start + original["storage_bytes"]]
        if original["role"] == "B":
            values = bytes((lo & 15) | ((hi & 15) << 4)
                           for lo, hi in zip(values[::2], values[1::2]))
        if len(values) != target["storage_bytes"]:
            raise ValueError("compact segment length mismatch")
        addr = target["byte_offset"]
        compact[addr:addr + len(values)] = values
    return compact


def quantize(w):
    absolute = np.max(np.abs(w.astype(np.int64)), axis=0)
    factor = np.where(absolute == 0, 1.0, absolute / 7.0)
    scaled = w.astype(np.float64) / factor
    assert np.isfinite(scaled).all()
    q = (np.sign(scaled) * np.floor(np.abs(scaled) + 0.5)).clip(-7, 7).astype(np.int8)
    return q, factor


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("model", "capture", "output-dir"):
        ap.add_argument("--" + name, required=True, type=Path)
    args = ap.parse_args()
    if sha256(args.model) != FROZEN_MODEL_SHA256 or sha256(args.capture) != CAPTURE_SHA:
        raise ValueError("unexpected model or input capture identity")
    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=False)
    model = onnx.load(args.model, load_external_data=False)
    graph = model.graph
    consumers = Counter(name for node in graph.node for name in node.input)
    initializer = {tensor.name: tensor for tensor in graph.initializer}
    nodes = {node.name: node for node in graph.node}
    inits = {tensor.name: numpy_helper.to_array(tensor) for tensor in graph.initializer}
    capture = np.load(args.capture, allow_pickle=False)
    profile = make_profile()
    rows, blocks = [], []
    write_json(output / "schedule_profile.json", profile)

    for selector, (node_name, capture_prefix, k) in enumerate(TARGETS, 1):
        node = nodes[node_name]
        w = inits[node.input[1]]
        a = capture[capture_prefix + "_a"].reshape(32, k)
        za = int(capture[capture_prefix + "_za"])
        if (node.op_type != "MatMulInteger" or w.shape != (k, 192) or w.dtype != np.int8
                or a.dtype != np.uint8 or int(inits[node.input[3]]) != 0):
            raise ValueError("fixed W4 Projection boundary mismatch")
        q, factor = quantize(w)
        # Keep standard ONNX MatMulInteger as a software reference. The
        # initializer holds sign-extended W4 and the original scalar weight
        # scale becomes a vector to compensate each quantized column.
        scale_node = nodes[node_name + "_scales_mul"]
        scale_names = [name for name in scale_node.input if name in initializer]
        if scale_node.op_type != "Mul" or len(scale_names) != 1:
            raise ValueError("unexpected weight rescale subgraph")
        scale_name, = scale_names
        if consumers[scale_name] != 1 or consumers[node.input[1]] != 1:
            raise ValueError("source W8 weight or scale has additional consumers")
        source_scale = inits[scale_name]
        if source_scale.dtype != np.float32 or source_scale.shape != ():
            raise ValueError("unexpected base weight scale")
        scale = (source_scale.astype(np.float64) * factor).astype(np.float32)
        initializer[scale_name].CopyFrom(numpy_helper.from_array(scale, scale_name))
        initializer[node.input[1]].CopyFrom(numpy_helper.from_array(q, node.input[1]))
        g = (a.astype(np.int64) - za) @ q.astype(np.int64)
        if np.any(g < -(1 << 31)) or np.any(g >= (1 << 31)):
            raise ValueError("INT32 overflow in fixed replay capture")
        expanded, compact = schedules(32, k, 192, profile)
        folder = output / f"p{selector}"
        folder.mkdir()
        write_json(folder / "schedule.json", compact)
        tx = bytearray(compact["staging"]["tx_bytes"])
        rx = bytearray()
        if len(compact["works"]) != 12:
            raise ValueError("unexpected work table count")
        for src, dst in zip(expanded["works"], compact["works"]):
            m0, n0 = dst["m0"], dst["n0"]
            if (dst["m_valid"], dst["n_valid"]) != (16, 32) or dst["output_bytes"] != 2048:
                raise ValueError("unexpected fixed work geometry")
            packet = compact_packet(src, dst, a, q, za)
            off = dst["tx_slot_offset"]
            tx[off:off + len(packet)] = packet
            rx.extend(g[m0:m0 + 16, n0:n0 + 32].astype("<i4").tobytes())
            work_id = dst["work_id"]
            rows.append({"name": f"P{selector}_{work_id}", "block_id": selector, "shape_id": 1,
                         "work_id": work_id, "m0": m0, "n0": n0, "m_valid": 16, "n_valid": 32,
                         "k_total": k, "expect_in_bytes": len(packet), "expect_out_bytes": 2048})
        (folder / "input_packets.bin").write_bytes(tx)
        (folder / "output_packets.bin").write_bytes(rx)
        (folder / "weights_w4_expanded.i8").write_bytes(q.tobytes())
        np.save(folder / "w4_weight_scale_f32.npy", scale)
        blocks.append({"node":node_name,"projection_id":selector,"k":k,"m":32,"n":192,"work_count":12})
    onnx.checker.check_model(model)
    onnx.save(model, output / "model.w4_cpu_reference.onnx")
    write_json(output / "work_table.json", rows)
    table_hash = sha256(output / "work_table.json")
    control = json.loads(M6_PROFILE.read_text(encoding="utf-8"))
    control.pop("vectors", None)
    control.pop("verification", None)
    control.update(profile_id=PROFILE_ID, task_id="P4-003", works=rows,
                   purpose="W4 compact transport reference",
                   projection_candidate_manifest_sha256=table_hash, projection_bundle_sha256=table_hash)
    control["constants"].update(BUILD_ID=BUILD_ID, CONFIG_ID=CONFIG_ID,
                                MAX_IN_PACKET_BYTES=max(row["expect_in_bytes"] for row in rows),
                                MAX_OUT_PACKET_BYTES=2048)
    for name, value in (("BUILD_ID", BUILD_ID), ("CONFIG_ID", CONFIG_ID)):
        control["registers"][name]["reset"] = value
    write_json(output / "control_profile.json", control)
    generated = output / "generated"
    generated.mkdir()
    header, sv = constants_text(profile)
    layout = {"LAYOUT_VERSION":LAYOUT_VERSION, "W4_COMPACT":1, "PARAM_BYTES":8,
              "A_SLICE_BYTES":1024, "B_SLICE_BYTES":1024, "A_SLICE_BEATS":128,
              "B_SLICE_BEATS":128, "B_Q_BYTES":16, "B_Q_BEATS":2, "B_NIBBLE_BITS":4,
              "B_NIBBLE_LOW_EVEN_COL":1, "BTT_BITS":17}
    for name, value in layout.items():
        header += f"#define P1006_{name} {value}\n"
    extra_sv = "".join(f"  localparam int {name}={value};\n" for name,value in layout.items())
    sv = sv.replace("endpackage", extra_sv + "endpackage")
    (generated / "p1006_reference_constants.h").write_text(header, encoding="ascii")
    (generated / "p1006_reference_constants.sv").write_text(sv, encoding="ascii")
    subprocess.run([sys.executable, str(Path(__file__).with_name("generate_m6_control_profile.py")),
                    "--profile", str(output / "control_profile.json"), "--output-dir", str(output / "control")],
                   check=True)
    sources = {p.name:sha256(p) for p in (Path(__file__),
               Path(__file__).with_name("compile_work_schedule.py"),
               Path(__file__).with_name("reference_pack.py"),
               Path(__file__).with_name("generate_m6_control_profile.py"),
               Path(__file__).with_name("validate_bundle.py"))}
    files = {path.relative_to(output).as_posix(): {"sha256": sha256(path), "bytes": path.stat().st_size}
             for path in sorted(output.rglob("*")) if path.is_file()}
    write_json(output / "manifest.json", {"profile_id":PROFILE_ID,"layout_version":LAYOUT_VERSION,
               "deployable":False,"hardware_validation":"NOT_RUN","quality_validation":"BLOCKED",
               "schema_version":1,"state":"REFERENCE_READY","model":identify(args.model),
               "capture":identify(args.capture),"build_id":BUILD_ID,"config_id":CONFIG_ID,
               "work_table_sha256":table_hash,"blocks":blocks,"generator_sha256":sources,"generated_files":files})
    print(f"PASS T4 compact work bundle works={len(rows)} tx={sum(r['expect_in_bytes'] for r in rows)}")


if __name__ == "__main__":
    main()
