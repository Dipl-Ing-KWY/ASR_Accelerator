#!/usr/bin/env python3
"""Create offline P5-001a ONNX/packet fixtures using independent INT64 math."""
import argparse
import hashlib
import json
from pathlib import Path
import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper

ROOT = Path(__file__).resolve().parents[4]
BUNDLE = ROOT / "model/prepared/20261123-navigator-8x8-reference"
MODEL = (
    ROOT
    / "model/original/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01/model.int8.onnx"
)
CAPTURE = ROOT / "reports/P1-005/20261123-dual-projection/raw/capture_final.npz"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def graph(path, bad_dtype=False):
    inputs = [
        helper.make_tensor_value_info(
            "A", TensorProto.INT8 if bad_dtype else TensorProto.UINT8, [None, None, None]
        ),
        helper.make_tensor_value_info("B", TensorProto.INT8, [None, None]),
        helper.make_tensor_value_info("Za", TensorProto.UINT8, []),
        helper.make_tensor_value_info("Zb", TensorProto.INT8, []),
    ]
    output = helper.make_tensor_value_info("Y", TensorProto.INT32, [None, None, None])
    node = helper.make_node(
        "FixedMatMulInteger", ["A", "B", "Za", "Zb"], ["Y"], domain="asr.test.hal"
    )
    model = helper.make_model(
        helper.make_graph([node], "fixed_projection_test", inputs, [output]),
        opset_imports=[helper.make_opsetid("", 13), helper.make_opsetid("asr.test.hal", 1)],
    )
    model.ir_version = 8
    onnx.checker.check_model(model)
    path.write_bytes(model.SerializeToString())


def dual_graph(path):
    inputs = []
    outputs = []
    nodes = []
    for prefix in ("out", "ffn3"):
        names = [prefix + "_" + name for name in ("A", "B", "Za", "Zb")]
        inputs.extend(
            [
                helper.make_tensor_value_info(names[0], TensorProto.UINT8, [None, None, None]),
                helper.make_tensor_value_info(names[1], TensorProto.INT8, [None, None]),
                helper.make_tensor_value_info(names[2], TensorProto.UINT8, []),
                helper.make_tensor_value_info(names[3], TensorProto.INT8, []),
            ]
        )
        output = prefix + "_Y"
        outputs.append(helper.make_tensor_value_info(output, TensorProto.INT32, [None, None, None]))
        nodes.append(helper.make_node("FixedMatMulInteger", names, [output], domain="asr.test.hal"))
    model = helper.make_model(
        helper.make_graph(nodes, "dual_projection_test", inputs, outputs),
        opset_imports=[helper.make_opsetid("", 13), helper.make_opsetid("asr.test.hal", 1)],
    )
    model.ir_version = 8
    onnx.checker.check_model(model)
    path.write_bytes(model.SerializeToString())


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output-dir", required=True, type=Path)
    args = p.parse_args()
    out = args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=False)
    manifest = json.loads((BUNDLE / "manifest.json").read_text())
    if (
        sha(MODEL.read_bytes()) != manifest["model"]["sha256"]
        or sha(CAPTURE.read_bytes()) != manifest["capture"]["sha256"]
    ):
        raise ValueError("original model/captured inputs identity mismatch")
    source = onnx.load(str(MODEL))
    weights = {x.name: numpy_helper.to_array(x) for x in source.graph.initializer}
    capture = np.load(CAPTURE)
    records = []
    dual_graph(out / "dual.onnx")
    graph(out / "single.onnx")
    graph(out / "bad_dtype.onnx", True)
    for name, prefix, k in [("out", "out", 2432), ("ffn3", "ffn", 640)]:
        block = next(b for b in manifest["blocks"] if b["name"] == name)
        a = np.asarray(capture[prefix + "_a"], dtype=np.uint8)
        za = int(capture[prefix + "_za"])
        b = np.asarray(weights[block["weight_name"]], dtype=np.int8)
        if b.shape != (k, 192) or sha(b.tobytes(order="C")) != block["weight_sha256"]:
            raise ValueError("weight mismatch " + name)
        y64 = (a.reshape(32, k).astype(np.int64) - za) @ b.astype(np.int64)
        if y64.min() < -(1 << 31) or y64.max() >= (1 << 31):
            raise ValueError("accumulator overflow")
        y = y64.astype("<i4")
        captured = np.asarray(capture[prefix + "_y"]).reshape(32, 192)
        if not np.array_equal(y, captured):
            raise ValueError("capture/int64 mismatch " + name)
        schedule_bytes = (BUNDLE / name / "schedule.json").read_bytes()
        schedule = json.loads(schedule_bytes)
        packed = (BUNDLE / name / "input_packets.bin").read_bytes()
        outputs = (BUNDLE / name / "output_packets.bin").read_bytes()
        for key, data in [
            (name + "/schedule.json", schedule_bytes),
            (name + "/input_packets.bin", packed),
            (name + "/output_packets.bin", outputs),
        ]:
            if sha(data) != manifest["files"][key]["sha256"]:
                raise ValueError("bundle hash mismatch " + key)
        works = schedule["works"]
        job = bytearray(schedule["staging"]["tx_bytes"])
        if len(works) != 96 or len(outputs) != 96 * 256:
            raise ValueError("work count " + name)
        ar = a.reshape(32, k)
        for wi, w in enumerate(works):
            m0 = (wi // 24) * 8
            n0 = (wi % 24) * 8
            if (w["work_id"], w["m0"], w["n0"], w["m_valid"], w["n_valid"]) != (wi, m0, n0, 8, 8):
                raise ValueError("work geometry")
            packet = bytearray([za]) + bytearray(7)
            for k0 in range(0, k, 64):
                packet.extend(ar[m0 : m0 + 8, k0 : k0 + 64].tobytes(order="C"))
                packet.extend(b[k0 : k0 + 64, n0 : n0 + 8].tobytes(order="C"))
            start = w["tx_slot_offset"]
            if bytes(packet) != packed[start : start + len(packet)]:
                raise ValueError(f"input packet {name}/{wi}")
            tile = y[m0 : m0 + 8, n0 : n0 + 8].tobytes(order="C")
            if tile != outputs[wi * 256 : (wi + 1) * 256]:
                raise ValueError(f"output packet {name}/{wi}")
            job[start : start + len(packet)] = packet
        if bytes(job) != packed:
            raise ValueError("packet staging/padding mismatch")
        for suffix, data in [
            ("a", a.tobytes()),
            ("b", b.tobytes()),
            ("za", bytes([za])),
            ("y", y.tobytes()),
            ("tx", bytes(job)),
            ("tiles", outputs),
        ]:
            path = out / (name + "_" + suffix + ".bin")
            path.write_bytes(data)
        records.append(
            {
                "name": name,
                "k": k,
                "za": za,
                "samples": 6144,
                "schedule_sha256": sha(schedule_bytes),
                "captured_a_sha256": sha(a.tobytes()),
                "weight_sha256": sha(b.tobytes()),
                "y_sha256": sha(y.tobytes()),
                "tx_sha256": sha(bytes(job)),
            }
        )
    (out / "fixture_manifest.json").write_text(
        json.dumps(
            {
                "deployable": False,
                "capture_sha256": sha(CAPTURE.read_bytes()),
                "model_sha256": sha(MODEL.read_bytes()),
                "blocks": records,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print("PASS P5-001a fixture independently checks 192 TX/RX works and INT64 matrices")


if __name__ == "__main__":
    main()
