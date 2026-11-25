"""Canonical byte packing for a validated reference schedule."""
import numpy as np


def pack(work, a, b, za):
    a, b = np.asarray(a), np.asarray(b)
    field = work["segments"][0]["fields"][0]
    if (
        a.dtype != np.uint8
        or b.dtype != np.int8
        or a.ndim != 2
        or b.ndim != 2
        or a.shape[1] != b.shape[0]
        or np.asarray(za).shape != ()
        or int(za) != za
        or not field["minimum"] <= int(za) <= field["maximum"]
    ):
        raise ValueError("invalid operands or activation zero point")
    result = bytearray(work["input_bytes"])
    result[field["byte_offset"]] = int(za)
    m0, n0 = work["m0"], work["n0"]
    for seg in work["segments"][1:]:
        k0 = seg["k0"]
        d0, d1 = seg["valid_dims"]
        if seg["role"] == "A":
            tile = np.full(seg["physical_dims"], int(za), dtype=np.uint8)
            tile[:d0, :d1] = a[m0 : m0 + d0, k0 : k0 + d1]
        elif seg["role"] == "B":
            tile = np.zeros(seg["physical_dims"], dtype=np.int8)
            tile[:d0, :d1] = b[k0 : k0 + d0, n0 : n0 + d1]
        else:
            raise ValueError("unsupported segment role")
        raw = tile.tobytes(order="C")
        if len(raw) != seg["payload_bytes"]:
            raise ValueError("segment size mismatch")
        start = seg["byte_offset"]
        result[start : start + len(raw)] = raw
    return bytes(result)


def unpack(work, packet, output):
    if (
        len(packet) != work["output_bytes"]
        or output.dtype != np.int32
        or output.ndim != 2
    ):
        raise ValueError("invalid result packet or output")
    tile = np.frombuffer(packet, dtype="<i4").reshape(work["m_valid"], work["n_valid"])
    m, n = work["m0"], work["n0"]
    output[m : m + work["m_valid"], n : n + work["n_valid"]] = tile
    return output
