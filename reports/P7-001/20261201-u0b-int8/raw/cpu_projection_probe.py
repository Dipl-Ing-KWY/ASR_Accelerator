"""Run native optimized ORT on captured inputs at the exact two projection boundaries."""
import argparse
import hashlib
import json
import statistics
import time
from pathlib import Path

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper
import onnxruntime as ort


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def options(path):
    result = ort.SessionOptions()
    result.intra_op_num_threads = 2
    result.inter_op_num_threads = 1
    result.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    result.optimized_model_filepath = str(path)
    return result


def build_probe(original, nodes, spec, capture, out):
    name = spec["name"]
    node = nodes[spec["node"]]
    if node.domain or node.op_type != "MatMulInteger" or len(node.input) != 4:
        raise ValueError(f"{node.name} does not expose the expected projection")
    a, b, za, zb = node.input
    inits = {entry.name: entry for entry in original.graph.initializer}
    if b != spec["weight_name"]:
        raise ValueError(f"{node.name} weight name differs from the frozen manifest")
    weights = numpy_helper.to_array(inits[b])
    if weights.dtype != np.int8 or tuple(weights.shape) != tuple(spec["b_shape"]):
        raise ValueError(f"{node.name} weight shape or signedness mismatch")
    if np.any(numpy_helper.to_array(inits[zb]) != 0):
        raise ValueError(f"{node.name} has nonzero Zb")
    qa, az, expected = (capture[f"{name}_{key}"] for key in ("a", "za", "y"))
    if list(qa.shape) != spec["a_shape"] or list(expected.shape) != spec["y_shape"]:
        raise ValueError(f"{node.name} input or output shape mismatch")
    graph = helper.make_graph(
        [node], name,
        [helper.make_tensor_value_info(a, TensorProto.UINT8, qa.shape),
         helper.make_tensor_value_info(za, TensorProto.UINT8, az.shape)],
        [helper.make_tensor_value_info(node.output[0], TensorProto.INT32, expected.shape)],
        initializer=[inits[b], inits[zb]],
    )
    model = helper.make_model(graph, opset_imports=original.opset_import, ir_version=original.ir_version)
    path, optimized = out / f"{name}.onnx", out / f"{name}.optimized.onnx"
    onnx.checker.check_model(model)
    onnx.save(model, path)
    sess = ort.InferenceSession(str(path), options(optimized), providers=["CPUExecutionProvider"])
    feeds = {a: qa, za: az}
    golden = (qa.astype(np.int64) - az.astype(np.int64)) @ weights.astype(np.int64)
    np.testing.assert_array_equal(golden, expected)
    np.testing.assert_array_equal(sess.run(None, feeds)[0], golden)
    inverted = np.bitwise_xor(qa, np.uint8(255))
    alternate_za = np.asarray(255 - int(az), dtype=np.uint8)
    np.testing.assert_array_equal(
        sess.run(None, {a: inverted, za: alternate_za})[0],
        (inverted.astype(np.int64) - int(alternate_za)) @ weights.astype(np.int64),
    )
    return sess, feeds, {
        "node": node.name, "source_probe_sha256": sha(path), "optimized_sha256": sha(optimized),
        "weight_sha256": hashlib.sha256(weights.tobytes()).hexdigest(),
        "optimized_ops": [f"{n.domain}:{n.op_type}" for n in onnx.load(optimized).graph.node],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((args.bundle / "manifest.json").read_bytes())
    model_hash = sha(args.model)
    if model_hash != manifest["source_model"]["sha256"]:
        raise ValueError("model differs from frozen source")
    capture_path = args.bundle / "capture.npz"
    capture_hash = sha(capture_path)
    original = onnx.load(args.model)
    optimized_original = args.out / "original.optimized.onnx"
    ort.InferenceSession(str(args.model), options(optimized_original), providers=["CPUExecutionProvider"])
    nodes = {node.name: node for node in original.graph.node}
    with np.load(capture_path, allow_pickle=False) as capture:
        probes = [build_probe(original, nodes, spec, capture, args.out) for spec in manifest["blocks"]]
    timings = [[] for _ in probes]
    for turn in range(110):
        for i in ((0, 1) if turn % 2 == 0 else (1, 0)):
            sess, feeds, _ = probes[i]
            start = time.perf_counter_ns()
            sess.run(None, feeds)
            duration = time.perf_counter_ns() - start
            if turn >= 10:
                timings[i].append(duration)
    print(json.dumps({
        "scope": "host x64 projection boundary only, not Navigator performance or full ASR",
        "model_sha256": model_hash, "capture_sha256": capture_hash,
        "ort": ort.__version__, "intra_threads": 2, "inter_threads": 1,
        "original_optimized_sha256": sha(optimized_original),
        "projections": [
            dict(probe[2], p50_ns=statistics.median(samples),
                 p95_ns=sorted(samples)[94], samples_ns=samples)
            for probe, samples in zip(probes, timings)
        ],
    }, indent=2))


if __name__ == "__main__":
    main()
