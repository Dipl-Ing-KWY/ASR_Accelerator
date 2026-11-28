"""Independent asset/profile verifier for frozen P9-T01 host candidates."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any


EXPECTED_SHERPA = "1.12.40"
EXPECTED_ORT = "1.24.4"
EXPECTED_PROVIDER = "cpu"
REQUIRED_ROLES = ("model", "tokens", "lexicon")


class ProfileFailure(AssertionError):
    pass


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _load(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ProfileFailure(f"cannot load JSON {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ProfileFailure(f"JSON root must be an object: {path}")
    return value


def verify_profile(profile_path: Path, source_lock_path: Path, expected_candidate: str) -> dict[str, Any]:
    profile = _load(profile_path)
    source_lock = _load(source_lock_path)
    if profile.get("schema") != 1:
        raise ProfileFailure("unsupported profile schema")
    if profile.get("candidate") != expected_candidate:
        raise ProfileFailure("candidate identity mismatch")
    if profile.get("deployable") is not False:
        raise ProfileFailure("exploration profile must remain deployable=false")
    if profile.get("sherpa_version") != EXPECTED_SHERPA or profile.get("ort_version") != EXPECTED_ORT:
        raise ProfileFailure("profile runtime version differs from pinned specification")
    if profile.get("provider") != EXPECTED_PROVIDER:
        raise ProfileFailure("profile provider must be CPU")

    lock_digest = sha256(source_lock_path)
    if profile.get("source_lock_sha256") != lock_digest:
        raise ProfileFailure("source lock SHA-256 mismatch")
    source_entries = source_lock.get("model_sources", {})
    profile_sources = profile.get("sources", {})
    if expected_candidate not in source_entries or expected_candidate not in profile_sources:
        raise ProfileFailure("candidate source identity is missing")
    source = source_entries[expected_candidate]
    profile_source = profile_sources[expected_candidate]
    for field in ("repository", "revision", "license"):
        if not source.get(field) or profile_source.get(field) != source[field]:
            raise ProfileFailure(f"source {field} missing or inconsistent for {expected_candidate}")
    if not re.fullmatch(r"[0-9a-fA-F]{40}", str(source.get("revision", ""))):
        raise ProfileFailure("source revision is not a full commit hash")

    profile_files = profile.get("files", {})
    profile_root = profile_path.parent.resolve()
    checked: list[dict[str, str]] = []

    def check_file(profile_key: str, source_name: str, source_relative: str) -> None:
        entry = profile_files.get(profile_key)
        if not isinstance(entry, dict):
            raise ProfileFailure(f"profile file role missing: {profile_key}")
        source_manifest = source_entries.get(source_name, {})
        source_digest = source_manifest.get("files", {}).get(source_relative)
        if not source_digest or entry.get("source") != source_name or entry.get("source_path") != source_relative:
            raise ProfileFailure(f"source manifest role mismatch: {profile_key}")
        if entry.get("sha256") != source_digest:
            raise ProfileFailure(f"profile/source manifest hash mismatch: {profile_key}")
        relative_path = Path(str(entry.get("path", "")))
        if relative_path.is_absolute() or ".." in relative_path.parts:
            raise ProfileFailure(f"profile path escapes its bundle: {profile_key}")
        asset = (profile_root / relative_path).resolve()
        if profile_root not in asset.parents:
            raise ProfileFailure(f"profile path escapes its bundle: {profile_key}")
        if not asset.is_file():
            raise ProfileFailure(f"required asset missing: {asset}")
        actual = sha256(asset)
        if actual != entry["sha256"]:
            raise ProfileFailure(f"asset SHA-256 mismatch: {profile_key}")
        checked.append({"role": profile_key, "path": str(asset), "sha256": actual})

    roles = source.get("roles", {})
    for role in REQUIRED_ROLES:
        relative = roles.get(role)
        if not relative:
            raise ProfileFailure(f"source manifest role missing: {role}")
        check_file(role, expected_candidate, relative)

    rules = source_lock.get("rules", {})
    rule_source_name = rules.get("source")
    rule_source = source_entries.get(rule_source_name, {})
    rule_files = rules.get("files", [])
    if not rule_source_name or not rule_files:
        raise ProfileFailure("normalization rule source/files are missing")
    if profile.get("frontend", {}).get("rules_order") != [f"rule_{i}" for i in range(len(rule_files))]:
        raise ProfileFailure("profile rule order is missing or inconsistent")
    for index, relative in enumerate(rule_files):
        rule_entry = profile_files.get(f"rule_{index}")
        if not isinstance(rule_entry, dict):
            raise ProfileFailure(f"profile rule missing: rule_{index}")
        if relative not in rule_source.get("files", {}):
            raise ProfileFailure(f"rule is absent from source lock: {relative}")
        check_file(f"rule_{index}", rule_source_name, relative)

    return {
        "candidate": expected_candidate,
        "status": "PASS",
        "deployable": False,
        "profile_sha256": sha256(profile_path),
        "source_lock_sha256": lock_digest,
        "assets": checked,
    }


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", type=Path, required=True)
    parser.add_argument("--source-lock", type=Path, required=True)
    parser.add_argument("--candidate", required=True)
    args = parser.parse_args()
    print(json.dumps(verify_profile(args.profile, args.source_lock, args.candidate), indent=2))
