"""Independent checks for the frozen pointwise_conv2 Conv+residual candidate."""

from __future__ import annotations

import copy
import hashlib
import unittest
from pathlib import Path

import numpy as np
import onnx
import onnxruntime as ort
from onnx import TensorProto, helper, numpy_helper


ROOT = Path(__file__).resolve().parents[3]
MODEL = ROOT / "model/original/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01/model.int8.onnx"
CANDIDATE = ROOT / "build/tests/pointwise-conv2-replay/model.pointwise_conv_candidate.onnx"
TARGET = "/pointwise_conv2/Conv"
ADD = "/Add_1"
PREFIX = "asr_pointwise_conv2_"
FROZEN_MODEL_SHA256 = "68c9c943840f7d9cf3e8a4970ba50f404feb5277f611fa82b7e72267786fa84a"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def info_by_name(model: onnx.ModelProto) -> dict[str, onnx.ValueInfoProto]:
    inferred = onnx.shape_inference.infer_shapes(model)
    values = [*inferred.graph.input, *inferred.graph.value_info, *inferred.graph.output]
    return {value.name: value for value in values}


def independent_dql(x: np.ndarray) -> tuple[np.ndarray, np.float32, np.uint8]:
    """ONNX DynamicQuantizeLinear definition, expressed without candidate code."""
    low = np.minimum(np.min(x), np.float32(0.0)).astype(np.float32)
    high = np.maximum(np.max(x), np.float32(0.0)).astype(np.float32)
    scale = np.float32((high - low) / np.float32(255.0))
    if scale == 0:
        scale = np.float32(1.0)
    zero = np.uint8(np.clip(np.rint(np.float32(-low / scale)), 0, 255))
    q = np.clip(np.rint(x / scale) + int(zero), 0, 255).astype(np.uint8)
    return q, scale, zero


