"""Exercise the host M2 waveform path and measure the original model on labelled audio."""

import argparse
from collections import defaultdict
import csv
import datetime as dt
import hashlib
import io
import json
import os
import platform
import subprocess
import sys
import tarfile
import time
import unicodedata
import urllib.request
from pathlib import Path

import numpy as np
import scipy
import sherpa_onnx
from scipy.io import wavfile


ROOT = Path(__file__).resolve().parents[2]
PROFILE = ROOT / "configs/verification/p1_pc_baseline.json"
SOURCE_LOCK = ROOT / "configs/model_preparation/fixed_source.json"
AUDIO_DIR = ROOT / "ps/app/audio"
VENDOR = ROOT / "third_party/src/sherpa_resample_5572246"
BRIDGE = ROOT / "tests/audio/m2_sherpa_waveform.cpp"
FLEURS_FILES = ("fleurs_test.tsv", "fleurs_test_prefix.tar.gz")


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def check_digest(data, expected, description):
    if sha256(data) != expected:
        raise ValueError(f"SHA-256 mismatch: {description}")


def verify_model_source(directory):
    lock_bytes = SOURCE_LOCK.read_bytes()
    lock = json.loads(lock_bytes)
    files = {}
    for entry in lock["expected_files"]:
        name = entry["path"]
        data = (directory / name).read_bytes()
        if len(data) != entry["bytes"]:
            raise ValueError(f"source file size mismatch: {name}")
        check_digest(data, entry["sha256"], name)
        files[name] = entry["sha256"]
    return {"model_id": lock["model_id"], "lock_sha256": sha256(lock_bytes), "files": files}


def fetch_fleurs(directory, config):
    base = (f"https://huggingface.co/datasets/{config['dataset']}/resolve/"
            f"{config['revision']}/data/{config['locale']}")
    prefix = config["archive_prefix_bytes"]
    directory.mkdir(parents=True, exist_ok=True)
    for name, suffix, limit, headers, digest in (
        (FLEURS_FILES[0], "test.tsv", 2_000_000, {}, config["tsv_sha256"]),
        (FLEURS_FILES[1], "audio/test.tar.gz", prefix,
         {"Range": f"bytes=0-{prefix - 1}"}, config["archive_prefix_sha256"]),
    ):
        destination = directory / name
        if destination.is_file():
            check_digest(destination.read_bytes(), digest, destination)
            continue
        request = urllib.request.Request(f"{base}/{suffix}", headers=headers)
        with urllib.request.urlopen(request, timeout=45) as response:
            data = response.read(limit)
        check_digest(data, digest, name)
        with destination.open("xb") as output:
            output.write(data)


def fleurs_samples(directory, config):
    tsv = (directory / FLEURS_FILES[0]).read_bytes()
    archive = (directory / FLEURS_FILES[1]).read_bytes()
    check_digest(tsv, config["tsv_sha256"], "FLEURS test.tsv")
    check_digest(archive, config["archive_prefix_sha256"], "FLEURS test archive prefix")
    labels = {row[1]: (row[0], row[3]) for row in csv.reader(
        io.StringIO(tsv.decode("utf-8")), delimiter="\t")}
    remaining = dict(config["samples"])
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r|gz") as source:
        for member in source:
            name = member.name.removeprefix("test/")
            if not member.isfile() or name not in remaining:
                continue
            with source.extractfile(member) as sample:
                data = sample.read()
            check_digest(data, remaining.pop(name), name)
            sample_rate, waveform = wavfile.read(io.BytesIO(data))
            if (waveform.ndim != 1 or waveform.dtype != np.float32 or not waveform.size
                    or not np.isfinite(waveform).all()):
                raise ValueError(f"unexpected FLEURS audio format: {name}")
            yield name, labels[name], sample_rate, waveform
            if not remaining:
                return
    raise ValueError(f"missing FLEURS archive members: {', '.join(remaining)}")


def load_demo(path):
    rate, pcm = wavfile.read(path)
    if pcm.ndim != 1 or pcm.dtype != np.int16 or not pcm.size:
        raise ValueError(f"expected mono 16-bit PCM: {path}")
    return rate, pcm


