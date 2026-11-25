#!/usr/bin/env python3
"""Independent CPU comparison of P1-005 original and reference-rewritten streams."""

import argparse
import copy
import hashlib
import json
import platform
import sys
from pathlib import Path

import numpy as np
import onnx
import onnxruntime as ort
import sherpa_onnx
from onnx import TensorProto, helper, numpy_helper

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "model_preparation"))
import trace_stream as trace

MODEL_SHA = "68c9c943840f7d9cf3e8a4970ba50f404feb5277f611fa82b7e72267786fa84a"
NODE = "/out/MatMul_quant"


def digest(path):
    size, sha = trace.sha256_file(path)
    return {"path": str(path.resolve()), "bytes": size, "sha256": sha}


def signature(values):
    return [v.SerializeToString().hex() for v in values]


def compare(a, b, label):
    if a.dtype != b.dtype or a.shape != b.shape:
        raise ValueError(f"{label}: dtype or shape mismatch")
    if a.tobytes() == b.tobytes():
        return "bitwise"
    raise ValueError(f"{label}: values differ")


def diagnostic_compare(expected, actual, names):
    differing, outside = [], []
    max_abs = 0.0
    for name in names:
        lhs, rhs = expected[name], actual[name]
        if lhs.dtype != rhs.dtype or lhs.shape != rhs.shape:
            raise ValueError(f"diagnostic dtype/shape mismatch: {name}")
        if lhs.tobytes() != rhs.tobytes():
            differing.append(name)
        if not np.allclose(lhs, rhs, atol=1e-6, rtol=1e-5, equal_nan=False):
            outside.append(name)
        if lhs.size:
            max_abs = max(
                max_abs,
                float(np.max(np.abs(lhs.astype(np.float64) - rhs.astype(np.float64)))),
            )
    return {
        "bitwise_different_outputs": differing,
        "outside_diagnostic_tolerance": outside,
        "max_abs": max_abs,
    }


def make_instrumented(model, names, types):
    m = copy.deepcopy(model)
    for name, dtype in zip(names, types):
        m.graph.output.append(helper.make_tensor_value_info(name, dtype, None))
    return m.SerializeToString()


def micro_tests(refopt, dual=False):
    node = helper.make_node(
        "FixedMatMulInteger", ["a", "b", "za", "zb"], ["y"], domain="asr.ref"
    )
    inputs = [
        helper.make_tensor_value_info("a", TensorProto.UINT8, None),
        helper.make_tensor_value_info("b", TensorProto.INT8, None),
        helper.make_tensor_value_info("za", TensorProto.UINT8, None),
        helper.make_tensor_value_info("zb", TensorProto.INT8, None),
    ]
    graph = helper.make_graph(
        [node],
        "reference_micro",
        inputs,
        [helper.make_tensor_value_info("y", TensorProto.INT32, None)],
    )
    model = helper.make_model(
        graph,
        opset_imports=[helper.make_opsetid("", 17), helper.make_opsetid("asr.ref", 1)],
        ir_version=9,
    )
    session = ort.InferenceSession(
        model.SerializeToString(),
        sess_options=refopt,
        providers=["CPUExecutionProvider"],
    )
    b = np.full((2432, 192), -128, dtype=np.int8)
    records = []
    for av, zav in ((0, 0), (0, 255), (255, 0), (255, 255)):
        a = np.full((1, 32, 2432), av, dtype=np.uint8)
        y = session.run(
            None,
            {
                "a": a,
                "b": b,
                "za": np.array(zav, dtype=np.uint8),
                "zb": np.array(0, dtype=np.int8),
            },
        )[0]
        oracle = (a.astype(np.int64) - zav) @ b.astype(np.int64)
        if y.dtype != np.int32 or not np.array_equal(y.astype(np.int64), oracle):
            raise ValueError(f"micro oracle mismatch A={av} za={zav}")
        records.append(
            {
                "a": av,
                "za": zav,
                "b": -128,
                "zb": 0,
                "y_value": int(y.flat[0]),
                "y_sha256": trace.sha256_array(y),
                "oracle_exact": True,
            }
        )
    if dual:
        a = np.full((32, 1, 640), 255, dtype=np.uint8)
        b2 = np.full((640, 192), -128, dtype=np.int8)
        y = session.run(None, {"a": a, "b": b2, "za": np.array(0, dtype=np.uint8), "zb": np.array(0, dtype=np.int8)})[0]
        if not np.array_equal(y.astype(np.int64), a.astype(np.int64) @ b2.astype(np.int64)):
            raise ValueError("ffn micro oracle mismatch")
        records.append({"case": "ffn_extreme", "oracle_exact": True})
    negatives = []
    cases = [
        (
            "unsupported_shape",
            np.zeros((1, 1, 2432), dtype=np.uint8),
            0,
            "unsupported tensor shape",
        ),
        (
            "nonzero_b_zero_point",
            np.zeros((1, 32, 2432), dtype=np.uint8),
            1,
            "B zero point must be zero",
        ),
    ]
    cases = [(label, a, b, zb, expected) for label, a, zb, expected in cases]
    if dual:
        cases += [
            ("mismatched_out_a_ffn_b", np.zeros((1,32,2432), dtype=np.uint8), b2, 0, "unsupported tensor shape"),
            ("mismatched_ffn_a_out_b", np.zeros((32,1,640), dtype=np.uint8), b, 0, "unsupported tensor shape"),
            ("bad_ffn_shape", np.zeros((1,32,640), dtype=np.uint8), b2, 0, "unsupported tensor shape"),
            ("ffn_nonzero_zb", np.zeros((32,1,640), dtype=np.uint8), b2, 1, "B zero point must be zero"),
        ]
    for label, a, case_b, zb, expected in cases:
        try:
            session.run(
                None,
                {
                    "a": a,
                    "b": case_b,
                    "za": np.array(0, dtype=np.uint8),
                    "zb": np.array(zb, dtype=np.int8),
                },
            )
        except Exception as exc:
            if expected not in str(exc):
                raise ValueError(f"{label}: unrelated error: {exc}") from exc
            negatives.append(
                {
                    "case": label,
                    "status": "PASS",
                    "error_type": type(exc).__name__,
                    "message": str(exc),
                }
            )
        else:
            raise ValueError(f"{label}: unexpectedly accepted")
    return {"positive": records, "negative": negatives}


