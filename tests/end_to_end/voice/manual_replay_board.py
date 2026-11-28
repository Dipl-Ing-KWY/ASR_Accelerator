"""Verify manual-only capture and replay on the experimental Navigator profile."""

import argparse
import hashlib
import json
from pathlib import Path
from time import monotonic
import uuid
import winsound

import serial

from manual_capture_board import Workbench


class ManualReplay(Workbench):
    def reject(self, op, error, **fields):
        request_id = uuid.uuid4().hex
        payload = dict(v=2, instance=self.instance, id=request_id, op=op, **fields)
        self.port.write((json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8"))
        result = self.until(lambda row: row["type"] == "reply" and row["id"] == request_id)
        assert result["ok"] is False and result["error"] == error, result

    def idle_without_audio(self, seconds=4):
        deadline = monotonic() + seconds
        while monotonic() < deadline:
            row = self.until(lambda _: True, timeout=4)
            assert row["type"] not in {"waveform", "tts_state", "tts_end", "asr_final"}, row
            assert row.get("voice_state", "IDLE") == "IDLE", row
            assert row.get("capture_armed", False) is False, row

    def run(self):
        hello = self.until(
            lambda row: row["type"] == "hello" and row["state"] == "READY"
            and "manual_replay" in row.get("capabilities", []),
            timeout=95,
        )
        self.instance = hello["instance"]
        assert set(hello["voice_modes"]) == {"asr", "tts"}, hello
        self.reject("set_mode", "INVALID_REQUEST", mode="repeat")
        assert self.send("set_mode", mode="asr")["capture_armed"] is False
        self.reject("speak", "REPLAY_TEXT_MISMATCH", text="旧文本")
        self.idle_without_audio()

        assert self.send("capture_start")["capture_armed"] is True
        self.state("RECORDING", armed=True)
        self.input_wave()
        self.reject("speak", "BUSY", text="不应播报")
        self.play_fixture_and_wait()
        assert self.send("capture_stop")["capture_armed"] is False
        final = self.final()
        self.state("IDLE", armed=False)
        self.idle_without_audio()
        print("ASR_FINAL_WITHOUT_AUTO_PLAYBACK_PASS", flush=True)

        self.reject("speak", "REPLAY_TEXT_MISMATCH", text="旧文本")
        replay = self.send("speak", text=final["text"])
        self.drained(replay["request_id"])
        self.state("IDLE", armed=False)
        self.idle_without_audio()
        print("MANUAL_REPLAY_AND_NO_AUTO_CAPTURE_PASS", flush=True)

        self.send("set_mode", mode="tts")
        tts = self.send("speak", text="你好，手动播报。")
        self.drained(tts["request_id"])
        self.state("IDLE", armed=False)
        self.send("set_mode", mode="asr")
        self.reject("speak", "REPLAY_TEXT_MISMATCH", text=final["text"])
        self.idle_without_audio()
        print("FREE_TEXT_TTS_AND_OLD_FINAL_FENCE_PASS", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default="COM3")
    parser.add_argument("--stimulus", type=Path, required=True)
    parser.add_argument("--log", type=Path, required=True)
    args = parser.parse_args()
    sha = hashlib.sha256(args.stimulus.read_bytes()).hexdigest()
    if sha != "576706ac63fe875e263d38410b50356029ea40a2acb648a32fea600e15094490":
        parser.error("the stimulus must match the verified x2 acoustic fixture")
    try:
        with serial.Serial(args.port, 115200, timeout=0.25, write_timeout=3) as port, \
                args.log.open("w", encoding="utf-8", newline="\n") as log:
            ManualReplay(port, log, args.stimulus.resolve()).run()
    finally:
        winsound.PlaySound(None, 0)


if __name__ == "__main__":
    main()
