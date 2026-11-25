#!/usr/bin/env python3
"""Verify and install the pinned sherpa-onnx model source without overwriting it."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import stat
import sys
import tarfile
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path, PurePosixPath
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_LOCK = REPO_ROOT / "configs" / "model_preparation" / "fixed_source.json"
DEFAULT_MANIFEST = REPO_ROOT / "model" / "metadata" / "model_source_manifest.json"
DEFAULT_CACHE = REPO_ROOT / "build" / "host" / "model_source_cache"


class SourceError(RuntimeError):
    pass


def sha256_file(path: Path) -> tuple[int, str]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        while True:
            block = stream.read(1024 * 1024)
            if not block:
                break
            size += len(block)
            digest.update(block)
    return size, digest.hexdigest()


def json_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def repo_path(path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return resolved.as_posix()


def load_lock(path: Path) -> dict[str, Any]:
    try:
        lock = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SourceError(f"cannot read source lock {path}: {exc}") from exc
    required = {"schema_version", "model_id", "model_version", "official_release", "huggingface_catalog", "license_notes", "expected_files"}
    if not isinstance(lock, dict) or not required.issubset(lock):
        raise SourceError(f"source lock is missing required fields: {sorted(required - set(lock if isinstance(lock, dict) else []))}")
    if lock["schema_version"] != 1:
        raise SourceError(f"unsupported source lock schema_version: {lock['schema_version']!r}")
    if not isinstance(lock["model_id"], str) or not lock["model_id"]:
        raise SourceError("source lock model_id must be a non-empty string")
    release = lock["official_release"]
    for key in ("repository", "tag", "asset_id", "filename", "download_url", "archive_bytes", "archive_sha256", "archive_root"):
        if key not in release:
            raise SourceError(f"source lock official_release missing {key}")
    parsed_url = urllib.parse.urlparse(release["download_url"])
    if parsed_url.scheme != "https" or parsed_url.hostname != "github.com":
        raise SourceError("locked official release URL must be HTTPS on github.com")
    if len(release["archive_sha256"]) != 64 or any(c not in "0123456789abcdef" for c in release["archive_sha256"]):
        raise SourceError("source lock archive_sha256 must be lowercase SHA-256 hex")
    seen: set[str] = set()
    for entry in lock["expected_files"]:
        if not isinstance(entry, dict) or not {"path", "bytes", "sha256", "classification"}.issubset(entry):
            raise SourceError("each expected_files entry needs path, bytes, sha256, classification")
        rel = checked_relative_path(entry["path"])
        if rel.as_posix() in seen:
            raise SourceError(f"duplicate source-lock file path: {rel.as_posix()}")
        seen.add(rel.as_posix())
        if not isinstance(entry["bytes"], int) or entry["bytes"] < 0:
            raise SourceError(f"invalid expected byte size for {rel.as_posix()}")
        if len(entry["sha256"]) != 64 or any(c not in "0123456789abcdef" for c in entry["sha256"]):
            raise SourceError(f"invalid expected SHA-256 for {rel.as_posix()}")
    if not seen:
        raise SourceError("source lock expected_files must not be empty")
    return lock


def checked_relative_path(value: str) -> PurePosixPath:
    if not isinstance(value, str) or not value or "\\" in value:
        raise SourceError(f"unsafe relative path: {value!r}")
    rel = PurePosixPath(value)
    if rel.is_absolute() or any(part in {"", ".", ".."} for part in rel.parts) or ":" in rel.parts[0]:
        raise SourceError(f"unsafe relative path: {value!r}")
    return rel


def check_archive(path: Path, lock: dict[str, Any]) -> tuple[int, str]:
    release = lock["official_release"]
    if not path.is_file() or path.is_symlink():
        raise SourceError(f"archive is not a regular file: {path}")
    size, digest = sha256_file(path)
    if size != release["archive_bytes"] or digest != release["archive_sha256"]:
        raise SourceError(
            f"archive hash/size mismatch for {path}: got {size} bytes sha256={digest}; "
            f"expected {release['archive_bytes']} bytes sha256={release['archive_sha256']}"
        )
    return size, digest


def normalize_tar_member(name: str, archive_root: str) -> str | None:
    if "\\" in name or name.startswith("/") or (len(name) >= 2 and name[1] == ":"):
        raise SourceError(f"unsafe archive member name: {name!r}")
    while name.startswith("./"):
        name = name[2:]
    if name in ("", "."):
        return None
    rel = checked_relative_path(name)
    if rel.parts[0] != archive_root:
        raise SourceError(f"archive member is outside expected root {archive_root!r}: {name!r}")
    if len(rel.parts) == 1:
        return ""
    return PurePosixPath(*rel.parts[1:]).as_posix()


def safe_extract_archive(archive_path: Path, staging: Path, lock: dict[str, Any]) -> None:
    expected = {entry["path"]: entry for entry in lock["expected_files"]}
    seen: set[str] = set()
    allowed_dirs: set[str] = {""}
    for rel in expected:
        p = PurePosixPath(rel)
        for index in range(1, len(p.parts)):
            allowed_dirs.add(PurePosixPath(*p.parts[:index]).as_posix())

    try:
        with tarfile.open(archive_path, mode="r:bz2") as tar:
            for member in tar.getmembers():
                rel = normalize_tar_member(member.name, lock["official_release"]["archive_root"])
                if rel is None:
                    continue
                if member.isdir():
                    if rel not in allowed_dirs:
                        raise SourceError(f"unexpected directory in archive: {member.name!r}")
                    continue
                if not member.isfile():
                    raise SourceError(f"archive contains non-regular file/link: {member.name!r}")
                if rel not in expected:
                    raise SourceError(f"unexpected file in archive: {member.name!r}")
                if rel in seen:
                    raise SourceError(f"duplicate archive member: {member.name!r}")
                seen.add(rel)
                target = staging.joinpath(*PurePosixPath(rel).parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                source = tar.extractfile(member)
                if source is None:
                    raise SourceError(f"cannot read archive member: {member.name!r}")
                with source, target.open("xb") as output:
                    shutil.copyfileobj(source, output, length=1024 * 1024)
                size, digest = sha256_file(target)
                locked = expected[rel]
                if size != locked["bytes"] or digest != locked["sha256"]:
                    raise SourceError(
                        f"archive member mismatch for {rel}: got {size} bytes sha256={digest}; "
                        f"expected {locked['bytes']} bytes sha256={locked['sha256']}"
                    )
    except (tarfile.TarError, OSError) as exc:
        raise SourceError(f"cannot safely read model archive {archive_path}: {exc}") from exc
    if seen != set(expected):
        missing = sorted(set(expected) - seen)
        raise SourceError(f"archive is missing locked files: {missing}")


def resolve_source_root(source_dir: Path, model_id: str) -> Path:
    if not source_dir.is_dir() or source_dir.is_symlink():
        raise SourceError(f"source-dir is not a regular directory: {source_dir}")
    if (source_dir / "model.int8.onnx").is_file():
        return source_dir
    nested = source_dir / model_id
    if nested.is_dir() and not nested.is_symlink() and (nested / "model.int8.onnx").is_file():
        return nested
    raise SourceError(f"could not find model.int8.onnx directly in source-dir or its {model_id!r} child")


def inspect_source_dir(source_dir: Path, lock: dict[str, Any]) -> list[dict[str, Any]]:
    expected = {entry["path"]: entry for entry in lock["expected_files"]}
    found: dict[str, Path] = {}
    allowed_dirs: set[str] = {""}
    for rel in expected:
        parts = PurePosixPath(rel).parts
        for index in range(1, len(parts)):
            allowed_dirs.add(PurePosixPath(*parts[:index]).as_posix())

    for current, directories, filenames in os.walk(source_dir, topdown=True, followlinks=False):
        current_path = Path(current)
        rel_dir = current_path.relative_to(source_dir).as_posix()
        if rel_dir == ".":
            rel_dir = ""
        for name in directories:
            candidate = current_path / name
            rel = (PurePosixPath(rel_dir) / name).as_posix() if rel_dir else name
            if candidate.is_symlink():
                raise SourceError(f"source-dir contains symlink directory: {candidate}")
            if rel not in allowed_dirs:
                raise SourceError(f"source-dir contains unexpected directory: {rel}")
        for name in filenames:
            candidate = current_path / name
            rel = (PurePosixPath(rel_dir) / name).as_posix() if rel_dir else name
            if candidate.is_symlink() or not candidate.is_file():
                raise SourceError(f"source-dir contains non-regular file: {candidate}")
            if rel not in expected:
                raise SourceError(f"source-dir contains unexpected file: {rel}")
            found[rel] = candidate

    if set(found) != set(expected):
        raise SourceError(f"source-dir file set mismatch; missing={sorted(set(expected) - set(found))}")
    result: list[dict[str, Any]] = []
    for rel in sorted(expected):
        size, digest = sha256_file(found[rel])
        entry = expected[rel]
        if size != entry["bytes"] or digest != entry["sha256"]:
            raise SourceError(
                f"source-dir file mismatch for {rel}: got {size} bytes sha256={digest}; "
                f"expected {entry['bytes']} bytes sha256={entry['sha256']}"
            )
        result.append({"source": found[rel], "path": rel, "bytes": size, "sha256": digest, "lock": entry})
    return result


def inspect_target(target: Path, lock: dict[str, Any]) -> list[dict[str, Any]] | None:
    if not target.exists():
        return None
    if not target.is_dir() or target.is_symlink():
        raise SourceError(f"output target exists but is not a regular directory: {target}")
    return inspect_source_dir(target, lock)


def set_tree_read_only(root: Path) -> None:
    for current, directories, filenames in os.walk(root, topdown=False, followlinks=False):
        current_path = Path(current)
        for name in filenames:
            path = current_path / name
            os.chmod(path, stat.S_IREAD)
        for name in directories:
            path = current_path / name
            os.chmod(path, stat.S_IREAD | stat.S_IEXEC)
        os.chmod(current_path, stat.S_IREAD | stat.S_IEXEC)


def make_tree_writable(root: Path) -> None:
    if not root.exists():
        return
    for current, directories, filenames in os.walk(root, topdown=False, followlinks=False):
        current_path = Path(current)
        for name in filenames:
            try:
                os.chmod(current_path / name, stat.S_IWRITE | stat.S_IREAD)
            except OSError:
                pass
        for name in directories:
            try:
                os.chmod(current_path / name, stat.S_IWRITE | stat.S_IREAD | stat.S_IEXEC)
            except OSError:
                pass
        try:
            os.chmod(current_path, stat.S_IWRITE | stat.S_IREAD | stat.S_IEXEC)
        except OSError:
            pass


def atomic_write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile("wb", delete=False, dir=path.parent, prefix=f".{path.name}.", suffix=".tmp") as stream:
            temporary = Path(stream.name)
            stream.write(json_bytes(value))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def download_archive(lock: dict[str, Any], cache_dir: Path) -> Path:
    release = lock["official_release"]
    cache_dir.mkdir(parents=True, exist_ok=True)
    target = cache_dir / release["filename"]
    if target.exists():
        check_archive(target, lock)
        return target
    temporary = cache_dir / f".{release['filename']}.partial"
    if temporary.exists():
        temporary.unlink()
    request = urllib.request.Request(release["download_url"], headers={"User-Agent": "ASR-Accelerator-model-freezer/1"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response, temporary.open("xb") as output:
            final_url = urllib.parse.urlparse(response.geturl())
            if final_url.scheme != "https":
                raise SourceError(f"release download redirected to non-HTTPS URL: {response.geturl()}")
            content_length = response.headers.get("Content-Length")
            if content_length is not None and int(content_length) != release["archive_bytes"]:
                raise SourceError(f"download Content-Length is {content_length}; expected {release['archive_bytes']}")
            total = 0
            while True:
                block = response.read(1024 * 1024)
                if not block:
                    break
                total += len(block)
                if total > release["archive_bytes"]:
                    raise SourceError(f"download exceeded locked size {release['archive_bytes']} bytes")
                output.write(block)
        check_archive(temporary, lock)
        os.replace(temporary, target)
    except Exception:
        if temporary.exists():
            temporary.unlink()
        raise
    return target


def create_manifest(
    lock: dict[str, Any],
    lock_path: Path,
    target: Path,
    mode: str,
    input_path: Path | None,
    archive_validation: dict[str, Any],
    source_files: list[dict[str, Any]],
    actual_files: list[dict[str, Any]],
) -> dict[str, Any]:
    lock_bytes = lock_path.read_bytes()
    entries: list[dict[str, Any]] = []
    expected_by_path = {entry["path"]: entry for entry in lock["expected_files"]}
    source_by_path = {entry["path"]: entry for entry in source_files}
    for actual in sorted(actual_files, key=lambda item: item["path"]):
        entry = expected_by_path[actual["path"]]
        source_actual = source_by_path[actual["path"]]
        entries.append(
            {
                "path": (Path(repo_path(target)) / actual["path"]).as_posix(),
                "source_bytes": source_actual["bytes"],
                "source_sha256": source_actual["sha256"],
                "installed_bytes": actual["bytes"],
                "installed_sha256": actual["sha256"],
                "expected_bytes": entry["bytes"],
                "expected_sha256": entry["sha256"],
                "hf_sha256": entry.get("hf_sha256"),
                "hf_blob_id": entry.get("hf_blob_id"),
                "classification": entry["classification"],
                "verification_status": "VERIFIED",
            }
        )
    hf = lock["huggingface_catalog"]
    return {
        "schema_version": 1,
        "model": {
            "model_id": lock["model_id"],
            "model_version": lock["model_version"],
            "original_dir": repo_path(target),
            "huggingface_catalog": {
                "repository": hf["repository"],
                "revision": hf.get("revision"),
                "revision_status": hf["revision_status"],
                "identity_status": hf["identity_status"],
                "identity_scope": hf["identity_scope"],
                "verified_file_count": hf["verified_file_count"],
                "api_evidence_url": hf["api_evidence_url"],
                "api_response_evidence": hf["api_response_evidence"],
                "url": hf["url"],
                "license_declaration": hf["license_declaration"],
                "license_evidence_url": hf["license_evidence_url"],
            },
            "license_notes": lock["license_notes"],
        },
        "source_lock": {"path": repo_path(lock_path), "sha256": sha256_bytes(lock_bytes)},
        "acquisition": {
            "mode": mode,
            "provided_input": repo_path(input_path) if input_path is not None else "downloaded_from_locked_url",
            "official_release": {
                "repository": lock["official_release"]["repository"],
                "tag": lock["official_release"]["tag"],
                "asset_id": lock["official_release"]["asset_id"],
                "filename": lock["official_release"]["filename"],
                "download_url": lock["official_release"]["download_url"],
                "expected_bytes": lock["official_release"]["archive_bytes"],
                "expected_sha256": lock["official_release"]["archive_sha256"],
            },
            "archive_validation": archive_validation,
            "hf_identity": {
                "repository": hf["repository"],
                "revision": hf.get("revision"),
                "revision_status": hf["revision_status"],
                "identity_status": hf["identity_status"],
                "identity_scope": hf["identity_scope"],
                "verified_file_count": hf["verified_file_count"],
                "api_evidence_url": hf["api_evidence_url"],
                "api_response_evidence": hf["api_response_evidence"],
            },
        },
        "files": entries,
        "verification_status": "SOURCE_FILES_VERIFIED",
        "deployable": False,
    }


def prepare_json_temp(path: Path, value: Any, *, allow_replace: bool = False) -> Path | None:
    content = json_bytes(value)
    if path.exists():
        if not path.is_file():
            raise SourceError(f"manifest path is not a regular file: {path}")
        if path.read_bytes() == content:
            return None
        if not allow_replace:
            raise SourceError(f"manifest already exists with different content; refusing to overwrite: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile("wb", delete=False, dir=path.parent, prefix=f".{path.name}.", suffix=".tmp") as stream:
            temporary = Path(stream.name)
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        return temporary
    except Exception:
        if temporary is not None and temporary.exists():
            temporary.unlink()
        raise


def commit_json_temp(path: Path, temporary: Path | None) -> None:
    if temporary is not None:
        os.replace(temporary, path)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-lock", type=Path, default=DEFAULT_LOCK, help="fixed source lock JSON")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--archive", type=Path, help="previously downloaded locked release archive")
    source.add_argument("--source-dir", type=Path, help="already extracted model directory (checked file-by-file)")
    source.add_argument("--download", action="store_true", help="download the locked official GitHub release asset")
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE, help="download cache used with --download")
    parser.add_argument("--output-dir", type=Path, required=True, help="must be model/original/<model-id>")
    parser.add_argument("--manifest-out", type=Path, default=DEFAULT_MANIFEST, help="small verification manifest output")
    parser.add_argument("--refresh-manifest", action="store_true", help="refresh a conflicting manifest only after existing target files verify byte-identical")
    return parser.parse_args(argv)


def run(args: argparse.Namespace) -> dict[str, Any]:
    lock_path = args.source_lock.resolve()
    lock = load_lock(lock_path)
    target = args.output_dir.resolve()
    expected_target = (REPO_ROOT / "model" / "original" / lock["model_id"]).resolve()
    if target != expected_target:
        raise SourceError(f"output-dir must be the locked model destination {expected_target}")

    archive_path: Path | None = None
    source_path: Path | None = None
    mode = "source_dir"
    archive_validation: dict[str, Any]
    stage_parent = target.parent
    stage_parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=f".{target.name}.staging-", dir=stage_parent))
    installed = False
    manifest_temporary: Path | None = None
    manifest_path = args.manifest_out.resolve()
    try:
        if args.download:
            mode = "download"
            archive_path = download_archive(lock, args.cache_dir.resolve())
            archive_size, archive_hash = check_archive(archive_path, lock)
        elif args.archive is not None:
            mode = "archive"
            archive_path = args.archive.resolve()
            archive_size, archive_hash = check_archive(archive_path, lock)
        else:
            source_path = resolve_source_root(args.source_dir.resolve(), lock["model_id"])
            archive_size = None
            archive_hash = None

        if archive_path is not None:
            safe_extract_archive(archive_path, stage, lock)
            archive_validation = {
                "status": "VERIFIED",
                "expected_bytes": lock["official_release"]["archive_bytes"],
                "expected_sha256": lock["official_release"]["archive_sha256"],
                "actual_bytes": archive_size,
                "actual_sha256": archive_hash,
            }
            validated_files = inspect_source_dir(stage, lock)
            input_path = archive_path
        else:
            assert source_path is not None
            validated_files = inspect_source_dir(source_path, lock)
            archive_validation = {
                "status": "NOT_PROVIDED",
                "expected_bytes": lock["official_release"]["archive_bytes"],
                "expected_sha256": lock["official_release"]["archive_sha256"],
                "actual_bytes": None,
                "actual_sha256": None,
            }
            input_path = source_path

        existing_files = inspect_target(target, lock)
        if existing_files is None:
            if source_path is not None:
                for item in validated_files:
                    rel = PurePosixPath(item["path"])
                    destination = stage.joinpath(*rel.parts)
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(item["source"], destination)
            # Re-hash staged bytes immediately before the directory is made immutable.
            staged_files = inspect_source_dir(stage, lock)
            actual_files = [{k: v for k, v in item.items() if k != "source" and k != "lock"} for item in staged_files]
            manifest = create_manifest(lock, lock_path, target, mode, input_path, archive_validation, validated_files, actual_files)
            manifest_temporary = prepare_json_temp(manifest_path, manifest)
            set_tree_read_only(stage)
            os.replace(stage, target)
            installed = True
            try:
                commit_json_temp(manifest_path, manifest_temporary)
                manifest_temporary = None
            except Exception:
                make_tree_writable(target)
                shutil.rmtree(target)
                installed = False
                raise
        else:
            existing_by_path = {item["path"]: item for item in existing_files}
            input_by_path = {item["path"]: item for item in validated_files}
            for rel in existing_by_path:
                if (existing_by_path[rel]["bytes"], existing_by_path[rel]["sha256"]) != (
                    input_by_path[rel]["bytes"],
                    input_by_path[rel]["sha256"],
                ):
                    raise SourceError(f"existing output differs from supplied verified source at {rel}; refusing to overwrite")
            actual_files = [{k: v for k, v in item.items() if k != "source" and k != "lock"} for item in existing_files]
            manifest = create_manifest(lock, lock_path, target, mode, input_path, archive_validation, validated_files, actual_files)
            manifest_temporary = prepare_json_temp(manifest_path, manifest, allow_replace=args.refresh_manifest)
            commit_json_temp(manifest_path, manifest_temporary)
            manifest_temporary = None
        return manifest
    finally:
        if manifest_temporary is not None and manifest_temporary.exists():
            manifest_temporary.unlink()
        if installed and not manifest_path.exists():
            # A failed manifest commit must not leave the model directory published alone.
            make_tree_writable(target)
            shutil.rmtree(target, ignore_errors=True)
        if stage.exists():
            make_tree_writable(stage)
            shutil.rmtree(stage, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        manifest = run(args)
    except (SourceError, OSError, ValueError, tarfile.TarError, urllib.error.URLError) as exc:
        print(f"freeze_sources: ERROR: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"status": manifest["verification_status"], "manifest": repo_path(args.manifest_out), "files": len(manifest["files"]), "archive_validation": manifest["acquisition"]["archive_validation"]["status"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
