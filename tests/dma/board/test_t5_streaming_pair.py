#!/usr/bin/env python3
"""Positive and negative predicate cases for the T5 stream checker."""
import json
import tempfile
import unittest
from pathlib import Path

from check_t5_streaming_pair import (
    EvidenceError, PROFILE, SAMPLES, compare_text_events, stream, verify_ready,
)


def write_stream(path: Path, rows: list[dict]) -> None:
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
                    encoding="utf-8")


def events() -> list[dict]:
    return [
        {"type": "partial", "observed_ns": 200, "epoch": 7, "generation": 1,
         "chunk": 1, "samples": 100, "last_sample_index": 99, "text": "测试"},
        {"type": "partial", "observed_ns": 300, "epoch": 7, "generation": 1,
         "chunk": 2, "samples": 200, "last_sample_index": 199, "text": "测试文本"},
        {"type": "final", "observed_ns": 400, "epoch": 7, "generation": 1,
         "chunk": 3, "samples": SAMPLES, "last_sample_index": SAMPLES - 1,
         "text": "测试文本。"},
    ]


class T5StreamingCheckerTest(unittest.TestCase):
    def test_fixed_partial_and_final_stream_is_accepted(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "results.jsonl"
            write_stream(path, events())
            self.assertEqual(stream(path), events())

    def test_rejects_partial_text_or_sample_boundary_change_by_full_signature(self):
        baseline = events()
        changed = events()
        changed[1]["text"] = "测试字幕"
        with self.assertRaisesRegex(EvidenceError, "differ in a partial/final text"):
            compare_text_events(baseline, changed)
        changed = events()
        changed[1]["samples"] += 1
        changed[1]["last_sample_index"] += 1
        with self.assertRaisesRegex(EvidenceError, "differ in a partial/final text"):
            compare_text_events(baseline, changed)

    def test_rejects_more_than_one_final_and_nonmonotonic_time(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "results.jsonl"
            bad = events()
            bad[0]["type"] = "final"
            write_stream(path, bad)
            with self.assertRaisesRegex(EvidenceError, "exactly one final"):
                stream(path)
            bad = events()
            bad[1]["observed_ns"] = bad[0]["observed_ns"]
            write_stream(path, bad)
            with self.assertRaisesRegex(EvidenceError, "timestamp did not increase"):
                stream(path)

    def test_profile_identity_distinguishes_t3_from_variable_t5_tx(self):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            t5 = "ASR_HYBRID M5_READY " + " ".join(f"{key}={value}" for key, value in PROFILE["t5"].items())
            (run / "kernel.log").write_text(t5 + "\n", encoding="utf-8")
            verify_ready(run, "t5")
            (run / "kernel.log").write_text(t5.replace("tx_bytes_out=1011904", "tx_bytes_out=1867968") + "\n",
                                            encoding="utf-8")
            with self.assertRaisesRegex(EvidenceError, "packet totals"):
                verify_ready(run, "t5")

    def test_t5_packet_totals_follow_frozen_fill_hit_sizes(self):
        out = 2 * 77832 + 22 * 38920
        ffn3 = 2 * 20488 + 22 * 10248
        self.assertEqual((out, ffn3),
                         (int(PROFILE["t5"]["tx_bytes_out"]),
                          int(PROFILE["t5"]["tx_bytes_ffn3"])))
        self.assertNotEqual(out, int(PROFILE["t3"]["tx_bytes_out"]))


if __name__ == "__main__":
    unittest.main()