def live_features(recognizer, profile, graph_feature_dim):
    config = recognizer.config.feat_config
    rate = int(config.sampling_rate)
    if not config.normalize_samples or config.feature_dim != graph_feature_dim:
        raise ValueError("sherpa effective input settings disagree with original graph")
    # Fields absent from the Python binding come from v1.12.40 features.h/cc.
    # The tail and implementation ID describe this host adapter's active policy.
    high = float(config.high_freq)
    return {
        "sample_rate_hz": rate,
        "mel_bins": int(config.feature_dim),
        "frame_length_ms": 25,
        "frame_shift_ms": 10,
        "dither": float(config.dither),
        "low_frequency_hz": float(config.low_freq),
        "high_frequency_hz": high if high > 0 else rate / 2 + high,
        "snip_edges": bool(config.snip_edges),
        "window_type": "povey",
        "tail_policy": f"{profile['tail_padding_ms']}ms_zero_then_input_finished",
        "implementation_id": f"sherpa-onnx-{sherpa_onnx.__version__}-online-fbank",
    }


def feature_fixture(path, fields):
    values = [fields[name] for name in (
        "sample_rate_hz", "mel_bins", "frame_length_ms", "frame_shift_ms", "dither",
        "low_frequency_hz", "high_frequency_hz", "snip_edges", "window_type",
        "tail_policy", "implementation_id")]
    path.write_text(" ".join(str(value).lower() if isinstance(value, bool)
                             else str(value) for value in values) + "\n", encoding="ascii")


def recognize(recognizer, rate, samples, profile, before_decode=None):
    stream = recognizer.create_stream()
    stride = rate * profile["waveform_chunk_ms"] // 1000
    steps = 0

    def drain():
        nonlocal steps
        while recognizer.is_ready(stream):
            if before_decode is not None:
                before_decode(stream, steps)
            recognizer.decode_stream(stream)
            steps += 1

    started = time.perf_counter()
    for offset in range(0, samples.size, stride):
        stream.accept_waveform(rate, samples[offset:offset + stride])
        drain()
    pad = rate * profile["tail_padding_ms"] // 1000
    stream.accept_waveform(rate, np.zeros(pad, dtype=np.float32))
    stream.input_finished()
    drain()
    transcript = recognizer.get_result(stream)
    elapsed = time.perf_counter() - started
    if steps == 0:
        raise ValueError("the original ONNX model ran no decode steps")
    return {"text": transcript, "decode_steps": steps, "seconds": elapsed,
            "audio_seconds": samples.size / rate, "tail_padding_samples": pad}


def cer_text(value):
    text = unicodedata.normalize("NFKC", value).casefold()
    return "".join(char for char in text if not char.isspace()
                   and not unicodedata.category(char).startswith("P"))


def edit_distance(reference, hypothesis):
    previous = list(range(len(hypothesis) + 1))
    for index, ref in enumerate(reference, 1):
        current = [index]
        for column, pred in enumerate(hypothesis, 1):
            current.append(min(current[-1] + 1, previous[column] + 1,
                               previous[column - 1] + (ref != pred)))
        previous = current
    return previous[-1]


def resampler_reference(pcm, resampler):
    """Independent finite, zero-extended 8-to-16 kHz sinc reference."""
    source_time = np.arange(2 * pcm.size, dtype=np.float64) / 2
    rate, cutoff = resampler["input_sample_rate_hz"], resampler["cutoff_hz"]
    zeros = resampler["filter_zeros"]
    radius = int(np.ceil(zeros * rate / (2 * cutoff)))
    neighbours = np.floor(source_time).astype(np.int64)[:, None] + np.arange(-radius, radius + 1)
    delta = (neighbours - source_time[:, None]) / rate
    weights = (2 * cutoff / rate) * np.sinc(2 * cutoff * delta)
    weights *= 0.5 + 0.5 * np.cos(2 * np.pi * cutoff * delta / zeros)
    support = (np.abs(delta) < zeros / (2 * cutoff)) & (neighbours >= 0) & (neighbours < pcm.size)
    signal = pcm[np.clip(neighbours, 0, pcm.size - 1)].astype(np.float64) / 32768
    return np.sum(np.where(support, weights * signal, 0), axis=1)


