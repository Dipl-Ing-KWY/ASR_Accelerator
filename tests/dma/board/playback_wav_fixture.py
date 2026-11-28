"""Generate the fixed T-PLAY-04 WAV and check an independent microphone capture."""

import argparse
import array
import hashlib
import json
import math
from pathlib import Path
import sys
import wave


RATE = 48000
FRAMES = 144000
TONES = ((0.25, 0.75, 631), (1.15, 1.65, 1187), (2.05, 2.55, 853))
WINDOW = 2048


def generate(path):
    samples = array.array("h", [0]) * (2 * FRAMES)
    for first, last, hz in TONES:
        start = round(RATE * first)
        stop = round(RATE * last)
        for index in range(start, stop):
            edges = min(index - start, stop - 1 - index, RATE // 100)
            envelope = edges / (RATE // 100)
            value = round(6400 * envelope * math.sin(2 * math.pi * hz * (index - start) / RATE))
            samples[2 * index] = samples[2 * index + 1] = value
    if sys.byteorder != "little":
        samples.byteswap()
    with path.open("xb") as output, wave.open(output, "wb") as writer:
        writer.setparams((2, 2, RATE, FRAMES, "NONE", "not compressed"))
        writer.writeframes(samples.tobytes())
    print(json.dumps({"frames": FRAMES, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}))


def native_samples(path):
    result = array.array("i")
    result.frombytes(path.read_bytes())
    if sys.byteorder != "little":
        result.byteswap()
    if len(result) != 262144 or any(sample < -(1 << 23) or sample >= (1 << 23) for sample in result):
        raise ValueError("expected complete 262144-frame S24-in-S32LE microphone capture")
    return result


def spectrum(samples):
    analysis_hz = [f for _, _, f in TONES]
    coefficients = [2 * math.cos(2 * math.pi * f / RATE) for f in analysis_hz]
    taper = [0.5 - 0.5 * math.cos(2 * math.pi * i / (WINDOW - 1)) for i in range(WINDOW)]
    rows = []
    for start in range(0, len(samples) - WINDOW + 1, WINDOW):
        window = samples[start:start + WINDOW]
        mean = sum(window) / WINDOW
        windowed = [(x - mean) * gain for x, gain in zip(window, taper)]
        energies = []
        for coefficient in coefficients:
            a = b = 0.0
            for x in windowed:
                a, b = x + coefficient * a - b, a
            energies.append(a * a + b * b - coefficient * a * b)
        rows.append(energies)
    return rows


def verify(playback_path, control_path):
    playback = native_samples(playback_path)
    quiet = native_samples(control_path)
    peak = max(abs(sample) for sample in playback)
    quiet_peak = max(abs(sample) for sample in quiet)
    if peak >= (1 << 23) - 1:
        raise ValueError("playback capture reached the ADC full-scale code")
    playing = spectrum(playback)
    control = spectrum(quiet)
    baseline = [max(1.0, *(row[i] for row in control)) for i in range(len(TONES))]
    matches = []
    for column, threshold in enumerate(baseline):
        peaks = [i for i, row in enumerate(playing) if row[column] >= 16 * threshold and
                 row[column] >= 4 * max(value for j, value in enumerate(row) if j != column)]
        # Locate the longest consecutive window run. The three groups must
        # match the fixed tone order and spacing without a trigger timestamp.
        groups = []
        for index in peaks:
            if not groups or index != groups[-1][-1] + 1:
                groups.append([])
            groups[-1].append(index)
        match = max(groups, default=[], key=len)
        if len(match) < 5:
            raise ValueError(f"tone {TONES[column][2]} Hz did not exceed the quiet baseline")
        matches.append({"hz": TONES[column][2], "onset_s": match[0] * WINDOW / RATE,
                        "windows": len(match), "peak_over_control": max(playing[i][column] for i in match) / threshold})
    required_interval = TONES[1][0] - TONES[0][0]
    if any(abs(second["onset_s"] - first["onset_s"] - required_interval) > 0.15
           for first, second in zip(matches, matches[1:])):
        raise ValueError(f"tone order or timing did not match the WAV: {matches}")
    # The last tone starts 950 ms before EOF. Allow 250 ms for onset
    # quantization and settling, then check all complete post-drain windows.
    tail_start = math.ceil((matches[-1]["onset_s"] + 1.20) * RATE / WINDOW)
    tail = playing[tail_start:]
    if len(tail) < 8:
        raise ValueError("capture has insufficient post-drain windows")
    tail_over_control = [max(row[i] for row in tail) / threshold
                         for i, threshold in enumerate(baseline)]
    if max(tail_over_control) >= 16:
        raise ValueError(f"fixture frequencies remain after drain: {tail_over_control}")
    print(json.dumps({"result": "PASS", "rate_hz": RATE, "matches": matches,
                      "playback_peak_s24": peak, "quiet_peak_s24": quiet_peak,
                      "tail_windows": len(tail), "tail_over_control": tail_over_control}, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="op", required=True)
    make = sub.add_parser("generate")
    make.add_argument("out", type=Path)
    check = sub.add_parser("verify")
    check.add_argument("playback_capture", type=Path)
    check.add_argument("silence_capture", type=Path)
    args = parser.parse_args()
    if args.op == "generate":
        generate(args.out)
    else:
        verify(args.playback_capture, args.silence_capture)


if __name__ == "__main__":
    main()
