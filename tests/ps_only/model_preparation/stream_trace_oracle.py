"""Replay M3.S02 trace artifacts without calling the trace implementation."""

from __future__ import annotations

import hashlib
import json
import math
import wave
from collections import defaultdict
from pathlib import Path
from typing import Any

from real_model_oracle import (
    MODEL_FILENAME,
    MODEL_SHA256,
    VerificationError,
    _create_ort_stream_state,
    _read_mono_pcm16,
    file_record,
    sha256_file,
)


WAV_0_SHA256 = "668bf8df51a10027b84d5d8816a1ce11ae93545538dc05cfe2aa6811d399c250"
FEATURE_SHAPE = (1, 77, 80)
FRAME_SHIFT = 64
STATE_COUNT = 74
REPRESENTATIVE_NODES = {
    "/Reshape_output_0_QuantizeLinear": ("DynamicQuantizeLinear", ("uint8", "float32", "uint8")),
    "/out/MatMul_quant": ("MatMulInteger", ("int32",)),
}
REQUIRED_TRACE_CHECKS = (
    "all_ready_trials_ctc_match_sherpa",
    "full_real_wav_ctc_matches_sherpa",
    "gap_restarts_match_clean_oracle",
    "original_outputs_bitwise_equal",
    "short_input_has_graph_call_only_after_tail",
    "short_input_has_no_graph_call_without_tail",
    "silence_decodes_without_tokens",
    "tail_padding_adds_graph_calls",
)


def _equal(actual: Any, expected: Any, label: str) -> None:
    if actual != expected:
        raise VerificationError(f"{label}: expected {expected!r}, observed {actual!r}")


def _tensor_bytes(array: Any) -> bytes:
    return array.astype(array.dtype.newbyteorder("<"), copy=False).tobytes(order="C")


def _tensor_digest(array: Any) -> str:
    return hashlib.sha256(_tensor_bytes(array)).hexdigest()


def _state_digest(state: dict[str, Any]) -> tuple[str, dict[str, str]]:
    combined = hashlib.sha256()
    individual = {}
    for name in sorted(state):
        array = state[name]
        dims = json.dumps(list(array.shape), separators=(",", ":"))
        data = _tensor_bytes(array)
        combined.update(f"{name}\0{array.dtype}\0{dims}\0".encode("utf-8"))
        combined.update(data)
        individual[name] = hashlib.sha256(data).hexdigest()
    return combined.hexdigest(), individual


def _tensor_record(record: dict[str, Any], array: Any, label: str) -> None:
    import numpy as np

    _equal(record["dtype"], str(array.dtype), f"{label} dtype")
    _equal(record["shape"], list(array.shape), f"{label} shape")
    _equal(record["sha256"], _tensor_digest(array), f"{label} bytes SHA256")
    _equal(record["all_finite"], True, f"{label} recorded finite flag")
    _equal(bool(np.isfinite(array).all()), True, f"{label} finite values")


def _check_instrumentation(
    model_path: Path, instrumented_path: Path, graph_report: dict[str, Any]
) -> dict[str, tuple[str, str, int, int, str]]:
    import onnx

    onnx.checker.check_model(str(instrumented_path))
    original = onnx.load(model_path, load_external_data=False)
    instrumented = onnx.load(instrumented_path, load_external_data=False)
    original_names = [item.name for item in original.graph.output]
    expected = {}
    for node_index, node in enumerate(original.graph.node):
        if node.name not in REPRESENTATIVE_NODES:
            continue
        op, dtypes = REPRESENTATIVE_NODES[node.name]
        _equal(node.op_type, op, f"original node {node.name} op")
        _equal(len(node.output), len(dtypes), f"original node {node.name} output count")
        for output_index, (name, dtype) in enumerate(zip(node.output, dtypes, strict=True)):
            expected[name] = (node.name, op, node_index, output_index, dtype)
    _equal(len(expected), 4, "representative output count")
    appended = [item.name for item in instrumented.graph.output[len(original_names) :]]
    _equal(sorted(appended), sorted(expected), "appended intermediate outputs")
    _equal(graph_report["added_graph_outputs"], appended, "reported intermediate outputs")
    _equal(graph_report["original_graph_output_names"], original_names, "reported original output order")
    for item in graph_report["intermediate_nodes"]:
        name = item["output_name"]
        _equal(
            (item["node_name"], item["op_type"], item["node_index"], item["output_index"]),
            expected[name][:4],
            f"{name} original graph provenance",
        )
    _equal(sorted(item["output_name"] for item in graph_report["intermediate_nodes"]), sorted(expected), "node record coverage")

    del instrumented.graph.output[len(original_names) :]
    _equal(instrumented == original, True, "instrumentation changes only appended output declarations")
    return expected


