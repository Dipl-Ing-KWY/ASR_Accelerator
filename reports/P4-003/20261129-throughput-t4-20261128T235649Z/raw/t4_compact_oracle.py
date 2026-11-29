"""Independent host oracle for the T4 compact 16x32 W4 AXIS layout."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import onnx
from onnx import numpy_helper

M, N, K_SLICE = 16, 32, 64


def sha(data):
    return hashlib.sha256(data).hexdigest()


def compact(a, b, za):
    """Return the padded reference packet for one logical M/N tile."""
    m, k = a.shape
    n = b.shape[1]
    assert 0 < m <= M and 0 < n <= N and k == b.shape[0] and k > 0
    assert np.all((b >= -8) & (b <= 7))
    packet = bytearray([za, 0, 0, 0, 0, 0, 0, 0])
    for k0 in range(0, k, K_SLICE):
        valid = min(K_SLICE, k - k0)
        a_slice = np.full((M, K_SLICE), za, dtype=np.uint8)
        a_slice[:m, :valid] = a[:, k0:k0 + valid]
        b_slice = np.zeros((K_SLICE, N), dtype=np.int8)
        b_slice[:valid, :n] = b[k0:k0 + valid, :]
        nibble = b_slice.astype(np.uint8) & 15
        packed = nibble[:, ::2] | (nibble[:, 1::2] << 4)
        packet.extend(a_slice.tobytes())
        packet.extend(packed.tobytes())
    return bytes(packet)


def unpack(packet, k):
    slices = (k + K_SLICE - 1) // K_SLICE
    if len(packet) != 8 + 2048 * slices or any(packet[1:8]):
        raise ValueError("incorrect work size or reserved PARAM")
    a_parts = []
    b_parts = []
    for start in range(8, len(packet), 2048):
        a_data = packet[start:start + 1024]
        b_data = packet[start + 1024:start + 2048]
        a_parts.append(np.frombuffer(a_data, dtype=np.uint8).reshape(M, K_SLICE))
        expanded = np.empty((K_SLICE, N), dtype=np.int8)
        for q in range(K_SLICE):
            for col in range(N):
                packed = b_data[q * (N // 2) + col // 2]
                unsigned = (packed >> (4 * (col % 2))) % 16
                expanded[q, col] = unsigned - 16 if unsigned >= 8 else unsigned
        b_parts.append(expanded)
    return np.concatenate(a_parts, axis=1), np.concatenate(b_parts), packet[0]


def integer_result(packet, k):
    a, b, za = unpack(packet, k)
    return (a.astype(np.int64) - za) @ b.astype(np.int64)


def negative_fixtures():
    a = np.arange(65, dtype=np.uint8).reshape(1, 65)
    b = (np.arange(65 * 31).reshape(65, 31) % 16 - 8).astype(np.int8)
    za = 93
    packet = compact(a, b, za)
    assert packet[1032] == 0x98
    a_actual, b_actual, _ = unpack(packet, 65)
    assert b_actual[0, 30] == b[0, 30] and b_actual[0, 31] == 0
    assert np.all(a_actual[:, 65:] == za) and np.all(b_actual[65:, :] == 0)
    expected = (a.astype(np.int64) - za) @ b.astype(np.int64)
    got = integer_result(packet, 65)
    assert np.array_equal(got[:1, :31], expected)
    assert not np.any(got[1:, :]) and not np.any(got[:, 31:])
    b_full = np.zeros((64, 32), dtype=np.int8)
    b_full[-1, -1] = -8
    last = compact(np.full((16,64), 2, dtype=np.uint8), b_full, 1)
    assert last[-1] == 0x80 and unpack(last, 64)[1][-1, -1] == -8
    corruptions = [packet[:-1], packet + packet[-8:], bytes([za, 1]) + packet[2:]]
    for bad in corruptions:
        try:
            unpack(bad, 65)
        except ValueError:
            continue
        raise AssertionError("malformed reference packet accepted")
    return ["K65", "odd_N31", "nonzero_Za", "signed_W4_-8", "last_nibble",
            "zero_masked_lanes", "missing_byte", "extra_beat", "reserved_PARAM"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--baseline-root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    hashes = json.loads(args.baseline.read_text())["inputs_and_golden_sha256"]
    args.out.mkdir(parents=True, exist_ok=False)

    def frozen(suffix):
        paths = [Path(path) for path in hashes if path.replace("\\", "/").endswith(suffix)]
        assert len(paths) == 1, suffix
        path, = paths
        expected = hashes[str(path)]
        if not path.is_absolute():
            path = args.baseline_root / path
        assert sha(path.read_bytes()) == expected
        return path

    graph = onnx.load(frozen("/model.int8.onnx")).graph
    by_name = {node.name: node for node in graph.node}
    inits = {i.name: numpy_helper.to_array(i) for i in graph.initializer}
    capture = np.load(frozen("/capture_final.npz"), allow_pickle=False)
    works = []
    all_tx = bytearray()
    all_rx = bytearray()
    for key, name in (("out", "/out/MatMul_quant"),
                      ("ffn", "/feed_forward3/out_proj/MatMul_quant")):
        w8 = inits[by_name[name].input[1]].astype(np.int64)
        a = capture[key + "_a"].reshape(-1, w8.shape[0])
        za = int(capture[key + "_za"])
        # Same defined FP64 column quantization as the frozen T0a reference.
        peaks = np.max(np.abs(w8), axis=0)
        normalized = w8 / np.where(peaks == 0, 1.0, peaks / 7.0)
        b = (np.sign(normalized) * np.floor(np.abs(normalized) + 0.5)).clip(-7, 7).astype(np.int8)
        reference = np.load(frozen("/" + key + "-w4-golden.npy"), allow_pickle=False)
        k, cols = b.shape
        for m0 in range(0, a.shape[0], M):
            for n0 in range(0, cols, N):
                tx = compact(a[m0:m0 + M], b[:, n0:n0 + N], za)
                result = integer_result(tx, k)
                assert np.array_equal(result, reference[m0:m0 + M, n0:n0 + N]), (key, m0, n0)
                rx = result.astype("<i4").tobytes()
                works.append({"projection":key,"m0":m0,"n0":n0,"k":k,"za":za,
                              "tx_offset":len(all_tx),"tx_bytes":len(tx),
                              "rx_offset":len(all_rx),"rx_bytes":len(rx)})
                all_tx.extend(tx)
                all_rx.extend(rx)
    assert (len(works), len(all_tx), len(all_rx)) == (24, 1179840, 49152)
    for name, data in (("input.bin", all_tx), ("golden.bin", all_rx)):
        (args.out / name).write_bytes(data)
    data = {"work_count":len(works),"tx_bytes":len(all_tx),"rx_bytes":len(all_rx),
            "input_sha256":sha(all_tx),"golden_sha256":sha(all_rx),
            "fixtures":negative_fixtures(),"works":works}
    (args.out / "ledger.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k:v for k,v in data.items() if k != "works"}))


if __name__ == "__main__":
    main()
