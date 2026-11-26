"""Offline arithmetic model for a dense 1x1 Conv on the fixed GEMM path."""

import numpy as np


def require_fp32(value):
    if value.dtype != np.float32 or value.size == 0 or not np.isfinite(value).all():
        raise ValueError("expected a nonempty finite FP32 tensor")


def quantize_activation(x):
    """Tensor-wise U8 dynamic quantization over the original activation."""
    require_fp32(x)
    low = np.minimum(x.min(), np.float32(0))
    high = np.maximum(x.max(), np.float32(0))
    scale = (high - low) / np.float32(255) if high != low else np.float32(1)
    if not np.isfinite(scale) or scale <= 0:
        raise ValueError("activation range cannot be represented by a finite positive scale")
    za = np.uint8(np.rint(np.clip(-low / scale, 0, 255)))
    # Write NHWC data directly in row-major GEMM order even for a transposed view.
    q = np.empty_like(x, order="C")
    np.divide(x, scale, out=q)
    np.rint(q, out=q)
    np.add(q, za, out=q)
    np.clip(q, 0, 255, out=q)
    return q.astype(np.uint8), scale, za


def quantize_weights(w):
    """Quantize KxN weights with a fixed symmetric scale per output channel."""
    require_fp32(w)
    if w.ndim != 2:
        raise ValueError("expected KxN weight matrix")
    peaks = np.max(np.abs(w), axis=0)
    scales = np.where(peaks == 0, np.float32(1), peaks / np.float32(127))
    if np.any(scales <= 0):
        raise ValueError("weight range underflows the FP32 scale")
    return np.clip(np.rint(w / scales), -127, 127).astype(np.int8), scales


def folded_epilogue(acc, x_scale, w_scales, bias):
    """FP32 output in MN order with one scale multiply and one bias add."""
    if (acc.ndim != 2 or acc.dtype != np.int32 or w_scales.shape != (acc.shape[1],)
            or bias.shape != w_scales.shape):
        raise ValueError("epilogue shape or dtype mismatch")
    require_fp32(w_scales)
    require_fp32(bias)
    if not np.isfinite(x_scale) or x_scale <= 0 or np.any(w_scales <= 0):
        raise ValueError("expected positive finite quantization scales")
    gain = np.float32(x_scale) * w_scales
    if not np.isfinite(gain).all() or np.any(gain <= 0):
        raise ValueError("combined scale is out of FP32 range")
    out = acc.astype(np.float32)
    np.multiply(out, gain, out=out)
    np.add(out, bias, out=out)
    return out


def nchw_epilogue(acc, gain, bias, height, width):
    """Write contiguous NCHW output directly from position-major INT32."""
    if (height <= 0 or width <= 0 or acc.ndim != 2 or acc.dtype != np.int32
            or acc.shape != (height * width, bias.size) or gain.shape != (bias.size,)
            or bias.shape != gain.shape or gain.dtype != np.float32 or bias.dtype != np.float32):
        raise ValueError("NCHW epilogue geometry or dtype mismatch")
    result = np.empty((1, bias.size, height, width), dtype=np.float32)
    out = result.reshape(bias.size, -1)
    np.multiply(acc.T, gain[:, None], out=out, dtype=np.float32)
    np.add(out, bias[:, None], out=out)
    return result


def tiled_accumulate(a, b, za, tile):
    """Decode the existing row-major A/K-major B slices with neutral tails."""
    if (a.ndim != 2 or b.ndim != 2 or a.shape[1] != b.shape[0] or not a.size or not b.size
            or a.dtype != np.uint8 or b.dtype != np.int8 or tile not in (8, 16)
            or int(za) != za or not 0 <= za <= 255):
        raise ValueError("unsupported GEMM layout, dtype or zero point")
    m, k = a.shape
    n = b.shape[1]
    if k * 255 * 128 > np.iinfo(np.int32).max:
        raise ValueError("worst-case signed INT32 accumulation would overflow")
    result = np.empty((m, n), dtype=np.int32)
    for m0 in range(0, m, tile):
        mv = min(tile, m - m0)
        for n0 in range(0, n, tile):
            nv = min(tile, n - n0)
            acc = np.zeros((tile, tile), dtype=np.int32)
            for k0 in range(0, k, 64):
                kv = min(64, k - k0)
                a_tile = np.full((tile, 64), za, dtype=np.uint8)
                b_tile = np.zeros((64, tile), dtype=np.int8)
                a_tile[:mv, :kv] = a[m0:m0 + mv, k0:k0 + kv]
                b_tile[:kv, :nv] = b[k0:k0 + kv, n0:n0 + nv]
                acc += (a_tile.astype(np.int32) - int(za)) @ b_tile.astype(np.int32)
            result[m0:m0 + mv, n0:n0 + nv] = acc[:mv, :nv]
    return result