def independent_weight_quantization(w_oihw: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Per-output-channel symmetric S8 quantization from the frozen OIHW tensor."""
    k_by_n = w_oihw[:, :, 0, 0].T
    quantized = np.zeros(k_by_n.shape, dtype=np.int8)
    scales = np.empty(k_by_n.shape[1], dtype=np.float32)
    for n in range(k_by_n.shape[1]):
        peak = np.max(np.abs(k_by_n[:, n])).astype(np.float32)
        scales[n] = np.float32(1.0) if peak == 0 else np.float32(peak / np.float32(127.0))
        quantized[:, n] = np.clip(np.rint(k_by_n[:, n] / scales[n]), -127, 127).astype(np.int8)
    return quantized, scales


def execute_conv_add(candidate: onnx.ModelProto, x: np.ndarray, residual: np.ndarray):
    """Run only candidate Conv2 replacement and the untouched FP32 Add branch."""
    nodes = [node for node in candidate.graph.node if node.name.startswith(PREFIX) or node.name == ADD]
    add, = [node for node in nodes if node.name == ADD]
    conv, = [node for node in candidate.graph.node if node.output == ["/pointwise_conv2/Conv_output_0"]]
    assert list(add.input) == ["/Slice_output_0", "/pointwise_conv2/Conv_output_0"]
    x_name = next(node.input[0] for node in nodes if node.name == PREFIX + "0_Transpose")
    residual_name = add.input[0]
    y_name = conv.output[0]
    sum_name = add.output[0]

    initializers = {item.name: item for item in candidate.graph.initializer}
    used = {name for node in nodes for name in node.input}
    mini_initializers = [copy.deepcopy(initializers[name]) for name in used if name in initializers]
    typed = info_by_name(candidate)
    probes = [PREFIX + "q", PREFIX + "sx", PREFIX + "za", PREFIX + "acc"]
    mini = helper.make_model(
        helper.make_graph(
            [copy.deepcopy(node) for node in nodes],
            "independent_pointwise_conv2_and_residual",
            [copy.deepcopy(typed[x_name]), copy.deepcopy(typed[residual_name])],
            [copy.deepcopy(typed[name]) for name in (y_name, sum_name, *probes)],
            initializer=mini_initializers,
        ),
        opset_imports=[copy.deepcopy(opset) for opset in candidate.opset_import],
    )
    mini.ir_version = candidate.ir_version
    onnx.checker.check_model(mini)
    runtime = ort.InferenceSession(mini.SerializeToString(), providers=["CPUExecutionProvider"])
    y, total, q, scale, zero, accum = runtime.run(None, {x_name: x, residual_name: residual})
    return y, total, (q, scale, zero, accum), nodes, mini


class PointwiseConv2CandidateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not MODEL.is_file() or not CANDIDATE.is_file():
            raise unittest.SkipTest("frozen source or retained Conv2 candidate snapshot is unavailable")
        cls.model_hash = sha256(MODEL)
        if cls.model_hash != FROZEN_MODEL_SHA256:
            raise AssertionError(f"wrong frozen model: {cls.model_hash}")
        cls.original = onnx.load(MODEL, load_external_data=False)
        cls.candidate = onnx.load(CANDIDATE, load_external_data=False)

    def test_only_conv2_changed_and_fp32_add_is_unchanged(self) -> None:
        source_nodes = list(self.original.graph.node)
        target, = [n for n in source_nodes if n.name == TARGET]
        source_add, = [n for n in source_nodes if n.name == ADD]
        self.assertEqual(target.op_type, "Conv")
        self.assertEqual(list(target.input)[0], "/activation/Sub_3_output_0")
        self.assertEqual(list(target.output), ["/pointwise_conv2/Conv_output_0"])
        self.assertEqual(list(source_add.input), ["/Slice_output_0", target.output[0]])

        candidate_add, = [n for n in self.candidate.graph.node if n.name == ADD]
        self.assertEqual(candidate_add.SerializeToString(), source_add.SerializeToString())
        self.assertEqual(candidate_add.op_type, "Add")
        self.assertEqual(list(candidate_add.input), ["/Slice_output_0", target.output[0]])

        expected_unchanged = [n.SerializeToString() for n in source_nodes if n.name != TARGET]
        actual_unchanged = [n.SerializeToString() for n in self.candidate.graph.node if not n.name.startswith(PREFIX)]
        self.assertEqual(actual_unchanged, expected_unchanged)
        source_initializers = {i.name: i.SerializeToString() for i in self.original.graph.initializer}
        candidate_initializers = {i.name: i.SerializeToString() for i in self.candidate.graph.initializer}
        self.assertTrue(all(candidate_initializers.get(name) == raw for name, raw in source_initializers.items()))
        self.assertEqual(set(candidate_initializers) - set(source_initializers), {
            PREFIX + "w", PREFIX + "sw", PREFIX + "zb"
        })

    def test_conv_bias_and_residual_add_match_independent_fp32_oracle(self) -> None:
        source_weights = {i.name: numpy_helper.to_array(i) for i in self.original.graph.initializer}
        source_nodes = {n.name: n for n in self.original.graph.node}
        conv_source = source_nodes[TARGET]
        w_oihw = source_weights[conv_source.input[1]]
        bias = source_weights[conv_source.input[2]]
        self.assertEqual(w_oihw.shape, (128, 384, 1, 1))
        self.assertEqual(bias.shape, (128,))

        rng = np.random.default_rng(0xC02A)
        x = rng.normal(0, 0.6, size=(1, 384, 32, 19)).astype(np.float32)
        residual = rng.normal(0, 0.7, size=(1, 128, 32, 19)).astype(np.float32)
        y, total, probes, selected_nodes, mini = execute_conv_add(self.candidate, x, residual)
        self.assertEqual([node.name for node in selected_nodes][-1], ADD)

        q, scale_a, zero_a = independent_dql(x.transpose(0, 2, 3, 1))
        q_candidate, scale_candidate, zero_candidate, accum_candidate = probes
        np.testing.assert_array_equal(q_candidate, q)
        self.assertEqual(scale_candidate, scale_a)
        self.assertEqual(zero_candidate, zero_a)
        b, scale_b = independent_weight_quantization(w_oihw)
        names = {i.name: numpy_helper.to_array(i) for i in self.candidate.graph.initializer}
        np.testing.assert_array_equal(names[PREFIX + "w"], b)
        np.testing.assert_array_equal(names[PREFIX + "sw"], scale_b)
        self.assertEqual(int(names[PREFIX + "zb"]), 0)

        a_mk = q.reshape(32 * 19, 384).astype(np.int64)
        accum = (a_mk - int(zero_a)) @ b.astype(np.int64)
        np.testing.assert_array_equal(accum_candidate.reshape(accum.shape), accum.astype(np.int32))
        self.assertTrue(np.all(accum >= np.iinfo(np.int32).min))
        self.assertTrue(np.all(accum <= np.iinfo(np.int32).max))
        gain = np.multiply(scale_a, scale_b, dtype=np.float32)
        scaled = np.multiply(accum.astype(np.float32), gain, dtype=np.float32)
        expected_conv_nchw = np.add(
            scaled.reshape(1, 32, 19, 128).transpose(0, 3, 1, 2),
            bias.reshape(1, 128, 1, 1), dtype=np.float32,
        )
        np.testing.assert_array_equal(y.view(np.uint32), expected_conv_nchw.view(np.uint32))

        # Force a real cancellation on one spatial position while retaining
        # distinct residual values everywhere else.
        residual[:, :, 0, 0] = -expected_conv_nchw[:, :, 0, 0]
        y, total, _, _, _ = execute_conv_add(self.candidate, x, residual)
        expected_total = np.add(residual, expected_conv_nchw, dtype=np.float32)
        np.testing.assert_array_equal(total.view(np.uint32), expected_total.view(np.uint32))
        np.testing.assert_array_equal(total[:, :, 0, 0], np.zeros((1, 128), np.float32))
        self.assertGreater(np.count_nonzero(residual[:, :, 0, 1:] != y[:, :, 0, 1:]), 0)
        self.assertTrue(np.all(np.isfinite(total)))

if __name__ == "__main__":
    unittest.main(verbosity=2)
