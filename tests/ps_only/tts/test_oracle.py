import json
import struct
import tempfile
import unittest
import wave
from pathlib import Path

from oracle import (
    MAX_REQUEST_SCALARS,
    MAX_SEGMENT_IDS,
    MAX_SEGMENT_SCALARS,
    OracleFailure,
    check_request_bytes,
    inspect_wav,
    validate_plan_event,
    validate_rejection,
    validate_success_run,
)


FIXTURES = Path(__file__).parent / "fixtures"


class IndependentTtsOracleTests(unittest.TestCase):
    def test_utf8_negative_fixtures_are_rejected(self):
        cases = json.loads((FIXTURES / "input_cases.json").read_text(encoding="utf-8"))["cases"]
        for case in cases:
            if case["id"].startswith("invalid-utf8") or case["id"] in {
                "invalid-nul", "invalid-control-lf"
            }:
                with self.subTest(case=case["id"]):
                    result = check_request_bytes(bytes.fromhex(case["hex"]))
                    self.assertFalse(result.accepted)
                    self.assertEqual(result.error, "INVALID_TEXT")

    def test_request_scalar_boundaries(self):
        accepted = check_request_bytes("一".encode("utf-8") * MAX_REQUEST_SCALARS)
        rejected = check_request_bytes("一".encode("utf-8") * (MAX_REQUEST_SCALARS + 1))
        self.assertTrue(accepted.accepted)
        self.assertEqual(accepted.scalar_count, MAX_REQUEST_SCALARS)
        self.assertFalse(rejected.accepted)
        self.assertEqual(rejected.error, "TEXT_TOO_LARGE")

    def test_request_byte_guard_is_independent(self):
        result = check_request_bytes(b"x" * 1025)
        self.assertFalse(result.accepted)
        self.assertEqual(result.error, "TEXT_TOO_LARGE")

    def test_segment_scalar_and_actual_id_boundaries(self):
        raw = "一" * MAX_SEGMENT_SCALARS
        plan = {
            "event": "plan",
            "segments": [{
                "sequence": 0,
                "text": "一" * MAX_SEGMENT_SCALARS,
                "normalized_text": "一" * MAX_SEGMENT_SCALARS,
                "token_ids": list(range(MAX_SEGMENT_IDS)),
            }],
        }
        self.assertEqual(validate_plan_event(plan, raw.encode())["segment_count"], 1)
        plan["segments"][0]["token_ids"].append(256)
        with self.assertRaisesRegex(OracleFailure, "257 IDs"):
            validate_plan_event(plan, raw.encode())
        plan["segments"][0]["token_ids"] = [1]
        plan["segments"][0]["text"] += "一"
        with self.assertRaisesRegex(OracleFailure, "40 original Unicode scalars"):
            validate_plan_event(plan, raw.encode())

    def test_wav_independent_shape_and_amplitude(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "segment-000.wav"
            with wave.open(str(path), "wb") as output:
                output.setnchannels(1)
                output.setsampwidth(2)
                output.setframerate(8000)
                output.writeframes(struct.pack("<hhh", -32768, 0, 32767))
            self.assertEqual(inspect_wav(path, expected_rate=8000)["frames"], 3)
            with self.assertRaisesRegex(OracleFailure, "does not match expected"):
                inspect_wav(path, expected_rate=16000)

    def test_success_run_checks_plan_order_audio_and_final_counts(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir) / "out"
            output_dir.mkdir()
            with wave.open(str(output_dir / "segment-000.wav"), "wb") as output:
                output.setnchannels(1)
                output.setsampwidth(2)
                output.setframerate(8000)
                output.writeframes(struct.pack("<hhh", -32768, 0, 32767))
            events = [
                {"event": "plan", "segments": [{
                    "sequence": 0, "text": "你好。", "normalized_text": "你好。",
                    "token_ids": [[1, 2, 3]],
                }]},
                {"event": "segment", "sequence": 0, "filename": "segment-000.wav",
                 "sample_rate": 8000, "frames": 3, "duration_ms": 0.375, "generation_ms": 1.0},
                {"event": "final", "generate_calls": 1, "published_segments": 1},
            ]
            self.assertEqual(
                validate_success_run(events, "你好。".encode("utf-8"), output_dir)["segment_count"], 1
            )
            out_of_order = [events[0], events[2], events[1]]
            with self.assertRaisesRegex(OracleFailure, "JSONL order"):
                validate_success_run(out_of_order, "你好。".encode("utf-8"), output_dir)

    def test_rejection_requires_independent_zero_run_evidence(self):
        events = [{"event": "error", "code": "INVALID_TEXT", "generate_calls": 0}]
        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir) / "out"
            with self.assertRaisesRegex(OracleFailure, "Run counter"):
                validate_rejection(events, output_dir, "INVALID_TEXT", onnx_run_delta=None)
            validate_rejection(
                events, output_dir, "INVALID_TEXT", onnx_run_delta=None,
                generate_is_only_run_entry=True,
            )
            validate_rejection(events, output_dir, "INVALID_TEXT", onnx_run_delta=0)
            with self.assertRaisesRegex(OracleFailure, "ONNX Run call"):
                validate_rejection(events, output_dir, "INVALID_TEXT", onnx_run_delta=1)


if __name__ == "__main__":
    unittest.main()