def profile_ort_nodes(model, recognizer, rate, waveform, profile, raw):
    """Measure optimized Windows CPU EP calls on the actual sherpa frame windows."""
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.intra_op_num_threads = profile["threads"]
    options.inter_op_num_threads = 1
    options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    optimization = profile["ort_graph_optimization"]
    options.graph_optimization_level = getattr(ort.GraphOptimizationLevel, f"ORT_ENABLE_{optimization}")
    options.enable_profiling = True
    options.profile_file_prefix = str(raw / "ort_cpu_ep")
    session = ort.InferenceSession(str(model), options, providers=["CPUExecutionProvider"])

    inputs, outputs = session.get_inputs(), session.get_outputs()
    metadata = session.get_modelmeta().custom_metadata_map
    length, shift = int(metadata["T"]), int(metadata["decode_chunk_len"])
    feature_dim = inputs[0].shape[-1]
    if inputs[0].name != "x" or outputs[0].name != "log_probs" or [
            f"new_{item.name}" for item in inputs[1:]] != [item.name for item in outputs[1:]]:
        raise ValueError("unexpected original model state pairing")
    types = {"tensor(float)": np.float32, "tensor(int64)": np.int64}
    states = {item.name: np.zeros([1 if dim == "N" else dim for dim in item.shape], dtype=types[item.type])
              for item in inputs[1:]}

    def execute(stream, step):
        frames = stream.get_frames(step * shift, length)
        features = np.asarray(frames, dtype=np.float32).reshape(1, length, feature_dim)
        values = session.run(None, {"x": features, **states})
        for item, value in zip(inputs[1:], values[1:], strict=True):
            previous = states[item.name]
            if (value.shape, value.dtype) != (previous.shape, previous.dtype):
                raise ValueError(f"unexpected next state contract: {item.name}")
            states[item.name] = value

    try:
        run = recognize(recognizer, rate, waveform, profile, before_decode=execute)
    finally:
        trace_path = Path(session.end_profiling())
    trace_data = trace_path.read_bytes()
    calls = defaultdict(int)
    duration_us = defaultdict(int)
    node_records = {}
    for event in json.loads(trace_data):
        name = event.get("name", "")
        if event.get("cat") != "Node" or not name.endswith("_kernel_time"):
            continue
        op = event["args"]["op_name"]
        provider = event["args"]["provider"]
        duration = event["dur"]
        key = (provider, op, name.removesuffix("_kernel_time"), event["args"].get("node_index"))
        count, elapsed = node_records.get(key, (0, 0))
        node_records[key] = (count + 1, elapsed + duration)
        calls[op] += 1
        duration_us[op] += duration
    if not node_records or {key[0] for key in node_records} != {"CPUExecutionProvider"}:
        raise ValueError("no usable ORT CPU kernel events")
    nodes = [{"provider": provider, "op_type": op, "node_name": name, "node_index": index,
              "calls": count, "sum_kernel_event_us": elapsed}
             for (provider, op, name, index), (count, elapsed) in node_records.items()]
    node_summary = raw / "ort_cpu_ep_node_calls.json"
    node_summary.write_text(json.dumps(nodes, indent=2) + "\n", encoding="utf-8")
    return {"ort_version": ort.__version__, "provider": "CPUExecutionProvider", "optimization": optimization,
            "intra_op": profile["threads"], "inter_op": 1, "decode_steps": run["decode_steps"],
            "unique_profiled_nodes": len(nodes), "total_kernel_calls": sum(calls.values()),
            "calls_by_operator": dict(calls), "sum_kernel_event_us_by_operator": dict(duration_us),
            "raw_profile": {"file": trace_path.name, "sha256": sha256(trace_data)},
            "raw_node_counts": {"file": node_summary.name, "sha256": sha256(node_summary.read_bytes())}}


