"""Evaluate one dense pointwise Conv replacement on a real streaming WAV."""

import argparse
import copy
import json
import math
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
from time import perf_counter_ns

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper
import onnxruntime as ort
import sherpa_onnx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/model_preparation"))
from compile_work_schedule import compile_schedule, load_profile
from pointwise_conv_gemm import folded_epilogue, nchw_epilogue, quantize_activation, quantize_weights, tiled_accumulate
from prepare_ffn_batch import FROZEN_MODEL_SHA256, identify, sha256
from reference_pack import pack
import trace_stream as trace


TARGETS = {"pointwise_conv1": (128, 384), "pointwise_conv2": (384, 128)}
HEIGHT, WIDTH = 32, 19


def session(path):
    options = ort.SessionOptions()
    options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_DISABLE_ALL
    options.intra_op_num_threads = options.inter_op_num_threads = 1
    options.log_severity_level = 3
    return ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])


def make_models(model, directory, target):
    k, n = TARGETS[target]
    node_name = f"/{target}/Conv"
    prefix = f"asr_{target}_"
    inferred = onnx.shape_inference.infer_shapes(model)
    typed = {v.name: v for v in inferred.graph.value_info}
    weights = {v.name: v for v in model.graph.initializer}
    index, = (i for i, node in enumerate(model.graph.node) if node.name == node_name)
    node = model.graph.node[index]
    attrs = {a.name: helper.get_attribute_value(a) for a in node.attribute}
    expected = dict(dilations=[1, 1], group=1, kernel_shape=[1, 1], pads=[0, 0, 0, 0], strides=[1, 1])
    if node.op_type != "Conv" or node.domain or attrs != expected or len(node.input) != 3:
        raise ValueError("unexpected frozen Conv contract")
    x, weight_name, bias_name = node.input
    y, = node.output
    weights_fp = numpy_helper.to_array(weights[weight_name])
    bias = numpy_helper.to_array(weights[bias_name])
    if weights_fp.shape != (n, k, 1, 1) or bias.shape != (n,) or bias.dtype != np.float32:
        raise ValueError("unexpected frozen weight or bias geometry")
    b, sw = quantize_weights(weights_fp[:, :, 0, 0].T)
    if any(name.startswith(prefix) for op in model.graph.node for name in (*op.input, *op.output)):
        raise ValueError("candidate name collision")

    residual = ()
    if target == "pointwise_conv2":
        add, = (op for op in model.graph.node if op.name == "/Add_1")
        if (add.op_type != "Add" or add.domain or add.attribute
                or list(add.input) != ["/Slice_output_0", y] or len(add.output) != 1):
            raise ValueError("unexpected frozen FP32 residual contract")
        residual = (add.input[0], add.output[0])
        if any(typed[name].type.tensor_type.elem_type != TensorProto.FLOAT for name in (*residual, y)):
            raise ValueError("expected FP32 residual edges")
    instrumented = copy.deepcopy(model)
    instrumented.graph.output.extend(typed[name] for name in (x, y, *residual))
    onnx.save_model(instrumented, directory / "capture.onnx")
    candidate = copy.deepcopy(model)
    nhwc, q, sx, za, acc, fp, gain, scaled, biased, w, scale, zb = (
        prefix + name for name in ("nhwc", "q", "sx", "za", "acc", "fp", "gain", "scaled", "biased", "w", "sw", "zb"))
    replacement = [
        helper.make_node("Transpose", [x], [nhwc], perm=[0, 2, 3, 1]),
        helper.make_node("DynamicQuantizeLinear", [nhwc], [q, sx, za]),
        helper.make_node("MatMulInteger", [q, w, za, zb], [acc]),
        helper.make_node("Cast", [acc], [fp], to=TensorProto.FLOAT),
        helper.make_node("Mul", [sx, scale], [gain]),
        helper.make_node("Mul", [fp, gain], [scaled]),
        helper.make_node("Add", [scaled, bias_name], [biased]),
        helper.make_node("Transpose", [biased], [y], perm=[0, 3, 1, 2]),
    ]
    for i, op in enumerate(replacement):
        op.name = prefix + str(i) + "_" + op.op_type
    del candidate.graph.node[index]
    for i, op in enumerate(replacement):
        candidate.graph.node.insert(index + i, op)
    candidate.graph.initializer.extend((numpy_helper.from_array(b, w), numpy_helper.from_array(sw, scale),
                                        numpy_helper.from_array(np.array(0, dtype=np.int8), zb)))
    onnx.checker.check_model(candidate)
    reverted = copy.deepcopy(candidate)
    del reverted.graph.node[index:index + len(replacement)]
    reverted.graph.node.insert(index, node)
    del reverted.graph.initializer[-3:]
    if reverted.SerializeToString() != model.SerializeToString():
        raise ValueError("graph edits exceed the selected Conv and its three initializers")
    onnx.save_model(candidate, directory / "model.pointwise_conv_candidate.onnx")
    candidate.graph.output.extend((*(typed[name] for name in (x, y, *residual)),
                                   helper.make_tensor_value_info(q, TensorProto.UINT8, ["N", HEIGHT, WIDTH, k]),
                                   helper.make_tensor_value_info(sx, TensorProto.FLOAT, []),
                                   helper.make_tensor_value_info(za, TensorProto.UINT8, []),
                                   helper.make_tensor_value_info(acc, TensorProto.INT32, ["N", HEIGHT, WIDTH, n])))
    onnx.save_model(candidate, directory / "candidate_probes.onnx")
    return x, y, residual, (q, sx, za, acc), b, sw, bias


