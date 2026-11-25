"""Build and atomically publish the fixed dual-projection offline reference."""
import argparse
import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path
import numpy as np
import onnx
from onnx import numpy_helper
from fixed_projection_config import ROOT, load_projection_config
from compile_projection_work import compile_block
from compile_work_schedule import compile_schedule, load_profile, PROFILE
from reference_pack import pack
from validate_bundle import validate_bundle

LOCK = ROOT / "configs/model_preparation/fixed_source.json"


def ident(path):
    resolved = path.resolve()
    name = (
        resolved.relative_to(ROOT).as_posix()
        if resolved.is_relative_to(ROOT)
        else str(resolved)
    )
    return {"path": name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def write_json(path, obj):
    path.write_text(
        json.dumps(obj, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--contract", action="append", required=True, type=Path)
    p.add_argument("--capture", required=True, type=Path)
    p.add_argument("--output-dir", required=True, type=Path)
    args = p.parse_args()
    output = args.output_dir.resolve()
    if output.exists():
        raise FileExistsError(output)
    config = load_projection_config()
    profile = load_profile()
    lock = json.loads(LOCK.read_text(encoding="utf-8-sig"))
    model_hash = next(
        e["sha256"] for e in lock["expected_files"] if e["path"] == "model.int8.onnx"
    )
    contracts = {}
    for path in args.contract:
        contract = json.loads(path.read_text(encoding="utf-8-sig"))
        node = contract["boundary"]["node"]
        if node in contracts:
            raise ValueError("duplicate contract")
        contracts[node] = (path, contract)
    if set(contracts) != {x["node"] for x in config["blocks"]}:
        raise ValueError("both fixed contracts required")
    model_path = (
        ROOT / contracts[config["blocks"][0]["node"]][1]["source_model"]["path"]
    )
    if ident(model_path)["sha256"] != model_hash:
        raise ValueError("model lock mismatch")
    model = onnx.load(model_path, load_external_data=False)
    nodes = {n.name: n for n in model.graph.node}
    weights = {t.name: t for t in model.graph.initializer}
    capture = np.load(args.capture, allow_pickle=False)
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix=".p1006-", dir=output.parent))
    try:
        blocks = []
        for name, prefix, block in zip(
            ("out", "ffn3"), ("out", "ffn"), config["blocks"]
        ):
            path, contract = contracts[block["node"]]
            if (
                contract["source_lock"]["sha256"] != ident(LOCK)["sha256"]
                or contract["reference_config"]["sha256"]
                != ident(
                    ROOT / "configs/model_preparation/fixed_projection_reference.json"
                )["sha256"]
            ):
                raise ValueError("contract input identity mismatch")
            compile_block(
                path,
                block,
                {
                    "max_total_k": profile["tile"]["max_total_k"],
                    "acc_width": profile["tile"]["acc_bits"],
                    "rows": profile["tile"]["rows"],
                    "cols": profile["tile"]["cols"],
                    "max_slice_k": profile["tile"]["k"],
                },
                model_hash,
            )
            core = nodes[block["node"]]
            b = numpy_helper.to_array(weights[core.input[1]])
            if (
                core.op_type != "MatMulInteger"
                or core.input[1] != contract["boundary"]["inputs"][1]["name"]
                or b.dtype != np.int8
                or list(b.shape) != block["b_shape"]
            ):
                raise ValueError("model weight mismatch")
            a = capture[prefix + "_a"]
            z = capture[prefix + "_za"]
            y = capture[prefix + "_y"]
            if (
                a.dtype != np.uint8
                or list(a.shape) != block["a_shape"]
                or z.dtype != np.uint8
                or z.shape != ()
                or y.dtype != np.int32
                or list(y.shape) != block["y_shape"]
            ):
                raise ValueError("captured tensor mismatch")
            a = a.reshape(-1, b.shape[0])
            y = y.reshape(-1, b.shape[1])
            za = int(z)
            oracle = (a.astype(np.int64) - za) @ b.astype(np.int64)
            if (
                np.any(oracle < -(2**31))
                or np.any(oracle > 2**31 - 1)
                or not np.array_equal(oracle, y)
            ):
                raise ValueError("captured output differs from int64 oracle")
            m, k = a.shape
            n = b.shape[1]
            schedule = compile_schedule(m, k, n, profile=profile)
            directory = temp / name
            directory.mkdir()
            tx = bytearray(schedule["staging"]["tx_bytes"])
            rx = bytearray()
            for w in schedule["works"]:
                packet = pack(w, a, b, za)
                off = w["tx_slot_offset"]
                tx[off : off + len(packet)] = packet
                tile = y[
                    w["m0"] : w["m0"] + w["m_valid"], w["n0"] : w["n0"] + w["n_valid"]
                ]
                rx.extend(tile.astype("<i4").tobytes())
            write_json(directory / "schedule.json", schedule)
            (directory / "input_packets.bin").write_bytes(tx)
            (directory / "output_packets.bin").write_bytes(rx)
            blocks.append(
                {
                    "name": name,
                    "node": block["node"],
                    "contract": ident(path),
                    "weight_name": core.input[1],
                    "weight_sha256": hashlib.sha256(b.tobytes()).hexdigest(),
                    "za": za,
                    "captured_y_matches_int64": True,
                    "work_count": len(schedule["works"]),
                    "input_packet_bytes": schedule["works"][0]["input_bytes"],
                    "staging": schedule["staging"],
                }
            )
        # Constants are generated from the same validated profile as the schedule.
        from validate_bundle import constants_text

        header, sv = constants_text(profile)
        (temp / "reference_constants.h").write_text(
            header, encoding="ascii", newline="\n"
        )
        (temp / "reference_constants.sv").write_text(sv, encoding="ascii", newline="\n")
        files = {
            x.relative_to(temp).as_posix(): {
                "bytes": x.stat().st_size,
                "sha256": hashlib.sha256(x.read_bytes()).hexdigest(),
            }
            for x in sorted(temp.rglob("*"))
            if x.is_file()
        }
        manifest = {
            "schema_version": 1,
            "state": "REFERENCE_READY",
            "scope": "offline_reference",
            "deployable": False,
            "profile_id": profile["profile_id"],
            "profile": ident(PROFILE),
            "source_lock": ident(LOCK),
            "model": ident(model_path),
            "capture": ident(args.capture),
            "reference_config": ident(
                ROOT / "configs/model_preparation/fixed_projection_reference.json"
            ),
            "generators": [
                ident(ROOT / "scripts/model_preparation" / name)
                for name in (
                    "compile_work_schedule.py",
                    "reference_pack.py",
                    "validate_bundle.py",
                    "publish_bundle.py",
                )
            ],
            "blocks": blocks,
            "files": files,
            "hardware_validation": "NOT_RUN",
            "staging_scope": "one job; metadata excluded",
        }
        write_json(temp / "manifest.json", manifest)
        validate_bundle(temp)
        os.rename(temp, output)
        print(output)
    except BaseException:
        shutil.rmtree(temp, ignore_errors=True)
        raise


if __name__ == "__main__":
    main()
