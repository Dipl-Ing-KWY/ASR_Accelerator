"""Compile the P1-005 projection work table for direct M8 simulation."""

import argparse
import json
import math
from pathlib import Path

from derive_numeric_contract import PROJECTION_CONFIG, ROOT, SOURCE_LOCK, identify

SIMULATION_PROFILE = ROOT / "configs/verification/m8_systolic_synthetic.json"


def compile_block(path, block, profile, model_hash):
    contract = json.loads(path.read_text(encoding="utf-8"))
    boundary = contract["boundary"]
    a, b, za, zb = boundary["inputs"]
    y, = boundary["outputs"]
    if (
        contract["schema_version"] != 1
        or contract["scope"] != "host_cpu_reference_only"
        or contract["deployable"] is not False
        or contract["source_model"]["sha256"] != model_hash
        or boundary["node"] != block["node"]
        or boundary["source_op"] != "ai.onnx::MatMulInteger"
        or [entry["dtype"] for entry in (a, b, za, zb, y)] != ["uint8", "int8", "uint8", "int8", "int32"]
        or [a["shape"], b["shape"], y["shape"]] != [block["a_shape"], block["b_shape"], block["y_shape"]]
        or za["shape"] != [] or za["source"] != "runtime"
        or zb["shape"] != [] or zb["source"] != "initializer" or zb["value"] != 0
    ):
        raise ValueError(f"contract does not match the fixed projection: {path}")
    k, n = b["shape"]
    m = math.prod(a["shape"][:-1])
    acc_bits = (k * 255 * 128).bit_length() + 1
    if k > profile["max_total_k"] or acc_bits > profile["acc_width"]:
        raise ValueError(f"projection is outside the simulation limits: {boundary['node']}")

    rows, cols, max_slice = profile["rows"], profile["cols"], profile["max_slice_k"]
    slices = [
        {"slice_id": index, "k0": k0, "k_valid": min(max_slice, k - k0),
         "first_k": k0 == 0, "last_k": k0 + max_slice >= k}
        for index, k0 in enumerate(range(0, k, max_slice))
    ]
    works = []
    for m0 in range(0, m, rows):
        for n0 in range(0, n, cols):
            works.append({
                "work_id": len(works), "m0": m0, "n0": n0,
                "m_valid": min(rows, m - m0), "n_valid": min(cols, n - n0),
            })
    return {
        **block, "contract": identify(path),
        "gemm": {"m": m, "k": k, "n": n},
        "a_signed": False, "b_signed": True, "weights_zero_point": 0,
        "slices": slices, "works": works,
    }


def compile_table(paths):
    source = json.loads(SOURCE_LOCK.read_text(encoding="utf-8"))
    model_hash = next(entry["sha256"] for entry in source["expected_files"] if entry["path"] == "model.int8.onnx")
    sim = json.loads(SIMULATION_PROFILE.read_text(encoding="utf-8"))
    if sim["deployable"] is not False or sim["arith_cfg"] != 0:
        raise ValueError("M8 profile is outside the supported simulation scope")
    profile = {
        "rows": sim["synthesis"]["rows"], "cols": sim["synthesis"]["cols"],
        **{key: sim[key] for key in ("max_slice_k", "max_total_k", "acc_width", "arith_cfg")},
    }
    if not (0 < profile["rows"] < 65536 and 0 < profile["cols"] < 65536
            and 0 < profile["max_slice_k"] <= profile["max_total_k"] < 65536):
        raise ValueError("invalid M8 simulation dimensions")
    projection_config = json.loads(PROJECTION_CONFIG.read_text(encoding="utf-8"))
    if projection_config["schema_version"] != 1:
        raise ValueError("unsupported projection reference config")
    by_node = {}
    for path in paths:
        contract = json.loads(path.read_text(encoding="utf-8"))
        node = contract["boundary"]["node"]
        if node in by_node:
            raise ValueError(f"duplicate contract for {node}")
        by_node[node] = path
    blocks = projection_config["blocks"]
    if set(by_node) != {block["node"] for block in blocks}:
        raise ValueError("supply a contract for each fixed projection")
    return {
        "schema_version": 1, "scope": "m8_logical_simulation", "deployable": False,
        "source_model_sha256": model_hash, "generator": identify(Path(__file__)),
        "reference_config": identify(PROJECTION_CONFIG), "simulation_profile": identify(SIMULATION_PROFILE),
        "profile": profile,
        "blocks": [compile_block(by_node[block["node"]], block, profile, model_hash) for block in blocks],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", action="append", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    table = compile_table(args.contract)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(table, stream, indent=2)
        stream.write("\n")
    print(args.output)


if __name__ == "__main__":
    main()
