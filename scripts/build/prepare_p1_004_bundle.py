"""Stage the frozen P1-002 WAV corpus and P1-004 ARM runtime overlay."""

import argparse
from hashlib import sha256
import io
import json
from pathlib import Path
import shutil
import tarfile


ROOT = Path(__file__).resolve().parents[2]
PC_REPORT = ROOT / "reports/P1-002/20261118-pc-asr-final/pc_baseline.json"
PROFILE = ROOT / "configs/verification/p1_pc_baseline.json"


def verify(data, expected, name):
    if sha256(data).hexdigest() != expected:
        raise ValueError(f"SHA-256 mismatch: {name}")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--runner", type=Path, required=True)
    parser.add_argument("--sherpa", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()

    fleurs = json.loads(PROFILE.read_text(encoding="utf-8"))["fleurs"]
    pc = json.loads(PC_REPORT.read_text(encoding="utf-8"))
    names = [item["name"] for item in pc["fleurs"]["examples"]]
    if set(names) != set(fleurs["samples"]) or len(names) != len(set(names)):
        raise ValueError("PC results and locked WAV set disagree")
    verify((args.cache / "fleurs_test.tsv").read_bytes(), fleurs["tsv_sha256"], "FLEURS test.tsv")
    archive = verify((args.cache / "fleurs_test_prefix.tar.gz").read_bytes(),
                     fleurs["archive_prefix_sha256"], "FLEURS archive prefix")
    remaining = dict(fleurs["samples"])
    corpus = {}
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r|gz") as source:
        for member in source:
            name = member.name.removeprefix("test/")
            if member.isfile() and name in remaining:
                with source.extractfile(member) as audio:
                    corpus[name] = verify(audio.read(), remaining.pop(name), name)
                if not remaining:
                    break
    if remaining:
        raise ValueError(f"Missing locked WAV files: {', '.join(remaining)}")

    root = args.output_dir.resolve()
    root.mkdir(parents=True)
    bundle = root / "bundle"
    (bundle / "audio").mkdir(parents=True)
    for name in names:
        (bundle / "audio" / name).write_bytes(corpus[name])
    (bundle / "corpus.tsv").write_bytes("".join(f"{name}\taudio/{name}\n" for name in names).encode("ascii"))
    shutil.copyfile(args.runner, bundle / "p1_004_cpu_runner")
    shutil.copyfile(args.sherpa, bundle / "libsherpa-onnx-c-api.so")
    board_script = (ROOT / "scripts/benchmark/run_p1_004_board.sh").read_bytes()
    (bundle / "run.sh").write_bytes(board_script.replace(b"\r\n", b"\n"))
    payload = sorted(path for path in bundle.rglob("*") if path.is_file())
    manifest = "".join(f"{sha256(path.read_bytes()).hexdigest()}  {path.relative_to(bundle).as_posix()}\n"
                       for path in payload)
    (bundle / "SHA256SUMS").write_bytes(manifest.encode("ascii"))
    archive_path = root / "p1-004-overlay.tar.gz"
    with tarfile.open(archive_path, "w:gz", compresslevel=4) as output:
        output.add(bundle, arcname="bundle")
    print(f"{archive_path} ({archive_path.stat().st_size:,} bytes); {len(names)} locked WAV files")


if __name__ == "__main__":
    main()
