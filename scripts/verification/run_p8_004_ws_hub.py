#!/usr/bin/env python3
"""Build and exercise the P8-004 primary cursor and durable ACK core."""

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
    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=False)
    fixtures = output / "sqlite-fixtures"
    fixtures.mkdir()
    binary = str(output / "test_ws_hub")
    test = "tests/ps_only/application/test_ws_hub.cc"
    service = Path("ps/app/service")
    units = ("event_codec", "event_journal", "runtime_bridge", "ws_hub")
    sources = [str(service / f"{unit}.cc") for unit in units]
    files = [test, *sources, *(service / f"{unit}.h" for unit in (*units, "session_manager")),
             "docs/spec/09_PS_APPLICATION_SERVICE.md", Path(__file__).resolve().relative_to(root)]
    options = ["-std=c++17", "-Wall", "-Wextra", "-Werror", "-pedantic", "-I", str(service)]
    if args.include_dir:
        options.extend(["-isystem", str(args.include_dir.resolve())])
    libraries = ["-lsqlite3"]
    if args.library_dir:
        directory = str(args.library_dir.resolve())
        libraries = ["-L", directory, f"-Wl,-rpath,{directory}", *libraries]

    commands = {
        "compiler": [args.cxx, "--version"],
        "ws_hub_build": [args.cxx, *options, test, *sources, *libraries, "-o", binary],
        "ws_hub_run": [binary, str(fixtures)],
    }
    before = {str(path): hashlib.sha256((root / path).read_bytes()).hexdigest() for path in files}
    steps = []
    for name, command in commands.items():
        with (output / f"{name}.log").open("wb") as log:
            completed = subprocess.run(command, cwd=root, stdout=log, stderr=subprocess.STDOUT,
                                       check=False, timeout=120)
        steps.append({"name": name, "command": command, "exit_code": completed.returncode})
        if completed.returncode != 0:
            break
    unchanged = all(hashlib.sha256((root / path).read_bytes()).hexdigest() == before[str(path)]
                    for path in files)
    status = "PASS" if unchanged and len(steps) == len(commands) and steps[-1]["exit_code"] == 0 else "FAIL"
    result = {
        "task": "P8-004", "status": status, "scope": "primary cursor and ACK host core; deployable=false",
        "base_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip(),
        "input_sha256": before, "input_unchanged": unchanged,
        "steps": steps,
    }
    (output / "manifest.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"{status} P8-004 hub: {output}")
    return 0 if status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