class _TraceReplay:
    def __init__(self, model_dir: Path, trace_dir: Path, trace: dict[str, Any]) -> None:
        import onnxruntime as ort
        import sherpa_onnx

        model_path = model_dir / MODEL_FILENAME
        instrumented_path = trace_dir / "raw" / "instrumented_original_graph.onnx"
        graph_report = trace["instrumented_graph"]
        _equal(graph_report["sha256"], sha256_file(instrumented_path), "saved instrumented graph SHA256")
        _equal(graph_report["onnx_checker_status"], "PASS", "saved instrumented graph checker status")
        self.shape_probe = graph_report["runtime_shape_probe"]
        _equal(self.shape_probe["saved_outputs_bitwise_equal_to_probe"], True, "reported saved-vs-probe equality")
        _equal(self.shape_probe["trial_id"], trace["main_trace"]["trial_id"], "shape probe trial")
        _equal(self.shape_probe["chunk_seq"], 0, "shape probe chunk")
        self.intermediates = _check_instrumentation(model_path, instrumented_path, graph_report)
        self.original, inputs, self.state_map, self.initial_state = _create_ort_stream_state(model_path)
        self.output_names = [item.name for item in self.original.get_outputs()]
        _equal(inputs["x"].shape, ["N", *FEATURE_SHAPE[1:]], "original feature input declaration")
        _equal(len(self.initial_state), STATE_COUNT, "original state input count")
        _equal(len(self.output_names), STATE_COUNT + 1, "original output count")
        _equal(trace["trace_configuration"]["state_names"], list(self.state_map), "reported ordered state names")

        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_DISABLE_ALL
        self.instrumented = ort.InferenceSession(
            str(instrumented_path), sess_options=options, providers=["CPUExecutionProvider"]
        )
        self.instrumented_names = [item.name for item in self.instrumented.get_outputs()]
        _equal(self.instrumented_names[:len(self.output_names)], self.output_names, "runtime original output order")
        self.recognizer = sherpa_onnx.OnlineRecognizer.from_zipformer2_ctc(
            tokens=str(model_dir / "tokens.txt"), model=str(model_path), num_threads=1,
            sample_rate=16000, feature_dim=FEATURE_SHAPE[2], provider="cpu",
            enable_endpoint_detection=False, decoding_method="greedy_search",
        )
        rows = (model_dir / "tokens.txt").read_text(encoding="utf-8").splitlines()
        self.tokens = {int(index): token for token, index in (row.rsplit(maxsplit=1) for row in rows)}
        blank_ids = [index for index, token in self.tokens.items() if token == "<blk>"]
        _equal(len(blank_ids), 1, "blank token count")
        self.blank_token_id = blank_ids[0]
        self.checked_samples: set[tuple[str, int, str]] = set()
        self.node_samples: dict[tuple[str, int], dict[str, Any]] = defaultdict(dict)
        samples_file = trace_dir / "node_samples.json"
        samples = json.loads(samples_file.read_text(encoding="utf-8"))
        _equal(samples["model_sha256"], MODEL_SHA256, "node samples model binding")
        for sample in samples["samples"]:
            key = (sample["trial_id"], sample["chunk_seq"])
            name = sample["output_name"]
            if name in self.node_samples[key]:
                raise VerificationError(f"duplicate intermediate sample: {key} {name}")
            self.node_samples[key][name] = sample

    def _check_intermediates(self, trial_id: str, seq: int, output: dict[str, Any]) -> None:
        chunk_samples = self.node_samples[trial_id, seq]
        _equal(sorted(chunk_samples), sorted(self.intermediates), f"{trial_id} chunk {seq} intermediate coverage")
        for name, sample in chunk_samples.items():
            value = output[name]
            label = f"{trial_id} chunk {seq} {name}"
            node_name, op, _, index, dtype = self.intermediates[name]
            _equal((sample["node_name"], sample["op_type"], sample["output_index"]), (node_name, op, index), f"{label} provenance")
            _equal(str(value.dtype), dtype, f"{label} op output dtype")
            _tensor_record(sample, value, label)
            _equal(sample["element_count"], value.size, f"{label} element count")
            _equal(sample["sample_values"], value.ravel()[:sample["sample_value_limit"]].tolist(), f"{label} sample prefix")
            _equal(sample["minimum"], float(value.min()), f"{label} minimum")
            _equal(sample["maximum"], float(value.max()), f"{label} maximum")
            self.checked_samples.add((trial_id, seq, name))

    def replay(
        self, trial: dict[str, Any], samples: Any, rate: int, block: int, tail: int, *,
        finish: bool, silence: bool, captured_outputs: list[dict[str, bytes]] | None,
    ) -> dict[str, Any]:
        import numpy as np

        trial_id = trial["trial_id"]
        real_samples = 0 if silence else int(samples.size)
        _equal(trial["input_samples"], int(samples.size), f"{trial_id} input sample count")
        _equal(trial["real_input_samples"], real_samples, f"{trial_id} real sample count")
        _equal(trial["real_input_duration_seconds"], real_samples / rate, f"{trial_id} real duration")
        _equal(trial["waveform_chunk_samples"], block, f"{trial_id} waveform chunk size")
        _equal(trial["synthetic_tail_samples"], tail, f"{trial_id} zero tail size")
        _equal(trial["input_finished_called"], finish, f"{trial_id} EOF")
        original_state = {name: value.copy() for name, value in self.initial_state.items()}
        instrumented_state = {name: value.copy() for name, value in self.initial_state.items()}
        initial_digest, initial_tensors = _state_digest(original_state)
        _equal(trial["initial_state_sha256"], initial_digest, f"{trial_id} initial state digest")
        _equal(trial["initial_state_tensor_sha256"], initial_tensors, f"{trial_id} all initial tensor digests")
        stream = self.recognizer.create_stream()
        observed = []
        argmax_ids: list[int] = []

        def drain(trigger: str) -> None:
            nonlocal original_state, instrumented_state
            while self.recognizer.is_ready(stream):
                seq = len(observed)
                label = f"{trial_id} chunk {seq}"
                if seq >= len(trial["chunks"]):
                    raise VerificationError(f"{label} was ready during independent replay but absent from trace")
                reported = trial["chunks"][seq]
                _equal(reported["trial_id"], trial_id, f"{label} trial identity")
                _equal(reported["chunk_seq"], seq, f"{label} sequence")
                _equal(reported["feature_frame_start"], seq * FRAME_SHIFT, f"{label} frame offset")
                _equal(reported["feature_frame_count"], FEATURE_SHAPE[1], f"{label} frame count")
                _equal(reported["trigger"]["kind"], trigger, f"{label} readiness trigger")
                frames = stream.get_frames(seq * FRAME_SHIFT, FEATURE_SHAPE[1])
                features = np.asarray(frames, dtype=np.float32).reshape(FEATURE_SHAPE)
                _tensor_record(reported["input_feature"], features, f"{label} Fbank")
                before_hash, before_tensors = _state_digest(original_state)
                _equal(reported["input_state_sha256"], before_hash, f"{label} input state digest")
                _equal(reported["input_state_tensor_sha256"], before_tensors, f"{label} all input tensor digests")
                original = dict(zip(self.output_names, self.original.run(None, {"x": features, **original_state}), strict=True))
                modified = dict(zip(self.instrumented_names, self.instrumented.run(None, {"x": features, **instrumented_state}), strict=True))
                original_bytes = {}
                for name, want in original.items():
                    got = modified[name]
                    _equal((got.dtype, got.shape), (want.dtype, want.shape), f"{label} {name} runtime type/shape")
                    original_bytes[name] = _tensor_bytes(want)
                    if _tensor_bytes(got) != original_bytes[name]:
                        raise VerificationError(f"{label} {name} differs bitwise between original and instrumented ORT")
                if captured_outputs is not None:
                    captured_outputs.append(original_bytes)
                _equal(reported["output_comparison"]["compared_tensor_count"], len(original), f"{label} compared output count")
                _equal(reported["output_comparison"]["bitwise_equal"], True, f"{label} reported bitwise comparison")
                _tensor_record(reported["output_log_probs"], original["log_probs"], f"{label} logits")
                self._check_intermediates(trial_id, seq, modified)
                if (trial_id, seq) == (self.shape_probe["trial_id"], self.shape_probe["chunk_seq"]):
                    _equal(self.shape_probe["input_feature_sha256"], _tensor_digest(features), "shape probe input feature hash")
                    observed_shapes = {name: (str(modified[name].dtype), list(modified[name].shape)) for name in self.intermediates}
                    reported_shapes = {name: (info["dtype"], info["shape"]) for name, info in self.shape_probe["outputs"].items()}
                    _equal(reported_shapes, observed_shapes, "first ready chunk runtime intermediate shapes")
                argmax_ids.extend(np.argmax(original["log_probs"], axis=-1).ravel().tolist())

                changed = [
                    name for name, old in original_state.items()
                    if not np.equal(old, original[self.state_map[name]]).all()
                ]
                original_state = {name: original[out] for name, out in self.state_map.items()}
                instrumented_state = {name: modified[out] for name, out in self.state_map.items()}
                after_hash, after_tensors = _state_digest(original_state)
                _equal(reported["output_state_sha256"], after_hash, f"{label} next state digest")
                _equal(reported["output_state_tensor_sha256"], after_tensors, f"{label} all next tensor digests")
                update = reported["cache_update"]
                _equal(update["state_count"], STATE_COUNT, f"{label} state count")
                _equal(update["processed_lens_before"], seq * 32, f"{label} processed length before")
                _equal(update["processed_lens_after"], (seq + 1) * 32, f"{label} processed length after")
                _equal(original_state["processed_lens"].tolist(), [(seq + 1) * 32], f"{label} actual processed length")
                _equal(update["changed_count"], len(changed), f"{label} changed state count")
                _equal(update["changed_names"], changed, f"{label} changed state names")
                if not math.isfinite(reported["ort_cpu_seconds"]) or reported["ort_cpu_seconds"] < 0:
                    raise VerificationError(f"{label} invalid ORT duration")
                self.recognizer.decode_stream(stream)
                _equal(reported["sherpa_partial_transcript_after_decode"], self.recognizer.get_result(stream) or "", f"{label} partial transcript")
                observed.append({
                    "trigger": trigger,
                    "features_sha256": _tensor_digest(features),
                    "input_state_sha256": before_hash,
                    "output_log_probs_sha256": _tensor_digest(original["log_probs"]),
                    "output_state_sha256": after_hash,
                })

        for start in range(0, samples.size, block):
            stream.accept_waveform(rate, samples[start:start + block])
            drain("synthetic_silence_chunk" if silence else "real_waveform_chunk")
        before_tail = len(observed)
        _equal(trial["graph_calls_before_tail"], before_tail, f"{trial_id} calls before tail/EOF")
        if tail:
            stream.accept_waveform(rate, np.zeros(tail, dtype=np.float32))
        if finish:
            stream.input_finished()
            drain("synthetic_tail_flush" if tail else "input_finished_flush")
        _equal(len(trial["chunks"]), len(observed), f"{trial_id} trace length")
        _equal(trial["graph_call_count"], len(observed), f"{trial_id} actual graph calls")
        _equal(trial["graph_calls_after_tail_or_eof"], len(observed) - before_tail, f"{trial_id} calls after tail/EOF")
        final_digest, _ = _state_digest(original_state)
        _equal(trial["final_state_sha256"], final_digest, f"{trial_id} final state digest")
        decoded = self.recognizer.get_result_all(stream)
        text, tokens = decoded.text.strip(), list(decoded.tokens)
        _equal(trial["sherpa_original_result"]["text"], text, f"{trial_id} fresh sherpa result")
        _equal(trial["sherpa_original_result"]["tokens"], tokens, f"{trial_id} fresh sherpa tokens")
        _equal(trial["sherpa_original_result"]["timestamps_seconds"], list(decoded.timestamps), f"{trial_id} token timestamps")
        collapsed = [
            self.tokens[token_id] for index, token_id in enumerate(argmax_ids)
            if token_id != self.blank_token_id and (index == 0 or token_id != argmax_ids[index - 1])
        ]
        _equal(collapsed, tokens, f"{trial_id} independent ORT CTC tokens against sherpa")
        _equal(trial["ort_greedy_ctc_tokens"], collapsed, f"{trial_id} reported ORT CTC tokens")
        if observed:
            for index, role in ((0, "first"), (len(observed) // 2, "middle"), (len(observed) - 1, "last")):
                if role not in trial["chunks"][index]["boundary_role"]:
                    raise VerificationError(f"{trial_id} chunk {index} missing boundary role {role}")
        return {
            "trial_id": trial_id,
            "real_input_samples": real_samples,
            "input_samples": int(samples.size),
            "synthetic_tail_samples": tail,
            "input_finished_called": finish,
            "chunk_count": len(observed),
            "chunk_count_before_tail": before_tail,
            "initial_state_sha256": initial_digest,
            "final_state_sha256": final_digest,
            "text": text,
            "tokens": tokens,
            "chunks": observed,
        }


def verify_stream_trace_outputs(trace_dir: Path, model_dir: Path, audio: Path) -> dict[str, Any]:
    """Independently exercise the fixed Windows PC trace profile and its boundary cases."""
    import numpy as np

    trace_dir = trace_dir.resolve(strict=True)
    trace_path = trace_dir / "trace_stream.json"
    trace = json.loads(trace_path.read_text(encoding="utf-8"))
    _equal(trace["trace_status"], "PASS", "stream trace result")
    for check in REQUIRED_TRACE_CHECKS:
        _equal(trace["trace_checks"].get(check), True, f"trace result component {check}")
    _equal(trace["source"]["model"]["sha256"], MODEL_SHA256, "trace model source binding")
    _equal(trace["source"]["tokens"]["sha256"], sha256_file(model_dir / "tokens.txt"), "trace token source binding")
    config = trace["trace_configuration"]
    _equal(config["graph_input_shape"], list(FEATURE_SHAPE), "configured feature window shape")
    _equal(config["decode_chunk_len_feature_frames"], FRAME_SHIFT, "configured feature step")
    _equal(config["model_state_input_count"], STATE_COUNT, "configured state count")
    _equal(config["tail_padding_counts_as_real_audio"], False, "configured tail accounting")
    _equal(trace["environment"]["ort_graph_optimization_level"], "ORT_DISABLE_ALL", "configured ORT optimizations")
    _equal(trace["environment"]["ort_intra_op_threads"], 1, "configured ORT threading")

    rate, waveform = _read_mono_pcm16(audio)
    audio_digest = sha256_file(audio)
    _equal(audio_digest, WAV_0_SHA256, "pinned 0.wav fixture SHA256")
    with wave.open(str(audio), "rb") as source_wave:
        pcm_digest = hashlib.sha256(source_wave.readframes(source_wave.getnframes())).hexdigest()
    _equal(trace["real_audio"]["pcm_payload_sha256"], pcm_digest, "trace WAV PCM binding")
    _equal(trace["real_audio"]["normalized_waveform_sha256"], _tensor_digest(waveform), "trace normalized WAV binding")
    if "file_sha256" in trace["real_audio"]:
        _equal(trace["real_audio"]["file_sha256"], audio_digest, "trace WAV file binding")
    _equal(rate, 16000, "fixture sample rate")
    _equal(config["waveform_chunk_ms"], 100, "configured feed interval")
    _equal(config["synthetic_tail_padding_seconds"], 0.66, "configured zero tail duration")
    _equal(config["short_probe_real_seconds_requested"], 0.2, "configured short waveform duration")
    block = rate // 10
    tail = rate * 66 // 100
    replay = _TraceReplay(model_dir, trace_dir, trace)

    gap = trace["upstream_gap_probe"]
    _equal(gap["status"], "PASS", "reported gap probe status")
    _equal(trace["silence_probe"]["status"], "PASS", "reported silence probe status")
    prefix_end = rate * 2
    restart_at = prefix_end + rate // 5
    restart_end = restart_at + rate * 2
    _equal(gap["discarded_prefix_end_sample_exclusive"], prefix_end, "discarded stream prefix end")
    _equal(gap["restart_sample_start"], restart_at, "post-gap first sample")
    _equal(gap["restart_sample_end_exclusive"], restart_end, "post-gap last sample boundary")

    cases = [
        ("full_with_tail", trace["main_trace"], waveform, tail, True),
        ("full_no_tail", trace["no_tail_probe"]["trace"], waveform, 0, True),
        ("short_no_tail", trace["short_input_probe"]["trace"], waveform[:rate // 5], 0, True),
        ("short_with_tail", trace["short_input_probe"]["tail_padded_trace"], waveform[:rate // 5], tail, True),
        ("silence", trace["silence_probe"]["trace"], np.zeros(rate * 2, dtype=np.float32), tail, True),
        ("gap_discarded", gap["discarded_trace"], waveform[:prefix_end], 0, False),
        ("gap_restarted", gap["restarted_trace"], waveform[restart_at:restart_end], tail, True),
        ("gap_clean", gap["clean_oracle_trace"], waveform[restart_at:restart_end], tail, True),
    ]
    _equal(len({trial["trial_id"] for _, trial, _, _, _ in cases}), len(cases), "independent trial identities")
    for case, trial, _, _, _ in cases:
        expected_samples = [
            sample for seq in range(len(trial["chunks"]))
            for sample in replay.node_samples.get((trial["trial_id"], seq), {}).values()
        ]
        if trial["node_samples"] != expected_samples:
            raise VerificationError(f"{case} differs between embedded and standalone intermediate samples")
    gap_outputs: dict[str, list[dict[str, bytes]]] = {"gap_restarted": [], "gap_clean": []}
    trials = {
        case: replay.replay(
            trial, samples, rate, block, padding, finish=finish, silence=case == "silence",
            captured_outputs=gap_outputs.get(case),
        )
        for case, trial, samples, padding, finish in cases
    }
    _equal(trials["full_with_tail"]["chunk_count"], 9, "frozen full WAV graph call count")
    _equal(trials["short_no_tail"]["chunk_count"], 0, "below-readiness short input")
    _equal(trials["short_with_tail"]["chunk_count"], 1, "short zero tail makes one window ready")
    _equal(trials["silence"]["tokens"], [], "silence decoded token count")
    if trials["silence"]["chunk_count"] <= 0:
        raise VerificationError("silence probe did not execute the original graph")
    _equal(trials["full_with_tail"]["chunk_count"] - trials["full_no_tail"]["chunk_count"], 1, "extra full WAV call after zero tail")
    _equal(trace["no_tail_probe"]["graph_call_count_difference_with_tail"], 1, "reported extra full WAV call after zero tail")
    _equal(trials["full_with_tail"]["chunk_count_before_tail"], trials["full_no_tail"]["chunk_count_before_tail"], "same real-audio readiness without tail")

    expired, restarted, clean = (trials[key] for key in ("gap_discarded", "gap_restarted", "gap_clean"))
    if expired["chunk_count"] == 0 or restarted["chunk_count"] == 0:
        raise VerificationError("gap requires a live old stream and an executed fresh stream")
    if expired["final_state_sha256"] == restarted["initial_state_sha256"]:
        raise VerificationError("gap did not exercise discarding an evolved state")
    for key in ("chunks", "text", "tokens", "initial_state_sha256", "final_state_sha256"):
        _equal(restarted[key], clean[key], f"post-gap stream equals independent clean suffix {key}")
    for seq, (actual, expected) in enumerate(zip(gap_outputs["gap_restarted"], gap_outputs["gap_clean"], strict=True)):
        for name, value in actual.items():
            if value != expected[name]:
                raise VerificationError(f"gap chunk {seq} output {name} differs bitwise from clean suffix")
    comparison = gap["comparison"]
    for key in ("bitwise_equal", "sherpa_result_equal", "initial_states_equal", "discarded_final_state_isolated"):
        _equal(comparison[key], True, f"reported gap comparison {key}")
    _equal(comparison["compared_graph_calls"], restarted["chunk_count"], "reported gap comparison call count")
    _equal(comparison["chunks"], [
        {"chunk_seq": seq, "input_tensor_count": STATE_COUNT + 1, "original_output_tensor_count": STATE_COUNT + 1,
         "intermediate_tensor_count": len(replay.intermediates), "bitwise_equal": True}
        for seq in range(restarted["chunk_count"])
    ], "reported gap comparison records")
    published_samples = sum(len(chunk) for chunk in replay.node_samples.values())
    _equal(len(replay.checked_samples), published_samples, "every serialized intermediate sample consumed")
    return {
        "status": "PASS",
        "requirement_ids": ["M03-IF-002", "M03-TM-001", "M00-IF-005"],
        "submodule_id": "M3.S02",
        "test_id": "T-MODEL-01",
        "model_sha256": MODEL_SHA256,
        "audio_sha256": audio_digest,
        "state_count": STATE_COUNT,
        "bitwise_outputs_per_chunk": len(replay.output_names),
        "verified_intermediate_samples": published_samples,
        "gap_clean_suffix_matches": True,
        "trial_chunk_counts": {case: result["chunk_count"] for case, result in trials.items()},
        "trials": trials,
        "trace_artifact": file_record(trace_path),
        "node_samples_artifact": file_record(trace_dir / "node_samples.json"),
        "instrumented_graph_artifact": file_record(trace_dir / "raw" / "instrumented_original_graph.onnx"),
    }
