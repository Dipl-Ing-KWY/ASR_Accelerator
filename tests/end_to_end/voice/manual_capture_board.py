"""Exercise the voice workbench on a Windows host with the E-tag board running."""

import argparse
import hashlib
import json
from pathlib import Path
from time import monotonic
import uuid
import winsound

import serial


class Workbench:
    def __init__(self, port, log, stimulus):
        self.port = port
        self.log = log
        self.stimulus = stimulus
        self.instance = None
        self.started = monotonic()

    def until(self, predicate, timeout=55):
        deadline = monotonic() + timeout
        while monotonic() < deadline:
            wire = self.port.readline(16384)
            if not wire.endswith(b"\n"):
                continue
            try:
                row = json.loads(wire)
            except ValueError:
                continue
            row["host_elapsed_sec"] = round(monotonic() - self.started, 3)
            print(json.dumps(row, ensure_ascii=False), file=self.log, flush=True)
            if row.get("type") in {"reply", "voice_state", "asr_final", "tts_end", "error"}:
                print(json.dumps(row), flush=True)
            assert row.get("state") != "FAULT", row
            if predicate(row):
                return row
        raise TimeoutError("Expected board event was not observed")

    def send(self, op, **fields):
        identifier = uuid.uuid4().hex
        row = dict(v=2, instance=self.instance, id=identifier, op=op, **fields)
        wire = (json.dumps(row, ensure_ascii=False) + "\n").encode("utf-8")
        assert self.port.write(wire) == len(wire)
        reply = self.until(lambda value: value["type"] == "reply" and value["id"] == identifier)
        assert reply["ok"] and reply["accepted"], reply
        return reply

    def state(self, name, *, armed=None):
        return self.until(
            lambda row: row["type"] in {"hello", "voice_state"}
            and row.get("voice_state") == name
            and (armed is None or row.get("capture_armed") is armed)
        )

    def input_wave(self):
        self.until(lambda row: row["type"] == "waveform" and row.get("channel") == "input")

    def play_fixture(self):
        print("PLAY_FIXED_ASR_STIMULUS", flush=True)
        winsound.PlaySound(str(self.stimulus), winsound.SND_FILENAME | winsound.SND_ASYNC)

    def play_fixture_and_wait(self):
        self.play_fixture()
        deadline = monotonic() + 6.2  # Has 5.6115 s of samples.
        while monotonic() < deadline:
            self.until(lambda row: True, timeout=3)

    def final(self):
        result = self.until(lambda row: row["type"] in {"asr_final", "error"})
        assert result["type"] == "asr_final" and result["text"].strip(), result
        return result

    def drained(self, request):
        result = self.until(lambda row: row["type"] == "tts_end")
        assert result["request_id"] == request and result["outcome"] == "COMPLETED", result
        assert result["resources_safe"] and int(result["confirmed_output_frames"]) > 0, result

    def run(self):
        hello = self.until(
            lambda row: row["type"] == "hello" and row["state"] == "READY"
            and "capture_controls" in row.get("capabilities", []),
            timeout=95,
        )
        self.instance = hello["instance"]
        assert self.send("set_mode", mode="asr")["capture_armed"] is False
        assert self.send("capture_start")["capture_armed"] is True
        self.state("RECORDING", armed=True)
        self.input_wave()
        assert self.send("capture_restart")["capture_armed"] is True
        self.state("RECORDING", armed=True)
        self.input_wave()
        self.play_fixture_and_wait()
        assert self.send("capture_stop")["capture_armed"] is False
        final = self.final()
        assert final["epoch"] == "1", final  # Abandoned take publishes no final.
        self.state("IDLE", armed=False)
        print("MANUAL_START_RESTART_STOP_PASS", flush=True)

        assert self.send("set_mode", mode="repeat")["capture_armed"] is True
        for _ in range(2):
            self.state("LISTENING", armed=True)
            for _ in range(5):
                self.input_wave()
            self.play_fixture()
            final = self.final()
            self.drained("echo-" + final["epoch"])
            self.input_wave()
            print("AUTO_REPEAT_DRAIN_RX_RESUME_PASS", flush=True)

        assert self.send("capture_stop")["capture_armed"] is False
        self.state("IDLE", armed=False)
        self.send("set_mode", mode="tts")
        submission = self.send("speak", text="你好，手动播报测试。")
        self.drained(submission["request_id"])
        print("MANUAL_TTS_PASS", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default="COM3")
    parser.add_argument("--stimulus", type=Path, required=True)
    parser.add_argument("--log", type=Path, required=True)
    args = parser.parse_args()
    digest = hashlib.sha256(args.stimulus.read_bytes()).hexdigest()
    if digest != "576706ac63fe875e263d38410b50356029ea40a2acb648a32fea600e15094490":
        parser.error("the fixture must match the verified x2 board audio fixture")
    try:
        with serial.Serial(args.port, 115200, timeout=0.25, write_timeout=3) as port, \
                args.log.open("w", encoding="utf-8", newline="\n") as log:
            Workbench(port, log, args.stimulus.resolve()).run()
    finally:
        winsound.PlaySound(None, 0)


if __name__ == "__main__":
    main()
