"""Verify the pinned TTS source files and stage one CPU-only candidate profile."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[2]
LOCK = ROOT / "model/metadata/tts/candidate_sources.json"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def asset(cache, name, candidate, relative, download):
    path = cache / name / relative
    expected = candidate["files"][relative]
    if download and not path.is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        url = f"https://huggingface.co/{candidate['repository']}/resolve/{candidate['revision']}/{relative}"
        with tempfile.TemporaryDirectory(dir=path.parent) as temp:
            staged = Path(temp) / "download"
            with urlopen(url, timeout=120) as response, staged.open("wb") as output:
                shutil.copyfileobj(response, output)
            if digest(staged) != expected:
                raise ValueError(f"download checksum mismatch: {relative}")
            staged.replace(path)
    if not path.is_file() or digest(path) != expected:
        raise ValueError(f"missing or invalid SHA-256: {path}")
    return path


def stage(args, lock):
    sources = lock["model_sources"]
    model = sources[args.candidate]
    rules = lock["rules"]
    inputs = [(role, args.candidate, relative) for role, relative in model["roles"].items()]
    inputs.extend((f"rule_{idx}", rules["source"], relative)
                  for idx, relative in enumerate(rules["files"]))
    identities = {}
    for name in sorted({args.candidate, rules["source"]}):
        source = sources[name]
        identities[name] = {key: source[key] for key in ("repository", "revision", "license")}
    resolved = [(role, name, relative, asset(args.cache, name, sources[name], relative, args.download))
                for role, name, relative in inputs]
    # Keep optional source evidence in the source cache, outside the runtime package.
    if args.download:
        for relative in model["files"]:
            asset(args.cache, args.candidate, model, relative, True)
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    files = {}
    for role, name, relative, path in resolved:
        filename = path.name
        shutil.copyfile(path, output / filename)
        files[role] = {"path": filename, "sha256": sources[name]["files"][relative],
                       "source": name, "source_path": relative}
    profile = {
        "schema": 1, "deployable": False, "candidate": args.candidate,
        "sherpa_version": "1.12.40", "ort_version": "1.24.4", "provider": "cpu",
        "sample_rate": model["sample_rate"], "speaker": 0, "threads": args.threads, "speed": 1.0,
        "limits": {"request_bytes": 1024, "request_scalars": 200, "segment_scalars": 40,
                   "segment_token_ids": 256, "segment_seconds": 10, "source_pcm_bytes": 2097152,
                   "live_pcm_blocks": 2},
        "frontend": {"kind": "sherpa_vits_lexicon", "rules_order": ["rule_0", "rule_1", "rule_2"],
                     "policy": "date/number/phone FST; upstream lexicon pronunciation; "
                               "reject unsupported characters; candidate quality under evaluation"},
        "source_lock_sha256": digest(LOCK),
        "sources": identities, "files": files,
    }
    (output / "profile.json").write_text(json.dumps(profile, indent=2) + "\n", encoding="utf-8")


def main():
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", choices=lock["model_sources"], required=True)
    parser.add_argument("--cache", type=Path, default=ROOT / "model/original/tts")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--threads", type=int, choices=(1, 2), default=1)
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    try:
        stage(args, lock)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
