"""Freeze a matched replay input for later CPU and W8 streaming board tests."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct
import wave


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    source, out = args.original, args.out
    model = source / "model/original/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01"
    stream = source / "build/issue9-streaming/bundle"
    expected = {
        "model.int8.onnx":(model/"model.int8.onnx","68c9c943840f7d9cf3e8a4970ba50f404feb5277f611fa82b7e72267786fa84a"),
        "model.offline.onnx":(source/"build/tests/m4_sherpa_fixed_win02/model.offline.onnx","82328cc4f12a4c19752b44ea1c466558b0bc209ba8d1aa7c078078ad4d71eca6"),
        "tokens.txt":(model/"tokens.txt","6fed8c6c248516f38e7faa19404b57413e8ce259f1cbc1fa4aebc86eac32fdfd"),
        "asr-stream16":(stream/"asr-stream16","ea34f6482f8c9f876bc4862fa5ba35dd1ab7c80b0c555b5e68c7b195646d5471"),
        "mic-live-stream":(stream/"mic-live-stream","b6461da72078e969a7b22fb6cf03c3d5ce7785ab65529209d0510e675da09a2b"),
        "exec16.ko":(stream/"exec16.ko","46ddf8359eac09fc4cdd479e97c9910ca3966fc185f830d6428d4be025f3f177"),
        "runtime/libonnxruntime.so":(source/"build/arm/m4-sherpa-fixed-guest01/runtime/libonnxruntime.so","33961681750ef47caf94aeb877a28891de0feefa36857d7ce299aeec6999f4b2"),
    }
    for name, (path, digest) in expected.items():
        if sha(path) != digest:
            raise ValueError(f"streaming input mismatch: {name}")
    src = model/"test_wavs/0.wav"
    if sha(src) != "668bf8df51a10027b84d5d8816a1ce11ae93545538dc05cfe2aa6811d399c250":
        raise ValueError("WAV identity mismatch")
    with wave.open(str(src),"rb") as wav:
        if (wav.getnchannels(),wav.getsampwidth(),wav.getframerate()) != (1,2,16000):
            raise ValueError("expected mono PCM16 16 kHz")
        signal = wav.readframes(wav.getnframes())
    # The board replay expects sign-extended Q23 in little-endian 32-bit words.
    pcm = bytearray()
    for (sample,) in struct.iter_unpack("<h",signal):
        pcm.extend(struct.pack("<i",sample * 256) * 3)
    samples = len(pcm)//4
    periods = (samples + 4095)//4096
    pcm.extend(bytes(periods*4096*4-len(pcm)))
    out.mkdir(parents=True,exist_ok=False)
    for name, (path, _) in expected.items():
        dest = out/name
        dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(path,dest)
    (out/"input.pcm32le").write_bytes(pcm)
    manifest = {"board_status":"NOT_RUN","sample_rate_hz":48000,"valid_bits":24,
                "periods":periods,"frames_per_period":4096,"signal_frames":samples,
                "wav_sha256":sha(src),"cpu_threads":2,
                "files":{name:sha(out/name) for name in (*expected,"input.pcm32le")}}
    (out/"manifest.json").write_text(json.dumps(manifest,indent=2)+"\n")
    print(f"Prepared one common PCM: {periods} periods, {samples} signal frames, sha256 {manifest['files']['input.pcm32le']}")


if __name__ == "__main__":
    main()
