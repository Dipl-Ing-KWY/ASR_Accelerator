#!/usr/bin/env python3
"""Build and verify the P8-004 host WebSocket endpoint on loopback."""

import argparse
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cxx", default="g++")
    parser.add_argument("--include-dir", type=Path)
    parser.add_argument("--library-dir", type=Path)
    parser.add_argument("--seed", required=True, type=Path,
                        help="P8-004 hub run's sqlite-fixtures/fence.sqlite (ACK 4, high 7)")
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()

    root = Path(__file__).resolve().parents[2]
    seed = args.seed.resolve(strict=True)
    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=False)
    fixtures = output / "socket-runs"
    fixtures.mkdir()
    binary = str(output / "asr_ws_host")
    service = Path("ps/app/service")
    units = ("event_codec", "event_journal", "runtime_bridge", "ws_hub", "ws_host")
    sources = [str(service / f"{unit}.cc") for unit in units]
    files = [*sources, *(service / f"{unit}.h" for unit in (*units[:-1], "session_manager")),
             "docs/spec/09_PS_APPLICATION_SERVICE.md", "tests/end_to_end/app_service/test_ws_host.py",
             Path(__file__).resolve().relative_to(root), seed]
    options = ["-std=c++17", "-Wall", "-Wextra", "-Werror", "-pedantic", "-pthread", "-I", str(service)]
    if args.include_dir:
        options.extend(["-isystem", str(args.include_dir.resolve())])
    libraries = ["-lwebsockets", "-lsqlite3"]
    if args.library_dir:
        directory = args.library_dir.resolve()
        libraries = ["-L", str(directory), f"-Wl,-rpath,{directory}", *libraries]
        files.extend((directory / lib).resolve(strict=True)
                     for lib in ("libwebsockets.so", "libsqlite3.so"))
    client_version = version("websockets")
    env = {**os.environ, "ASR_WS_HOST_BIN": binary, "ASR_WS_HOST_SEED": str(seed),
           "ASR_WS_HOST_OUTPUT": str(fixtures), "PYTHONDONTWRITEBYTECODE": "1"}
    commands = {
        "compiler": [args.cxx, "--version"],
        "ws_host_build": [args.cxx, *options, *sources, *libraries, "-o", binary],
        "ws_host_run": [sys.executable, "-m", "unittest", "discover", "-v",
                        "-s", "tests/end_to_end/app_service", "-p", "test_ws_host.py"],
    }
    before = {str(path): hashlib.sha256((root / path).read_bytes()).hexdigest() for path in files}
    steps = []
    for name, command in commands.items():
        with (output / f"{name}.log").open("wb") as log:
            completed = subprocess.run(command, cwd=root, stdout=log, stderr=subprocess.STDOUT,
                                       env=env, check=False, timeout=120)
        steps.append({"name": name, "command": command, "exit_code": completed.returncode})
        if completed.returncode != 0:
            break
    unchanged = all(hashlib.sha256((root / path).read_bytes()).hexdigest() == before[str(path)]
                    for path in files)
    status = "PASS" if unchanged and len(steps) == len(commands) and steps[-1]["exit_code"] == 0 else "FAIL"
    result = {
        "task": "P8-004", "status": status, "scope": "primary endpoint on host loopback; deployable=false",
        "base_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip(),
        "websockets_client_version": client_version, "input_sha256": before,
        "input_unchanged": unchanged, "steps": steps,
    }
    (output / "manifest.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"{status} P8-004 host WebSocket: {output}")
    return 0 if status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
