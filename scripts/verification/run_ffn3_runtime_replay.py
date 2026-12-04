"""Replay two pinned FFN3 captures through XSim and the real ONNX Runtime Custom Op."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import numpy as np
import onnx
from onnx import TensorProto as T, helper as h, numpy_helper
import onnxruntime
import sherpa_onnx

from run_matrix_raw_loader import FIX, ROOT, SECOND_CAPTURE

sys.path.insert(0, str(ROOT / "scripts/model_preparation"))
import prepare_ffn_batch as capture

ASSETS = {
    "model.int8.onnx": "68c9c943840f7d9cf3e8a4970ba50f404feb5277f611fa82b7e72267786fa84a",
    "tokens.txt": "6fed8c6c248516f38e7faa19404b57413e8ce259f1cbc1fa4aebc86eac32fdfd",
    "test_wavs/1.wav": "30edbabea84ca4c076f5b43bb44495f436f6711319c32a200d3fc5c67c1fee1d",
}
ARCHIVED = {
    "p2.a.bin": "0bf74a4774196a8363057e8e89e73da4f7582cf82a2aa1ebf35b906b993c8a0c",
    "p2.b.bin": "3666fad16d5093df478272dabbde67d0745824bea90d5e17b090327bc1c8b8e3",
}
TABLES = ROOT / "reports/P7-001/20261201-u2/generated"
TEST = Path("tests/ps_only/runtime/custom_op")
SOURCES = [
    "ps/ort_custom_op/fixed_projection_op.cc",
    "ps/pl_hal/job_planner.cc",
    "ps/pl_hal/matrix_job_backend.cc",
    TEST / "ffn3_replay_matrix_port.cc",
    TEST / "test_matrix_w0_replay.cc",
]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(directory, hashes):
    for name, expected in hashes.items():
        if digest(directory / name) != expected:
            raise ValueError(f"input hash mismatch: {directory / name}")


def run(*command, **kwargs):
    subprocess.run(command, cwd=ROOT, check=True, **kwargs)


def capture_sample(assets, directory):
    directory.mkdir()
    model_path = assets / "model.int8.onnx"
    model = onnx.load(model_path, load_external_data=False)
    node = next(n for n in model.graph.node if n.name == capture.FFN3_NODE)
    weights = next(tensor for tensor in model.graph.initializer if tensor.name == node.input[1])
    model_b = numpy_helper.to_array(weights)
    if model_b.shape != (640, 192) or model_b.dtype != np.int8 or (
            model_b.tobytes() != (FIX / "p2.b.bin").read_bytes()):
        raise ValueError("fixed audio and archived FFN3 B differ")
    block = dict(node=node.name, weight_name=node.input[1], b_shape=[640, 192],
                 a_shape=[32, 1, 640], y_shape=[32, 1, 192])
    graph = directory / "capture.onnx"
    capture.add_capture_outputs(model, [block], graph)
    _, outputs = capture.first_stream_inputs(model_path, assets / "test_wavs/1.wav",
                                              assets / "tokens.txt", graph)
    for name, key, dtype in (("a", node.input[0], "u1"), ("za", node.input[2], "u1"),
                             ("c", node.output[0], "<i4")):
        outputs[key].astype(dtype, copy=False).tofile(directory / f"{name}.bin")
    verify(directory, SECOND_CAPTURE)
    if (directory / "za.bin").read_bytes() != b"\x02":
        raise ValueError("fixed audio sample Za changed")


def write_graph(path, b):
    dims = [32, 1, 640]
    op = h.make_node("FixedMatMulInteger", ["A", "B", "Za", "Zb"], ["Y"],
                     domain="asr.test.hal")
    graph = h.make_graph([op], "ffn3", [h.make_tensor_value_info("A", T.UINT8, dims),
                         h.make_tensor_value_info("Za", T.UINT8, [])],
                         [h.make_tensor_value_info("Y", T.INT32, [32, 1, 192])],
                         [numpy_helper.from_array(b, "B"),
                          numpy_helper.from_array(np.array(0, "i1"), "Zb")])
    onnx.save(h.make_model(graph, opset_imports=[h.make_opsetid("", 17),
                                                h.make_opsetid("asr.test.hal", 1)]), path)


def make_fixture(out):
    fixture = out / "fixture"
    fixture.mkdir()
    manifest = dict(schema=1, flow="HOST_ORTRUNTIME_CUSTOM_OP_XSIM_RESPONSE_REPLAY_ONLY",
                    node=2, physical_dma="false", za0=1, za1=2)

    def bind(stem, name, data):
        path = fixture / name
        path.write_bytes(data)
        manifest[f"{stem}_file"] = path.name
        manifest[f"{stem}_sha256"] = digest(path)

    b_path = FIX / "p2.b.bin"
    b = np.fromfile(b_path, "i1").reshape(640, 192)
    graph = fixture / "ffn3.onnx"
    write_graph(graph, b)
    bind("model", graph.name, graph.read_bytes())
    bind("b", "b.bin", b_path.read_bytes())
    identity = (out / "rtl0/identity.txt").read_bytes()
    if identity != (out / "rtl1/identity.txt").read_bytes():
        raise ValueError("XSim jobs disagree on MMIO identity")
    bind("identity", "identity.txt", identity)
    # Feed the production predicate the historical nominal snapshot as a HOST fixture.
    bind("clock", "clock.txt", b"ctrl=0x00300600\npll=0x00036000\nlock=0x3f\n"
         b"gate=0\nmode=0\nps_hz=33333333\nccf_hz=99999999\nccf_enabled=1\n")
    for i, a_path in enumerate((FIX / "p2.a.bin", out / "capture/a.bin")):
        rtl = out / f"rtl{i}"
        # These addresses are the testbench's boundary-crossing AXI sentinels.
        descriptor = [int(word, 16) for word in (rtl / "descriptor.hex").read_text().split()]
        if descriptor != [2, i + 1, 0, 0x00100ff8, 0x00200fe8, 0x00401ff8,
                          manifest[f"za{i}"]]:
            raise ValueError("unexpected HOST-to-XSim FFN3 descriptor")
        a = np.fromfile(a_path, "u1").reshape(32, 640)
        c = (a.astype("i8") - manifest[f"za{i}"]) @ b.astype("i8")
        if c.min() < -(2**31) or c.max() >= 2**31:
            raise ValueError("independent oracle exceeds INT32")
        golden = c.astype("<i4").tobytes()
        if golden != (rtl / "p2.c.i32le").read_bytes():
            raise ValueError("independent oracle disagrees with captured reference")
        private_c = (rtl / "sim-c.i32le").read_bytes()
        if private_c != golden or (rtl / "published-c.i32le").read_bytes() != golden:
            raise ValueError("XSim private C or HOST-retired C disagrees with oracle")
        bind(f"a{i}", f"a{i}.bin", a_path.read_bytes())
        bind(f"gold{i}", f"gold{i}.i32le", golden)
        bind(f"rtl_c{i}", f"sim-c{i}.i32le", private_c)
        for stem in ("terminal", "ack"):
            bind(f"{stem}{i}", f"{stem}{i}.txt", (rtl / f"{stem}.txt").read_bytes())
    (fixture / "replay.manifest").write_text(
        "".join(f"{key}={value}\n" for key, value in manifest.items()), encoding="utf-8")
    return fixture


def run_custom_op(args, out, fixture):
    gen = out / "generated"
    gen.mkdir()
    run(sys.executable, "-B", ROOT / "scripts/model_preparation/render_matrix_job_v1.py",
        gen / "matrix_job_nodes.inc")
    old = (TABLES / "fixed_projection_op_shapes.inc").read_text()
    # The archived T5 table predates the explicit adapter marker.
    (gen / "fixed_projection_op_shapes.inc").write_text(old.replace('", {', '", true, {'))
    includes = [args.ort_sdk / "include", gen, TABLES, out / "rtl0/host-include",
                "ps/include", "ps/driver", "ps/pl_hal", "ps/ort_custom_op"]
    lib = args.ort_sdk / "lib"
    exe = out / "ffn3_replay.exe"
    run(args.cxx, "-std=c++17", "-O2", "-DASR_MATRIX_HOST_DEV",
        *("-I" + str(path) for path in includes), *SOURCES, lib / "onnxruntime.lib", "-o", exe)
    for name in ("onnxruntime.dll", "onnxruntime_providers_shared.dll"):
        shutil.copyfile(lib / name, out / name)
    env = dict(os.environ, PATH=str(args.cxx.parent) + os.pathsep + os.environ["PATH"])
    run(exe, fixture, out / "result.json", env=env, timeout=60)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("assets", "ort-sdk", "cxx", "out"):
        parser.add_argument("--" + name, required=True, type=lambda s: Path(s).resolve())
    args = parser.parse_args()
    if os.name != "nt" or ROOT / "build" not in args.out.parents or args.out.exists():
        parser.error("requires Windows and a fresh --out under checkout build/")
    verify(args.assets, ASSETS)
    verify(FIX, ARCHIVED)
    out = args.out
    out.mkdir(parents=True)
    capture_sample(args.assets, out / "capture")
    for i in range(2):
        second = ("--ffn3-second-capture", out / "capture") if i else ()
        run(sys.executable, "-B", ROOT / "scripts/verification/run_matrix_raw_loader.py",
            "--sim", "xsim", "--ffn3-host-replay", "--ffn3-output", out / f"rtl{i}", *second)
    fixture = make_fixture(out)
    run_custom_op(args, out, fixture)
    artifacts = [args.cxx, *(args.ort_sdk / "lib" / n for n in
                  ("onnxruntime.dll", "onnxruntime.lib", "onnxruntime_providers_shared.dll"))]
    evidence = dict(assets=ASSETS, archived=ARCHIVED, second_capture=SECOND_CAPTURE,
                    rtl_descriptors=[digest(out / f"rtl{i}/descriptor.hex") for i in range(2)],
                    local_tools={p.name: digest(p) for p in artifacts},
                    python_versions=dict(numpy=np.__version__, onnx=onnx.__version__,
                                         onnxruntime=onnxruntime.__version__,
                                         sherpa_onnx=sherpa_onnx.__version__))
    (out / "inputs.json").write_text(json.dumps(evidence, indent=2) + "\n")


if __name__ == "__main__":
    main()
