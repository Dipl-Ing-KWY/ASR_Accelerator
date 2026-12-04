"""Run one pinned WAV through CPU sherpa and the opt-in FFN3 Custom Op graph."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

import numpy as np
import onnx
import onnxruntime
import sherpa_onnx

ROOT = Path(__file__).resolve().parents[2]
ASSET_HASHES = {
    "model.int8.onnx": "68c9c943840f7d9cf3e8a4970ba50f404feb5277f611fa82b7e72267786fa84a",
    "tokens.txt": "6fed8c6c248516f38e7faa19404b57413e8ce259f1cbc1fa4aebc86eac32fdfd",
    "test_wavs/1.wav": "30edbabea84ca4c076f5b43bb44495f436f6711319c32a200d3fc5c67c1fee1d",
}
FFN3_NAME = "/feed_forward3/out_proj/MatMul_quant"
B_HASH = "3666fad16d5093df478272dabbde67d0745824bea90d5e17b090327bc1c8b8e3"
NORMALIZED_AUDIO_HASH = "732d63891d961f0c1efa728a871f70f3e097e5c5c7c2b107a9662c97df725972"
EXPECTED_TRANSCRIPT = "重点呢想谈三个问题首先呢就是这一轮全球金融动荡的表现"
EXPECTED_DECODE_CALLS = 8


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(command, log_path, timeout=600):
    result = subprocess.run([str(value) for value in command], cwd=ROOT,
                            capture_output=True, timeout=timeout)
    log_path.with_suffix(".stdout.txt").write_bytes(result.stdout)
    log_path.with_suffix(".stderr.txt").write_bytes(result.stderr)
    if result.returncode:
        raise RuntimeError(f"{command[0]} failed with {result.returncode}; see {log_path}")
    return result.stdout.decode("utf-8").splitlines(), result.stderr.decode("utf-8", "replace")


def convert_audio(wav, output):
    sys.path.insert(0, str(ROOT / "scripts/model_preparation"))
    import trace_stream

    samples, facts = trace_stream.read_wave(wav)
    if (facts["sample_rate_hz"], facts["channels"], facts["sample_width_bytes"]) != (16000, 1, 2):
        raise ValueError(f"fixed sample audio format changed: {facts}")
    np.asarray(samples, dtype="<f4").tofile(output)
    if sha256(output) != NORMALIZED_AUDIO_HASH:
        raise ValueError("fixed WAV normalization bytes changed")
    return facts


def derive_ffn3_graph(source, output):
    model = onnx.load(source, load_external_data=False)
    original_nodes = [node.SerializeToString(deterministic=True) for node in model.graph.node]
    original_initializers = [tensor.SerializeToString(deterministic=True)
                             for tensor in model.graph.initializer]
    target_indices = [index for index, node in enumerate(model.graph.node)
                      if node.name == FFN3_NAME]
    if len(target_indices) != 1:
        raise ValueError("pinned graph must contain exactly one FFN3 projection node")
    target_index = target_indices[0]
    node = model.graph.node[target_index]
    if (node.domain not in ("", "ai.onnx") or node.op_type != "MatMulInteger" or
            len(node.input) != 4 or len(node.output) != 1):
        raise ValueError("pinned FFN3 node contract changed")
    initializer = {value.name: onnx.numpy_helper.to_array(value) for value in model.graph.initializer}
    b = initializer.get(node.input[1])
    zb = initializer.get(node.input[3])
    if b is None or b.dtype != np.int8 or b.shape != (640, 192) or hashlib.sha256(b.tobytes()).hexdigest() != B_HASH:
        raise ValueError("pinned FFN3 B identity or shape changed")
    if zb is None or zb.shape != () or zb.dtype != np.int8 or int(zb) != 0:
        raise ValueError("pinned FFN3 weight zero-point contract changed")
    node.op_type = "FixedMatMulInteger"
    node.domain = "asr.test.hal"
    if not any(item.domain == "asr.test.hal" for item in model.opset_import):
        model.opset_import.append(onnx.helper.make_opsetid("asr.test.hal", 1))
    onnx.checker.check_model(model)
    rewritten_nodes = list(model.graph.node)
    changed_indices = [index for index, (before, after) in
                       enumerate(zip(original_nodes, rewritten_nodes))
                       if before != after.SerializeToString(deterministic=True)]
    if len(rewritten_nodes) != len(original_nodes) or changed_indices != [target_index]:
        raise ValueError("derived graph changed a non-FFN3 node or its ordering")
    if [tensor.SerializeToString(deterministic=True) for tensor in model.graph.initializer] != original_initializers:
        raise ValueError("derived graph changed fixed model initializers")
    if sum(item.domain == "asr.test.hal" for item in model.graph.node) != 1:
        raise ValueError("derived graph must contain exactly one test Custom Op")
    onnx.save_model(model, output)
    check = onnx.load(output, load_external_data=False)
    if sum(item.domain == "asr.test.hal" for item in check.graph.node) != 1:
        raise ValueError("saved graph Custom Op count mismatch")
    if len(check.graph.node) != len(original_nodes):
        raise ValueError("saved derived graph node count changed")
    saved_changes = [index for index, (before, after) in
                     enumerate(zip(original_nodes, check.graph.node))
                     if before != after.SerializeToString(deterministic=True)]
    if saved_changes != changed_indices:
        raise ValueError("saved graph changed more than the designated FFN3 node")
    return sha256(output)


def parse_runtime(lines, stderr):
    values = {}
    for line in lines:
        if "=" in line:
            key, value = line.split("=", 1)
            if key in ("transcript", "decode_calls"):
                values[key] = value
    all_lines = [*lines, *stderr.splitlines()]
    dispatch = [line for line in all_lines if line.startswith("ffn3_dispatch=")]
    summary = next((line for line in all_lines if line.startswith("ffn3_b_installs=")), None)
    if not all(key in values for key in ("transcript", "decode_calls")):
        raise ValueError("runtime omitted transcript or decode_calls")
    if summary is None:
        raise ValueError("FFN3 run omitted explicit dispatch and fallback summary")
    match = re.fullmatch(
        r"ffn3_b_installs=(\d+) xsim_witness=(\d+) host_reference=(\d+) "
        r"cpu_fallback=(\d+) physical_dma=(\d+)", summary)
    if not match:
        raise ValueError(f"malformed FFN3 summary: {summary}")
    counts = tuple(int(value) for value in match.groups())
    if counts != (1, 1, 7, 0, 0):
        raise ValueError(f"unexpected FFN3 dispatch/fallback accounting: {counts}")
    if len(dispatch) != 8:
        raise ValueError(f"expected 8 explicit FFN3 dispatch records, got {len(dispatch)}")
    for index, line in enumerate(dispatch):
        expected_source = "xsim-witness" if index == 0 else "host-int8-reference"
        pattern = (rf"ffn3_dispatch={index + 1} source={expected_source} "
                   rf"A_sha256=[0-9a-f]{{64}} Za=\d+ C_sha256=[0-9a-f]{{64}} "
                   r"terminal_valid=1 ack=1 acquired=1 published=1 int32=6144")
        if not re.fullmatch(pattern, line):
            raise ValueError(f"dispatch accounting or retirement failed at invocation {index + 1}")
    if ("A_sha256=f87ef71421c27e3f1f4de7e50b48cfaa0729fabf3b7c0e366d7c47f5f63f425f" not in dispatch[0] or
            "Za=2" not in dispatch[0] or
            "C_sha256=b8a774e5978f907f85d847d94610453a8b094ebc63320b8a5e0f79e9f2e59412" not in dispatch[0]):
        raise ValueError("first dispatch did not reproduce the pinned XSim audio witness")
    return values, dispatch, summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", required=True, type=Path)
    parser.add_argument("--cpu-runner", required=True, type=Path)
    parser.add_argument("--ffn3-runner", required=True, type=Path)
    parser.add_argument("--witness", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--tool-input", action="append", default=[], type=Path,
                        help="additional compiler, SDK, or link archive file to hash")
    args = parser.parse_args()
    assets = args.assets.resolve(strict=True)
    cpu_runner = args.cpu_runner.resolve(strict=True)
    ffn3_runner = args.ffn3_runner.resolve(strict=True)
    witness = args.witness.resolve(strict=True)
    out = args.out.resolve()
    if ROOT / "build" not in out.parents or out.exists():
        parser.error("--out must be a fresh path under checkout build/")
    for relative, expected in ASSET_HASHES.items():
        if sha256(assets / relative) != expected:
            raise ValueError(f"fixed source hash mismatch: {relative}")
    out.mkdir(parents=True)
    audio_f32 = out / "1.wav.normalized.f32le"
    audio_facts = convert_audio(assets / "test_wavs/1.wav", audio_f32)
    graph = out / "model.ffn3-only-custom-op.onnx"
    graph_hash = derive_ffn3_graph(assets / "model.int8.onnx", graph)
    tokens = assets / "tokens.txt"
    original_model = assets / "model.int8.onnx"

    cpu_lines, _ = run(
        [cpu_runner, "cpu", original_model, tokens, audio_f32], out / "cpu")
    cpu = {"transcript": next(line.split("=", 1)[1] for line in cpu_lines
                              if line.startswith("transcript=")),
           "decode_calls": int(next(line.split("=", 1)[1] for line in cpu_lines
                                    if line.startswith("decode_calls=")))}
    if int(cpu["decode_calls"]) <= 0 or not cpu["transcript"]:
        raise ValueError("original graph CPU baseline did not complete successfully")

    ffn3_lines, ffn3_stderr = run(
        [ffn3_runner, "ffn3", graph, tokens, audio_f32, witness], out / "ffn3")
    custom, dispatch, summary = parse_runtime(ffn3_lines, ffn3_stderr)
    candidate = {"transcript": custom["transcript"], "decode_calls": int(custom["decode_calls"])}
    if candidate != cpu:
        raise ValueError(f"FFN3 audio result differs from original CPU baseline: {candidate} != {cpu}")
    if candidate != {"transcript": EXPECTED_TRANSCRIPT, "decode_calls": EXPECTED_DECODE_CALLS}:
        raise ValueError(f"pinned audio result differs from accepted baseline: {candidate}")
    witness_files = sorted(path for path in witness.rglob("*") if path.is_file())
    source_inputs = [
        ROOT / "ps/app/runtime/sherpa_adapter.cc",
        ROOT / "ps/ort_custom_op/fixed_projection_op.cc",
        ROOT / "ps/pl_hal/job_planner.cc",
        ROOT / "ps/pl_hal/matrix_job_backend.cc",
        ROOT / "tests/ps_only/runtime/custom_op/ffn3_replay_matrix_port.cc",
        ROOT / "tests/ps_only/runtime/custom_op/test_ffn3_audio_smoke.cc",
        Path(__file__).resolve(),
    ]
    tools = [cpu_runner, ffn3_runner, *source_inputs,
             *(path.resolve(strict=True) for path in args.tool_input)]
    evidence = {
        "status": "PASS",
        "mode": "offline sherpa audio, single FFN3 graph rewrite, injected test MatrixPort",
        "assets": {relative: expected for relative, expected in ASSET_HASHES.items()},
        "normalized_audio_sha256": sha256(audio_f32),
        "normalized_audio_bytes": audio_f32.stat().st_size,
        "audio_facts": audio_facts,
        "derived_model_sha256": graph_hash,
        "baseline": cpu,
        "ffn3": candidate,
        "dispatch_records": dispatch,
        "dispatch_summary": summary,
        "witness_directory": str(witness),
        "witness_files": {path.relative_to(witness).as_posix(): sha256(path)
                          for path in witness_files},
        "tool_hashes": {str(path): sha256(path) for path in tools},
        "software_versions": {
            "python": sys.version.split()[0],
            "numpy": np.__version__,
            "onnx": onnx.__version__,
            "onnxruntime": onnxruntime.__version__,
            "sherpa_onnx": sherpa_onnx.__version__,
        },
        "deployable": False,
        "physical_dma": False,
    }
    (out / "evidence.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n",
                                      encoding="utf-8")
    print(f"PASS fixed audio CPU transcript/decode baseline matched FFN3 Custom Op run; "
          f"decode_calls={cpu['decode_calls']} dispatches={len(dispatch)} CPU fallback=0 physical DMA=0")


if __name__ == "__main__":
    main()
