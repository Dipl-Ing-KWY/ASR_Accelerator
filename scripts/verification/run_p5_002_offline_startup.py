#!/usr/bin/env python3
"""Replay both validated Windows startup modes on locked speech."""

import argparse
import json
from pathlib import Path
import sys

from run_p2_004_mic_capture_facts import ROOT, record_step, sha256


LOADER = ROOT / "ps/app/runtime/bundle_loader.py"
SPEECH_LOCK = ROOT / "reports/P2-004/20261125-mic-ps-speech-smoke/raw/results.json"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--staging-run", type=Path, required=True)
    parser.add_argument("--speech-run", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    staging, speech, out = (path.resolve() for path in (args.staging_run, args.speech_run, args.output_dir))
    if ROOT / "build" not in out.parents:
        parser.error("output-dir must be under project build/")
    bundle = staging / "bundle"
    manifest = bundle / "manifest.json"
    anchor = (staging / "manifest.sha256").read_text(encoding="ascii").strip()
    lock = json.loads(SPEECH_LOCK.read_bytes())
    waves = []
    for i, entry in enumerate(lock["results"], 1):
        wave = speech / f"sample-{i}/replay.f32le"
        if sha256(wave) != entry["f32_sha256"]:
            raise ValueError(f"unexpected locked waveform: {wave}")
        waves.append((wave, entry["replay"], entry["f32_sha256"]))
    out.mkdir(parents=True, exist_ok=False)
    evidence = {"scope": "P5-002 Windows PS-only startup", "deployable": False, "steps": [],
                "manifest_sha256": sha256(manifest), "external_manifest_sha256": anchor,
                "inputs": {str(p): sha256(p) for p in (LOADER, SPEECH_LOCK, Path(__file__).resolve())},
                "waves": {str(wave): digest for wave, _, digest in waves}}
    base = [sys.executable, LOADER, "--bundle", bundle, "--manifest-sha256", anchor, "--mode"]
    passed = True
    for mode in ("CPU_ONLY", "OFFLINE_FIXED"):
        for i, (wave, expected, _) in enumerate(waves, 1):
            name = f"{mode.lower()}_{i}"
            ok = record_step(out, evidence, name, [*base, mode, "--wave", wave], "PASS sherpa file")
            lines = (out / f"{name}.log").read_text(encoding="utf-8").splitlines()
            match = (f"transcript={expected['text']}" in lines and
                     f"decode_calls={expected['decode_steps']}" in lines)
            evidence["steps"][-1]["matches_locked_transcript_and_count"] = match
            passed = passed and ok and match
    evidence["status"] = "PASS" if passed else "FAIL"
    (out / "results.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
