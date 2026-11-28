"""Independent tests for the common manual/model TTS submission path."""

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts" / "host"))
from serial_voice import VoiceSession


def receive(session, kind, *, instance="app-a", **fields):
    return session.receive(json.dumps({"v": 2, "instance": instance, "type": kind, **fields}).encode())


def hello(session, state="READY", **fields):
    arguments = {"state": state, "capabilities": ["tts_speak"], "profile": "huayan", **fields}
    receive(session, "hello", **arguments)


class VoiceSessionTests(unittest.TestCase):
    def test_requires_explicit_ready_hello(self):
        session = VoiceSession()
        with self.assertRaises(ValueError):
            session.submit_tts("你好。")
        session.receive(b'{"v":1,"type":"hello","state":"READY"}')
        self.assertFalse(session.can_submit)
        for state in ("BOOT", "PLAYING", "FAULT"):
            hello(session, state)
            self.assertFalse(session.can_submit)
            with self.assertRaises(ValueError):
                session.submit_tts("你好。")
        hello(session, capabilities=[])
        self.assertFalse(session.can_submit)
        hello(session)
        self.assertTrue(session.can_submit)

    def test_manual_and_model_can_use_one_submission_method(self):
        session = VoiceSession()
        hello(session)
        for request, text in (("tts-1", "你好，串口播报。"), ("tts-2", "请继续。")):
            wire = session.submit_tts(text)
            self.assertTrue(wire.endswith(b"\n"))
            self.assertIn(text.encode(), wire)
            message = json.loads(wire)
            self.assertEqual(message["op"], "speak")
            self.assertEqual(message["instance"], "app-a")
            receive(session, "reply", id=message["id"], ok=True, accepted=True, request_id=request)
            self.assertFalse(session.can_submit)
            receive(session, "tts_state", request_id=request, state="PLAYING")
            self.assertFalse(session.can_submit)
            receive(session, "tts_end", request_id=request, outcome="COMPLETED",
                    resources_safe=True, partial_played=False, confirmed_output_frames="96000")
            self.assertTrue(session.can_submit)

    def test_unrelated_and_inconsistent_terminal_proof_cannot_unlock(self):
        session = VoiceSession()
        hello(session)
        command = json.loads(session.submit_tts("你好。"))
        receive(session, "error", error="UNRELATED")
        self.assertFalse(session.can_submit)
        receive(session, "reply", id=command["id"], ok=True, accepted=True, request_id="tts-1")
        terminal = dict(request_id="tts-1", outcome="COMPLETED", resources_safe=True,
                        partial_played=False, confirmed_output_frames="96000")
        receive(session, "tts_end", instance="old-app", **terminal)
        self.assertFalse(session.can_submit)
        receive(session, "tts_end", **{**terminal, "resources_safe": False})
        self.assertFalse(session.can_submit)
        receive(session, "tts_end", **{**terminal, "confirmed_output_frames": "0"})
        self.assertFalse(session.can_submit)
        receive(session, "tts_end", **terminal)
        self.assertTrue(session.can_submit)

    def test_timeout_does_not_replay(self):
        session = VoiceSession(reply_timeout=0)
        hello(session)
        session.submit_tts("你好。")
        self.assertIsNone(session.poll())
        self.assertEqual(session.active["phase"], "UNKNOWN")
        with self.assertRaises(ValueError):
            session.submit_tts("你好。")
        hello(session, instance="app-b")
        self.assertTrue(session.can_submit)

    def test_invalid_text_is_rejected_before_transport(self):
        session = VoiceSession()
        hello(session)
        for text in ("", "   ", "你好\0", "测试\n文本", "字" * 201, "\ud800"):
            with self.subTest(text=repr(text)), self.assertRaises(ValueError):
                session.submit_tts(text)
        self.assertTrue(session.can_submit)

    def test_v2_work_modes_and_audio_controls_require_capabilities(self):
        session = VoiceSession()
        hello(session, voice_modes=["asr", "tts"], audio_controls=True,
              mode="tts", voice_state="IDLE", mic_sensitivity=50, speaker_level=100)
        frame = json.loads(session.set_mode("asr"))
        self.assertEqual(frame["op"], "set_mode")
        receive(session, "reply", id=frame["id"], ok=True, accepted=True,
                mode="asr", voice_state="LISTENING",
                mic_sensitivity=50, speaker_level=100)
        self.assertEqual(session.mode, "asr")
        self.assertEqual(session.voice_state, "LISTENING")

        frame = json.loads(session.set_audio(65, 40))
        self.assertEqual((frame["mic_sensitivity"], frame["speaker_level"]), (65, 40))
        receive(session, "reply", id=frame["id"], ok=True, accepted=True,
                mode="asr", voice_state="LISTENING",
                mic_sensitivity=64, speaker_level=40)
        self.assertEqual(session.mic_sensitivity, 64)
        self.assertEqual(session.speaker_level, 40)
        with self.assertRaises(ValueError):
            session.set_mode("invalid")
        for values in ((-1, 10), (10, 101), (True, 10)):
            with self.assertRaises(ValueError):
                session.set_audio(*values)

    def test_asr_final_waveform_sequence_and_instance_are_checked(self):
        session = VoiceSession()
        hello(session, voice_modes=["asr", "tts"], mode="asr",
              voice_state="LISTENING")
        receive(session, "asr_final", text="你好。", epoch="2")
        self.assertEqual(session.transcript, "你好。")
        frame = receive(session, "waveform", channel="input", seq=0,
                        bins=[[-100, 100], [-400, 300]])
        self.assertEqual(frame, "")
        self.assertEqual(session.waveforms["input"], ((-100, 100), (-400, 300)))
        for fields in (
            {"channel": "input", "seq": 0, "bins": [[-2, 2]]},
            {"channel": "output", "seq": 0, "bins": [[-2, 32768]]},
            {"channel": "other", "seq": 1, "bins": [[-2, 2]]},
        ):
            receive(session, "waveform", **fields)
            self.assertNotEqual(session.waveforms.get(fields["channel"]), ((-2, 2),))
        receive(session, "waveform", instance="old-app", channel="output",
                seq=1, bins=[[-5, 5]])
        self.assertEqual(session.waveforms["output"], ())
        receive(session, "hello", instance="app-b", state="READY",
                capabilities=["tts_speak"], profile="huayan")
        self.assertEqual(session.transcript, "")
        self.assertEqual(session.waveforms["input"], ())

    def test_legacy_repeat_mode_is_not_a_supported_command_or_automatic_playback(self):
        session = VoiceSession()
        hello(session, voice_modes=["asr", "tts", "repeat"], mode="repeat",
              voice_state="LISTENING")
        receive(session, "tts_state", request_id="repeat-1", state="PLAYING")
        self.assertIn("无匹配请求", session.error)
        self.assertFalse(any(event["type"].startswith("automatic_tts") for event in session.events))
        with self.assertRaises(ValueError):
            session.set_mode("repeat")
        receive(session, "tts_end", request_id="repeat-1", outcome="COMPLETED",
                resources_safe=True, partial_played=False,
                confirmed_output_frames="48000")
        self.assertNotEqual(session.voice_state, "IDLE")

    def test_no_speech_error_suggests_manual_retry(self):
        session = VoiceSession()
        hello(session, capabilities=["tts_speak", "capture_controls"],
              voice_modes=["asr", "tts"], mode="asr",
              voice_state="LISTENING", capture_armed=True)
        receive(session, "error", error="NO_SPEECH")
        self.assertEqual(session.last_event, "未检测到有效语音，请按「重新录制」再说一遍。")
        self.assertIsNone(session.active)

    def test_manual_capture_controls_require_advertised_capability_and_snapshot(self):
        session = VoiceSession()
        hello(session, voice_modes=["asr", "tts"], mode="asr",
              voice_state="LISTENING")
        with self.assertRaisesRegex(ValueError, "尚未公布"):
            session.capture_control("capture_start")

        hello(session, capabilities=["tts_speak", "capture_controls"],
              voice_modes=["asr", "tts"], mode="asr",
              voice_state="LISTENING", capture_armed=True)
        self.assertTrue(session.capture_armed)
        frame = json.loads(session.capture_control("capture_stop"))
        self.assertEqual(frame["op"], "capture_stop")
        self.assertEqual(set(frame), {"v", "id", "instance", "op"})
        receive(session, "reply", id=frame["id"], ok=True, accepted=True,
                mode="asr", voice_state="TRANSCRIBING", capture_armed=False)
        self.assertEqual(session.voice_state, "TRANSCRIBING")
        self.assertFalse(session.capture_armed)

        with self.assertRaisesRegex(ValueError, "不能开始录音"):
            session.capture_control("capture_start")
        with self.assertRaisesRegex(ValueError, "不能重新录音"):
            session.capture_control("capture_restart")

        receive(session, "voice_state", mode="asr", state="LISTENING", capture_armed=True)
        frame = json.loads(session.capture_control("capture_restart"))
        receive(session, "reply", id=frame["id"], ok=True, accepted=True,
                mode="asr", voice_state="RECORDING", capture_armed=True)
        self.assertEqual(session.voice_state, "RECORDING")
        self.assertTrue(session.capture_armed)

    def test_capture_armed_must_be_a_boolean_and_only_with_capability(self):
        session = VoiceSession()
        hello(session, voice_modes=["asr"], mode="asr", voice_state="LISTENING",
              capture_armed=True)
        self.assertIsNone(session.instance)
        hello(session, capabilities=["tts_speak", "capture_controls"], voice_modes=["asr"],
              mode="asr", voice_state="LISTENING", capture_armed=1)
        self.assertIsNone(session.instance)

    def test_manual_replay_requires_current_final_idle_asr_and_capability(self):
        session = VoiceSession()
        hello(session, capabilities=["tts_speak", "capture_controls", "manual_replay"],
              voice_modes=["asr", "tts"], mode="asr", voice_state="IDLE")
        self.assertFalse(session.can_replay)
        receive(session, "asr_final", text="手动复读这一句。", epoch="1")
        self.assertTrue(session.can_replay)
        frame = json.loads(session.submit_replay())
        self.assertEqual((frame["op"], frame["text"]), ("speak", "手动复读这一句。"))
        self.assertFalse(session.can_replay)

    def test_manual_replay_is_blocked_while_armed_busy_or_unsupported(self):
        session = VoiceSession()
        hello(session, capabilities=["tts_speak", "capture_controls", "manual_replay"],
              voice_modes=["asr", "tts"], mode="asr", voice_state="IDLE")
        receive(session, "asr_final", text="本轮定稿。")
        self.assertTrue(session.can_replay)
        session.capture_armed = True
        self.assertFalse(session.can_replay)
        session.capture_armed = False
        session.voice_state = "TRANSCRIBING"
        self.assertFalse(session.can_replay)
        session.voice_state = "IDLE"
        session.capabilities = frozenset({"tts_speak", "capture_controls"})
        self.assertFalse(session.can_replay)

    def test_accepted_new_recording_clears_previous_final(self):
        session = VoiceSession()
        hello(session, capabilities=["tts_speak", "capture_controls", "manual_replay"],
              voice_modes=["asr", "tts"], mode="asr", voice_state="IDLE")
        receive(session, "asr_final", text="旧定稿。")
        frame = json.loads(session.capture_control("capture_start"))
        receive(session, "reply", id=frame["id"], ok=True, accepted=True,
                mode="asr", voice_state="LISTENING", capture_armed=True)
        self.assertEqual(session.transcript, "")
        self.assertFalse(session.can_replay)


if __name__ == "__main__":
    unittest.main()
