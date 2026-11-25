"""Validate a P1-006 immutable offline reference bundle."""
import hashlib
import json
from pathlib import Path
from compile_work_schedule import PROFILE, ROOT, compile_schedule, load_profile
from fixed_projection_config import load_projection_config


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_path(identity):
    path = Path(identity["path"])
    return path if path.is_absolute() else ROOT / path


def constants_text(profile):
    tile, axis = profile["tile"], profile["transport"]["axis_bytes"]
    m, n, k = tile["rows"], tile["cols"], tile["k"]
    header = (
        f"#pragma once\n#define P1006_TILE_M {m}\n#define P1006_TILE_N {n}\n"
        f"#define P1006_TILE_K {k}\n#define P1006_AXIS_BYTES {axis}\n#define P1006_DEPLOYABLE 0\n"
    )
    sv = (
        f"package p1006_reference_constants;\n  localparam int TILE_M={m}, TILE_N={n}, "
        f"TILE_K={k}, AXIS_BYTES={axis};\n  localparam bit DEPLOYABLE=0;\nendpackage\n"
    )
    return header, sv


def validate_bundle(root):
    root = Path(root)
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    if (
        manifest.get("schema_version") != 1
        or manifest.get("scope") != "offline_reference"
        or manifest.get("hardware_validation") != "NOT_RUN"
        or manifest.get("state") != "REFERENCE_READY"
        or manifest.get("deployable") is not False
    ):
        raise ValueError("invalid bundle state")
    blocks = manifest["blocks"]
    if [x["name"] for x in blocks] != ["out", "ffn3"]:
        raise ValueError("bundle blocks mismatch")
    identities = (
        [
            manifest[key]
            for key in (
                "profile",
                "source_lock",
                "model",
                "capture",
                "reference_config",
            )
        ]
        + manifest["generators"]
        + [block["contract"] for block in blocks]
    )
    for item in identities:
        source = source_path(item)
        if not source.is_file() or digest(source) != item["sha256"]:
            raise ValueError("source identity mismatch: " + str(source))
    if source_path(manifest["profile"]).resolve() != PROFILE.resolve():
        raise ValueError("unexpected profile source")
    fixed_sources = {
        "source_lock": ROOT / "configs/model_preparation/fixed_source.json",
        "reference_config": ROOT
        / "configs/model_preparation/fixed_projection_reference.json",
    }
    for key, path in fixed_sources.items():
        if source_path(manifest[key]).resolve() != path.resolve():
            raise ValueError("unexpected fixed source: " + key)
    expected_generators = {
        ROOT / "scripts/model_preparation" / name
        for name in (
            "compile_work_schedule.py",
            "reference_pack.py",
            "validate_bundle.py",
            "publish_bundle.py",
        )
    }
    if {
        source_path(x).resolve() for x in manifest["generators"]
    } != expected_generators:
        raise ValueError("generator inventory mismatch")
    profile = load_profile()
    lock = json.loads(
        source_path(manifest["source_lock"]).read_text(encoding="utf-8-sig")
    )
    model_hash = next(
        x["sha256"] for x in lock["expected_files"] if x["path"] == "model.int8.onnx"
    )
    if (
        profile["profile_id"] != manifest["profile_id"]
        or manifest["model"]["sha256"] != model_hash
    ):
        raise ValueError("source lock or profile mismatch")
    required = {"reference_constants.h", "reference_constants.sv"} | {
        f"{block}/{name}"
        for block in ("out", "ffn3")
        for name in ("schedule.json", "input_packets.bin", "output_packets.bin")
    }
    if set(manifest["files"]) != required:
        raise ValueError("bundle inventory mismatch")
    for name, meta in manifest["files"].items():
        path = root / name
        if (
            not path.is_file()
            or path.stat().st_size != meta["bytes"]
            or digest(path) != meta["sha256"]
        ):
            raise ValueError("bundle file identity mismatch: " + name)
    header, sv = constants_text(profile)
    if (root / "reference_constants.h").read_text(encoding="ascii") != header or (
        root / "reference_constants.sv"
    ).read_text(encoding="ascii") != sv:
        raise ValueError("generated constants mismatch")
    config = load_projection_config()
    for block, fixed in zip(blocks, config["blocks"]):
        name = block["name"]
        if block["node"] != fixed["node"]:
            raise ValueError("unexpected fixed projection")
        contract = json.loads(
            source_path(block["contract"]).read_text(encoding="utf-8-sig")
        )
        if (
            source_path(manifest["model"]).resolve()
            != (ROOT / contract["source_model"]["path"]).resolve()
            or contract["boundary"]["node"] != fixed["node"]
            or contract["source_model"]["sha256"] != model_hash
            or contract["source_lock"]["sha256"] != manifest["source_lock"]["sha256"]
            or contract["reference_config"]["sha256"]
            != manifest["reference_config"]["sha256"]
        ):
            raise ValueError("contract identity mismatch")
        schedule = json.loads(
            (root / name / "schedule.json").read_text(encoding="utf-8")
        )
        dims = schedule["gemm"]
        expected_dims = {
            "m": fixed["a_shape"][0] * fixed["a_shape"][1],
            "k": fixed["b_shape"][0],
            "n": fixed["b_shape"][1],
        }
        if dims != expected_dims or schedule != compile_schedule(
            dims["m"], dims["k"], dims["n"], profile=profile
        ):
            raise ValueError("schedule is not canonical")
        if (
            block["input_packet_bytes"] != schedule["works"][0]["input_bytes"]
            or any(
                work["input_bytes"] != block["input_packet_bytes"]
                for work in schedule["works"]
            )
            or block["work_count"] != len(schedule["works"])
            or block["staging"] != schedule["staging"]
        ):
            raise ValueError("block summary mismatch")
        data = (root / name / "input_packets.bin").read_bytes()
        if len(data) != schedule["staging"]["tx_bytes"]:
            raise ValueError("input stream size mismatch")
        for work in schedule["works"]:
            start = work["tx_slot_offset"]
            param = work["segments"][0]
            field = param["fields"][0]
            if (
                data[start + field["byte_offset"]] != block["za"]
                or any(
                    data[
                        start + param["payload_bytes"] : start + param["storage_bytes"]
                    ]
                )
                or any(
                    data[start + work["input_bytes"] : start + work["tx_slot_bytes"]]
                )
            ):
                raise ValueError("packet parameter or slot padding mismatch")
        if (root / name / "output_packets.bin").stat().st_size != sum(
            w["output_bytes"] for w in schedule["works"]
        ):
            raise ValueError("output stream size mismatch")
    return manifest


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("bundle", type=Path)
    print("REFERENCE_READY", validate_bundle(parser.parse_args().bundle)["profile_id"])