def errors(got, reference):
    if not np.isfinite(got).all() or not np.isfinite(reference).all():
        raise ValueError("non-finite evaluation result")
    delta = got.astype(np.float64) - reference
    rms = float(np.sqrt(np.mean(delta ** 2)))
    ref_rms = float(np.sqrt(np.mean(reference.astype(np.float64) ** 2)))
    return {"max_abs": float(np.abs(delta).max()), "rmse": rms,
            "relative_rmse": rms / ref_rms if ref_rms else None}


def timed(function):
    values = []
    for _ in range(7):
        start = perf_counter_ns()
        function()
        values.append((perf_counter_ns() - start) / 1000)
    return statistics.median(values[2:])


def transport(tile, a, b, za, acc, out):
    m, k = a.shape
    n = b.shape[1]
    positions = math.ceil(m / tile)
    columns = math.ceil(n / tile)
    profile = load_profile()
    profile["tile"].update(rows=tile, cols=tile)
    profile["capacities"].update(m7_slice_operand_bytes=tile * 128, m7_output_tile_bytes=tile ** 2 * 4)
    rows_per_job = profile["capacities"]["max_work_count_per_job"] // columns
    if rows_per_job < 1:
        raise ValueError("one output-row tile cannot fit existing work budget")
    batch_rows = rows_per_job * tile
    tx_bytes = rx_bytes = jobs = works = 0
    sample = None
    for start in range(0, m, batch_rows):
        rows = min(batch_rows, m - start)
        schedule = compile_schedule(rows, k, n, profile=profile)
        jobs += 1
        works += len(schedule["works"])
        tx_bytes += sum(w["input_bytes"] for w in schedule["works"])
        rx_bytes += sum(w["output_bytes"] for w in schedule["works"])
        if start == 0:
            work = schedule["works"][0]
            packet = pack(work, a[:rows], b, za)
            recovered = np.zeros((tile, tile), dtype=np.int64)
            for left, right in zip(work["segments"][1::2], work["segments"][2::2], strict=True):
                aq = np.frombuffer(packet, dtype="u1", count=tile * 64, offset=left["byte_offset"]).reshape(tile, 64)
                bq = np.frombuffer(packet, dtype="i1", count=tile * 64, offset=right["byte_offset"]).reshape(64, tile)
                recovered += (aq.astype(np.int64) - int(za)) @ bq.astype(np.int64)
            np.testing.assert_array_equal(recovered, acc[:tile, :tile])
            (out / f"tile{tile}_input.bin").write_bytes(packet)
            (out / f"tile{tile}_golden.bin").write_bytes(recovered.astype("<i4").tobytes())
            sample = work["input_bytes"]
    assert works == positions * columns and rx_bytes == m * n * 4
    # Candidate reuse models count each resident operand once over its reuse domain.
    # This target is tile-aligned on both arrays and K is a multiple of the slice.
    assert m % tile == n % tile == k % 64 == 0
    resident_weights = m * k * columns + k * n + works * 8
    return {"tile": tile, "jobs_at_max_96_work": jobs, "works": works, "tx_bytes": tx_bytes, "rx_bytes": rx_bytes,
            "first_packet_bytes": sample, "serial_dma_floor_ms_at_800_MBps": (tx_bytes + rx_bytes) / 800000,
            "hypothetical_resident_b_tx_bytes": resident_weights,
            "hypothetical_resident_b_and_a_reuse_tx_bytes": m * k + k * n + works * 8,
            "ideal_sustained_mac_floor_ms_at_100MHz": (m * k * n) / (tile ** 2 * 100000)}


