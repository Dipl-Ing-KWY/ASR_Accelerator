#!/usr/bin/env python3
"""Build and run the P8-002 host session-manager scenarios."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cxx", default="g++")
    parser.add_argument("--sanitize", action="store_true")
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    out = args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=False)
    paths = ["ps/app/service/session_manager.cc", "ps/app/service/runtime_bridge.cc",
             "tests/ps_only/application/test_session_manager.cc"]
    headers = ["ps/app/service/session_manager.h", "ps/app/service/runtime_bridge.h"]
    binary = out / "test_session_manager"
    flags = ["-std=c++17", "-Wall", "-Wextra", "-Werror", "-pedantic", "-I", "ps/app/service"]
    if args.sanitize:
        flags += ["-fsanitize=address,undefined", "-fno-omit-frame-pointer", "-g"]
    steps = []
    for name, command in (("compiler", [args.cxx, "--version"]),
                          ("build", [args.cxx, *flags, *paths, "-o", str(binary)]),
                          ("run", [str(binary)])):
        with (out / f"{name}.log").open("wb") as log:
            completed = subprocess.run(command, cwd=root, stdout=log, stderr=subprocess.STDOUT,
                                       check=False, timeout=120)
        steps.append({"name": name, "command": command, "exit_code": completed.returncode})
        if completed.returncode != 0:
            break
    status = "PASS" if len(steps) == 3 and steps[-1]["exit_code"] == 0 else "FAIL"
    spec = "docs/spec/09_PS_APPLICATION_SERVICE.md"
    inputs = [spec, *paths, *headers, Path(__file__).resolve().relative_to(root)]
    result = {"task": "P8-002", "status": status, "scope": "host mock; deployable=false",
              "base_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root,
                                                     text=True).strip(),
              "input_sha256": {str(path): hashlib.sha256((root / path).read_bytes()).hexdigest()
                               for path in inputs}, "steps": steps}
    (out / "manifest.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"{status} P8-002: {out}")
    return 0 if status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
