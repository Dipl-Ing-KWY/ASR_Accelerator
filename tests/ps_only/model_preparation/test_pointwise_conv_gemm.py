"""Independent host acceptance tests for the offline pointwise Conv GEMM helper.

The activation quantizer is compared with ONNX Runtime's CPU implementation of
DynamicQuantizeLinear.  Integer accumulation is checked against a scalar,
int64 oracle that does not reuse the helper's tiling or matrix multiplication.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np
import onnx
import onnxruntime as ort
from onnx import TensorProto, helper


ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts" / "model_preparation"))
import pointwise_conv_gemm as candidate  # noqa: E402


def onnx_dql_cpu(x: np.ndarray) -> tuple[np.ndarray, np.float32, np.uint8]:
    """Execute a minimal standard-op DQL graph using only ORT CPUExecutionProvider."""
    x_info = helper.make_tensor_value_info("x", TensorProto.FLOAT, list(x.shape))
    outputs = [
        helper.make_tensor_value_info("q", TensorProto.UINT8, list(x.shape)),
        helper.make_tensor_value_info("scale", TensorProto.FLOAT, []),
        helper.make_tensor_value_info("zero_point", TensorProto.UINT8, []),
    ]
    graph = helper.make_graph(
        [helper.make_node("DynamicQuantizeLinear", ["x"], ["q", "scale", "zero_point"])],
        "independent_dql_oracle",
        [x_info],
        outputs,
    )
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 11)])
    # IR 8 is accepted by the pinned ORT package and does not change DQL semantics.
    model.ir_version = 8
    session = ort.InferenceSession(
        model.SerializeToString(), providers=["CPUExecutionProvider"]
    )
    q, scale, zero_point = session.run(None, {"x": x})
    return q, np.float32(scale), np.uint8(zero_point)


def scalar_accumulator(a: np.ndarray, b: np.ndarray, za: int) -> np.ndarray:
    """Coordinate-by-coordinate int64 oracle for Y[m,n]=sum_k((A-za)*B)."""
    m_count, k_count = a.shape
    n_count = b.shape[1]
    result = np.zeros((m_count, n_count), dtype=np.int64)
    for m in range(m_count):
        for n in range(n_count):
            total = 0
            for k in range(k_count):
                total += (int(a[m, k]) - int(za)) * int(b[k, n])
            result[m, n] = total
    return result


def rowwise_int64_accumulator(a: np.ndarray, b: np.ndarray, za: int) -> np.ndarray:
    """Direct per-row int64 reduction for the full fixed Conv shape."""
    result = np.empty((a.shape[0], b.shape[1]), dtype=np.int64)
    wide_b = b.astype(np.int64)
    for m in range(a.shape[0]):
        centered = a[m].astype(np.int64) - int(za)
        result[m] = np.sum(centered[:, None] * wide_b, axis=0, dtype=np.int64)
    return result


class PointwiseConvGemmTests(unittest.TestCase):
    def assert_dql_match(self, values: np.ndarray) -> tuple[np.ndarray, np.float32, np.uint8]:
        expected_q, expected_scale, expected_za = onnx_dql_cpu(values)
        actual_q, actual_scale, actual_za = candidate.quantize_activation(values)
        self.assertEqual(actual_q.dtype, np.uint8)
        self.assertEqual(np.asarray(actual_scale).dtype, np.float32)
        self.assertEqual(np.asarray(actual_za).dtype, np.uint8)
        np.testing.assert_array_equal(actual_q, expected_q)
        self.assertEqual(actual_scale, expected_scale)
        self.assertEqual(actual_za, expected_za)
        self.assertTrue(np.isfinite(actual_scale))
        self.assertGreater(actual_scale, np.float32(0))
        return actual_q, actual_scale, actual_za

    def test_activation_quantizer_matches_onnx_dql_cpu_signed_and_ties(self) -> None:
        # Includes negatives, exact extrema, half-step candidates and clipping
        # candidates outside the inferred [low, high] range.
        x = np.array(
            [-1.0, -0.5, 0.0, 0.5, 1.0, -2.0, 2.0, -3.0, 3.0], dtype=np.float32
        )
        self.assert_dql_match(x)

        # This range produces a scalar activation zero point away from zero;
        # values around half-quantum boundaries exercise the rounding path.
        tied = np.array([-1.0, 0.0, 0.5, 0.515, 2.55, 4.0], dtype=np.float32)
        self.assert_dql_match(tied)

    def test_activation_quantizer_all_zero_and_extreme_zero_points(self) -> None:
        q, scale, za = self.assert_dql_match(np.zeros((2, 3, 5), dtype=np.float32))
        np.testing.assert_array_equal(q, np.zeros_like(q))
        self.assertEqual(scale, np.float32(1.0))
        self.assertEqual(za, np.uint8(0))

        low_only = np.array([-3.0, -2.0, -1.0], dtype=np.float32)
        _, _, low_za = self.assert_dql_match(low_only)
        self.assertEqual(low_za, np.uint8(255))
        high_only = np.array([1.0, 2.0, 3.0], dtype=np.float32)
        _, _, high_za = self.assert_dql_match(high_only)
        self.assertEqual(high_za, np.uint8(0))

    def test_activation_quantizer_writes_row_major_from_nchw_view(self) -> None:
        nchw = np.arange(-78, 78, dtype=np.float32).reshape(1, 3, 4, 13)
        nhwc = nchw.transpose(0, 2, 3, 1)
        self.assertFalse(nhwc.flags.c_contiguous)
        actual, _, _ = self.assert_dql_match(nhwc)
        self.assertTrue(actual.flags.c_contiguous)

    def test_direct_nchw_epilogue_matches_scalar_oracle(self) -> None:
        acc = np.array([[123, -456, 77], [9, 17, -2], [-31, 8, 500], [-7, 5, 9]], dtype=np.int32)
        gain = np.array([0.013, 0.008, 0.03], dtype=np.float32)
        bias = np.array([-1.7, 3.4, -0.3], dtype=np.float32)
        expected = np.empty((1, 3, 2, 2), dtype=np.float32)
        for c in range(3):
            for h in range(2):
                for w in range(2):
                    expected[0, c, h, w] = np.float32(acc[2 * h + w, c]) * gain[c] + bias[c]
        actual = candidate.nchw_epilogue(acc, gain, bias, 2, 2)
        np.testing.assert_array_equal(actual, expected)
        self.assertTrue(actual.flags.c_contiguous)

    def test_weight_quantizer_matches_independent_per_channel_reference(self) -> None:
        weights = np.array(
            [
                [-2.0, 0.0, 0.25, 0.0],
                [-1.0, 0.0, -0.25, 0.0],
                [0.0, 0.0, 0.0, 0.0],
                [1.0, 0.0, 0.75, 0.0],
            ],
            dtype=np.float32,
        )
        got_q, got_scales = candidate.quantize_weights(weights)

        # Deliberately formulate this as a small column loop rather than using
        # the production broadcasting expression.
        expected_q = np.zeros(weights.shape, dtype=np.int8)
        expected_scales = np.empty(weights.shape[1], dtype=np.float32)
        for column in range(weights.shape[1]):
            peak = max(abs(float(value)) for value in weights[:, column])
            scale = np.float32(1.0) if peak == 0 else np.float32(peak / 127.0)
            expected_scales[column] = scale
            for row in range(weights.shape[0]):
                rounded = np.rint(np.float32(weights[row, column] / scale))
                expected_q[row, column] = np.int8(np.clip(rounded, -127, 127))

        np.testing.assert_array_equal(got_q, expected_q)
        np.testing.assert_array_equal(got_scales, expected_scales)
        self.assertEqual(got_q.dtype, np.int8)
        self.assertEqual(got_scales.dtype, np.float32)
        self.assertTrue(np.isfinite(got_scales).all())
        self.assertTrue(np.all(got_scales > 0))
        self.assertLessEqual(int(got_q.max()), 127)
        self.assertGreaterEqual(int(got_q.min()), -127)
        self.assertTrue(np.all(got_q[:, 1] == 0))
        self.assertEqual(got_scales[1], np.float32(1.0))

    def test_tiled_accumulate_matches_int64_oracle_for_all_tails(self) -> None:
        rng = np.random.default_rng(0xC04A)
        # M=19 and N=23 tail both 8- and 16-element output tiling; K=131
        # leaves a 3-element K tail after two complete 64-element blocks.
        a = rng.integers(0, 256, size=(19, 131), dtype=np.uint8)
        b = rng.integers(-127, 128, size=(131, 23), dtype=np.int16).astype(np.int8)
        # Force clearly negative and positive contributions into both M/N tails.
        a[-1, :] = np.where(np.arange(131) % 2 == 0, 0, 255).astype(np.uint8)
        b[:, -1] = np.where(np.arange(131) % 2 == 0, -127, 126).astype(np.int8)

        for zero_point in (0, 137, 255):
            expected64 = scalar_accumulator(a, b, zero_point)
            self.assertGreater(np.count_nonzero(expected64 < 0), 0)
            self.assertGreater(np.count_nonzero(expected64 > 0), 0)
            self.assertGreaterEqual(int(expected64.min()), np.iinfo(np.int32).min)
            self.assertLessEqual(int(expected64.max()), np.iinfo(np.int32).max)
            for tile in (8, 16):
                with self.subTest(zero_point=zero_point, tile=tile):
                    actual = candidate.tiled_accumulate(a, b, zero_point, tile)
                    self.assertEqual(actual.shape, (19, 23))
                    self.assertEqual(actual.dtype, np.int32)
                    np.testing.assert_array_equal(actual, expected64.astype(np.int32))

    def test_tiled_accumulate_zero_and_neutral_padding_cases(self) -> None:
        # Zero-valued logical matrices remain zero for every zero point and both
        # tile shapes. This also checks empty contribution in all K blocks.
        a = np.full((9, 65), 201, dtype=np.uint8)
        b = np.zeros((65, 11), dtype=np.int8)
        for tile in (8, 16):
            for za in (0, 201, 255):
                with self.subTest(tile=tile, za=za):
                    got = candidate.tiled_accumulate(a, b, za, tile)
                    np.testing.assert_array_equal(got, np.zeros((9, 11), dtype=np.int32))

        # The final K element is valid and non-zero. A 64-wide padded tail must
        # not introduce terms from A=za / B=0 padding or truncate this term.
        tail_a = np.array([[255] * 64 + [254]], dtype=np.uint8)
        tail_b = np.array([[1]] * 64 + [[-127]], dtype=np.int8)
        for tile in (8, 16):
            got = candidate.tiled_accumulate(tail_a, tail_b, 255, tile)
        np.testing.assert_array_equal(got, np.array([[127]], dtype=np.int32))

    def test_tiled_accumulate_accepts_a_strided_matrix_view(self) -> None:
        rng = np.random.default_rng(0x57A1DE)
        # A physically strided MxK view models the result of materializing an
        # NCHW-to-NHWC view into a GEMM row layout with a larger row stride.
        storage = np.zeros((11, 2 * 67), dtype=np.uint8)
        logical_a = rng.integers(0, 256, size=(11, 67), dtype=np.uint8)
        storage[:, ::2] = logical_a
        a_view = storage[:, ::2]
        self.assertFalse(a_view.flags.c_contiguous)
        self.assertEqual(a_view.shape, (11, 67))
        b = rng.integers(-127, 128, size=(67, 13), dtype=np.int16).astype(np.int8)
        expected = scalar_accumulator(logical_a, b, 203)
        for tile in (8, 16):
            with self.subTest(tile=tile):
                got = candidate.tiled_accumulate(a_view, b, 203, tile)
                np.testing.assert_array_equal(got, expected.astype(np.int32))

    def test_folded_epilogue_is_fp32_scale_then_bias(self) -> None:
        acc = np.array(
            [[-1234567, -1, 0, 1], [7654321, -9876, 42, -42]], dtype=np.int32
        )
        x_scale = np.float32(0.0078125)
        w_scales = np.array([0.03125, 0.125, 0.5, 0.0009765625], dtype=np.float32)
        bias = np.array([0.25, -3.5, 1.0, -0.125], dtype=np.float32)

        actual = candidate.folded_epilogue(acc, x_scale, w_scales, bias)
        combined = np.multiply(x_scale, w_scales, dtype=np.float32)
        expected = np.add(
            np.multiply(acc.astype(np.float32), combined, dtype=np.float32),
            bias,
            dtype=np.float32,
        )
        self.assertEqual(actual.dtype, np.float32)
        self.assertEqual(actual.shape, acc.shape)
        self.assertTrue(np.isfinite(actual).all())
        np.testing.assert_array_equal(actual, expected)

    def test_pointwise_conv_nchw_to_gemm_mapping_matches_scalar_oracle(self) -> None:
        # Fixed candidate Conv shape: [1,128,32,19] x [384,128,1,1].
        # Keep it deterministic and include negatives, zero channels and tails.
        rng = np.random.default_rng(0x1C0A)
        x_storage = rng.normal(0.0, 0.8, size=(1, 128, 32, 38)).astype(np.float32)
        x = x_storage[:, :, :, ::2]
        self.assertFalse(x.flags.c_contiguous)
        self.assertEqual(x.shape, (1, 128, 32, 19))
        x[0, 0, 0, 0] = np.float32(-4.0)
        x[0, 1, 0, 1] = np.float32(3.25)
        w_oihw = rng.normal(0.0, 0.07, size=(384, 128, 1, 1)).astype(np.float32)
        w_oihw[0, :, :, :] = 0
        w_kn = w_oihw[:, :, 0, 0].T.copy()

        q_nchw, x_scale, za = self.assert_dql_match(x)
        q_weights, w_scales = candidate.quantize_weights(w_kn)
        # NCHW [batch,channel,height,width] -> GEMM [spatial,channel].
        nhwc_view = q_nchw.transpose(0, 2, 3, 1)
        self.assertFalse(nhwc_view.flags.c_contiguous)
        a_mk = np.ascontiguousarray(nhwc_view).reshape(32 * 19, 128)
        acc_expected = rowwise_int64_accumulator(a_mk, q_weights, int(za))
        acc = candidate.tiled_accumulate(a_mk, q_weights, int(za), 16)
        np.testing.assert_array_equal(acc, acc_expected.astype(np.int32))

        bias = rng.normal(0.0, 0.5, size=(384,)).astype(np.float32)
        actual = candidate.folded_epilogue(acc, x_scale, w_scales, bias)
        expected_mn = (
            acc_expected.astype(np.float32)
            * np.multiply(x_scale, w_scales, dtype=np.float32)
            + bias
        )
        np.testing.assert_array_equal(actual, expected_mn.astype(np.float32))

        # Verify the flattened row order maps back to NCHW output positions.
        actual_nchw = actual.reshape(1, 32, 19, 384).transpose(0, 3, 1, 2)
        expected_nchw = expected_mn.reshape(1, 32, 19, 384).transpose(0, 3, 1, 2)
        np.testing.assert_array_equal(actual_nchw, expected_nchw.astype(np.float32))
        self.assertTrue(np.isfinite(actual_nchw).all())


if __name__ == "__main__":
    unittest.main(verbosity=2)
