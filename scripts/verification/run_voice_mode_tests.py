"""Exercise the synthetic M9.V01 half-duplex ownership transitions."""

import argparse
import json
from pathlib import Path

from run_audio_preprocessing_tests import ROOT, execute, find_clang, sha256_file


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-dir", type=Path, required=True)
    parser.add_argument("--report-dir", type=Path, required=True)
    args = parser.parse_args()
    build = args.build_dir.resolve()
    report = args.report_dir.resolve()
    if ROOT / "build" not in build.parents or ROOT / "reports" not in report.parents:
        parser.error("directories must be under build/ and reports/")
    build.mkdir(parents=True)
    report.mkdir(parents=True)
    binary = build / "test_voice_mode_controller.exe"
    voice = ROOT / "ps/app/voice"
    sources = [ROOT / "tests/ps_only/voice/test_voice_mode_controller.cc",
               voice / "voice_mode_controller.cc"]
    results = [execute("build", [find_clang(), "-std=c++17", "-O2", "-pthread",
                                 "-I", voice, *sources, "-o", binary], report, 120)]
    if results[0]["status"] == "PASS":
        results.append(execute("run", [binary], report, 30))
    identity = [Path(__file__), *sources, voice / "voice_mode_controller.h"]
    evidence = {
        "scope": "M9.V01 synthetic dual-resident mode and owner events",
        "deployable": False, "results": results,
        "sources_sha256": {p.relative_to(ROOT).as_posix(): sha256_file(p) for p in identity},
    }
    (report / "manifest.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    return 0 if all(result["status"] == "PASS" for result in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
