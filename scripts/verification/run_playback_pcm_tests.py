"""Verify T-PLAY-01 PCM conversion with a non-deployable software fixture."""

import argparse
import json
from pathlib import Path

from run_audio_preprocessing_tests import (
    AUDIO_DIR, INCLUDE_DIR, ROOT, TEST_DIR, UPSTREAM_DIR, execute, find_clang, sha256_file,
)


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
    binary = build / "test_playback_pcm.exe"
    sources = [ROOT / "tests/ps_only/tts/test_playback_pcm.cc", AUDIO_DIR / "playback_pcm.cc",
               AUDIO_DIR / "stream_resampler.cc", UPSTREAM_DIR / "sherpa-onnx/csrc/resample.cc"]
    includes = [arg for path in (TEST_DIR, INCLUDE_DIR, AUDIO_DIR, UPSTREAM_DIR) for arg in ("-I", path)]
    build_result = execute("build", [find_clang(), "-std=c++11", "-O2", *includes,
                                     *sources, "-o", binary], report, 120)
    results = [build_result]
    if build_result["status"] == "PASS":
        results.append(execute("run", [binary], report, 30))
    identity = [Path(__file__), *sources, AUDIO_DIR / "playback_pcm.h",
                AUDIO_DIR / "stream_resampler.h", TEST_DIR / "audio_test_support.h",
                INCLUDE_DIR / "audio_types.h", UPSTREAM_DIR / "sherpa-onnx/csrc/resample.h"]
    data = {"test": "T-PLAY-01", "deployable": False, "results": results,
            "sources_sha256": {p.relative_to(ROOT).as_posix(): sha256_file(p) for p in identity}}
    (report / "manifest.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return 0 if all(result["status"] == "PASS" for result in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
