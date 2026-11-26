#!/usr/bin/env python3
"""Focused fixtures for the independent P6-002 MIC HYBRID checker."""
import tempfile
import unittest
from pathlib import Path

from check_p6_002_mic_hybrid import (
    EvidenceError, compare_streams, verify_archive, verify_array_identity,
    verify_irq_delta, verify_live_hybrid_jobs, verify_runner,
)


def event(kind, chunk, samples, text):
    return {"type": kind, "chunk": chunk, "samples": samples,
            "last_sample_index": samples - 1, "text": text}


class MicHybridCheckerTest(unittest.TestCase):
    def test_archive_sha_and_exact_length(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            pcm = bytes(range(256)) * 4
            (root / "capture.pcm32le").write_bytes(pcm)
            import hashlib
            (root / "capture.sha256").write_text(hashlib.sha256(pcm).hexdigest() + "\n")
            self.assertEqual(verify_archive(root, expected_samples=256),
                             hashlib.sha256(pcm).hexdigest())
            with self.assertRaisesRegex(EvidenceError, "length"):
                verify_archive(root, expected_samples=257)

    def test_rejects_archive_hash_mismatch(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "capture.pcm32le").write_bytes(b"\x00" * 16)
            (root / "capture.sha256").write_text("0" * 64)
            with self.assertRaisesRegex(EvidenceError, "SHA-256 mismatch"):
                verify_archive(root, expected_samples=4)

    def test_cpu_replay_may_have_different_partial_sample_watermark(self):
        live = [event("partial", 1, 1200, "hello"), event("final", 2, 2000, "hello.")]
        replay = [event("partial", 1, 1280, "hello"), event("final", 2, 2000, "hello.")]
        result = compare_streams(live, replay)
        self.assertEqual(result["common_text_chunks"], 2)
        self.assertEqual(result["sample_boundary_differences"], 1)

    def test_rejects_final_text_or_boundary_mismatch(self):
        live = [event("partial", 1, 1200, "hello"), event("final", 2, 2000, "hello.")]
        replay = [event("partial", 1, 1200, "hello"), event("final", 2, 1999, "hello.")]
        with self.assertRaisesRegex(EvidenceError, "final sample boundary"):
            compare_streams(live, replay)

    def test_requires_completed_pl_job_inside_live_recording(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "recognizer.log").write_text("\n".join([
                "ASR_HYBRID_HAL job_id=1 projection=1 chunk=1 invocation=1 works=96",
                "ASR_HYBRID_HAL job_id=2 projection=2 chunk=1 invocation=2 works=96",
            ]) + "\n")
            (root / "kernel.log").write_text("\n".join([
                "ASR_HYBRID M5 job_id=1 projection=1 works=96 tx=96 rx=96 m6=96 irq_done=96 irq_error=0",
                "ASR_HYBRID M5 job_id=2 projection=2 works=96 tx=96 rx=96 m6=96 irq_done=96 irq_error=0",
                "ASR_HYBRID PROFILE job_id=1 start_ns=180 end_ns=220",
                "ASR_HYBRID PROFILE job_id=2 start_ns=260 end_ns=280",
            ]) + "\n")
            capture = {"kernel": {"start": 100, "last_open": 250, "stop": 300,
                                  "periods": {0: 205}}}
            events = [{"type": "final", "chunk": 1, "observed_ns": 500}]
            result = verify_live_hybrid_jobs(root, capture, events)
            self.assertEqual(result["decode_calls"], 1)
            self.assertEqual(result["m5_jobs_completed_before_last_open"], 1)
            self.assertEqual(result["m5_jobs_drained_after_last_open"], 1)
            self.assertEqual(result["m5_jobs_with_hp1_period_callback"], 1)
            # Drain after SOURCE_CLOSED / last-open remains valid while there
            # was real M5 completion during the live audio window.
            (root / "kernel.log").write_text((root / "kernel.log").read_text().replace(
                "start_ns=180 end_ns=220", "start_ns=260 end_ns=270"))
            with self.assertRaisesRegex(EvidenceError, "no M5 job completed between MIC START"):
                verify_live_hybrid_jobs(root, capture, events)

    def test_counts_distinct_hp0_hp1_and_m6_irqs(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            before = "".join(f"{irq}: 1 2 GIC-0 {irq} Level test{irq}\n"
                             for irq in (61, 62, 63, 64))
            after = "".join(f"{irq}: 4 5 GIC-0 {irq} Level test{irq}\n"
                            for irq in (61, 62, 63, 64))
            (root / "irq-before.txt").write_text(before)
            (root / "irq-after.txt").write_text(after)
            self.assertEqual(verify_irq_delta(root, m5_jobs=2),
                             {61: 6, 62: 6, 63: 6, 64: 6})
            (root / "irq-after.txt").write_text(after.replace("64: 4 5", "64: 1 2"))
            with self.assertRaisesRegex(EvidenceError, "did not advance"):
                verify_irq_delta(root, m5_jobs=2)

    def test_16x16_identity_requires_fixture_build_config_and_tile(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            ready = ("ASR_HYBRID M5_READY device=/dev/asr-projection-exec "
                     "fixture=f6001000 ip=4d365359 abi=80000001 build=f6000010 "
                     "config=f6000310 tx_bytes_out=1867968 tx_bytes_ffn3=491712 "
                     "rx_bytes=24576 works=24 array_side=16 tile_bytes=1024\n")
            (root / "kernel.log").write_text(ready)
            self.assertEqual(verify_array_identity(root, 16)["array_side"], "16")
            (root / "kernel.log").write_text(ready.replace("tile_bytes=1024", "tile_bytes=512"))
            with self.assertRaisesRegex(EvidenceError, "work geometry"):
                verify_array_identity(root, 16)

    def test_16x16_runner_must_report_requested_side_but_old_8_fixture_defaults(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "runner.json"
            path.write_text('{"requested_backend":"CPU_ONLY","actual_ort_backend":0}\n')
            verify_runner(path, "CPU_ONLY", 0, array_side=8)
            verify_runner(path, "CPU_ONLY", 0, array_side=16)
            path.write_text('{"requested_backend":"HYBRID","actual_ort_backend":1}\n')
            verify_runner(path, "HYBRID", 1, array_side=8)
            with self.assertRaisesRegex(EvidenceError, "array_side identity"):
                verify_runner(path, "HYBRID", 1, array_side=16)
            path.write_text('{"requested_backend":"HYBRID","actual_ort_backend":1,'
                            '"array_side":16}\n')
            self.assertEqual(verify_runner(path, "HYBRID", 1, array_side=16)["array_side"], 16)

    def test_16x16_live_jobs_use_24_works_and_real_period_callback(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "recognizer.log").write_text("\n".join([
                "ASR_HYBRID_HAL job_id=1 projection=1 chunk=1 invocation=1 works=24",
                "ASR_HYBRID_HAL job_id=2 projection=2 chunk=1 invocation=2 works=24",
            ]) + "\n")
            (root / "kernel.log").write_text("\n".join([
                "ASR_HYBRID M5 job_id=1 projection=1 works=24 tx=24 rx=24 m6=24 irq_done=24 irq_error=0",
                "ASR_HYBRID M5 job_id=2 projection=2 works=24 tx=24 rx=24 m6=24 irq_done=24 irq_error=0",
                "ASR_HYBRID PROFILE job_id=1 start_ns=178 end_ns=230",
                "ASR_HYBRID PROFILE job_id=2 start_ns=260 end_ns=320",
                "ASR_HYBRID PROFILE_VECTOR job_id=1 metric=m6_start_monotonic_ns first=0 values=178," + ",".join(str(180 + i) for i in range(1, 24)),
                "ASR_HYBRID PROFILE_VECTOR job_id=1 metric=pl_irq_delta_ns_from_start first=0 values=" + ",".join("1" for _ in range(24)),
                "ASR_HYBRID PROFILE_VECTOR job_id=1 metric=tx_callback_delta_ns_from_start first=0 values=3," + ",".join(str(1 + i) for i in range(1, 24)),
                "ASR_HYBRID PROFILE_VECTOR job_id=1 metric=rx_callback_delta_ns_from_start first=0 values=" + ",".join(str(2 + i) for i in range(24)),
                "ASR_HYBRID PROFILE_VECTOR job_id=1 metric=m6_elapsed_cycles_raw first=0 values=" + ",".join("2" for _ in range(24)),
                "ASR_HYBRID PROFILE_VECTOR job_id=2 metric=m6_start_monotonic_ns first=0 values=" + ",".join(str(261 + i) for i in range(24)),
                "ASR_HYBRID PROFILE_VECTOR job_id=2 metric=pl_irq_delta_ns_from_start first=0 values=" + ",".join("1" for _ in range(24)),
                "ASR_HYBRID PROFILE_VECTOR job_id=2 metric=tx_callback_delta_ns_from_start first=0 values=" + ",".join(str(1 + i) for i in range(24)),
                "ASR_HYBRID PROFILE_VECTOR job_id=2 metric=rx_callback_delta_ns_from_start first=0 values=" + ",".join(str(2 + i) for i in range(24)),
                "ASR_HYBRID PROFILE_VECTOR job_id=2 metric=m6_elapsed_cycles_raw first=0 values=" + ",".join("1" for _ in range(24)),
            ]) + "\n")
            capture = {"kernel": {"start": 100, "last_open": 250, "stop": 300,
                                  "periods": {0: 200, 1: 210}}}
            result = verify_live_hybrid_jobs(
                root, capture, [{"type": "final", "chunk": 1, "observed_ns": 500}],
                array_side=16)
            self.assertEqual(result["works_per_projection"], 24)
            self.assertEqual(result["m5_jobs_with_hp1_period_callback"], 1)
            self.assertEqual(result["work_windows_during_hp1_callback_span"], 5)
            self.assertEqual(result["exact_hp1_callback_overlaps"], 2)
            self.assertEqual(result["m6_output_handshake_elapsed_ns_at_100mhz"], 720)


if __name__ == "__main__":
    unittest.main()
