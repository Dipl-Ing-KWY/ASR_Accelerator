#!/usr/bin/env python3
"""Positive and known-failure fixtures for the live MIC evidence oracle."""
import copy
import json
import tempfile
import unittest
from pathlib import Path

from check_p6_001_mic_live import EvidenceError, verify


def fixture(periods=3):
    period_samples = 4096
    kernel = [
        f"ASR_MIC CONFIG t_ns=100 mode=CPU_ONLY source=mic route=es8388-s2mm-sg periods={periods} period_samples=4096 epoch=7",
        f"ASR_MIC ARM t_ns=105 periods={periods} cr=0x20002001 sr=0x00000008 tail=0x00001000",
        f"ASR_MIC START t_ns=110 periods={periods} epoch=7",
    ]
    ingest = []
    stdout = []
    for seq in range(periods):
        period_time = 200 + seq * 100
        kernel.append(f"ASR_MIC PERIOD t_ns={period_time} seq={seq} bytes=16384 valid=1")
        ingest.append(f"MIC_INGEST t_ns={period_time+10} seq={seq} epoch=7 input_frames=4096 output_frames=1365 total_output_frames={(seq+1)*1365}")
    model_frames = (periods * period_samples + 2) // 3
    ingest.append(f"MIC_EOF t_ns=710 flush_frames={model_frames-periods*1365} total_output_frames={model_frames}")
    kernel.extend([
        "ASR_MIC SOURCE_CLOSED t_ns=600 last_open_ns=590",
        "ASR_MIC DMA_STOP t_ns=650 rc=0 poll=0 cr=0x20002000 sr=0x00000009",
        "ASR_MIC STOP t_ns=700 safe=1 result=0",
    ])
    rows = ([(1, 1000, 350, "hello"), (2, 2000, 550, "hello world")]
            if periods > 2 else [])
    rows.append((len(rows) + 1, model_frames, 800, "hello world."))
    for chunk, samples, when, text in rows:
        stdout.append({
            "type": "final" if chunk == len(rows) else "partial",
            "epoch": 7, "generation": 1, "chunk": chunk, "samples": samples,
            "last_sample_index": samples - 1, "monotonic_us": chunk * 1000,
            "observed_ns": when, "text": text,
        })
    return kernel, ingest, stdout


def write_fixture(root, kernel, ingest, stdout):
    kernel_path = root / "kernel.log"
    ingest_path = root / "ingest.log"
    stdout_path = root / "stdout.jsonl"
    kernel_path.write_text("\n".join(kernel) + "\n", encoding="utf-8")
    ingest_path.write_text("\n".join(ingest) + "\n", encoding="utf-8")
    stdout_path.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in stdout), encoding="utf-8")
    return str(kernel_path), str(ingest_path), str(stdout_path)


class LiveMicOracleTest(unittest.TestCase):
    def run_case(self, kernel, ingest, stdout):
        with tempfile.TemporaryDirectory() as temp:
            paths = write_fixture(Path(temp), kernel, ingest, stdout)
            return verify(*paths, periods=3, period_samples=4096)

    def test_valid_partial_delivery_precedes_physical_stop(self):
        kernel, ingest, stdout = fixture()
        stdout[-1]["chunk"] = stdout[-2]["chunk"]
        self.assertTrue(self.run_case(kernel, ingest, stdout).startswith("PASS:"))

    def test_partial_can_race_success_log_for_its_completed_pipe_write(self):
        kernel, ingest, stdout = fixture()
        stdout[1].update(samples=3000, last_sample_index=2999, observed_ns=405)
        with tempfile.TemporaryDirectory() as temp:
            paths = write_fixture(Path(temp), kernel, ingest, stdout)
            result = verify(*paths, periods=3, period_samples=4096)
        self.assertTrue(result.startswith("PASS:"))

    def test_rejects_watermark_beyond_one_inflight_period(self):
        kernel, ingest, stdout = fixture()
        stdout[0].update(samples=3000, last_sample_index=2999, observed_ns=305)
        stdout[1].update(samples=3500, last_sample_index=3499)
        with tempfile.TemporaryDirectory() as temp:
            paths = write_fixture(Path(temp), kernel, ingest, stdout)
            with self.assertRaisesRegex(EvidenceError, "one in-flight MIC period"):
                verify(*paths, periods=3, period_samples=4096)

    def test_rejects_when_only_late_partials_exist(self):
        kernel, ingest, stdout = fixture()
        stdout[0]["observed_ns"] = 590
        stdout[1]["observed_ns"] = 620
        with self.assertRaisesRegex(EvidenceError, "fewer than two nonempty partials"):
            self.run_case(kernel, ingest, stdout)

    def test_rejects_missing_sg_period(self):
        kernel, ingest, stdout = fixture()
        kernel = [line for line in kernel if " PERIOD " not in line or "seq=1 " not in line]
        with self.assertRaisesRegex(EvidenceError, "sequence is incomplete"):
            self.run_case(kernel, ingest, stdout)

    def test_rejects_wrong_run_mode(self):
        kernel, ingest, stdout = fixture()
        kernel[0] = kernel[0].replace("CPU_ONLY", "HYBRID")
        with self.assertRaisesRegex(EvidenceError, "mode=CPU_ONLY"):
            self.run_case(kernel, ingest, stdout)

    def test_rejects_duplicate_final(self):
        kernel, ingest, stdout = fixture()
        stdout.append(copy.deepcopy(stdout[-1]))
        stdout[-1]["chunk"] = 4
        stdout[-1]["observed_ns"] = 900
        stdout[-1]["monotonic_us"] = 4000
        with self.assertRaisesRegex(EvidenceError, "exactly one final"):
            self.run_case(kernel, ingest, stdout)

    def test_rejects_ingest_gap(self):
        kernel, ingest, stdout = fixture()
        ingest.pop(1)
        with self.assertRaisesRegex(EvidenceError, "MIC_INGEST cumulative frontend count mismatch|MIC_INGEST sequence is incomplete"):
            self.run_case(kernel, ingest, stdout)

    def test_short_capture_does_not_require_speech_partials(self):
        kernel, ingest, stdout = fixture(2)
        with tempfile.TemporaryDirectory() as temp:
            paths = write_fixture(Path(temp), kernel, ingest, stdout)
            result = verify(*paths, periods=2, period_samples=4096)
        self.assertIn("partials=0", result)

    def test_later_partials_are_accepted_but_not_counted_as_live(self):
        kernel, ingest, stdout = fixture()
        late = copy.deepcopy(stdout[1])
        late.update(chunk=3, samples=2730, last_sample_index=2729,
                    monotonic_us=3000, observed_ns=650)
        stdout.insert(2, late)
        stdout[3].update(chunk=4, monotonic_us=4000)
        with tempfile.TemporaryDirectory() as temp:
            paths = write_fixture(Path(temp), kernel, ingest, stdout)
            result = verify(*paths, periods=3, period_samples=4096)
        self.assertIn("nonempty=2", result)

    def test_cpu_ingest_backlog_may_finish_after_dma_stop(self):
        kernel, ingest, stdout = fixture()
        ingest[2] = ingest[2].replace("t_ns=410", "t_ns=705")
        with tempfile.TemporaryDirectory() as temp:
            paths = write_fixture(Path(temp), kernel, ingest, stdout)
            result = verify(*paths, periods=3, period_samples=4096)
        self.assertTrue(result.startswith("PASS:"))


if __name__ == "__main__":
    unittest.main()
