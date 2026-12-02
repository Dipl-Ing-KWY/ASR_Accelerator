"""Run the frozen tts_demo CLI against raw text inputs and save full evidence."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from oracle import OracleFailure, read_jsonl, validate_rejection, validate_success_run


ROOT = Path(__file__).resolve().parents[3]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def make_cases() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = [
        {"id": "positive-typical", "raw": "你好。".encode("utf-8"), "success": True},
        {"id": "positive-numeric-date", "raw": "今天是2026年11月27日。".encode("utf-8"), "success": True},
        {"id": "negative-symbol-oov", "raw": "你好#$|世界".encode("utf-8"),
         "codes": ["UNSUPPORTED_PRONUNCIATION"]},
        {"id": "negative-late-unsupported-marker", "raw": "你好。#$|世界".encode("utf-8"),
         "codes": ["UNSUPPORTED_PRONUNCIATION"]},
        {"id": "negative-late-oov-after-valid-segment",
         "raw": ("你好。" * 14 + "\U0010ffff").encode("utf-8"),
         "codes": ["UNSUPPORTED_PRONUNCIATION"]},
        {"id": "negative-empty", "raw": b"", "codes": ["INVALID_TEXT"]},
        {"id": "negative-nul", "raw": "你好\x00世界".encode("utf-8"), "codes": ["INVALID_TEXT"]},
        {"id": "negative-control", "raw": "你好\n世界".encode("utf-8"), "codes": ["INVALID_TEXT"]},
        {"id": "negative-invalid-truncated-utf8", "raw": bytes.fromhex("e4bda0e5a5"),
         "codes": ["INVALID_TEXT"]},
        {"id": "negative-invalid-overlong-utf8", "raw": bytes.fromhex("c0af"),
         "codes": ["INVALID_TEXT"]},
        {"id": "negative-201-scalars", "raw": "一".encode("utf-8") * 201,
         "codes": ["TEXT_TOO_LARGE"]},
        {"id": "negative-byte-guard", "raw": b"x" * 1025, "codes": ["TEXT_TOO_LARGE"]},
    ]
    return cases


def altered_profile_cases(profile_path: Path) -> list[dict[str, Any]]:
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    variants = []
    for case_id, edit in (
        ("negative-wrong-asset-hash", lambda data: data["files"]["model"].update(sha256="0" * 64)),
        ("negative-fractional-threads", lambda data: data.update(threads=1.5)),
        ("negative-fractional-speaker", lambda data: data.update(speaker=0.5)),
    ):
        variant = json.loads(json.dumps(profile))
        edit(variant)
        variants.append({
            "id": case_id, "raw": "你好。".encode("utf-8"),
            "profile": variant, "codes": ["MODEL_INVALID"],
        })
    return variants


def run_case(binary: Path, profile: Path, case: dict[str, Any], evidence_dir: Path,
             source_head: str) -> dict[str, Any]:
    case_dir = evidence_dir / case["id"]
    case_dir.mkdir(parents=True, exist_ok=False)
    input_path = case_dir / "input.raw"
    input_path.write_bytes(case["raw"])
    output_dir = case_dir / "output"
    invocation_profile = profile
    temporary_profile: Path | None = None
    if "profile" in case:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", suffix=".json", prefix="tts-negative-",
            dir=profile.parent, delete=False,
        ) as temporary:
            temporary.write(json.dumps(case["profile"], ensure_ascii=False, indent=2) + "\n")
            temporary_profile = Path(temporary.name)
        invocation_profile = temporary_profile
        shutil.copyfile(temporary_profile, case_dir / "mutated-profile.json")

    binary_hash_before = sha256(binary)
    profile_hash = sha256(invocation_profile)
    command = [
        str(binary.resolve()), "--profile", str(invocation_profile.resolve()),
        "--text-file", str(input_path.resolve()), "--output", str(output_dir.resolve()),
    ]
    proc = subprocess.run(command, cwd=binary.parent, capture_output=True, check=False)
    (case_dir / "stdout.jsonl").write_bytes(proc.stdout)
    (case_dir / "stderr.bin").write_bytes(proc.stderr)
    binary_hash_after = sha256(binary)
    if temporary_profile is not None:
        temporary_profile.unlink(missing_ok=True)

    row: dict[str, Any] = {
        "case": case["id"],
        "source_head": source_head,
        "binary": str(binary.resolve()),
        "binary_sha256_before": binary_hash_before,
        "binary_sha256_after": binary_hash_after,
        "profile": str(invocation_profile.resolve()),
        "profile_sha256": profile_hash,
        "input_sha256": hashlib.sha256(case["raw"]).hexdigest(),
        "command": command,
        "cwd": str(binary.parent.resolve()),
        "exit_code": proc.returncode,
        "evidence_dir": str(case_dir.resolve()),
    }
    if temporary_profile is not None:
        row["profile_evidence"] = str((case_dir / "mutated-profile.json").resolve())
    if binary_hash_before != binary_hash_after:
        raise OracleFailure("binary changed while test was executing")

    events_path = case_dir / "stdout.jsonl"
    events = read_jsonl(events_path) if proc.stdout.strip() else []
    try:
        if case.get("success"):
            if proc.returncode != 0:
                raise OracleFailure(f"positive case {case['id']} exited {proc.returncode}")
            row["oracle"] = validate_success_run(events, case["raw"], output_dir)
        else:
            errors = [event for event in events if event.get("event") == "error"]
            if len(errors) != 1 or errors[0].get("code") not in case["codes"]:
                raise OracleFailure(f"case {case['id']} emitted unexpected error event: {errors!r}")
            validate_rejection(
                events, output_dir, errors[0]["code"], onnx_run_delta=None,
                generate_is_only_run_entry=True,
            )
            if proc.returncode == 0:
                raise OracleFailure(f"negative case {case['id']} returned success")
            row["error"] = errors[0]
        row["status"] = "PASS"
    except OracleFailure as exc:
        row["status"] = "FAIL"
        row["reason"] = str(exc)
    write_json(case_dir / "result.json", row)
    return row


def run_profile(binary: Path, profile: Path, evidence_dir: Path, source_head: str,
                positive_only: bool = False) -> list[dict[str, Any]]:
    profile = profile.resolve()
    evidence_dir.mkdir(parents=True, exist_ok=False)
    rows = []
    cases = make_cases()
    if positive_only:
        cases = [case for case in cases if case.get("success")]
    for case in cases:
        rows.append(run_case(binary, profile, case, evidence_dir, source_head))
    if not positive_only:
        for case in altered_profile_cases(profile):
            rows.append(run_case(binary, profile, case, evidence_dir, source_head))
    summary = {
        "binary": str(binary.resolve()),
        "binary_sha256": sha256(binary),
        "profile": str(profile),
        "profile_sha256": sha256(profile),
        "source_head": source_head,
        "run_scope": "positive-exploration-only" if positive_only else "full-cli-acceptance",
        "case_count": len(rows),
        "passed": sum(row["status"] == "PASS" for row in rows),
        "cases": rows,
    }
    write_json(evidence_dir / "summary.json", summary)
    return rows


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--profile", type=Path, required=True)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument("--source-head", required=True)
    parser.add_argument("--positive-only", action="store_true",
                        help="run typical/numeric positive cases only; exploratory, not acceptance")
    args = parser.parse_args()
    binary = args.binary.resolve()
    profile = args.profile.resolve()
    evidence = args.evidence_dir.resolve()
    if not binary.is_file() or not profile.is_file():
        parser.error("binary and profile must be existing files")
    if evidence.exists():
        parser.error("evidence-dir must be a new path")
    try:
        rows = run_profile(binary, profile, evidence, args.source_head, args.positive_only)
    except (OSError, OracleFailure, json.JSONDecodeError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    failures = [row for row in rows if row["status"] != "PASS"]
    if failures:
        print(f"FAIL: {len(failures)}/{len(rows)} cases; summary={evidence / 'summary.json'}")
        return 1
    print(f"PASS: {len(rows)} cases; summary={evidence / 'summary.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
