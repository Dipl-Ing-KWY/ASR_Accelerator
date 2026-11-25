"""Independent host-side checks for the pinned M3 streaming model.

This module deliberately does not import scripts/model_preparation. It inspects
the pinned source artifacts directly, then uses ONNX Runtime and sherpa-onnx as
separate execution paths.
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import os
import platform
import re
import subprocess
import sys
import tempfile
import tarfile
import time
import wave
from collections import Counter
from pathlib import Path, PurePosixPath
from typing import Any


MODEL_ID = "sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01"
ARCHIVE_BYTES = 21_264_113
ARCHIVE_SHA256 = "b3b309f7ce4a737195fcc6963ea19b0653a7d3401580af5ae0d3e284cbb71f0b"
MODEL_FILENAME = "model.int8.onnx"
MODEL_BYTES = 26_342_340
MODEL_SHA256 = "68c9c943840f7d9cf3e8a4970ba50f404feb5277f611fa82b7e72267786fa84a"
OFFICIAL_GITHUB_ASSET_ID = "242594222"
OFFICIAL_REPOSITORY = "k2-fsa/sherpa-onnx"
OFFICIAL_HF_MODEL = f"csukuangfj/{MODEL_ID}"
REPO_ROOT = Path(__file__).resolve().parents[3]


class VerificationError(AssertionError):
    """An independent M3 acceptance check failed."""


def verify_freeze_sources_negative_cases(model_dir: Path) -> dict[str, Any]:
    """Exercise the source-freezer's path/hash guards using isolated bad inputs."""
    source_script = REPO_ROOT / "scripts" / "model_preparation" / "freeze_sources.py"
    source_lock = REPO_ROOT / "configs" / "model_preparation" / "fixed_source.json"
    target_dir = REPO_ROOT / "model" / "original" / MODEL_ID
    scratch_parent = REPO_ROOT / "build" / "tests"
    scratch_parent.mkdir(parents=True, exist_ok=True)
    results: dict[str, Any] = {}

    def invoke(label: str, extra_args: list[str], temporary: Path) -> dict[str, Any]:
        manifest_out = temporary / f"{label}.json"
        command = [
            sys.executable,
            str(source_script),
            "--output-dir",
            str(target_dir),
            "--manifest-out",
            str(manifest_out),
            *extra_args,
        ]
        result = subprocess.run(
            command,
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        return {
            "exit_code": result.returncode,
            "stdout": result.stdout.strip(),
            "stderr": result.stderr.strip(),
            "command": command,
        }

    with tempfile.TemporaryDirectory(prefix="m3-freeze-negative-", dir=scratch_parent) as temp_name:
        temp = Path(temp_name)
        original_lock = json.loads(source_lock.read_text(encoding="utf-8"))

        traversal_lock = json.loads(json.dumps(original_lock))
        traversal_lock["expected_files"][0]["path"] = "../outside.bin"
        traversal_lock_path = temp / "path_traversal_lock.json"
        traversal_lock_path.write_text(json.dumps(traversal_lock), encoding="utf-8")
        result = invoke(
            "path_traversal_lock",
            ["--source-lock", str(traversal_lock_path), "--source-dir", str(model_dir.resolve())],
            temp,
        )
        if result["exit_code"] != 2 or "unsafe relative path" not in result["stderr"]:
            raise VerificationError(f"freeze_sources accepted a path-traversal source lock: {result}")
        results["path_traversal_source_lock"] = {"status": "REJECTED_AS_EXPECTED", **result}

        corrupt_lock = json.loads(json.dumps(original_lock))
        corrupt_lock["expected_files"][0]["sha256"] = "0" * 64
        corrupt_lock_path = temp / "corrupt_hash_lock.json"
        corrupt_lock_path.write_text(json.dumps(corrupt_lock), encoding="utf-8")
        result = invoke(
            "corrupt_source_hash",
            ["--source-lock", str(corrupt_lock_path), "--source-dir", str(model_dir.resolve())],
            temp,
        )
        if result["exit_code"] != 2 or "mismatch" not in result["stderr"]:
            raise VerificationError(f"freeze_sources accepted a wrong source hash: {result}")
        results["corrupt_source_hash"] = {"status": "REJECTED_AS_EXPECTED", **result}

        malicious_archive = temp / "malicious.tar.bz2"
        with tarfile.open(malicious_archive, mode="w:bz2") as archive:
            payload = b"outside"
            member = tarfile.TarInfo(f"{original_lock['official_release']['archive_root']}/../outside.txt")
            member.size = len(payload)
            archive.addfile(member, io.BytesIO(payload))
        archive_lock = json.loads(json.dumps(original_lock))
        archive_lock["official_release"]["archive_bytes"] = malicious_archive.stat().st_size
        archive_lock["official_release"]["archive_sha256"] = sha256_file(malicious_archive)
        archive_lock_path = temp / "malicious_archive_lock.json"
        archive_lock_path.write_text(json.dumps(archive_lock), encoding="utf-8")
        result = invoke(
            "archive_path_traversal",
            ["--source-lock", str(archive_lock_path), "--archive", str(malicious_archive)],
            temp,
        )
        if result["exit_code"] != 2 or "unsafe relative path" not in result["stderr"]:
            raise VerificationError(f"freeze_sources accepted a traversal archive member: {result}")
        results["archive_path_traversal"] = {"status": "REJECTED_AS_EXPECTED", **result}

        symlink_root = temp / "symlink_source"
        symlink_root.mkdir()
        symlink_target = model_dir.resolve() / MODEL_FILENAME
        try:
            (symlink_root / MODEL_FILENAME).symlink_to(symlink_target)
        except (OSError, NotImplementedError) as exc:
            results["source_symlink"] = {
                "status": "NOT_RUN",
                "reason": f"host did not allow symlink creation: {type(exc).__name__}: {exc}",
            }
        else:
            result = invoke(
                "source_symlink",
                ["--source-lock", str(source_lock), "--source-dir", str(symlink_root)],
                temp,
            )
            if result["exit_code"] != 2 or "symlink" not in result["stderr"].casefold() and "non-regular" not in result["stderr"].casefold():
                raise VerificationError(f"freeze_sources accepted a symlink source file: {result}")
            results["source_symlink"] = {"status": "REJECTED_AS_EXPECTED", **result}

    return {"status": "PASS", "source_tool": str(source_script), "cases": results}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def file_record(path: Path, root: Path | None = None) -> dict[str, Any]:
    resolved = path.resolve(strict=True)
    record: dict[str, Any] = {
        "path": str(path if root is None else path.relative_to(root)),
        "bytes": resolved.stat().st_size,
        "sha256": sha256_file(resolved),
    }
    return record


def _walk_dicts(value: Any):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk_dicts(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_dicts(child)


def _first_value(records: list[dict[str, Any]], names: set[str]) -> Any:
    for record in records:
        for key, value in record.items():
            if key.casefold() in names and value not in (None, ""):
                return value
    return None


def _safe_manifest_path(root: Path, relative_path: str) -> Path:
    normalized = relative_path.replace("\\", "/")
    pure = PurePosixPath(normalized)
    raw_parts = normalized.split("/")
    if pure.is_absolute() or not pure.parts or any(part in ("", ".", "..") for part in raw_parts):
        raise VerificationError(f"unsafe manifest path: {relative_path!r}")
    # Windows drive and UNC paths are not absolute under PurePosixPath.
    if re.match(r"^[A-Za-z]:", normalized) or normalized.startswith("//"):
        raise VerificationError(f"unsafe manifest path: {relative_path!r}")
    candidate = root.joinpath(*pure.parts)
    resolved = candidate.resolve(strict=True)
    root_resolved = root.resolve(strict=True)
    if not resolved.is_relative_to(root_resolved):
        raise VerificationError(f"manifest path escapes source root: {relative_path!r}")
    if not resolved.is_file():
        raise VerificationError(f"manifest path is not a regular file: {relative_path!r}")
    return resolved


def _safe_manifest_dir(root: Path, relative_path: str) -> Path:
    normalized = relative_path.replace("\\", "/")
    pure = PurePosixPath(normalized)
    raw_parts = normalized.split("/")
    if pure.is_absolute() or not pure.parts or any(part in ("", ".", "..") for part in raw_parts):
        raise VerificationError(f"unsafe manifest directory: {relative_path!r}")
    if re.match(r"^[A-Za-z]:", normalized) or normalized.startswith("//"):
        raise VerificationError(f"unsafe manifest directory: {relative_path!r}")
    candidate = root.joinpath(*pure.parts)
    resolved = candidate.resolve(strict=True)
    root_resolved = root.resolve(strict=True)
    if not resolved.is_relative_to(root_resolved):
        raise VerificationError(f"manifest directory escapes repository root: {relative_path!r}")
    if not resolved.is_dir():
        raise VerificationError(f"manifest directory is not a directory: {relative_path!r}")
    return resolved


def verify_source_manifest(manifest_path: Path, model_dir: Path, archive_path: Path) -> dict[str, Any]:
    if not manifest_path.is_file():
        raise VerificationError(f"source manifest not found: {manifest_path}")
    repo_root = REPO_ROOT.resolve(strict=True)
    root = model_dir.resolve(strict=True)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise VerificationError("source manifest root must be a JSON object")
    if manifest.get("schema_version") != 1 or manifest.get("verification_status") != "SOURCE_FILES_VERIFIED":
        raise VerificationError("source manifest schema/status does not identify a verified v1 source freeze")
    if manifest.get("deployable") is not False:
        raise VerificationError("source-only model manifest must remain deployable=false")
    model_record = manifest.get("model", {})
    if model_record.get("model_id") != MODEL_ID:
        raise VerificationError("source manifest model_id does not match the pinned target")
    original_dir = model_record.get("original_dir")
    if not isinstance(original_dir, str):
        raise VerificationError("source manifest lacks model.original_dir")
    declared_root = _safe_manifest_dir(repo_root, original_dir)
    if declared_root != root:
        raise VerificationError("manifest model.original_dir does not resolve to the explicit model directory")

    lock_record = manifest.get("source_lock", {})
    lock_path_value = lock_record.get("path")
    if not isinstance(lock_path_value, str):
        raise VerificationError("source manifest lacks source_lock.path")
    lock_path = _safe_manifest_path(repo_root, lock_path_value)
    if sha256_file(lock_path) != lock_record.get("sha256"):
        raise VerificationError("source manifest source_lock hash mismatch")
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    if lock.get("model_id") != MODEL_ID:
        raise VerificationError("locked source model_id mismatch")

    acquisition = manifest.get("acquisition", {})
    release = acquisition.get("official_release", {})
    archive_validation = acquisition.get("archive_validation", {})
    expected_release = lock.get("official_release", {})
    if release.get("repository") != OFFICIAL_REPOSITORY or str(release.get("asset_id")) != OFFICIAL_GITHUB_ASSET_ID:
        raise VerificationError("source manifest does not identify the pinned official GitHub release asset")
    if release.get("expected_sha256") != ARCHIVE_SHA256 or release.get("expected_bytes") != ARCHIVE_BYTES:
        raise VerificationError("source manifest official release hash/size differs from the independent pin")
    if expected_release.get("archive_sha256") != ARCHIVE_SHA256 or expected_release.get("archive_bytes") != ARCHIVE_BYTES:
        raise VerificationError("hashed source lock does not contain the independently pinned release asset")
    actual_archive = archive_path.resolve(strict=True)
    archive_size = actual_archive.stat().st_size
    archive_hash = sha256_file(actual_archive)
    if archive_validation.get("status") != "VERIFIED":
        raise VerificationError("source manifest does not record a verified archive input")
    if archive_validation.get("actual_bytes") != archive_size or archive_validation.get("actual_sha256") != archive_hash:
        raise VerificationError("source manifest archive validation does not match the supplied archive")
    if archive_hash != ARCHIVE_SHA256 or archive_size != ARCHIVE_BYTES:
        raise VerificationError("source manifest archive is not the independently pinned release asset")

    hf = manifest.get("model", {}).get("huggingface_catalog", {})
    hf_acquisition = acquisition.get("hf_identity", {})
    lock_hf = lock.get("huggingface_catalog", {})
    if hf.get("repository") != OFFICIAL_HF_MODEL or hf_acquisition.get("repository") != OFFICIAL_HF_MODEL:
        raise VerificationError("source manifest does not identify the official Hugging Face model repository")
    revision = hf.get("revision")
    if not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise VerificationError("source manifest Hugging Face revision is not a resolved 40-character commit")
    if revision != lock_hf.get("revision"):
        raise VerificationError("source manifest Hugging Face revision differs from the hashed source lock")
    if hf_acquisition.get("revision") != revision or hf.get("revision_status") != "PINNED" or hf_acquisition.get("revision_status") != "PINNED":
        raise VerificationError("source manifest does not bind one pinned Hugging Face revision")
    if hf.get("identity_status") != "VERIFIED_FILE_HASHES_ONLY" or hf_acquisition.get("identity_status") != "VERIFIED_FILE_HASHES_ONLY":
        raise VerificationError("source manifest does not distinguish per-file HF identity from archive container identity")
    if hf.get("verified_file_count") != len(lock.get("expected_files", [])) or hf_acquisition.get("verified_file_count") != len(lock.get("expected_files", [])):
        raise VerificationError("source manifest HF identity does not cover the complete locked file set")
    if hf.get("license_declaration") != "Apache-2.0" or not hf.get("license_evidence_url"):
        raise VerificationError("source manifest does not record the model-card Apache-2.0 license provenance")
    license_notes = model_record.get("license_notes", {})
    wav_license_note = str(license_notes.get("test_wavs", "")).casefold()
    if "not" not in wav_license_note and "unknown" not in wav_license_note and "unverified" not in wav_license_note:
        raise VerificationError("source manifest does not preserve the unresolved test_wavs license/consent status")

    manifest_files = manifest.get("files")
    if not isinstance(manifest_files, list) or not manifest_files:
        raise VerificationError("source manifest has no files array")
    expected_lock_files = {entry["path"]: entry for entry in lock.get("expected_files", [])}
    validated: dict[str, dict[str, Any]] = {}
    seen_relative: set[str] = set()
    for record in manifest_files:
        if not isinstance(record, dict):
            raise VerificationError("source manifest contains a non-object file record")
        relative = record.get("path")
        if not isinstance(relative, str):
            raise VerificationError("source manifest file record lacks a string path")
        actual_path = _safe_manifest_path(repo_root, relative)
        if not actual_path.is_relative_to(root):
            raise VerificationError(f"manifest file escapes declared model.original_dir: {relative}")
        actual_hash = sha256_file(actual_path)
        actual_bytes = actual_path.stat().st_size
        locked = expected_lock_files.get(actual_path.relative_to(root).as_posix())
        if locked is None:
            raise VerificationError(f"source manifest contains a file absent from the source lock: {relative}")
        if record.get("verification_status") != "VERIFIED":
            raise VerificationError(f"source manifest file is not verified: {relative}")
        for size_key in ("source_bytes", "installed_bytes", "expected_bytes"):
            if record.get(size_key) != actual_bytes or record.get(size_key) != locked["bytes"]:
                raise VerificationError(f"source manifest {size_key} mismatch: {relative}")
        for hash_key in ("source_sha256", "installed_sha256", "expected_sha256"):
            if record.get(hash_key) != actual_hash or record.get(hash_key) != locked["sha256"]:
                raise VerificationError(f"source manifest {hash_key} mismatch: {relative}")
        if record.get("hf_sha256") != actual_hash:
            raise VerificationError(f"source manifest HF file hash mismatch: {relative}")
        normalized = relative.replace("\\", "/")
        if normalized in validated:
            raise VerificationError(f"duplicate source manifest file record: {relative}")
        validated[normalized] = {"bytes": actual_bytes, "sha256": actual_hash}
        seen_relative.add(actual_path.relative_to(root).as_posix())
    if set(expected_lock_files) != seen_relative:
        raise VerificationError(
            f"manifest/source-lock file set mismatch; missing={sorted(set(expected_lock_files) - seen_relative)}, "
            f"extra={sorted(seen_relative - set(expected_lock_files))}"
        )

    # Every file installed under the immutable source root must be in the manifest.
    tree_files = []
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise VerificationError(f"source tree contains a symlink: {path}")
        if path.is_file():
            tree_files.append(path.relative_to(root).as_posix())
    if set(tree_files) != set(expected_lock_files):
        raise VerificationError(
            f"installed source tree differs from source lock; missing={sorted(set(expected_lock_files) - set(tree_files))}, "
            f"extra={sorted(set(tree_files) - set(expected_lock_files))}"
        )

    # Independently reject path traversal, absolute paths, and symlink escapes.
    negative_results: dict[str, str] = {}
    for label, malicious_path in (
        ("parent_traversal", "../outside.bin"),
        ("absolute_path", str((repo_root.parent / "outside.bin").resolve())),
    ):
        try:
            _safe_manifest_path(repo_root, malicious_path)
        except (VerificationError, FileNotFoundError, OSError):
            negative_results[label] = "REJECTED_AS_EXPECTED"
        else:
            raise VerificationError(f"independent path guard accepted {label}")

    return {
        "status": "PASS",
        "manifest_path": str(manifest_path.resolve()),
        "manifest_sha256": sha256_file(manifest_path),
        "source_lock_path": str(lock_path),
        "source_lock_sha256": sha256_file(lock_path),
        "huggingface_revision": revision,
        "archive_validation": {"bytes": archive_size, "sha256": archive_hash},
        "validated_file_count": len(validated),
        "validated_files": [
            {"path": path, **metadata} for path, metadata in sorted(validated.items())
        ],
        "path_safety_negative_cases": negative_results,
    }


def verify_model_source(model_dir: Path, archive_path: Path) -> dict[str, Any]:
    root = model_dir.resolve(strict=True)
    archive = archive_path.resolve(strict=True)
    archive_bytes = archive.stat().st_size
    archive_sha = sha256_file(archive)
    if archive_bytes != ARCHIVE_BYTES or archive_sha != ARCHIVE_SHA256:
        raise VerificationError(
            f"official archive mismatch: bytes={archive_bytes}, sha256={archive_sha}"
        )

    model = root / MODEL_FILENAME
    if not model.is_file():
        raise VerificationError(f"model file not found: {model}")
    model_bytes = model.stat().st_size
    model_sha = sha256_file(model)
    if model_bytes != MODEL_BYTES or model_sha != MODEL_SHA256:
        raise VerificationError(f"pinned ONNX mismatch: bytes={model_bytes}, sha256={model_sha}")

    required = [root / "tokens.txt", root / "bbpe.model"]
    for path in required:
        if not path.is_file():
            raise VerificationError(f"required model-side file missing: {path.name}")
    # The source-freeze contract rejects symlinks, including links that remain in-root.
    tree_files = []
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise VerificationError(f"source tree contains a symlink: {path}")
        if path.is_file():
            tree_files.append(file_record(path, root))

    return {
        "status": "PASS",
        "source": {
            "official_repository": OFFICIAL_REPOSITORY,
            "release_asset_id": OFFICIAL_GITHUB_ASSET_ID,
            "archive": {"path": str(archive), "bytes": archive_bytes, "sha256": archive_sha},
        },
        "model_tree": {"root": str(root), "file_count": len(tree_files), "files": tree_files},
        "pinned_onnx": {"path": str(model), "bytes": model_bytes, "sha256": model_sha},
    }


def _shape_from_value_info(value_info: Any) -> list[Any]:
    tensor_shape = value_info.type.tensor_type.shape
    result: list[Any] = []
    for dim in tensor_shape.dim:
        if dim.HasField("dim_value"):
            result.append(int(dim.dim_value))
        elif dim.dim_param:
            result.append(dim.dim_param)
        else:
            result.append(None)
    return result


def _onnx_external_locations(model: Any) -> list[str]:
    from onnx import AttributeProto

    locations: list[str] = []

    def visit_tensor(tensor: Any) -> None:
        for item in tensor.external_data:
            if item.key == "location":
                locations.append(item.value)

    for tensor in model.graph.initializer:
        visit_tensor(tensor)
    for sparse in model.graph.sparse_initializer:
        visit_tensor(sparse.values)
        visit_tensor(sparse.indices)
    for node in model.graph.node:
        for attr in node.attribute:
            if attr.type == AttributeProto.TENSOR:
                visit_tensor(attr.t)
            elif attr.type == AttributeProto.TENSORS:
                for tensor in attr.tensors:
                    visit_tensor(tensor)
    return sorted(set(locations))


def inspect_real_graph(model_path: Path, model_dir: Path) -> dict[str, Any]:
    import onnx
    from onnx import numpy_helper

    onnx_model = onnx.load(str(model_path), load_external_data=False)
    onnx.checker.check_model(onnx_model, full_check=False)
    external_locations = _onnx_external_locations(onnx_model)
    external_records = []
    model_root = model_dir.resolve(strict=True)
    for location in external_locations:
        external_path = _safe_manifest_path(model_root, location)
        external_records.append(file_record(external_path, model_root))

    op_counts = Counter((node.domain or "", node.op_type) for node in onnx_model.graph.node)
    initializer_type_counts = Counter(
        numpy_helper.to_array(initializer).dtype.name
        for initializer in onnx_model.graph.initializer
    )
    imports = {entry.domain or "ai.onnx": int(entry.version) for entry in onnx_model.opset_import}
    if onnx_model.ir_version != 7:
        raise VerificationError(f"pinned model IR version changed: {onnx_model.ir_version}")
    if imports.get("ai.onnx") != 13:
        raise VerificationError(f"pinned model ai.onnx opset changed: {imports}")
    if len(onnx_model.graph.node) != 7996 or len(onnx_model.graph.initializer) != 1077:
        raise VerificationError("pinned graph node/initializer counts differ from fixed-hash baseline")
    if initializer_type_counts != Counter({"float32": 641, "int8": 436}):
        raise VerificationError(f"initializer dtypes differ from fixed-hash baseline: {initializer_type_counts}")
    if op_counts[("", "MatMulInteger")] != 218:
        raise VerificationError("fixed-hash graph MatMulInteger count mismatch")
    if op_counts[("", "DynamicQuantizeLinear")] != 200:
        raise VerificationError("fixed-hash graph DynamicQuantizeLinear count mismatch")
    if op_counts[("", "QLinearMatMul")] != 0 or op_counts[("", "QuantizeLinear")] != 0 or op_counts[("", "DequantizeLinear")] != 0:
        raise VerificationError("fixed-hash graph unexpectedly contains QLinearMatMul/Q/DQ")
    if external_locations:
        raise VerificationError(f"fixed-hash model unexpectedly references external data: {external_locations}")

    inputs = {value.name: _shape_from_value_info(value) for value in onnx_model.graph.input}
    outputs = {value.name: _shape_from_value_info(value) for value in onnx_model.graph.output}
    if inputs.get("x") != ["N", 77, 80]:
        raise VerificationError(f"fixed-hash graph feature input contract changed: {inputs.get('x')}")

    producers = {out: node for node in onnx_model.graph.node for out in node.output}
    initializers = {initializer.name: initializer for initializer in onnx_model.graph.initializer}
    first_mmi = next(node for node in onnx_model.graph.node if node.op_type == "MatMulInteger")
    weight = initializers.get(first_mmi.input[1])
    weight_zero_point = initializers.get(first_mmi.input[3]) if len(first_mmi.input) > 3 else None
    activation_producer = producers.get(first_mmi.input[0])
    if weight is None or list(weight.dims) != [2432, 192] or weight.data_type != onnx.TensorProto.INT8:
        raise VerificationError("first MatMulInteger weight is not the pinned INT8 [2432,192] initializer")
    if weight_zero_point is None or weight_zero_point.data_type != onnx.TensorProto.INT8 or len(weight_zero_point.dims) != 0:
        raise VerificationError("first MatMulInteger weight zero-point is not an INT8 scalar initializer")
    if activation_producer is None or activation_producer.op_type != "DynamicQuantizeLinear":
        raise VerificationError("first MatMulInteger activation is not produced by DynamicQuantizeLinear")

    return {
        "status": "PASS",
        "path": str(model_path.resolve()),
        "ir_version": int(onnx_model.ir_version),
        "opset_imports": imports,
        "node_count": len(onnx_model.graph.node),
        "initializer_count": len(onnx_model.graph.initializer),
        "initializer_dtype_counts": dict(initializer_type_counts),
        "operator_counts": {f"{domain or 'ai.onnx'}::{op}": count for (domain, op), count in sorted(op_counts.items())},
        "input_shapes": inputs,
        "output_shapes": outputs,
        "external_data_references": external_records,
        "first_matmulinteger": {
            "activation_input": first_mmi.input[0],
            "activation_quantizer": activation_producer.op_type,
            "weight_initializer": first_mmi.input[1],
            "weight_shape": list(weight.dims),
            "weight_dtype": "int8",
            "weight_zero_point_initializer": first_mmi.input[3],
            "weight_zero_point_shape": list(weight_zero_point.dims),
            "weight_zero_point_dtype": "int8",
        },
        "interpretation": "The graph has mixed float32/int8 state and weights with runtime activation quantization; this inventory does not select a PL subgraph or freeze a numeric contract.",
    }


def _inventory_counts(value: Any) -> dict[str, int]:
    if isinstance(value, list):
        result: dict[str, int] = {}
        for item in value:
            if not isinstance(item, dict):
                raise VerificationError("operator inventory entry is not an object")
            domain = item.get("domain") or "ai.onnx"
            op_type = item.get("op_type")
            count = item.get("count")
            if not isinstance(op_type, str) or not isinstance(count, int):
                raise VerificationError("operator inventory entry lacks op_type/count")
            result[f"{domain}::{op_type}"] = count
        return result
    if isinstance(value, dict):
        if all(isinstance(count, int) for count in value.values()):
            return {str(key): count for key, count in value.items()}
    raise VerificationError("unrecognized operator inventory representation")


def _load_json_artifact(descriptor: Any, label: str) -> Any:
    if not isinstance(descriptor, dict):
        raise VerificationError(f"{label} artifact reference is missing")
    path = _safe_manifest_path(REPO_ROOT.resolve(strict=True), descriptor.get("path", ""))
    if path.stat().st_size != descriptor.get("bytes") or sha256_file(path) != descriptor.get("sha256"):
        raise VerificationError(f"{label} artifact size/hash mismatch")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise VerificationError(f"{label} artifact is not valid JSON: {exc}") from exc


def _contract_dims(tensor: dict[str, Any]) -> list[tuple[str, Any]]:
    result = []
    for dim in tensor.get("dims", []):
        if not isinstance(dim, dict):
            raise VerificationError(f"tensor {tensor.get('name')} has malformed dimension record")
        if dim.get("source") == "dim_value":
            result.append(("value", dim.get("value")))
        elif dim.get("source") == "dim_param":
            result.append(("symbol", dim.get("symbol")))
        elif dim.get("source") in {"unknown", "unset", None}:
            result.append(("unknown", None))
        else:
            raise VerificationError(f"tensor {tensor.get('name')} has unknown dimension source {dim.get('source')!r}")
    return result


def _verify_node_correspondence(
    descriptor: dict[str, Any], original_model: Any, optimized_model: Any,
    original_nodes: list[dict[str, Any]], optimized_nodes: list[dict[str, Any]],
) -> dict[str, Any]:
    def graph_nodes(model: Any, records: list[dict[str, Any]]):
        opsets = {entry.domain: entry.version for entry in model.opset_import}
        for index, (node, record) in enumerate(zip(model.graph.node, records, strict=True)):
            domain = node.domain or "ai.onnx"
            identity = f"{domain}::{node.op_type}::{index:05d}:{node.name or f'{node.op_type}_{index}'}"
            observed = (record["stable_id"], record["domain"], record["op_type"], record["inputs"], record["outputs"])
            expected = (identity, domain, node.op_type, list(node.input), list(node.output))
            if observed != expected:
                raise VerificationError(f"node inventory differs from parsed ONNX at {identity}")
            fields = (
                node.name, domain, node.op_type, opsets.get(node.domain),
                tuple(node.attribute), tuple(node.input), tuple(node.output),
            )
            yield identity, fields, node.output

    correspondence = _load_json_artifact(descriptor.get("artifact"), "optimized graph node correspondence")
    if not isinstance(correspondence, list) or len(correspondence) != len(optimized_nodes):
        raise VerificationError("optimized graph node correspondence does not cover the serialized model")
    original_producers = {
        name: (identity, fields)
        for identity, fields, outputs in graph_nodes(original_model, original_nodes)
        for name in outputs if name
    }
    status_counts: Counter[str] = Counter()
    for relation, (identity, fields, outputs) in zip(
        correspondence, graph_nodes(optimized_model, optimized_nodes), strict=True
    ):
        anchors = {name: original_producers[name] for name in outputs if name in original_producers}
        anchor_producers = {name: original[0] for name, original in anchors.items()}
        if not anchors:
            expected_status = "UNRESOLVED"
        elif len(set(anchor_producers.values())) == 1 and next(iter(anchors.values()))[1] == fields:
            expected_status = "UNCHANGED_NODE_FIELDS"
        else:
            expected_status = "SHARED_OUTPUT_ANCHOR"
        if (
            relation.get("optimized_node") != identity
            or relation.get("original_output_producers") != anchor_producers
            or relation.get("status") != expected_status
        ):
            raise VerificationError(f"node correspondence disagrees with graph output producers at {identity}")
        status_counts[expected_status] += 1
    if dict(status_counts) != descriptor.get("status_counts"):
        raise VerificationError("optimized graph node correspondence status counts differ from validated records")
    return {"classification_status": "VERIFIED", "status_counts": dict(status_counts), "fusion_lineage_status": "NOT_VERIFIED"}


def verify_inspect_graph_outputs(inspect_dir: Path, independent_graph: dict[str, Any]) -> dict[str, Any]:
    import onnx

    inspect_root = inspect_dir.resolve(strict=True)
    inventory_path = inspect_root / "operator_inventory.json"
    contracts_path = inspect_root / "tensor_contracts.json"
    optimized_inventory_path = inspect_root / "ort_optimized_operator_inventory.json"
    for path in (inventory_path, contracts_path, optimized_inventory_path):
        if not path.is_file():
            raise VerificationError(f"inspect_graph artifact missing: {path}")
    inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
    contracts = json.loads(contracts_path.read_text(encoding="utf-8"))
    optimized = json.loads(optimized_inventory_path.read_text(encoding="utf-8"))
    if inventory.get("schema_version") != 1 or contracts.get("schema_version") != 1 or optimized.get("schema_version") != 1:
        raise VerificationError("inspect_graph artifact schema version mismatch")
    if inventory.get("analysis_status") != "STATIC_GRAPH_INVENTORY_COMPLETE":
        raise VerificationError("inspect_graph did not mark original graph inventory complete")
    if inventory.get("hardware_candidate_selection") != "NOT_PERFORMED":
        raise VerificationError("inspect_graph overstates hardware subgraph selection")
    if inventory.get("source", {}).get("model_sha256") != MODEL_SHA256:
        raise VerificationError("operator inventory is not bound to the fixed original model hash")
    if contracts.get("model_sha256") != MODEL_SHA256:
        raise VerificationError("tensor contracts are not bound to the fixed original model hash")
    if optimized.get("source_model_sha256") != MODEL_SHA256:
        raise VerificationError("optimized graph inventory is not bound to the fixed original model hash")

    original = inventory.get("original_graph", {})
    if original.get("sha256") != MODEL_SHA256 or original.get("bytes") != MODEL_BYTES:
        raise VerificationError("inspect_graph original graph file identity mismatch")
    original_path = _safe_manifest_path(REPO_ROOT.resolve(strict=True), original.get("path", ""))
    if str(original_path) != independent_graph["path"]:
        raise VerificationError("inspect_graph original graph path differs from the explicitly tested model")
    if original.get("checker_status") != "SUCCEEDED":
        raise VerificationError("inspect_graph original ONNX checker did not succeed")
    if original.get("external_data", {}).get("all_external_data_verified") is not True:
        raise VerificationError("inspect_graph did not verify original ONNX external-data references")
    if original.get("external_data", {}).get("references") != []:
        raise VerificationError("fixed original ONNX unexpectedly reports external-data references")
    if original.get("node_count") != 7996 or original.get("initializer_count") != 1077:
        raise VerificationError("inspect_graph original node/initializer count differs from independent inventory")
    reported_counts = _inventory_counts(inventory.get("original_operator_counts"))
    if reported_counts != independent_graph["operator_counts"]:
        raise VerificationError("inspect_graph original operator counts differ from independent ONNX parsing")
    original_nodes = inventory.get("original_nodes")
    original_nodes_artifact = inventory.get("original_nodes_artifact")
    if original_nodes is None:
        if not isinstance(original_nodes_artifact, dict):
            raise VerificationError("inspect_graph has neither inline original nodes nor a node artifact reference")
        original_nodes = _load_json_artifact(original_nodes_artifact, "operator_inventory.original_nodes")
    if not isinstance(original_nodes, list) or len(original_nodes) != 7996:
        raise VerificationError("inspect_graph stable node list is incomplete")
    node_ids = [node.get("stable_id") for node in original_nodes]
    if any(not isinstance(node_id, str) or not node_id for node_id in node_ids) or len(set(node_ids)) != 7996:
        raise VerificationError("inspect_graph stable node IDs are missing or duplicated")

    tensor_records = contracts.get("tensors", [])
    if contracts.get("tensor_count") != len(tensor_records):
        if tensor_records:
            raise VerificationError("tensor_contracts tensor_count disagrees with its inline record list")
        tensor_records = _load_json_artifact(contracts.get("tensors_artifact"), "tensor_contracts.tensors")
        if not isinstance(tensor_records, list) or contracts.get("tensor_count") != len(tensor_records):
            raise VerificationError("tensor_contracts tensor_count disagrees with its artifact record list")
    quantization_sites = contracts.get("quantization_sites")
    if quantization_sites is None:
        quantization_sites = _load_json_artifact(
            contracts.get("quantization_sites_artifact"), "tensor_contracts.quantization_sites"
        )
    if not isinstance(quantization_sites, list) or len(quantization_sites) != 418:
        raise VerificationError("tensor_contracts quantization site artifact is incomplete")
    tensors_by_name = {item.get("name"): item for item in tensor_records if isinstance(item, dict)}
    for name, expected_dims in {
        "x": [("symbol", "N"), ("value", 77), ("value", 80)],
        "cached_key_0": [("value", 256), ("symbol", "N"), ("value", 128)],
        "log_probs": [("symbol", "N"), ("symbol", "LogSoftmaxlog_probs_dim_1"), ("value", 1000)],
    }.items():
        actual = tensors_by_name.get(name)
        if actual is None or _contract_dims(actual) != expected_dims:
            raise VerificationError(f"tensor_contracts shape differs from the original graph for {name}")
    if contracts.get("quantization_site_counts") != {"DynamicQuantizeLinear": 200, "MatMulInteger": 218}:
        raise VerificationError("tensor_contracts quantization site counts mismatch")
    if contracts.get("support_status") != "ANALYSIS_ONLY_NO_HARDWARE_SELECTION":
        raise VerificationError("tensor_contracts overstates model/hardware support")

    exec_graph = inventory.get("ort_optimized_execution_graph", {})
    config = optimized.get("optimization_config", {})
    if exec_graph.get("status") != "SUCCEEDED":
        raise VerificationError("inspect_graph fixed-optimization ORT session did not succeed")
    valid_optimization_levels = {"DISABLE", "BASIC", "EXTENDED", "ALL"}
    optimization_level = config.get("graph_optimization_level")
    if optimization_level not in valid_optimization_levels or exec_graph.get("graph_optimization_level") != optimization_level:
        raise VerificationError("inspect_graph did not record one supported, consistent ORT optimization level")
    if config.get("provider_requested") != "CPUExecutionProvider" or config.get("providers_used") != ["CPUExecutionProvider"]:
        raise VerificationError("optimized graph provider configuration is unexpected")
    if config.get("intra_op_num_threads") != 1 or config.get("inter_op_num_threads") != 1:
        raise VerificationError("optimized graph thread configuration is not the pinned one-thread profile")
    if config.get("ort_version") != "1.23.2":
        raise VerificationError("optimized graph ORT version differs from the pinned host environment")
    if optimized.get("environment", {}).get("onnxruntime_version") != "1.23.2":
        raise VerificationError("optimized inventory environment does not match pinned ORT")
    optimized_model = optimized.get("optimized_model", {})
    optimized_model_path = _safe_manifest_path(REPO_ROOT.resolve(strict=True), optimized_model.get("path", ""))
    if optimized_model.get("sha256") != sha256_file(optimized_model_path):
        raise VerificationError("optimized model hash does not match its artifact file")
    if optimized_model.get("bytes") != optimized_model_path.stat().st_size:
        raise VerificationError("optimized model size does not match its artifact file")
    optimized_model_proto = onnx.load(str(optimized_model_path), load_external_data=False)
    onnx.checker.check_model(optimized_model_proto, full_check=False)
    optimized_graph = optimized.get("optimized_graph", {})
    optimized_node_count = len(optimized_model_proto.graph.node)
    if optimized_graph.get("node_count") != optimized_node_count:
        raise VerificationError("optimized model node count differs from its serialized inventory")
    optimized_nodes = optimized_graph.get("node_inventory")
    optimized_node_artifact = optimized_graph.get("node_inventory_artifact")
    if optimized_nodes is None:
        if not isinstance(optimized_node_artifact, dict):
            raise VerificationError("optimized graph has neither inline nodes nor a node artifact reference")
        optimized_nodes = _load_json_artifact(optimized_node_artifact, "optimized_graph.node_inventory")
    if not isinstance(optimized_nodes, list) or len(optimized_nodes) != optimized_node_count:
        raise VerificationError("optimized graph node inventory is incomplete")
    optimized_counts = _inventory_counts(optimized_graph.get("operator_counts"))
    if optimized_counts != _inventory_counts(exec_graph.get("optimized_graph", {}).get("operator_counts")):
        raise VerificationError("nested and standalone optimized graph operator inventories differ")
    if exec_graph.get("optimized_model", {}).get("sha256") != optimized_model.get("sha256"):
        raise VerificationError("operator inventory and standalone optimized inventory point at different artifacts")
    correspondence = optimized_graph.get("node_correspondence")
    if correspondence != exec_graph.get("optimized_graph", {}).get("node_correspondence"):
        raise VerificationError("nested and standalone node correspondence descriptors differ")
    correspondence_result = {"status": "NOT_RUN", "reason": "node correspondence descriptor absent"}
    if correspondence is not None:
        original_model_proto = onnx.load(original_path, load_external_data=False)
        correspondence_result = _verify_node_correspondence(
            correspondence, original_model_proto, optimized_model_proto, original_nodes, optimized_nodes
        )

    return {
        "status": "PASS",
        "operator_inventory_path": str(inventory_path),
        "operator_inventory_sha256": sha256_file(inventory_path),
        "tensor_contracts_path": str(contracts_path),
        "tensor_contracts_sha256": sha256_file(contracts_path),
        "optimized_operator_inventory_path": str(optimized_inventory_path),
        "optimized_operator_inventory_sha256": sha256_file(optimized_inventory_path),
        "original_graph_node_count": original["node_count"],
        "original_initializer_count": original["initializer_count"],
        "original_tensor_count": contracts["tensor_count"],
        "original_quantization_site_counts": contracts["quantization_site_counts"],
        "optimized_graph_optimization_level": optimization_level,
        "optimized_graph_node_count": optimized_node_count,
        "optimized_node_correspondence": correspondence_result,
        "optimized_model_path": str(optimized_model_path),
        "optimized_model_bytes": optimized_model_path.stat().st_size,
        "optimized_model_sha256": sha256_file(optimized_model_path),
        "ort_version": config["ort_version"],
        "provider": config["provider_requested"],
        "hardware_selection_status": inventory["hardware_candidate_selection"],
    }


def _state_hash(array: Any) -> str:
    # Normalize to contiguous bytes so the digest is stable across strides.
    import numpy as np

    contiguous = np.ascontiguousarray(array)
    return hashlib.sha256(contiguous.tobytes(order="C")).hexdigest()


def _create_ort_stream_state(model_path: Path):
    import numpy as np
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_DISABLE_ALL
    session = ort.InferenceSession(str(model_path), sess_options=options, providers=["CPUExecutionProvider"])
    input_by_name = {item.name: item for item in session.get_inputs()}
    output_by_name = {item.name: item for item in session.get_outputs()}
    if "x" not in input_by_name or "log_probs" not in output_by_name:
        raise VerificationError("ORT model input/output names lack x/log_probs")
    state_inputs = {name: item for name, item in input_by_name.items() if name != "x"}
    state_map = {name: f"new_{name}" for name in state_inputs}
    if not state_inputs or any(output_name not in output_by_name for output_name in state_map.values()):
        raise VerificationError("ORT graph has missing streaming state input/output mappings")
    if set(output_by_name) != {"log_probs", *state_map.values()}:
        raise VerificationError("ORT outputs include unmapped or missing state outputs")
    state: dict[str, Any] = {}
    for name, item in state_inputs.items():
        shape: list[int] = []
        for dim in item.shape:
            if isinstance(dim, int):
                shape.append(dim)
            elif dim == "N":
                shape.append(1)
            else:
                raise VerificationError(f"state input has unresolved dimension {name}:{dim!r}")
        if any(dim <= 0 for dim in shape):
            raise VerificationError(f"state input has nonpositive dimension: {name}:{shape}")
        dtype = np.int64 if item.type == "tensor(int64)" else np.float32 if item.type == "tensor(float)" else None
        if dtype is None:
            raise VerificationError(f"unsupported pinned state dtype: {name}:{item.type}")
        state[name] = np.zeros(shape, dtype=dtype)
    return session, input_by_name, state_map, state


def _execute_ort_feature_window(
    session: Any,
    state_map: dict[str, str],
    state: dict[str, Any],
    features: Any,
    stage: str,
    input_kind: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    import numpy as np

    if tuple(features.shape) != (1, 77, 80):
        raise VerificationError(f"feature window shape mismatch at {stage}: {features.shape}")
    if not np.isfinite(features).all():
        raise VerificationError(f"feature window contains non-finite values at {stage}")
    started = time.perf_counter()
    values = session.run(None, {"x": features, **state})
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    output_arrays = {meta.name: value for meta, value in zip(session.get_outputs(), values)}
    logits = output_arrays["log_probs"]
    if logits.ndim != 3 or logits.shape[0] != 1 or logits.shape[2] != 1000:
        raise VerificationError(f"ORT output runtime shape is unexpected at {stage}: {logits.shape}")
    if not np.isfinite(logits).all():
        raise VerificationError(f"ORT produced non-finite log_probs at {stage}")
    updated: dict[str, Any] = {}
    state_records = []
    for input_name, output_name in state_map.items():
        before = state[input_name]
        after = output_arrays[output_name]
        if tuple(after.shape) != tuple(before.shape):
            raise VerificationError(f"ORT state shape changed for {input_name}: {before.shape} -> {after.shape}")
        if not np.isfinite(after).all():
            raise VerificationError(f"ORT state output is non-finite: {output_name}")
        changed = not np.array_equal(before, after)
        state_records.append(
            {
                "input_name": input_name,
                "output_name": output_name,
                "input_dtype": str(before.dtype),
                "output_dtype": str(after.dtype),
                "input_shape": list(before.shape),
                "output_shape": list(after.shape),
                "input_sha256": _state_hash(before),
                "output_sha256": _state_hash(after),
                "updated": changed,
            }
        )
        updated[input_name] = after
    update_count = sum(item["updated"] for item in state_records)
    if update_count == 0:
        raise VerificationError(f"ORT did not update any streaming state at {stage}")
    trace = {
        "stage": stage,
        "input_kind": input_kind,
        "input_shape": list(features.shape),
        "input_dtype": str(features.dtype),
        "input_sha256": _state_hash(features),
        "log_probs_shape": list(logits.shape),
        "log_probs_dtype": str(logits.dtype),
        "log_probs_sha256": _state_hash(logits),
        "greedy_argmax_ids": np.argmax(logits, axis=2)[0].astype(np.int64).tolist(),
        "state_count": len(state_records),
        "state_updates": update_count,
        "processed_lens_after": updated.get("processed_lens").tolist() if "processed_lens" in updated else None,
        "elapsed_ms_pc": elapsed_ms,
        "states": state_records,
    }
    return trace, updated


def trace_ort_state_updates(model_path: Path) -> dict[str, Any]:
    import numpy as np
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_DISABLE_ALL
    session = ort.InferenceSession(str(model_path), sess_options=options, providers=["CPUExecutionProvider"])
    inputs = {item.name: item for item in session.get_inputs()}
    outputs = {item.name: item for item in session.get_outputs()}
    if "x" not in inputs or "log_probs" not in outputs:
        raise VerificationError("ORT model input/output names lack x/log_probs")

    state_inputs = {name: item for name, item in inputs.items() if name != "x"}
    if not state_inputs:
        raise VerificationError("ORT graph has no streaming state inputs")
    state_map: dict[str, str] = {}
    for input_name in state_inputs:
        output_name = f"new_{input_name}"
        if output_name not in outputs:
            raise VerificationError(f"streaming state output missing for input {input_name}")
        state_map[input_name] = output_name
    if set(outputs) != {"log_probs", *state_map.values()}:
        raise VerificationError("ORT outputs include unmapped or missing state outputs")

    state: dict[str, Any] = {}
    for name, item in state_inputs.items():
        shape: list[int] = []
        for dim in item.shape:
            if isinstance(dim, int):
                shape.append(dim)
            elif dim == "N":
                shape.append(1)
            else:
                raise VerificationError(f"state input has unresolved dimension {name}:{dim!r}")
        if any(dim <= 0 for dim in shape):
            raise VerificationError(f"state input has nonpositive dimension: {name}:{shape}")
        dtype = np.int64 if item.type == "tensor(int64)" else np.float32 if item.type == "tensor(float)" else None
        if dtype is None:
            raise VerificationError(f"unsupported pinned state dtype: {name}:{item.type}")
        state[name] = np.zeros(shape, dtype=dtype)

    feature_shape = [1 if dim == "N" else dim for dim in inputs["x"].shape]
    if feature_shape != [1, 77, 80]:
        raise VerificationError(f"ORT feature input runtime shape differs from pinned contract: {feature_shape}")
    rng = np.random.default_rng(0x4D33)
    stages = ("first", "middle", "final")
    traces: list[dict[str, Any]] = []
    for index, stage in enumerate(stages):
        features = rng.normal(loc=0.0, scale=0.5, size=feature_shape).astype(np.float32)
        feed = {"x": features, **state}
        started = time.perf_counter()
        values = session.run(None, feed)
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        output_arrays = {meta.name: value for meta, value in zip(session.get_outputs(), values)}
        logits = output_arrays["log_probs"]
        if logits.ndim != 3 or logits.shape[0] != 1 or logits.shape[2] != 1000:
            raise VerificationError(f"ORT output runtime shape is unexpected: {logits.shape}")
        if not np.isfinite(logits).all():
            raise VerificationError(f"ORT produced non-finite log_probs at {stage} chunk")

        state_records = []
        updated: dict[str, Any] = {}
        for input_name, output_name in state_map.items():
            before = state[input_name]
            after = output_arrays[output_name]
            if tuple(after.shape) != tuple(before.shape):
                raise VerificationError(
                    f"ORT state shape changed for {input_name}: {before.shape} -> {after.shape}"
                )
            if not np.isfinite(after).all():
                raise VerificationError(f"ORT state output is non-finite: {output_name}")
            changed = not np.array_equal(before, after)
            state_records.append(
                {
                    "input_name": input_name,
                    "output_name": output_name,
                    "input_shape": list(before.shape),
                    "output_shape": list(after.shape),
                    "input_sha256": _state_hash(before),
                    "output_sha256": _state_hash(after),
                    "updated": changed,
                }
            )
            updated[input_name] = after
        changed_count = sum(item["updated"] for item in state_records)
        if changed_count == 0:
            raise VerificationError(f"ORT did not update any streaming state at {stage} chunk")
        state = updated
        processed_lens = state.get("processed_lens")
        traces.append(
            {
                "stage": stage,
                "input_kind": "deterministic synthetic feature tensor; not derived from the WAV transcript run",
                "input_shape": list(features.shape),
                "input_sha256": _state_hash(features),
                "log_probs_shape": list(logits.shape),
                "log_probs_sha256": _state_hash(logits),
                "log_probs_finite": True,
                "state_count": len(state_records),
                "state_updates": changed_count,
                "processed_lens_after": processed_lens.tolist() if processed_lens is not None else None,
                "elapsed_ms_pc": elapsed_ms,
                "states": state_records,
            }
        )
    return {
        "status": "PASS",
        "execution_provider": "CPUExecutionProvider",
        "intra_op_threads": 1,
        "graph_optimization_level": "ORT_DISABLE_ALL",
        "state_input_count": len(state_inputs),
        "state_output_count": len(state_map),
        "feature_input_metadata_shape": inputs["x"].shape,
        "chunks": traces,
        "limitations": [
            "ORT state trace uses deterministic synthetic 77x80 feature tensors to exercise the real pinned ONNX graph.",
            "These ORT feature tensors are not asserted to match sherpa's Fbank output and are not a model Golden.",
            "PC runtime duration is diagnostic only and is not an ARM32 or performance acceptance result.",
        ],
    }


def _read_mono_pcm16(path: Path):
    import numpy as np

    with wave.open(str(path), "rb") as wav:
        channels = wav.getnchannels()
        sample_width = wav.getsampwidth()
        sample_rate = wav.getframerate()
        frame_count = wav.getnframes()
        raw = wav.readframes(frame_count)
    if channels != 1 or sample_width != 2:
        raise VerificationError(
            f"sherpa smoke expects mono PCM16 WAV; got channels={channels}, sample_width={sample_width}"
        )
    if sample_rate <= 0 or frame_count <= 0:
        raise VerificationError("input WAV is empty or has invalid sample rate")
    samples = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    if samples.size != frame_count:
        raise VerificationError("WAV frame count does not match decoded PCM sample count")
    return sample_rate, samples


def run_sherpa_stream(model_dir: Path, audio_path: Path) -> dict[str, Any]:
    import numpy as np
    import sherpa_onnx

    audio = audio_path.resolve(strict=True)
    sample_rate, samples = _read_mono_pcm16(audio)
    model = model_dir.resolve(strict=True) / MODEL_FILENAME
    tokens = model_dir.resolve(strict=True) / "tokens.txt"
    recognizer = sherpa_onnx.OnlineRecognizer.from_zipformer2_ctc(
        tokens=str(tokens),
        model=str(model),
        num_threads=1,
        sample_rate=sample_rate,
        feature_dim=80,
        enable_endpoint_detection=False,
        decoding_method="greedy_search",
        provider="cpu",
        debug=False,
    )
    stream = recognizer.create_stream()
    ort_session, ort_inputs, state_map, ort_state = _create_ort_stream_state(model)
    feature_meta_shape = ort_inputs["x"].shape
    if feature_meta_shape != ["N", 77, 80]:
        raise VerificationError(f"pinned ORT x metadata changed: {feature_meta_shape}")
    chunk_samples = max(1, sample_rate // 10)  # 100 ms, matching the host smoke profile.
    synthetic_tail_samples = round(sample_rate * 0.66)
    decode_calls = 0
    real_chunks = 0
    processed_frames = 0
    chunk_shift = 64
    chunk_length = 77
    real_feature_trace: list[dict[str, Any]] = []

    def drain_ready(stage_group: str) -> None:
        nonlocal decode_calls, processed_frames, ort_state
        while recognizer.is_ready(stream):
            # sherpa's online stream exposes the actual Fbank frames that it passes to
            # its streaming model. Read them before decode_stream consumes the window.
            raw_features = stream.get_frames(processed_frames, chunk_length)
            features = np.asarray(raw_features, dtype=np.float32).reshape(1, chunk_length, 80)
            if stage_group == "real":
                stage = "first" if not real_feature_trace else "middle"
                kind = "actual sherpa Fbank window from real WAV"
            else:
                stage = "final_with_synthetic_tail"
                kind = "actual sherpa Fbank window after appending the recorded synthetic tail"
            trace, ort_state = _execute_ort_feature_window(
                ort_session, state_map, ort_state, features, stage, kind
            )
            trace["chunk_sequence"] = decode_calls
            trace["processed_frame_offset"] = processed_frames
            trace["chunk_length_frames"] = chunk_length
            trace["chunk_shift_frames"] = chunk_shift
            real_feature_trace.append(trace)
            processed_frames += chunk_shift
            recognizer.decode_stream(stream)
            decode_calls += 1

    for start in range(0, samples.size, chunk_samples):
        chunk = samples[start : start + chunk_samples]
        stream.accept_waveform(sample_rate, chunk.tolist())
        real_chunks += 1
        drain_ready("real")
    # sherpa's online model convention uses a short synthetic tail before finish.
    # It is recorded separately and excluded from the real audio duration/sample count.
    tail = np.zeros(synthetic_tail_samples, dtype=np.float32)
    for start in range(0, tail.size, chunk_samples):
        stream.accept_waveform(sample_rate, tail[start : start + chunk_samples].tolist())
        drain_ready("tail")
    stream.input_finished()
    drain_ready("tail")
    result = recognizer.get_result(stream)
    if not isinstance(result, str) or not result.strip():
        raise VerificationError("sherpa-onnx real WAV streaming decode returned an empty transcript")
    if "\ufffd" in result:
        raise VerificationError("sherpa-onnx transcript contains Unicode replacement characters")
    sherpa_result = recognizer.get_result_all(stream)
    token_id_to_piece: dict[int, str] = {}
    for line_number, line in enumerate(tokens.read_text(encoding="utf-8").splitlines(), start=1):
        parts = line.rsplit(maxsplit=1)
        if len(parts) != 2:
            raise VerificationError(f"invalid tokens.txt row {line_number}")
        try:
            token_id = int(parts[1])
        except ValueError as exc:
            raise VerificationError(f"tokens.txt row {line_number} lacks an integer id") from exc
        if token_id in token_id_to_piece:
            raise VerificationError(f"duplicate token id {token_id} in tokens.txt")
        token_id_to_piece[token_id] = parts[0]
    blank_ids = [token_id for token_id, piece in token_id_to_piece.items() if piece == "<blk>"]
    if len(token_id_to_piece) != 1000 or len(blank_ids) != 1:
        raise VerificationError("tokens.txt does not define 1000 entries with one <blk> token")
    collapsed_ids: list[int] = []
    previous: int | None = None
    for trace in real_feature_trace:
        for token_id in trace["greedy_argmax_ids"]:
            if token_id != blank_ids[0] and token_id != previous:
                collapsed_ids.append(token_id)
            previous = token_id
    direct_tokens = [token_id_to_piece[token_id] for token_id in collapsed_ids]
    sherpa_tokens = list(sherpa_result.tokens)
    if direct_tokens != sherpa_tokens:
        raise VerificationError(
            "independent direct-ORT greedy CTC token sequence differs from sherpa stream tokens: "
            f"direct={direct_tokens!r}, sherpa={sherpa_tokens!r}"
        )
    if getattr(sherpa_result, "text", result) != result:
        raise VerificationError("sherpa get_result and get_result_all text differ")
    return {
        "status": "PASS",
        "engine": "sherpa-onnx OnlineRecognizer.from_zipformer2_ctc",
        "sherpa_onnx_version": getattr(sherpa_onnx, "__version__", "not-exported"),
        "execution_provider": "cpu",
        "decoding_method": "greedy_search",
        "endpoint_detection": False,
        "num_threads": 1,
        "audio_path": str(audio),
        "audio_bytes": audio.stat().st_size,
        "audio_sha256": sha256_file(audio),
        "sample_rate": sample_rate,
        "real_sample_count": int(samples.size),
        "real_duration_seconds": float(samples.size / sample_rate),
        "waveform_chunk_ms": 100,
        "real_waveform_chunks": real_chunks,
        "synthetic_tail_samples": synthetic_tail_samples,
        "synthetic_tail_seconds": float(synthetic_tail_samples / sample_rate),
        "synthetic_tail_is_excluded_from_real_duration": True,
        "decode_calls": decode_calls,
        "feature_input_shape": [1, chunk_length, 80],
        "feature_chunk_shift": chunk_shift,
        "processed_frame_offsets": [record["processed_frame_offset"] for record in real_feature_trace],
        "real_fbank_ort_trace_chunks": real_feature_trace,
        "real_fbank_ort_trace_status": "PASS" if real_feature_trace else "FAIL",
        "real_fbank_trace_method": "OnlineStream.get_frames(processed_frames, 77) before each ready decode; processed_frames advances by 64",
        "real_fbank_trace_scope": "The same sherpa Fbank windows are executed through a separate direct ORT session with independent zero-initialized states; internal sherpa state tensors are not exposed or claimed equal.",
        "transcript": result,
        "direct_ort_greedy_ctc_tokens": direct_tokens,
        "sherpa_result_tokens": sherpa_tokens,
        "direct_ort_ctc_matches_sherpa_tokens": True,
        "sherpa_get_result_matches_result_all_text": True,
        "transcript_use": "functional streaming smoke only; no reference text was supplied, so no CER/WER claim is made",
    }


def environment_snapshot() -> dict[str, Any]:
    import numpy
    import onnx
    import onnxruntime
    import sherpa_onnx

    return {
        "python": sys.version,
        "platform": platform.platform(),
        "python_executable": sys.executable,
        "numpy": numpy.__version__,
        "onnx": onnx.__version__,
        "onnxruntime": onnxruntime.__version__,
        "sherpa_onnx": getattr(sherpa_onnx, "__version__", "not-exported"),
        "cpu_count": os.cpu_count(),
    }

