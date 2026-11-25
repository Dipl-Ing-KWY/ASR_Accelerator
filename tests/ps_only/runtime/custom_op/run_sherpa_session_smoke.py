"""Compare the fixed P1-003 probe against an independent M3 streaming run."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[4]
GRAPH_BUILDER = Path(__file__).with_name("make_sherpa_probe.py").resolve()


def file_record(path):
    with path.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    return {"path": str(path), "sha256": digest}


def validate(args, record, raw):
    lock_path = ROOT / "configs/model_preparation/fixed_source.json"
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    expected = {item["path"]: item["sha256"] for item in lock["expected_files"]}
    paths = [args.model_dir / name for name in ("model.int8.onnx", "tokens.txt", "test_wavs/0.wav")]
    model, tokens, audio = paths
    for path in paths:
        name = path.relative_to(args.model_dir).as_posix()
        item = file_record(path)
        if item["sha256"] != expected[name]:
            raise ValueError(f"source SHA-256 mismatch: {name}")
        record["inputs"][name] = item
    golden = json.loads(args.golden.read_text(encoding="utf-8"))
    if (golden["trace_status"] != "PASS" or golden["real_audio"]["file_sha256"] != expected["test_wavs/0.wav"]
            or golden["source"]["model"]["sha256"] != expected["model.int8.onnx"]
            or golden["source"]["tokens"]["sha256"] != expected["tokens.txt"]):
        raise ValueError("M3 golden does not bind the fixed model and WAV")

    env = dict(os.environ, ASR_POC_TRACE="1")

    def execute(name, *argv):
        command = [str(part) for part in argv]
        completed = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, timeout=120)
        (raw / f"{name}.stdout.txt").write_bytes(completed.stdout)
        (raw / f"{name}.stderr.txt").write_bytes(completed.stderr)
        result = {"argv": command, "exit_code": completed.returncode}
        record["steps"][name] = result
        return completed, result

    probe = raw / "sherpa_probe.onnx"
    generated, _ = execute("generate_probe", sys.executable, GRAPH_BUILDER, model, probe)
    generated.check_returncode()
    record["probe"] = file_record(probe)
    if file_record(model)["sha256"] != expected["model.int8.onnx"]:
        raise ValueError("probe generation changed the fixed model")

    reference_text = golden["main_trace"]["sherpa_original_result"]["text"]
    reference_calls = golden["main_trace"]["graph_call_count"]
    if not reference_text or reference_calls <= 0:
        raise ValueError("M3 golden is missing reference transcript or call count")
    cases = [("original", args.runner, model, False), ("custom_graph", args.runner, probe, True)]
    if args.unpatched_runner:
        cases.append(("unpatched_original", args.unpatched_runner, model, False))
    for name, runner, model_path, exercise_op in cases:
        completed, result = execute(name, runner, model_path, tokens, audio)
        completed.check_returncode()
        fields = dict(line.split("=", 1) for line in completed.stdout.decode("utf-8").splitlines() if "=" in line)
        trace = re.findall(rb"^ASR_POC AddOne compute=(\d+)\r?$", completed.stderr, re.MULTILINE)
        observed = [int(count) for count in trace]
        result.update(transcript=fields["transcript"], decode_calls=int(fields["decode_calls"]), add_one_calls=observed)
        wanted = list(range(1, reference_calls + 1)) if exercise_op else []
        if (result["transcript"] != reference_text or result["decode_calls"] != reference_calls or observed != wanted):
            raise ValueError(f"streaming result or AddOne call count mismatch: {name}")

    if args.unpatched_runner:
        completed, result = execute("missing_registration", args.unpatched_runner, probe, tokens, audio)
        if completed.returncode == 0:
            raise ValueError("the unpatched runner unexpectedly accepted the custom graph")
        result["registration_diagnostic_observed"] = b"AddOne" in completed.stderr and b"registered" in completed.stderr


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("runner", "model-dir", "golden", "output-dir"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    parser.add_argument("--unpatched-runner", type=Path)
    args = parser.parse_args()
    for name in ("runner", "model_dir", "golden", "unpatched_runner"):
        path = getattr(args, name)
        if path is not None:
            setattr(args, name, path.resolve(strict=True))
    args.output_dir = args.output_dir.resolve()
    args.output_dir.mkdir(parents=True, exist_ok=False)
    raw = args.output_dir / "raw"
    raw.mkdir()
    record = {"status": "FAIL", "deployable": False, "test_id": "T-RUNTIME-01",
              "submodule_ids": ["M4.S02", "M4.S05"],
              "requirement_ids": ["M04-IF-001", "M04-IF-002", "M04-TM-001"],
              "argv": sys.argv, "python": sys.version, "inputs": {}, "steps": {}}
    try:
        record["golden"] = file_record(args.golden)
        record["runner_files"] = [file_record(path) for path in (args.runner, *sorted(args.runner.parent.glob("*.dll")))]
        if args.unpatched_runner:
            record["unpatched_runner"] = file_record(args.unpatched_runner)
        validate(args, record, raw)
        record["status"] = "PASS"
    except (KeyError, OSError, ValueError, subprocess.SubprocessError) as exc:
        record["error"] = str(exc)
        print(exc, file=sys.stderr)
    finally:
        record["exit_code"] = 0 if record["status"] == "PASS" else 1
        (args.output_dir / "manifest.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{record['status']}: {args.output_dir / 'manifest.json'}")
    return record["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