def run(args):
    for p in (args.original, args.rewritten, args.dll, args.audio, args.tokens):
        if not p.is_file():
            raise ValueError(f"input missing: {p}")
    provenance = {
        name: digest(getattr(args, name))
        for name in ("original", "rewritten", "dll", "audio", "tokens")
    }
    if provenance["original"]["sha256"] != MODEL_SHA:
        raise ValueError("original model hash mismatch")
    original = onnx.load(args.original, load_external_data=False)
    rewritten = onnx.load(args.rewritten, load_external_data=False)
    if signature(original.graph.input) != signature(rewritten.graph.input) or signature(
        original.graph.output
    ) != signature(rewritten.graph.output):
        raise ValueError("graph input/output contract changed")
    left = [i for i, n in enumerate(original.graph.node) if n.name == NODE]
    right = [i for i, n in enumerate(rewritten.graph.node) if n.name == NODE]
    if (
        len(left) != 1
        or left != right
        or len(original.graph.node) != len(rewritten.graph.node)
    ):
        raise ValueError("selected node missing/ambiguous or node count changed")
    selected = [NODE] + (["/feed_forward3/out_proj/MatMul_quant"] if args.dual else [])
    indices = []
    for name in selected:
        found = [i for i, n in enumerate(original.graph.node) if n.name == name]
        if len(found) != 1 or rewritten.graph.node[found[0]].name != name:
            raise ValueError(f"selected node missing/ambiguous: {name}")
        indices.append(found[0])
    for idx in indices:
        old, new = original.graph.node[idx], rewritten.graph.node[idx]
        if (
            old.domain not in ("", "ai.onnx")
            or old.op_type != "MatMulInteger"
            or new.domain != "asr.ref"
            or new.op_type != "FixedMatMulInteger"
            or list(old.input) != list(new.input)
            or list(old.output) != list(new.output)
            or len(old.input) != 4
            or len(old.output) != 1
            or old.attribute
            or new.attribute
        ):
            raise ValueError("selected replacement contract mismatch")
    if [
        (x.domain, x.version) for x in rewritten.opset_import if x.domain == "asr.ref"
    ] != [("asr.ref", 1)]:
        raise ValueError("reference domain version mismatch")
    if any(
        a.SerializeToString() != b.SerializeToString()
        for i, (a, b) in enumerate(zip(original.graph.node, rewritten.graph.node))
        if i not in indices
    ):
        raise ValueError("nonselected graph node changed")
    if signature(original.graph.initializer) != signature(rewritten.graph.initializer):
        raise ValueError("initializers changed")
    # Restore the exact original nodes and remove only our added opset. Comparing
    # the entire ModelProto also guards metadata, value_info and graph attributes.
    reverted = copy.deepcopy(rewritten)
    for idx in indices:
        reverted.graph.node[idx].CopyFrom(original.graph.node[idx])
    kept = [x for x in reverted.opset_import if x.domain != "asr.ref"]
    del reverted.opset_import[:]
    reverted.opset_import.extend(kept)
    if reverted.SerializeToString() != original.SerializeToString():
        raise ValueError("whole graph/model changed outside selected replacements")
    init = {x.name: numpy_helper.to_array(x) for x in original.graph.initializer}
    contracts = []
    for idx, a_shape, b_shape, y_shape, key in zip(indices,
            [(1, 32, 2432), (32, 1, 640)], [(2432, 192), (640, 192)],
            [(1, 32, 192), (32, 1, 192)], ["out", "ffn"]):
        old = original.graph.node[idx]
        b, zb = init[old.input[1]], init[old.input[3]]
        if b.shape != b_shape or b.dtype != np.int8 or zb.shape != () or zb.dtype != np.int8 or int(zb) != 0:
            raise ValueError("weight/zero-point contract mismatch")
        contracts.append((key, [old.input[0], old.input[2], old.output[0]], b, a_shape, y_shape))
    names = [name for _, group, *_ in contracts for name in group]
    types = [t for _ in contracts for t in (TensorProto.UINT8, TensorProto.UINT8, TensorProto.INT32)]
    opt = ort.SessionOptions()
    opt.graph_optimization_level = ort.GraphOptimizationLevel.ORT_DISABLE_ALL
    opt.intra_op_num_threads = 1
    opt.inter_op_num_threads = 1
    refopt = ort.SessionOptions()
    refopt.graph_optimization_level = ort.GraphOptimizationLevel.ORT_DISABLE_ALL
    refopt.intra_op_num_threads = 1
    refopt.inter_op_num_threads = 1
    refopt.register_custom_ops_library(str(args.dll.resolve()))
    try:
        ort.InferenceSession(
            str(args.rewritten), sess_options=opt, providers=["CPUExecutionProvider"]
        )
    except Exception as exc:
        if "FixedMatMulInteger" not in str(exc) or "not a registered" not in str(exc):
            raise ValueError(
                f"missing-registration failure was unrelated: {exc}"
            ) from exc
        missing_registration = {
            "status": "PASS",
            "error_type": type(exc).__name__,
            "message": str(exc),
        }
    else:
        raise ValueError(
            "rewritten model unexpectedly loaded without reference registration"
        )
    micro = micro_tests(refopt, args.dual)
    formal = [
        ort.InferenceSession(
            str(path), sess_options=options, providers=["CPUExecutionProvider"]
        )
        for path, options in ((args.original, opt), (args.rewritten, refopt))
    ]
    optimized_options = []
    for is_ref in (False, True):
        o = ort.SessionOptions()
        o.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        o.intra_op_num_threads = 1
        o.inter_op_num_threads = 1
        if is_ref:
            o.register_custom_ops_library(str(args.dll.resolve()))
        optimized_options.append(o)
    optimized = [
        ort.InferenceSession(
            str(path), sess_options=options, providers=["CPUExecutionProvider"]
        )
        for path, options in zip((args.original, args.rewritten), optimized_options)
    ]
    sessions = [
        ort.InferenceSession(
            make_instrumented(m, names, types),
            sess_options=o,
            providers=["CPUExecutionProvider"],
        )
        for m, o in ((original, opt), (rewritten, refopt))
    ]
    ins = [[(x.name, x.type, x.shape) for x in s.get_inputs()] for s in sessions]
    outs = [[(x.name, x.type, x.shape) for x in s.get_outputs()[:-len(names)]] for s in sessions]
    if ins[0] != ins[1] or outs[0] != outs[1]:
        raise ValueError("ORT session graph interface mismatch")
    state_names, _, initial = trace.state_shapes_and_init(sessions[0])
    original_out = [x.name for x in sessions[0].get_outputs()[:-len(names)]]
    waveform, wave_info = trace.read_wave(args.audio)
    if wave_info["sample_rate_hz"] != 16000:
        raise ValueError("requires 16 kHz mono PCM")
    recognizer = sherpa_onnx.OnlineRecognizer.from_zipformer2_ctc(
        tokens=str(args.tokens),
        model=str(args.original),
        num_threads=1,
        sample_rate=16000,
        feature_dim=80,
        enable_endpoint_detection=False,
        decoding_method="greedy_search",
        provider="cpu",
    )
    token_table, blank = trace.parse_tokens(args.tokens)
    metadata = {x.key: x.value for x in original.metadata_props}
    window, shift = int(metadata["T"]), int(metadata["decode_chunk_len"])
    trials = []
    for trial_id, samples in [
        ("full_real", waveform),
        ("short_real", waveform[:3200]),
        ("fresh_stream_repeat", waveform[:3200]),
    ]:
        stream = recognizer.create_stream()
        states = [{k: v.copy() for k, v in initial.items()} for _ in sessions]
        calls = []
        diagnostic = []
        diagnostic_states = [
            {k: v.copy() for k, v in initial.items()} for _ in optimized
        ]
        ids = [[], []]

        def drain():
            nonlocal states, diagnostic_states
            while recognizer.is_ready(stream):
                seq = len(calls)
                feat = np.asarray(
                    stream.get_frames(seq * shift, window), dtype=np.float32
                ).reshape(1, window, 80)
                before = [trace.hash_state(s)[0] for s in states]
                result = [
                    dict(
                        zip(
                            original_out + names,
                            session.run(original_out + names, {"x": feat, **state}),
                            strict=True,
                        )
                    )
                    for session, state in zip(sessions, states)
                ]
                for side in range(2):
                    formal_result = formal[side].run(
                        original_out, {"x": feat, **states[side]}
                    )
                    for name, value in zip(original_out, formal_result):
                        compare(
                            result[side][name],
                            value,
                            f"formal uninstrumented {trial_id}/{seq}/{side}/{name}",
                        )
                diagnostic_results = [
                    dict(
                        zip(
                            original_out,
                            session.run(original_out, {"x": feat, **state}),
                            strict=True,
                        )
                    )
                    for session, state in zip(optimized, diagnostic_states)
                ]
                diagnostic.append(
                    {
                        "chunk_seq": seq,
                        "original": diagnostic_compare(
                            result[0], diagnostic_results[0], original_out
                        ),
                        "rewritten": diagnostic_compare(
                            result[1], diagnostic_results[1], original_out
                        ),
                        "optimized_pair": diagnostic_compare(
                            diagnostic_results[0], diagnostic_results[1], original_out
                        ),
                    }
                )
                diagnostic_states = [
                    {name: r["new_" + name] for name in state_names}
                    for r in diagnostic_results
                ]
                modes = {
                    name: compare(
                        result[0][name], result[1][name], f"{trial_id}/{seq}/{name}"
                    )
                    for name in original_out + names
                }
                oracle_hashes = {}
                for side, r in enumerate(result):
                    for key, group, b, a_shape, y_shape in contracts:
                        a, za, y = (r[n] for n in group)
                        if (a.shape != a_shape or a.dtype != np.uint8 or za.shape != ()
                                or za.dtype != np.uint8 or y.shape != y_shape or y.dtype != np.int32):
                            raise ValueError(f"{trial_id}/{seq}/{key}: arithmetic contract mismatch")
                        oracle = (a.astype(np.int64) - np.int64(za)) @ b.astype(np.int64)
                        oracle_hashes[key] = trace.sha256_array(oracle)
                        if not np.array_equal(y.astype(np.int64), oracle):
                            raise ValueError(f"{trial_id}/{seq}/{key}: int64 oracle mismatch side={side}")
                    if args.capture_first and trial_id == "full_real" and seq == 0 and side == 0:
                        np.savez(args.capture_first, **{f"{key}_{suffix}": r[name]
                            for key, group, *_ in contracts
                            for suffix, name in zip(("a", "za", "y"), group)})
                    ids[side].extend(r["log_probs"].argmax(axis=2).reshape(-1).tolist())
                next_states = [
                    {name: r["new_" + name] for name in state_names} for r in result
                ]
                after = [trace.hash_state(s)[0] for s in next_states]
                calls.append(
                    {
                        "stream_id": trial_id,
                        "chunk_seq": seq,
                        "input_tensor_hash": trace.sha256_array(feat),
                        "input_state_hash": before,
                        "output_tensor_hash": [
                            trace.hash_state({n: r[n] for n in original_out})[0]
                            for r in result
                        ],
                        "next_state_hash": after,
                        "cores": {key: {
                            "a": [trace.sha256_array(r[group[0]]) for r in result],
                            "za": [int(r[group[1]]) for r in result],
                            "y": [trace.sha256_array(r[group[2]]) for r in result],
                            "oracle_exact_both": True, "oracle_dtype": "int64",
                            "oracle_sha256": oracle_hashes[key]}
                            for key, group, *_ in contracts},
                        "outputs_compared": len(original_out),
                        "comparison": "bitwise_exact",
                    }
                )
                if not args.dual:
                    # Preserve the legacy per-chunk report field for existing consumers.
                    c = calls[-1].pop("cores")["out"]
                    group = contracts[0][1]
                    a, za = result[1][group[0]], result[1][group[1]]
                    oracle = (a.astype(np.int64) - np.int64(za)) @ contracts[0][2].astype(np.int64)
                    c["oracle_sha256"] = trace.sha256_array(oracle)
                    calls[-1]["core"] = c
                states = next_states
                recognizer.decode_stream(stream)

        for start in range(0, len(samples), 1600):
            stream.accept_waveform(16000, samples[start : start + 1600])
            drain()
        stream.accept_waveform(16000, np.zeros(round(0.66 * 16000), dtype=np.float32))
        stream.input_finished()
        drain()
        tokens = [trace.collapse_ctc(x, token_table, blank) for x in ids]
        sherpa = recognizer.get_result_all(stream)
        if not calls or tokens[0] != tokens[1] or tokens[0] != list(sherpa.tokens):
            raise ValueError(f"{trial_id}: call count/text mismatch")
        trials.append(
            {
                "stream_id": trial_id,
                "real_samples": len(samples),
                "call_count_original": len(calls),
                "call_count_rewritten": len(calls),
                "tokens_original": tokens[0],
                "tokens_rewritten": tokens[1],
                "sherpa_text": sherpa.text,
                "sherpa_tokens": list(sherpa.tokens),
                "optimization_diagnostic": diagnostic,
                "chunks": calls,
            }
        )
    if trials[1]["chunks"] != [
        {**c, "stream_id": "short_real"} for c in trials[2]["chunks"]
    ]:
        raise ValueError("fresh stream restart differs from clean short stream")
    return {
        "status": "PASS",
        "invocation": sys.argv,
        "verifier": digest(Path(__file__)),
        "requirements": ["M03-FR-002", "M03-NUM-001", "M03-TM-001"],
        "test": "T-MODEL-02 CPU stage",
        "provenance": provenance,
        "environment": {
            "python": sys.version,
            "platform": platform.platform(),
            "onnx": onnx.__version__,
            "onnxruntime": ort.__version__,
            "sherpa": sherpa_onnx.__version__,
            "provider": "CPUExecutionProvider",
            "optimization": "ORT_DISABLE_ALL",
            "threads": 1,
        },
        "graph_guard": "PASS: exact serialized graph input/output, all non-selected nodes, and initializers; replacement domain/op/version/edges",
        "negative_missing_registration": missing_registration,
        "micro_tests": micro,
        "formal_uninstrumented_disable_all": "all outputs compared against instrumented counterparts each step",
        "optimization_diagnostic_policy": "separate exploratory ORT_ENABLE_ALL; independent state chains vs no-optimization; atol=1e-6 rtol=1e-5 predefined; not acceptance",
        "audio": wave_info,
        "trials": trials,
        "limits": [
            "CPU reference only; no PL, target-board, CER or performance acceptance",
            "Formal acceptance requires exact dtype, shape, and bytes, including signed zero",
            "Fresh stream reconstruction is tested; endpoint-triggered sherpa reset is not tested",
        ],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("original", "rewritten", "dll", "audio", "tokens", "output-dir"):
        p.add_argument("--" + name, type=Path, required=True)
    p.add_argument("--dual", action="store_true")
    p.add_argument("--capture-first", type=Path)
    args = p.parse_args()
    if args.output_dir.exists() and any(args.output_dir.iterdir()):
        print("output directory must be fresh", file=sys.stderr)
        return 2
    args.output_dir.mkdir(parents=True, exist_ok=True)
    try:
        result = run(args)
    except Exception as exc:
        result = {"status": "FAIL", "error_type": type(exc).__name__, "error": str(exc)}
        (args.output_dir / "result.json").write_text(
            json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        print(json.dumps(result, ensure_ascii=False), file=sys.stderr)
        return 1
    (args.output_dir / "result.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "status": result["status"],
                "calls": [x["call_count_original"] for x in result["trials"]],
                "output": str(args.output_dir),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
