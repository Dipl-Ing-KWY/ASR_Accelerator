"""Build the isolated sherpa/ORT TTS demo for Windows x64 or Linux ARM hard-float."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess

from build_p1_003_sherpa import (
    ARM_FLAGS, LOCK, ROOT, WINDOWS_PATCH, archive, digest, expand, windows_dependencies,
)

PATCH = ROOT / "third_party/patches/sherpa-onnx-v1.12.40-tts-frontend-preflight.patch"
CMAKE = ROOT / "scripts/build/tts_demo.cmake"
MODEL_LOCK = ROOT / "model/metadata/tts/candidate_sources.json"


def build(args, run, record):
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    source = expand(archive(args.cache_dir, lock["sherpa"]), run / "src")
    sdk = expand(archive(args.cache_dir, lock[args.target]), run / "sdk")
    if (sdk / "GIT_COMMIT_ID").read_text().strip() != lock["ort_commit"]:
        raise ValueError("unexpected ORT SDK commit")
    windows = args.target == "windows-x64"
    env = os.environ.copy()
    env["PATH"] = str(args.toolchain_bin.resolve()) + os.pathsep + env.get("PATH", "")

    def execute(stage, *command, cwd=ROOT, environment=env):
        argv = list(map(str, command))
        print(f"{stage} → {run / (stage + '.log')}", flush=True)
        with (run / (stage + ".log")).open("wb") as log:
            result = subprocess.run(argv, cwd=cwd, env=environment, stdout=log,
                                    stderr=subprocess.STDOUT)
        record["commands"].append({"argv": argv, "cwd": str(cwd), "exit_code": result.returncode})
        result.check_returncode()

    # Apply from the extracted source as its own repository so git apply cannot
    # silently restrict the patch to the enclosing ASR working tree.
    patch_env = env | {"GIT_CEILING_DIRECTORIES": str(source.parent)}
    inputs = [Path(__file__).resolve(), Path(__file__).with_name("build_p1_003_sherpa.py"),
              LOCK, MODEL_LOCK, PATCH, CMAKE]
    if windows:
        inputs.append(WINDOWS_PATCH)
    if args.contract_tests:
        inputs.append(ROOT / "tests/ps_only/tts/tts_engine_contract.cc")
    inputs.extend(sorted((ROOT / "ps/app/tts").glob("*.[ch]*")))
    record["source_sha256"] = {p.relative_to(ROOT).as_posix(): digest(p) for p in inputs}
    execute("preflight_patch", "git", "apply", "--whitespace=nowarn", PATCH,
            cwd=source, environment=patch_env)
    with (source / "CMakeLists.txt").open("a", encoding="utf-8") as f:
        f.write(f'\ninclude("{CMAKE.as_posix()}")\n')
    suffix = ".exe" if os.name == "nt" else ""
    cc, cxx = ("clang", "clang++") if windows else ("arm-linux-gnueabihf-gcc", "arm-linux-gnueabihf-g++")
    cc = args.toolchain_bin.resolve() / (cc + suffix)
    cxx = args.toolchain_bin.resolve() / (cxx + suffix)
    execute("compiler", cxx, "--version")
    cmake = args.cmake.resolve(strict=True)
    configure = [
        cmake, "-S", source, "-B", run / "obj", "-G", "Ninja",
        f"-DCMAKE_MAKE_PROGRAM={args.ninja.resolve(strict=True).as_posix()}",
        f"-DCMAKE_C_COMPILER={cc.as_posix()}", f"-DCMAKE_CXX_COMPILER={cxx.as_posix()}",
        f"-DFETCHCONTENT_SOURCE_DIR_ONNXRUNTIME={sdk.as_posix()}",
        "-DCMAKE_BUILD_TYPE=Release", "-DBUILD_SHARED_LIBS=ON",
        "-DSHERPA_ONNX_USE_PRE_INSTALLED_ONNXRUNTIME_IF_AVAILABLE=OFF",
        "-DSHERPA_ONNX_ENABLE_TTS=ON", "-DSHERPA_ONNX_ENABLE_C_API=ON",
        "-DSHERPA_ONNX_BUILD_C_API_EXAMPLES=OFF",
        f"-DASR_TTS_BUILD_CONTRACT_TESTS={'ON' if args.contract_tests else 'OFF'}",
    ]
    configure.extend(f"-DSHERPA_ONNX_ENABLE_{option}=OFF" for option in
                     ("PORTAUDIO", "WEBSOCKET", "SPEAKER_DIARIZATION", "BINARY"))
    if windows:
        execute("windows_patch", "git", "apply", "--whitespace=nowarn", WINDOWS_PATCH,
                cwd=source, environment=patch_env)
        configure.extend(("-DCMAKE_VS_PLATFORM_NAME=x64", "-DSHERPA_ONNX_USE_STATIC_CRT=OFF",
                          f"-DCMAKE_RC_COMPILER={(args.toolchain_bin.resolve() / 'windres.exe').as_posix()}",
                          "-DCMAKE_CXX_FLAGS=-D_USE_MATH_DEFINES -fsized-deallocation"))
        configure.extend(f"-DFETCHCONTENT_SOURCE_DIR_{name}={path.as_posix()}"
                         for name, path in windows_dependencies(args.cache_dir, lock, run).items())
    else:
        configure.extend(("-DCMAKE_SYSTEM_NAME=Linux", "-DCMAKE_SYSTEM_PROCESSOR=armv7l",
                          "-DCMAKE_SKIP_RPATH=ON", f"-DCMAKE_C_FLAGS={ARM_FLAGS}",
                          f"-DCMAKE_CXX_FLAGS={ARM_FLAGS}"))
    execute("configure", *configure, *args.cmake_arg)
    targets = ["tts_demo"] + (["tts_engine_contract"] if args.contract_tests else [])
    if args.navigator_serial:
        targets.append("navigator_tts_serial")
    execute("compile", cmake, "--build", run / "obj", "--parallel", args.jobs, "--target", *targets)
    runtime = run / "runtime"
    runtime.mkdir()
    names = [target + (".exe" if windows else "") for target in targets]
    names.append("libsherpa-onnx-c-api.dll" if windows else "libsherpa-onnx-c-api.so")
    products = [next((run / "obj").rglob(name)) for name in names]
    products.extend(sorted((sdk / "lib").glob("*.dll" if windows else "libonnxruntime.so*")))
    if windows:
        products.extend(args.toolchain_bin.resolve() / name
                        for name in ("libc++.dll", "libunwind.dll"))
    for product in products:
        shutil.copyfile(product, runtime / product.name)
    record["artifacts"] = {p.name: digest(p) for p in sorted(runtime.iterdir())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", required=True, choices=("windows-x64", "linux-armhf"))
    for name in ("cmake", "ninja", "toolchain-bin", "output-dir"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--cache-dir", type=Path, default=ROOT / "build/host/p1_003_downloads")
    parser.add_argument("--cmake-arg", action="append", default=[])
    parser.add_argument("--contract-tests", action="store_true")
    parser.add_argument("--navigator-serial", action="store_true",
                        help="also build the Navigator ARM TTS serial service")
    args = parser.parse_args()
    if args.navigator_serial and args.target != "linux-armhf":
        parser.error("--navigator-serial requires --target linux-armhf")
    run = args.output_dir.resolve()
    if ROOT / "build" not in run.parents or args.jobs < 1:
        parser.error("output-dir must be under build/ and jobs must be positive")
    run.mkdir(parents=True, exist_ok=False)
    record = {"target": args.target, "deployable": False, "status": "FAIL", "commands": []}
    try:
        build(args, run, record)
        record["status"] = "PASS"
    finally:
        (run / "build_manifest.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
