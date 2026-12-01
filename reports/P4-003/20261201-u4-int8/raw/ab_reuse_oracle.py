"""Independently verify and account for an A-once, B-once N→M→K schedule."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from onnx import load, numpy_helper


def sha(data):
    return hashlib.sha256(data).hexdigest()


def evaluate(spec, capture, weights, legacy_golden):
    name = spec["name"]
    k = spec["k"]
    a = capture[f"{name}_a"].reshape(32, k)
    za = int(capture[f"{name}_za"])
    b = weights[spec["weight_name"]]
    embedded_golden = capture[f"{name}_y"].reshape(32, 192)
    full_reference = (a.astype(np.int64) - za) @ b.astype(np.int64)
    np.testing.assert_array_equal(full_reference, embedded_golden)
    a_panels = tuple(a[m:m + 16].copy(order="C") for m in (0, 16))
    b_panels = [b[:, n:n + 16].copy(order="C") for n in range(0, 192, 16)]
    tx = bytearray().join(panel.tobytes() for panel in a_panels)
    out = bytearray()
    row_major = np.empty((32, 192), dtype="<i4")
    order = []
    for ni, b_panel in enumerate(b_panels):
        tx.extend(b_panel.tobytes())
        for mi, a_panel in enumerate(a_panels):
            n, m = ni * 16, mi * 16
            tile = (a_panel.astype(np.int64) - za) @ b_panel.astype(np.int64)
            assert -(1 << 31) <= tile.min() <= tile.max() < (1 << 31)
            row_major[m:m + 16, n:n + 16] = tile
            tile_bytes = tile.astype("<i4").tobytes()
            src = (mi*12 + ni)*1024
            assert tile_bytes == legacy_golden[src:src + 1024]
            out.extend(tile_bytes)
            order.append({"m0": m, "n0": n, "k": k})
    np.testing.assert_array_equal(row_major, full_reference)
    return {
        "node": spec["node"], "za": za, "order": order,
        "a_loads": 2, "b_loads": 12,
        "a_bytes": 32*k, "b_bytes": 192*k, "tx_raw_bytes": len(tx), "rx_bytes": len(out),
        "working_set_single_b_bytes": 48*k, "working_set_double_b_bytes": 64*k,
        "payload_without_headers_sha256": sha(tx),
        "rx_n_major_sha256": sha(out), "rx_row_major_sha256": sha(row_major.tobytes()),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("oracle", type=Path)
    args = parser.parse_args()
    manifest = json.loads((args.bundle / "manifest.json").read_bytes())
    legacy_golden = (args.oracle / "golden.bin").read_bytes()
    ledger = json.loads((args.oracle / "ledger.json").read_bytes())
    assert sha(legacy_golden) == ledger["golden_sha256"]
    assert sha(args.model.read_bytes()) == manifest["source_model"]["sha256"]
    weights = {w.name: numpy_helper.to_array(w) for w in load(args.model).graph.initializer
               if w.name in {p["weight_name"] for p in manifest["blocks"]}}
    with np.load(args.bundle / "capture.npz", allow_pickle=False) as capture:
        results = [evaluate(spec, capture, weights, legacy_golden[i*24576:(i+1)*24576])
                   for i, spec in enumerate(manifest["blocks"])]
    byte_count = sum(r["tx_raw_bytes"] for r in results)
    assert byte_count == 688128
    print(json.dumps({"deployable": False, "tx_raw_bytes": byte_count,
                      "tx_with_old_param_bytes": byte_count + 48*8,
                      "rx_bytes": sum(r["rx_bytes"] for r in results),
                      "projections": results}, indent=2))


if __name__ == "__main__":
    main()
