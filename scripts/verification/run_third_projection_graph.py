"""Run the full three-node candidate graph through the real ORT/host HAL."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys

import numpy as np
import onnx

from run_p5_001_fixed_projection_backend import BUNDLE, HAL_DIR, INCLUDE, OP_DIR, TABLES, TEST_DIR
from run_p2_004_mic_capture_facts import ROOT, record_step, sha256


def export_feed(source, directory):
    directory.mkdir()
    types = {np.dtype("float32"): (1, "<f4"), np.dtype("int32"): (6, "<i4"),
             np.dtype("int64"): (7, "<i8")}
    lines = []
    with np.load(source, allow_pickle=False) as fixture:
        for index, name in enumerate(fixture.files):
            array = fixture[name]
            type_id, dtype = types[array.dtype]
            filename = f"{index}.bin"
            (directory / filename).write_bytes(array.astype(dtype, copy=False).tobytes())
            lines.append(" ".join(map(str, (name, filename, type_id, array.ndim, *array.shape))))
    (directory / "inputs.txt").write_text("\n".join(lines) + "\n", encoding="ascii")


def reject_bad_graph(command, graph, directory, evidence, mutation, projection_count):
    model = onnx.load(graph, load_external_data=False)
    nodes = {node.name: node for node in model.graph.node}
    if mutation.startswith("linear_pos_"):
        target = nodes["/linear_pos/MatMul_quant"]
        same_shape = nodes["/linear_pos_1/MatMul_quant"]
    elif projection_count == 2:
        target = nodes["/feed_forward3/out_proj/MatMul_quant"]
        same_shape = nodes["/feed_forward3/out_proj_1/MatMul_quant"]
    else:
        target = nodes["/feed_forward3/out_proj_1/MatMul_quant"]
        same_shape = nodes["/feed_forward3/out_proj/MatMul_quant"]
    if mutation.endswith("wrong_weight"):
        if target.input[1] == same_shape.input[1]:
            raise ValueError("candidate weights are not distinct")
        target.input[1] = same_shape.input[1]
        marker = ("batch projection payload mismatch" if target.op_type.endswith("Batch")
                  else "third-node payload mismatch")
    elif mutation == "missing_id":
        del target.attribute[:]
        marker = "projection_id"
    else:
        projection_id, = (attr for attr in target.attribute if attr.name == "projection_id")
        if mutation.endswith("wrong_id"):
            other_id, = (attr for attr in same_shape.attribute if attr.name == "projection_id")
            projection_id.i = other_id.i
            marker = "batch projection payload mismatch"
        else:
            projection_id.i = projection_count + 1
            marker = "invalid projection_id"
    bad_graph = directory / (mutation + ".onnx")
    onnx.save_model(model, bad_graph)
    argv = [str(part) for part in command]
    argv[2] = str(bad_graph)
    run = subprocess.run(argv, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         timeout=90, check=False)
    log = run.stdout.decode(errors="replace")
    log_name = mutation + ".log"
    (directory / log_name).write_text(log, encoding="utf-8")
    passed = run.returncode == 1 and marker in log
    evidence["steps"].append({"command": argv, "exit_code": run.returncode,
                              "log": log_name, "expected_rejection": passed,
                              "model_sha256": sha256(bad_graph)})
    return passed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("model", "candidate-dir", "ort-sdk", "output-dir"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--cxx", required=True)
    parser.add_argument("--batch", action="store_true", help="run an explicitly generated batch candidate")
    args = parser.parse_args()
    output, sdk, candidate = (path.resolve() for path in (args.output_dir, args.ort_sdk, args.candidate_dir))
    output.mkdir(parents=True, exist_ok=False)
    session_inputs = candidate / "session_inputs.npz"
    export_feed(session_inputs, output / "feed")
    windows = sys.platform == "win32"
    binary = output / ("test_third_projection_graph.exe" if windows else "test_third_projection_graph")
    libraries = [sdk / "lib/onnxruntime.dll", sdk / "lib/onnxruntime_providers_shared.dll"] if windows else [sdk / "lib/libonnxruntime.so"]
    link = ["-static", sdk / "lib/onnxruntime.lib"] if windows else ["-pthread", "-L", sdk / "lib", "-lonnxruntime", "-Wl,-rpath,$ORIGIN"]
    sources = [OP_DIR / "fixed_projection_op.cc", HAL_DIR / "job_planner.cc", HAL_DIR / "host_projection_backend.cc",
               TEST_DIR / "test_third_projection_graph.cc"]
    model = args.model.resolve()
    graph = candidate / ("model.ffn_batch_test_hal.onnx" if args.batch else "model.third_test_hal.onnx")
    third_tx = candidate / "ffn3_next/input_packets.bin"
    legacy_tx = BUNDLE / "ffn3/input_packets.bin"
    candidate_includes = sorted((candidate / "generated").glob("ffn_batch_*.inc")) if args.batch else []
    projection_count = 3
    if args.batch:
        manifest = json.loads((candidate / "manifest.json").read_text(encoding="utf-8"))
        expected_counts = {"opt_in_ffn_batch_candidate": 37, "opt_in_expanded_gemm_candidate": 161,
                           "opt_in_linear_pos_gemm_candidate": 173,
                           "opt_in_navigator_16x16_candidate": 2}
        projection_count = expected_counts.get(manifest.get("scope"))
        if (projection_count is None or manifest.get("deployable") is not False or
                [b["projection_id"] for b in manifest["blocks"]] != list(range(1, projection_count + 1))):
            raise ValueError("unexpected candidate mapping identity")
    packets = ([candidate / f"p{i}/input_packets.bin" for i in range(1, projection_count + 1)]
               if args.batch else [third_tx, legacy_tx])
    inputs = [*sources, model, graph, session_inputs, *packets, *candidate_includes, candidate / "manifest.json",
              BUNDLE / "manifest.json", OP_DIR / "fixed_projection_op.h", HAL_DIR / "job_planner.h",
              HAL_DIR / "host_projection_backend.h", INCLUDE / "asr_fixed_projection_backend.h",
              TABLES, Path(__file__).resolve(), *libraries]
    evidence = {"deployable": False, "board_test": "NOT_RUN", "steps": [],
                "inputs_sha256": {path.as_posix(): sha256(path) for path in inputs}}
    build_flags = ["-DASR_FFN_BATCH", "-I", candidate / "generated"] if args.batch else []
    passed = False
    for flags, name in (([], "hal_projection_tables.inc"), (["--codec"], "host_projection_codec.inc"),
                        (["--adapter"], "fixed_projection_op_shapes.inc")):
        if not record_step(output, evidence, name, [sys.executable, TABLES, "--bundle", BUNDLE, *flags,
                                                    "--output", output / name]):
            break
    else:
        for library in libraries:
            shutil.copy2(library, output / library.name)
        if record_step(output, evidence, "compile", [args.cxx, "-std=c++17", "-O2", "-Wall", "-Wextra", "-Werror",
                       "-pedantic", "-isystem", sdk / "include", "-I", INCLUDE, "-I", OP_DIR, "-I", HAL_DIR,
                       "-I", output, *build_flags, *sources, *link, "-o", binary]):
            fixture_args = ["--batch", candidate, projection_count] if args.batch else [third_tx, legacy_tx]
            test_command = [binary, model, graph, output / "feed", *fixture_args]
            marker = (f"PASS FFN batch graph outputs=75 runs=2 projections={projection_count}" if args.batch else
                      "PASS triple projection graph outputs=75 runs=2 backend_calls=2,2,2")
            if record_step(output, evidence, "test", test_command, marker):
                mutations = ("wrong_weight", "same_shape_wrong_id", "out_of_range_id", "missing_id") if args.batch else ("wrong_weight",)
                if projection_count == 2:
                    mutations = ("wrong_weight", "out_of_range_id", "missing_id")
                if projection_count == 173:
                    mutations += ("linear_pos_wrong_weight", "linear_pos_wrong_id")
                passed = all(reject_bad_graph(test_command, graph, output, evidence, mutation, projection_count)
                             for mutation in mutations)
    evidence["status"] = "PASS" if passed else "FAIL"
    evidence["outputs_sha256"] = {path.name: sha256(path) for path in output.iterdir()
                                  if path.suffix in {".log", ".inc"}}
    (output / "results.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