def run(args, profile, report):
    raw = args.output_dir / "raw"
    raw.mkdir()

    def command(name, *arguments):
        argv = [str(arg) for arg in arguments]
        completed = subprocess.run(argv, cwd=ROOT, capture_output=True, timeout=120)
        (raw / f"{name}.stdout.txt").write_bytes(completed.stdout)
        (raw / f"{name}.stderr.txt").write_bytes(completed.stderr)
        report["commands"].append({"argv": argv, "exit_code": completed.returncode})
        completed.check_returncode()

    if args.fetch_fleurs:
        fetch_fleurs(args.fleurs_dir, profile["fleurs"])
    if sys.byteorder != "little" or sherpa_onnx.__version__ != profile["sherpa_version"]:
        raise ValueError("the host evidence needs little-endian and the pinned sherpa version")
    report["model_source"] = verify_model_source(args.model_dir)

    # Parse the original graph independent of the sherpa adapter.
    import onnx

    model = args.model_dir / "model.int8.onnx"
    tokens = args.model_dir / "tokens.txt"
    graph = onnx.load(model, load_external_data=False)
    feature = next(item for item in graph.graph.input if item.name == "x")
    dimensions = feature.type.tensor_type.shape.dim
    if len(dimensions) != 3 or feature.type.tensor_type.elem_type != onnx.TensorProto.FLOAT:
        raise ValueError("unexpected original model feature input")
    report["onnx_feature_input"] = [dim.dim_param or dim.dim_value for dim in dimensions]
    report["sha256"] = {p.name: sha256(p.read_bytes()) for p in (model, tokens, PROFILE)}

    recognizer = sherpa_onnx.OnlineRecognizer.from_zipformer2_ctc(
        tokens=str(tokens), model=str(model), num_threads=profile["threads"],
        sample_rate=profile["feature_config"]["sample_rate_hz"],
        feature_dim=profile["feature_config"]["mel_bins"],
        enable_endpoint_detection=profile["endpoint_detection"],
        decoding_method=profile["decode_method"], provider="cpu")
    effective = live_features(recognizer, profile, dimensions[-1].dim_value)
    report["effective_feature_config"] = effective

    command("vendor_check", sys.executable, ROOT / "scripts/build/fetch_sherpa_resample.py", "--check")
    command("compiler_version", args.cxx, "--version")
    executable = raw / ("m2_sherpa_waveform.exe" if os.name == "nt" else "m2_sherpa_waveform")
    audio_sources = [AUDIO_DIR / f"{name}.cc" for name in (
        "audio_frontend", "audio_epoch_coordinator", "pcm_normalizer", "period_ingest",
        "stream_resampler", "wave_queue", "feature_contract")]
    vendor_source = VENDOR / "sherpa-onnx/csrc/resample.cc"
    report["source_sha256"] = {p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()) for p in (
        *audio_sources, *sorted(AUDIO_DIR.glob("*.h")), ROOT / "ps/include/audio_types.h",
        BRIDGE, vendor_source, Path(__file__).resolve())}
    command("compile", args.cxx, "-std=c++11", "-Wall", "-Wextra", "-Werror", "-pedantic",
            "-pthread", *(["-static"] if os.name == "nt" else []),
            "-I", ROOT / "ps/include", "-I", AUDIO_DIR, "-I", VENDOR,
            *audio_sources, vendor_source, BRIDGE, "-o", executable)

    report["demo"] = {}
    for name in ("0.wav", "1.wav", "8k.wav"):
        path = args.model_dir / "test_wavs" / name
        rate, pcm = load_demo(path)
        result = recognize(recognizer, rate, pcm.astype(np.float32) / 32768, profile)
        if not result["text"]:
            raise ValueError(f"empty original-model transcript: {name}")
        report["demo"][name] = dict(result, sample_rate=rate, samples=pcm.size,
                                    sha256=sha256(path.read_bytes()))
    m2 = profile["m2_bridge"]
    bridge_demo = m2["audio"]
    rate, pcm = load_demo(args.model_dir / "test_wavs" / bridge_demo)
    if rate != m2["input_sample_rate_hz"] or rate * 2 != effective["sample_rate_hz"]:
        raise ValueError("the bridge requires a source at half the model rate")
    pcm_path, wave_path = raw / "input.pcm32le", raw / "frontend.f32le"
    pcm.astype("<i4").tofile(pcm_path)
    manifest_path, effective_path = raw / "feature_manifest.txt", raw / "feature_effective.txt"
    feature_fixture(manifest_path, profile["feature_config"])
    feature_fixture(effective_path, effective)
    resampler_path = raw / "resampler.txt"
    resampler_path.write_text(f"{rate} {m2['cutoff_hz']} {m2['filter_zeros']}\n", encoding="ascii")
    command("bridge", executable, pcm_path, wave_path, manifest_path, effective_path, resampler_path)
    waveform = np.fromfile(wave_path, dtype="<f4")
    if waveform.size != 2 * pcm.size or not np.isfinite(waveform).all():
        raise ValueError("invalid M2 resampler output")
    worst_error = float(np.max(np.abs(waveform - resampler_reference(pcm, m2))))
    tolerance = m2["max_abs_error"]
    if worst_error > tolerance:
        raise ValueError(f"M2 resampler max absolute error {worst_error} exceeds {tolerance}")
    result = recognize(recognizer, effective["sample_rate_hz"], waveform, profile)
    report["m2_bridge"] = dict(result, source_samples=pcm.size, model_samples=waveform.size,
                               waveform_sha256=sha256(wave_path.read_bytes()),
                               max_abs_error=worst_error, max_abs_error_limit=tolerance)
    if result["text"] != report["demo"][bridge_demo]["text"]:
        raise ValueError("M2 output transcript disagrees with sherpa native 8 kHz path")

    labelled = []
    for name, (utterance, reference), sample_rate, samples in fleurs_samples(args.fleurs_dir, profile["fleurs"]):
        if sample_rate != effective["sample_rate_hz"]:
            raise ValueError(f"unexpected FLEURS sample rate: {name}")
        result = recognize(recognizer, sample_rate, samples, profile)
        expected, hypothesis = cer_text(reference), cer_text(result["text"])
        if not expected:
            raise ValueError(f"empty normalized FLEURS reference: {name}")
        labelled.append(dict(result, name=name, utterance_id=utterance, reference=reference,
                             reference_chars=len(expected), edits=edit_distance(expected, hypothesis)))
    audio = sum(item["audio_seconds"] for item in labelled)
    elapsed = sum(item["seconds"] for item in labelled)
    chars = sum(item["reference_chars"] for item in labelled)
    edits = sum(item["edits"] for item in labelled)
    report["fleurs"] = {"examples": labelled, "reference_chars": chars, "edits": edits,
                        "cer": edits / chars, "audio_seconds": audio, "seconds": elapsed,
                        "rtf": elapsed / audio}

    audio_path = args.model_dir / "test_wavs/0.wav"
    rate, pcm = load_demo(audio_path)
    report["ort_node_profile"] = profile_ort_nodes(
        model, recognizer, rate, pcm.astype(np.float32) / 32768, profile, raw)
    report["ort_node_profile"]["audio_sha256"] = sha256(audio_path.read_bytes())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--fleurs-dir", type=Path, default=ROOT / "build/host/fleurs-p1")
    parser.add_argument("--fetch-fleurs", action="store_true")
    parser.add_argument("--cxx", default=os.environ.get("CXX", "clang++"))
    args = parser.parse_args()
    args.model_dir = args.model_dir.resolve()
    args.output_dir = args.output_dir.resolve()
    args.fleurs_dir = args.fleurs_dir.resolve()
    args.output_dir.mkdir(parents=True, exist_ok=False)
    profile = json.loads(PROFILE.read_text(encoding="utf-8"))
    report = {"status": "FAIL", "argv": sys.argv, "python": sys.version,
              "started_utc": dt.datetime.now(dt.timezone.utc).isoformat(), "cwd": str(ROOT),
              "platform": platform.platform(), "machine": platform.machine(),
              "numpy": np.__version__, "scipy": scipy.__version__,
              "sherpa_onnx": sherpa_onnx.__version__, "profile": profile,
              "test_ids": ["T-MODEL-01", "T-PRE-01", "T-PRE-02"],
              "requirement_ids": ["M03-IF-001", "M03-FR-001", "M02-IF-001", "M02-IF-002",
                                  "M02-NUM-001", "M02-TM-003", "M02-TM-005"],
              "submodule_ids": ["M3.S01", "M3.S02", "M2.S01", "M2.S02", "M2.S03", "M2.S04",
                                "M2.S05", "M2.S06"], "commands": []}
    try:
        run(args, profile, report)
        report["status"] = "PASS"
    except (OSError, ValueError, subprocess.SubprocessError, tarfile.TarError) as exc:
        report["error"] = str(exc)
        print(str(exc), file=sys.stderr)
    finally:
        report["finished_utc"] = dt.datetime.now(dt.timezone.utc).isoformat()
        report["exit_code"] = 0 if report["status"] == "PASS" else 1
        (args.output_dir / "pc_baseline.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{report['status']}: {args.output_dir / 'pc_baseline.json'}")
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
