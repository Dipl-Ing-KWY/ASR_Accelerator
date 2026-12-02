import hashlib
import json
import sys
from pathlib import Path
from time import monotonic
import winsound

import serial
from serial_voice import VoiceSession


source = Path("artifacts/deploy/20261122-p1-003/p1-003-smoke/0.wav").resolve()
source_hash = "668bf8df51a10027b84d5d8816a1ce11ae93545538dc05cfe2aa6811d399c250"
if len(sys.argv) == 3:
    source = Path(sys.argv[2]).resolve()
    source_hash = "576706ac63fe875e263d38410b50356029ea40a2acb648a32fea600e15094490"
assert hashlib.sha256(source.read_bytes()).hexdigest() == source_hash
session = VoiceSession()
begin = monotonic()

with serial.Serial("COM3", 115200, timeout=0.25, write_timeout=3) as port, \
        open(sys.argv[1], "w", encoding="utf-8", newline="\n") as log:
    def event(timeout=60):
        deadline = monotonic() + timeout
        while monotonic() < deadline:
            frame = port.readline(16384)
            if not frame.endswith(b"\n"):
                continue
            try:
                row = json.loads(frame)
            except ValueError:
                continue
            row["host_elapsed_sec"] = round(monotonic() - begin, 3)
            print(json.dumps(row, ensure_ascii=False), file=log, flush=True)
            session.receive(frame)
            if row.get("type") in ("reply", "voice_state", "asr_final", "tts_end", "error"):
                print(json.dumps(row), flush=True)
            if row.get("state") == "FAULT":
                raise AssertionError(row)
            return row
        raise TimeoutError("No serial frame")

    def until(predicate, limit=100):
        deadline = monotonic() + limit
        while monotonic() < deadline:
            row = event(min(4, deadline - monotonic()))
            if predicate(row):
                return row
        raise TimeoutError(f"Condition not observed at {session.state}/{session.voice_state}")

    def send(wire):
        request = json.loads(wire)
        assert port.write(wire) == len(wire)
        reply = until(lambda row: row["type"] == "reply" and row["id"] == request["id"])
        assert reply["ok"] and reply["accepted"], reply
        return reply

    def speak_stimulus():
        print("PLAY_FIXED_ASR_STIMULUS", flush=True)
        winsound.PlaySound(str(source), winsound.SND_FILENAME | winsound.SND_ASYNC)

    def await_input():
        return until(lambda row: row["type"] == "waveform" and row["channel"] == "input")

    try:
        until(lambda row: row["type"] == "hello" and row["state"] == "READY"
              and set(row.get("voice_modes", [])) == {"asr", "tts", "repeat"})
        send(session.set_audio(50, 40))
        send(session.set_mode("asr"))
        await_input()
        speak_stimulus()
        asr = until(lambda row: row["type"] == "asr_final")
        assert asr["text"].strip()
        print("ASR_FINAL_PASS", flush=True)

        send(session.set_mode("repeat"))
        for index in range(2):
            await_input()
            speak_stimulus()
            transcript = until(lambda row: row["type"] == "asr_final")
            assert transcript["text"].strip()
            output_nonzero = False
            while True:
                row = event(4)
                if row["type"] == "waveform":
                    assert row["channel"] == "output", "Input resumed before the output terminal"
                    output_nonzero |= any(low != 0 or high != 0 for low, high in row["bins"])
                if row["type"] == "tts_end":
                    drained = row
                    break
            assert output_nonzero, "No active output waveform"
            assert drained["request_id"] == "echo-" + transcript["epoch"], drained
            assert drained["outcome"] == "COMPLETED" and drained["resources_safe"]
            assert int(drained["confirmed_output_frames"]) > 0
            await_input()
            print(f"REPEAT_DRAIN_AND_RX_RESUME_PASS {index + 1}", flush=True)

        send(session.set_mode("tts"))
        until(lambda row: session.can_submit)
        for level in (0, 100):
            applied = send(session.set_audio(50, level))
            assert applied["speaker_level"] == level
            send(session.submit_tts("\u4f60\u597d\u3002"))
            nonzero = False
            waves = 0
            while True:
                row = event(4)
                if row["type"] == "waveform" and row["channel"] == "output":
                    waves += 1
                    nonzero |= any(low or high for low, high in row["bins"])
                if row["type"] == "tts_end":
                    assert row["outcome"] == "COMPLETED" and row["resources_safe"], row
                    break
            assert waves > 0 and nonzero == (level > 0), (level, waves, nonzero)
            print(f"TTS_DIGITAL_LEVEL_PASS {level}", flush=True)
            until(lambda row: session.can_submit)
    finally:
        winsound.PlaySound(None, 0)
