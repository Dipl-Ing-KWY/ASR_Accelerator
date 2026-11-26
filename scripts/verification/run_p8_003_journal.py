#!/usr/bin/env python3
"""Build and verify the P8-003 host codec and SQLite journal core."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cxx", default="g++")
    parser.add_argument("--include-dir", type=Path)
    parser.add_argument("--library-dir", type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    out = args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=False)
    sources = ["ps/app/service/event_codec.cc", "ps/app/service/runtime_bridge.cc"]
    journal_source = "ps/app/service/event_journal.cc"
    codec_test = "tests/ps_only/application/test_event_codec.cc"
    journal_test = "tests/ps_only/application/test_event_journal.cc"
    files = [*sources, journal_source, codec_test, journal_test,
             "ps/app/service/event_codec.h", "ps/app/service/event_journal.h",
             "ps/app/service/runtime_bridge.h", "ps/app/service/session_manager.h",
             "docs/spec/09_PS_APPLICATION_SERVICE.md",
             Path(__file__).resolve().relative_to(root)]
    flags = ["-std=c++17", "-Wall", "-Wextra", "-Werror", "-pedantic", "-I", "ps/app/service"]
    if args.include_dir:
        flags.extend(["-isystem", str(args.include_dir.resolve())])
    linker = ["-lsqlite3"]
    if args.library_dir:
        directory = str(args.library_dir.resolve())
        linker = ["-L", directory, f"-Wl,-rpath,{directory}", *linker]
    codec_binary = str(out / "test_event_codec")
    journal_binary = str(out / "test_event_journal")
    fixture_dir = out / "sqlite-fixtures"
    fixture_dir.mkdir()
    commands = {
        "compiler": [args.cxx, "--version"],
        "codec_build": [args.cxx, *flags, codec_test, *sources, "-o", codec_binary],
        "codec_run": [codec_binary],
        "journal_build": [args.cxx, *flags, journal_test, *sources, journal_source,
                          *linker, "-o", journal_binary],
        "journal_run": [journal_binary, str(fixture_dir)],
    }
    steps = []
    for name, command in commands.items():
        with (out / f"{name}.log").open("wb") as log:
            completed = subprocess.run(command, cwd=root, stdout=log, stderr=subprocess.STDOUT,
                                       check=False, timeout=120)
        steps.append({"name": name, "command": command, "exit_code": completed.returncode})
        if completed.returncode != 0:
            break
    status = "PASS" if len(steps) == len(commands) and steps[-1]["exit_code"] == 0 else "FAIL"
    result = {"task": "P8-003", "status": status, "scope": "host core; deployable=false",
              "base_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root,
                                                     text=True).strip(),
              "input_sha256": {str(path): hashlib.sha256((root / path).read_bytes()).hexdigest()
                               for path in files}, "steps": steps}
    (out / "manifest.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"{status} P8-003: {out}")
    return 0 if status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
