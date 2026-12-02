"""Produce 48 kHz sign-extended 24-bit replay fixtures from pinned WAV clips."""
import argparse
import gzip
import hashlib
import json
from math import gcd
from pathlib import Path
import wave

import numpy as np
from scipy.signal import resample_poly

PERIOD_FRAMES = 4096
REPLAY_HZ = 48000


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fixture(source, destination):
    with wave.open(str(source), "rb") as wav:
        if wav.getnchannels() != 1 or wav.getsampwidth() != 2:
            raise ValueError(f"{source}: expected mono 16-bit WAV")
        source_rate = wav.getframerate()
        pcm = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2")
    divisor = gcd(source_rate, REPLAY_HZ)
    resampled = resample_poly(pcm.astype(np.float64), REPLAY_HZ // divisor,
                              source_rate // divisor)
    sample24 = np.clip(np.rint(resampled * 256), -(1 << 23), (1 << 23) - 1).astype("<i4")
    periods = (sample24.size + PERIOD_FRAMES - 1) // PERIOD_FRAMES
    frames = periods * PERIOD_FRAMES
    replay = np.pad(sample24, (0, frames - sample24.size)).tobytes()
    with destination.open("wb") as file, gzip.GzipFile(
        filename="", mode="wb", fileobj=file, mtime=0
    ) as compressed:
        compressed.write(replay)
    return {
        "source": source.name,
        "wave_sha256": sha(source.read_bytes()),
        "source_rate_hz": source_rate,
        "source_samples": pcm.size,
        "replay_sha256": sha(replay),
        "gzip_sha256": sha(destination.read_bytes()),
        "periods": periods,
        "input_frames": frames,
        "output_samples": (frames + 2) // 3,
    }


parser = argparse.ArgumentParser()
parser.add_argument("wav_dir", type=Path)
parser.add_argument("out_dir", type=Path)
args = parser.parse_args()
args.out_dir.mkdir(parents=True, exist_ok=True)
identity = {name: fixture(args.wav_dir / f"{name}.wav", args.out_dir / f"{name}.pcm.gz")
            for name in ("0", "1")}
(args.out_dir / "fixtures.json").write_text(json.dumps(identity, indent=2) + "\n",
                                             encoding="utf-8")