def replay_m8(tile, directory, k_total):
    """Replay the representative canonical packet with real M8 and its existing testbench."""
    iverilog, vvp = shutil.which("iverilog"), shutil.which("vvp")
    if not iverilog or not vvp:
        raise RuntimeError("RTL replay requires iverilog and vvp on PATH")
    replay = directory / f"m8_{tile}"
    replay.mkdir()
    packet = (directory / f"tile{tile}_input.bin").read_bytes()
    golden = np.fromfile(directory / f"tile{tile}_golden.bin", dtype="<i4")
    span = tile * 64
    slices, tail = divmod(k_total, 64)
    if tail or not slices or len(packet) != 8 + 2 * slices * span or golden.size != tile ** 2:
        raise ValueError("unexpected full-K packet geometry")
    lines = ["1", f"1 0 0 {packet[0]} {slices}", *map(str, golden)]
    for i in range(slices):
        a_start = 8 + 2 * i * span
        a = np.frombuffer(packet, dtype=np.uint8, count=span, offset=a_start).reshape(tile, 64)
        b = np.frombuffer(packet, dtype=np.uint8, count=span, offset=a_start + span).reshape(64, tile)
        lines.append(f"{i} {i * 64} 64 {int(i == slices - 1)}")
        lines.extend(f"{int.from_bytes(a[:, k].tobytes(), 'little'):x} "
                     f"{int.from_bytes(b[k, :].tobytes(), 'little'):x}" for k in range(64))
    stim, exe = replay / "vectors.txt", replay / "simulation.vvp"
    stim.write_text("\n".join(lines) + "\n", encoding="ascii")
    sources = [ROOT / p for p in ("pl/tb/compute/tb_projection_replay.sv",
                                   "pl/rtl/compute/compute_engine_top.sv", "pl/rtl/compute/systolic_array.sv")]
    compile_command = [iverilog, "-g2012", "-s", "tb_projection_replay", f"-Ptb_projection_replay.M_ROWS={tile}",
                       f"-Ptb_projection_replay.N_COLS={tile}", f"-Ptb_projection_replay.DSP_ROWS={12 if tile == 16 else -1}",
                       "-o", str(exe), *map(str, sources)]
    sim_command = [vvp, str(exe), "+STIM=" + stim.as_posix()]
    steps = []
    for name, cmd in (("compile", compile_command), ("simulation", sim_command)):
        run = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=120, check=False)
        log = replay / f"{name}.log"
        log.write_text(run.stdout, encoding="utf-8")
        if run.returncode or (name == "simulation" and "PASS projection replay works=1" not in run.stdout):
            raise RuntimeError(f"M8 {tile} {name} failed: {log}")
        steps.append({"command": cmd, "exit_code": run.returncode, "log": identify(log)})
    return {"status": "PASS", "tile": tile, "integer_outputs": int(golden.size),
            "sources": [identify(path) for path in sources], "steps": steps}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for opt in ("model", "audio", "tokens", "output-dir"):
        parser.add_argument("--" + opt, type=Path, required=True)
    parser.add_argument("--rtl", action="store_true", help="also replay both representative tiles in M8 RTL")
    parser.add_argument("--node", choices=tuple(TARGETS), default="pointwise_conv1")
    args = parser.parse_args()
    if sha256(args.model) != FROZEN_MODEL_SHA256:
        raise ValueError("unexpected source model SHA-256")
    out = args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=False)
    model = onnx.load(args.model, load_external_data=False)
    x_name, y_name, residual, probes, b, sw, bias = make_models(model, out, args.node)
    k, n = TARGETS[args.node]
    m = HEIGHT * WIDTH
    probe_names = [x_name, y_name, *residual, *probes]
    original = session(args.model)
    captured = session(out / "capture.onnx")
    uninstrumented = session(out / "model.pointwise_conv_candidate.onnx")
    changed = session(out / "candidate_probes.onnx")
    state_names, state_shapes, baseline_states = trace.state_shapes_and_init(original)
    changed_states = baseline_states.copy()
    metadata = {item.key: item.value for item in model.metadata_props}
    waveform, wave_info = trace.read_wave(args.audio)
    if wave_info["sample_rate_hz"] != 16000:
        raise ValueError("expected 16 kHz input")
    recognizer = sherpa_onnx.OnlineRecognizer.from_zipformer2_ctc(
        tokens=str(args.tokens), model=str(args.model), num_threads=1, sample_rate=16000, feature_dim=80,
        enable_endpoint_detection=False, decoding_method="greedy_search", provider="cpu")
    names = [item.name for item in original.get_outputs()]
    baseline_ids, changed_ids, per_chunk = [], [], []
    estimates = []
    output_calibration = None

    def observe(index, feed, reference):
        nonlocal changed_states, output_calibration
        candidate_feed = {"x": feed["x"], **changed_states}
        logits, *values = changed.run([*names, *probe_names], candidate_feed)
        next_states = values[:len(state_names)]
        tensors = dict(zip(probe_names, values[len(state_names):], strict=True))
        y = tensors[y_name]
        q, sx, za, acc = (tensors[name] for name in probes)
        plain = uninstrumented.run(names, candidate_feed)
        trace.compare_tensor_bytes(dict(zip(names, plain, strict=True)),
                                   dict(zip(names, [logits, *next_states], strict=True)),
                                   names, f"candidate/instrumented chunk {index}")
        for name, value in zip(state_names, next_states, strict=True):
            if value.shape != state_shapes[name] or value.dtype != feed[name].dtype or not np.isfinite(value).all():
                raise ValueError(f"invalid candidate streaming state: {name}")
        np.testing.assert_array_equal(plain[names.index("new_processed_lens")], reference["new_processed_lens"])
        changed_states = dict(zip(state_names, next_states, strict=True))
        trace.compare_tensor_bytes(reference, tensors, [x_name], f"pre-Conv activation chunk {index}")
        activation = tensors[x_name].transpose(0, 2, 3, 1)
        if activation.shape != (1, HEIGHT, WIDTH, k):
            raise ValueError(f"unexpected pointwise activation {activation.shape}")
        qa, ref_scale, ref_za = quantize_activation(activation)
        if ref_scale != sx or ref_za != za or not np.array_equal(qa, q):
            raise ValueError(f"NumPy and ONNX activation quantization differ on chunk {index}")
        q2 = q.reshape(-1, b.shape[0])
        direct = (q2.astype(np.int64) - int(za)) @ b.astype(np.int64)
        acc2 = acc.reshape(direct.shape)
        np.testing.assert_array_equal(acc2, direct)
        baseline_result = reference[y_name].transpose(0, 2, 3, 1).reshape(direct.shape)
        y2 = y.transpose(0, 2, 3, 1).reshape(direct.shape)
        folded = folded_epilogue(acc2, sx, sw, bias)
        np.testing.assert_array_equal(folded, y2)
        gain = np.float32(sx) * sw
        conv_nchw = nchw_epilogue(acc2, gain, bias, HEIGHT, WIDTH)
        np.testing.assert_array_equal(conv_nchw.view("u4"), y.view("u4"))
        residual_result = None
        if residual:
            skip_name, sum_name = residual
            skip, total = (tensors[name] for name in residual)
            trace.compare_tensor_bytes(reference, tensors, [skip_name], f"residual skip chunk {index}")
            if any(value.shape != (1, n, HEIGHT, WIDTH) or value.dtype != np.float32
                   or not np.isfinite(value).all() for value in (skip, total, conv_nchw)):
                raise ValueError("residual must be equal-shape finite FP32 without broadcasting")
            expected_sum = np.add(skip, conv_nchw, dtype=np.float32)
            np.testing.assert_array_equal(total.view("u4"), expected_sum.view("u4"))
            residual_result = {"fp32_exact_values": int(total.size), "skip_bitwise_equal_to_original": True,
                               "vs_original": errors(total, reference[sum_name])}
        unfused = acc2.astype(np.float32) * np.float32(sx) * sw + bias
        u8_out, out_scale, out_za = quantize_activation(y2)
        if output_calibration is None:
            _, static_scale, static_za = quantize_activation(baseline_result)
            output_calibration = static_scale, static_za
        static_scale, static_za = output_calibration
        static_q = np.rint(y2 / static_scale) + int(static_za)
        roundtrip = (u8_out.astype(np.float32) - int(out_za)) * out_scale
        static_roundtrip = (np.clip(static_q, 0, 255) - int(static_za)) * static_scale
        base = reference["log_probs"].argmax(axis=2).ravel()
        actual = logits.argmax(axis=2).ravel()
        baseline_ids.extend(base.tolist())
        changed_ids.extend(actual.tolist())
        per_chunk.append({"chunk": index, "scale": float(sx), "za": int(za),
                          "onnx_vs_numpy_matching_scale": bool(ref_scale == sx),
                          "onnx_vs_numpy_matching_za": bool(ref_za == za),
                          "onnx_vs_numpy_different_u8": int(np.count_nonzero(qa != q)),
                          "conv_error": errors(y2, baseline_result), "log_probs_error": errors(logits, reference["log_probs"]),
                          "argmax_changes": int(np.count_nonzero(base != actual)),
                          "argmax_frames": int(base.size),
                          **({"residual": residual_result} if residual else {}),
                          "folded_vs_two_multiplies": errors(folded, unfused),
                          "optional_output_u8": {
                              "dynamic_roundtrip": errors(roundtrip, y2),
                              "first_chunk_calibration_roundtrip": errors(static_roundtrip, y2),
                              "first_chunk_calibration_clipped_values": int(np.count_nonzero((static_q < 0) | (static_q > 255))),
                          },
                          "host_median_us": {
                              "nchw_to_u8": timed(lambda: quantize_activation(activation)),
                              "two_multiplies_fp32": timed(lambda: acc2.astype(np.float32) * np.float32(sx) * sw + bias),
                              "folded_fp32": timed(lambda: folded_epilogue(acc2, sx, sw, bias)),
                              "folded_then_nchw_copy": timed(lambda: folded_epilogue(acc2, sx, sw, bias).reshape(
                                  1, HEIGHT, WIDTH, -1).transpose(0, 3, 1, 2).copy()),
                              "direct_nchw_write": timed(lambda: nchw_epilogue(acc2, gain, bias, HEIGHT, WIDTH)),
                          }})
        if index == 0:
            for tile in (8, 16):
                np.testing.assert_array_equal(tiled_accumulate(q2, b, za, tile), direct)
                estimates.append(transport(tile, q2, b, za, acc2, out))

    def instrumented_output(name):
        return dict(output_name=name, stable_id=name, op_type="Add" if name in residual else "Conv",
                    node_name="/Add_1" if name in residual else f"/{args.node}/Conv",
                    output_index=0, output_role="activation")

    trial = trace.run_one_trial(trial_id="pointwise", recognizer=recognizer, original_session=original,
                                get_instrumented_session=lambda _: captured, state_names=state_names,
                                state_shapes=state_shapes, initial_state_template=baseline_states,
                                selected_nodes=[instrumented_output(name) for name in (x_name, y_name, *residual)],
                                real_samples=waveform, sample_rate=16000, feature_window=int(metadata["T"]),
                                feature_dim=80, feature_shift=int(metadata["decode_chunk_len"]), pcm_chunk_ms=100,
                                tail_padding_seconds=trace.DEFAULT_TAIL_PADDING_SECONDS, observe_tensors=observe)
    table, blank = trace.parse_tokens(args.tokens)
    baseline_text = " ".join(trace.collapse_ctc(baseline_ids, table, blank))
    changed_text = " ".join(trace.collapse_ctc(changed_ids, table, blank))
    count = [node for node in model.graph.node if node.op_type == "Conv"]
    grouped = [node.name for node in count if next((a.i for a in node.attribute if a.name == "group"), 1) != 1]
    data = {"status": "PASS_ARITHMETIC", "deployable": False, "hardware": "NOT_RUN",
            "model": identify(args.model), "audio": identify(args.audio), "tokens": identify(args.tokens),
            "graph": identify(out / "model.pointwise_conv_candidate.onnx"),
            "sources": [identify(Path(__file__)), identify(ROOT / "scripts/model_preparation/pointwise_conv_gemm.py")],
            "command": [sys.executable, *sys.argv], "ort": ort.__version__, "numpy": np.__version__,
            "node": f"/{args.node}/Conv", "graph_edits": "selected Conv and three initializers verified by reversal",
            "conv_inventory": {"conv": len(count), "grouped": len(grouped),
                                                "dense_nodes": [node.name for node in count if node.name not in grouped]},
            "gemm": {"m": m, "k": k, "n": n, "mac_per_chunk": m * k * n},
            "transport_estimates": estimates, "chunks": per_chunk,
            "rtl_m8": [replay_m8(tile, out, k) for tile in (8, 16)] if args.rtl else "NOT_RUN",
            "candidate_instrumentation_check": "all outputs bitwise identical; state dtype/shape/finite and processed_lens checked",
            "baseline_ctc": baseline_text, "candidate_ctc": changed_text, "same_ctc": baseline_text == changed_text,
            "baseline_trace_calls": trial["graph_call_count"]}
    (out / "results.json").write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"PASS arithmetic: {len(per_chunk)} chunks; CTC agreement={data['same_ctc']}; {out / 'results.json'}")


if __name__ == "__main__":
    main()
