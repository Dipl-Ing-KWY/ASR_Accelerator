"""Strict offline bundle validation and launcher for the Windows x64 replay."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import stat
import struct
import subprocess
import sys
from typing import Any


FEATURE = {
    "sample_rate_hz": 16000,
    "feature_dim": 80,
    "sample_format": "f32le",
    "fbank_owner": "sherpa",
}
RUNTIME = {
    "ort_version": "1.24.4",
    "ort_api_version": 24,
    "sherpa_version": "1.12.40",
    "sherpa_commit": "d795ccd164bd2360ffda6c3431b1316e2c898be2",
    "compiler": "clang",
    "compiler_version": "22.1.8",
    "custom_domain": "asr.test.hal",
    "custom_version": 1,
}

FILE_PATHS = (
    "models/original.onnx",
    "models/fixed.onnx",
    "models/tokens.txt",
    "reference/manifest.json",
    "reference/projection_config.json",
    "reference/out/schedule.json",
    "reference/ffn3/schedule.json",
    "reference/hal_projection_tables.inc",
    "reference/host_projection_codec.inc",
    "reference/fixed_projection_op_shapes.inc",
    "runtime/asr-sherpa-file.exe",
    "runtime/onnxruntime.dll",
    "runtime/onnxruntime_providers_shared.dll",
)
_EXPECTED_DIRS = {
    "models", "reference", "reference/out", "reference/ffn3", "runtime"
}
_ALLOWED_ENTRIES = _EXPECTED_DIRS | {"manifest.json", *FILE_PATHS}
_MANIFEST_KEYS = {
    "schema_version", "kind", "deployable", "target", "feature", "runtime", "files"
}
_HEX64 = re.compile(r"[0-9a-f]{64}\Z")


class BundleError(ValueError):
    """Raised when a bundle does not match the frozen offline contract."""


@dataclass(frozen=True)
class Bundle:
    mode: str
    model: Path
    tokens: Path
    executable: Path
    runtime_dir: Path


def _fail(message: str) -> None:
    raise BundleError(message)


def _pairs_no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            _fail(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _bad_constant(value: str) -> None:
    _fail(f"invalid JSON constant: {value}")


def _is_reparse(info: os.stat_result) -> bool:
    attrs = getattr(info, "st_file_attributes", 0)
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    return bool(attrs & reparse_flag)


def _reject_reparse_components(path: Path) -> None:
    """Reject links/junctions in the supplied absolute root path."""
    current = Path(path.anchor)
    for part in path.parts[1:]:
        current = current / part
        try:
            info = current.lstat()
        except OSError as exc:
            _fail(f"cannot inspect bundle path component {current}: {exc}")
        if current.is_symlink() or _is_reparse(info):
            _fail(f"reparse point is not allowed: {current}")


def _inventory(root: Path) -> None:
    actual_files: set[str] = set()
    actual_dirs: set[str] = set()
    pending = [root]
    while pending:
        directory = pending.pop()
        try:
            entries = list(os.scandir(directory))
        except OSError as exc:
            _fail(f"cannot enumerate bundle directory {directory}: {exc}")
        for entry in entries:
            path = Path(entry.path)
            rel = path.relative_to(root).as_posix()
            if rel not in _ALLOWED_ENTRIES:
                _fail(f"unexpected bundle entry: {rel}")
            try:
                info = entry.stat(follow_symlinks=False)
            except OSError as exc:
                _fail(f"cannot inspect bundle entry {rel}: {exc}")
            if entry.is_symlink() or _is_reparse(info):
                _fail(f"reparse point is not allowed: {rel}")
            if entry.is_dir(follow_symlinks=False):
                actual_dirs.add(rel)
                pending.append(path)
            elif entry.is_file(follow_symlinks=False):
                actual_files.add(rel)
            else:
                _fail(f"non-regular bundle entry is not allowed: {rel}")
    expected_files = {"manifest.json", *FILE_PATHS}
    if actual_files != expected_files:
        missing = sorted(expected_files - actual_files)
        extra = sorted(actual_files - expected_files)
        _fail(f"bundle inventory mismatch (missing={missing}, extra={extra})")
    if actual_dirs != _EXPECTED_DIRS:
        _fail("bundle directory inventory mismatch")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as source:
            for block in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(block)
    except OSError as exc:
        _fail(f"cannot read bundle file {path}: {exc}")
    return digest.hexdigest()


def _check_host() -> None:
    if (os.name != "nt" or struct.calcsize("P") != 8 or
            sys.byteorder != "little" or platform.machine().lower() not in
            ("amd64", "x86_64", "x64")):
        _fail("bundle target windows-x64 requires a little-endian 64-bit Windows host")


def load_bundle(root: str | os.PathLike[str], manifest_sha256: str,
                mode: str) -> Bundle:
    """Validate the complete allowlisted bundle and select the mode's model."""
    if mode not in ("CPU_ONLY", "OFFLINE_FIXED"):
        _fail(f"unsupported mode: {mode!r}")
    if not isinstance(manifest_sha256, str) or not _HEX64.fullmatch(manifest_sha256):
        _fail("manifest_sha256 must be 64 lowercase hexadecimal characters")
    _check_host()
    supplied = Path(root).absolute()
    _reject_reparse_components(supplied)
    if not supplied.is_dir():
        _fail("bundle root is not a directory")
    bundle_root = supplied.resolve(strict=True)
    _inventory(bundle_root)

    manifest_path = bundle_root / "manifest.json"
    try:
        manifest_bytes = manifest_path.read_bytes()
    except OSError as exc:
        _fail(f"cannot read manifest: {exc}")
    if hashlib.sha256(manifest_bytes).hexdigest() != manifest_sha256:
        _fail("manifest SHA-256 does not match the external trust anchor")
    try:
        manifest = json.loads(
            manifest_bytes,
            object_pairs_hook=_pairs_no_duplicates,
            parse_constant=_bad_constant,
        )
    except BundleError:
        raise
    except (OSError, UnicodeError, ValueError, RecursionError) as exc:
        _fail(f"invalid manifest JSON: {exc}")
    if not isinstance(manifest, dict) or set(manifest) != _MANIFEST_KEYS:
        _fail("manifest fields do not match schema v1")
    if type(manifest["schema_version"]) is not int or manifest["schema_version"] != 1:
        _fail("unsupported manifest schema_version")
    if manifest["kind"] != "asr_ps_offline" or type(manifest["kind"]) is not str:
        _fail("unsupported manifest kind")
    if type(manifest["deployable"]) is not bool or manifest["deployable"] is not False:
        _fail("offline reference manifest must set deployable=false")
    if manifest["target"] != "windows-x64" or type(manifest["target"]) is not str:
        _fail("unsupported manifest target")
    if manifest["feature"] != FEATURE or type(manifest["feature"]) is not dict:
        _fail("feature contract mismatch")
    if any(type(value) is not type(FEATURE[key]) for key, value in manifest["feature"].items()):
        _fail("feature contract has invalid value types")
    if manifest["runtime"] != RUNTIME or type(manifest["runtime"]) is not dict:
        _fail("runtime ABI/version contract mismatch")
    if any(type(value) is not type(RUNTIME[key]) for key, value in manifest["runtime"].items()):
        _fail("runtime contract has invalid value types")

    files = manifest["files"]
    if not isinstance(files, dict) or set(files) != set(FILE_PATHS):
        _fail("manifest file set does not match the fixed inventory")
    for rel in FILE_PATHS:
        record = files[rel]
        if not isinstance(record, dict) or set(record) != {"bytes", "sha256"}:
            _fail(f"invalid file record: {rel}")
        size = record["bytes"]
        digest = record["sha256"]
        if type(size) is not int or size <= 0:
            _fail(f"invalid byte count: {rel}")
        if not isinstance(digest, str) or not _HEX64.fullmatch(digest):
            _fail(f"invalid SHA-256: {rel}")
        path = bundle_root / Path(rel)
        try:
            actual_size = path.stat(follow_symlinks=False).st_size
        except OSError as exc:
            _fail(f"cannot stat bundle file {rel}: {exc}")
        if actual_size != size or _sha256(path) != digest:
            _fail(f"bundle file integrity mismatch: {rel}")

    model_rel = "models/original.onnx" if mode == "CPU_ONLY" else "models/fixed.onnx"
    return Bundle(
        mode=mode,
        model=(bundle_root / model_rel).resolve(strict=True),
        tokens=(bundle_root / "models/tokens.txt").resolve(strict=True),
        executable=(bundle_root / "runtime/asr-sherpa-file.exe").resolve(strict=True),
        runtime_dir=(bundle_root / "runtime").resolve(strict=True),
    )


def _system_directory_environment(runtime_dir: Path) -> dict[str, str]:
    import ctypes
    from ctypes import wintypes

    system = ctypes.WinDLL("kernel32", use_last_error=True)

    def directory(function) -> str:
        function.argtypes = (wintypes.LPWSTR, wintypes.UINT)
        function.restype = wintypes.UINT
        buffer = ctypes.create_unicode_buffer(32768)
        length = function(buffer, len(buffer))
        if not 0 < length < len(buffer):
            _fail("cannot obtain the Windows system directory")
        return buffer.value

    system_root = directory(system.GetSystemWindowsDirectoryW)
    system32 = directory(system.GetSystemDirectoryW)
    return {
        "SystemRoot": system_root,
        "WINDIR": system_root,
        "PATH": os.pathsep.join((str(runtime_dir), str(system32))),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--mode", required=True)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--wave", type=Path)
    action.add_argument("--stdin", action="store_true",
                         help="stream raw f32le audio from inherited stdin")
    action.add_argument("--validate-only", action="store_true")
    args = parser.parse_args(argv)
    try:
        bundle = load_bundle(args.bundle, args.manifest_sha256, args.mode)
        if args.validate_only:
            print("PASS bundle validation")
            return 0
        if args.stdin:
            wave_arg = "-"
        else:
            wave = args.wave.absolute().resolve(strict=True)
            if not wave.is_file():
                _fail("wave input is not a regular file")
            wave_arg = str(wave)
        command = [str(bundle.executable), bundle.mode, str(bundle.model),
                   str(bundle.tokens), wave_arg]
        result = subprocess.run(command, executable=str(bundle.executable),
                                shell=False, cwd=str(bundle.runtime_dir),
                                env=_system_directory_environment(bundle.runtime_dir),
                                check=False)
        return result.returncode
    except (BundleError, OSError, subprocess.SubprocessError) as exc:
        print(f"bundle_loader: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
