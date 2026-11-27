"""Independent profiling aggregates from locked board data and synthetic inputs."""

import json
import tempfile
import unittest
from pathlib import Path

from scripts.host.serial_profile import LinkProfile, load_profile


ROOT = Path(__file__).resolve().parents[3]
BOARD_RUN = ROOT / "reports/P1-004/20261122-navigator-b1"


class ReportTests(unittest.TestCase):
    def test_pc_timings_keep_latest_observations_and_scope_milestones(self):
        profile = LinkProfile()
        for ms in range(1, 131):
            profile.observe("status 回复往返", 0, ms / 1000)
        profile.start(10)
        profile.milestone("开始 → 定稿", 11)
        profile.milestone("开始 → 定稿", 12)
        profile.stop(11.5)
        profile.milestone("开始 → 成功终态", 12)
        profile.reset_run()
        profile.milestone("开始 → 定稿", 100)
        self.check_metric(profile.report(), "串口观测", "status 回复往返", 128,
                          sum(range(3, 131)) * 1_000_000, 124_000_000, 130_000_000)
        self.check_metric(profile.report(), "串口观测", "开始 → 定稿", 1,
                          1_000_000_000, 1_000_000_000, 1_000_000_000)
        self.check_metric(profile.report(), "串口观测", "停止请求 → 成功终态", 1,
                          500_000_000, 500_000_000, 500_000_000)

    def profile(self, payload, name="test.profile"):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / name
            path.write_text(payload, encoding="utf-8")
            return load_profile(path)

    def check_metric(self, report, group, name, count, total, p95, maximum, cpu=None):
        rows = [row for row in report.rows if (row.group, row.name) == (group, name)]
        self.assertEqual(len(rows), 1, (group, name))
        row = rows[0]
        self.assertEqual((row.count, row.total_ns, row.p95_ns, row.max_ns, row.cpu_ns),
                         (count, total, p95, maximum, cpu), (group, name))

    def test_real_benchmark_uses_audio_and_service_without_nested_double_count(self):
        report = load_profile(BOARD_RUN / "baseline/intra1.jsonl")
        # Fixed independently from the 16 utterance rows and each chunk's
        # end minus begin. Chunk spans are nested in the service spans.
        self.check_metric(report, "基准", "service", 16,
                          430461623237, 31124939536, 31124939536)
        self.check_metric(report, "基准", "chunk/input", 314,
                          401820734107, 1280506759, 1281060283)
        self.check_metric(report, "基准", "chunk/flush", 18,
                          23033116770, 1280399988, 1280399988)
        self.check_metric(report, "基准", "init", 1,
                          16110341092, 16110341092, 16110341092)
        self.assertEqual((report.audio_ns, report.service_ns, report.ignored),
                         (210440000000, 430461623237, 0))
        self.assertAlmostEqual(report.rtf, 2.045531378240829)

    def test_real_ort_trace_preserves_operation_and_exact_node_groups(self):
        report = load_profile(BOARD_RUN / "profile/ort-intra1_2018-03-09_13-29-26.json")
        # The trace's durations are microseconds. This exact node is part
        # of the aggregate Conv operation, so these views are not additive.
        self.check_metric(report, "ORT 算子", "CPUExecutionProvider / Conv", 486,
                          3763021000, 79235000, 90338000)
        self.check_metric(report, "ORT 节点", "CPUExecutionProvider / /conv/conv.0/Conv_kernel_time",
                          9, 27001000, 3126000, 3126000)
        self.assertEqual(sum(row.count for row in report.rows if row.group == "ORT 算子"), 34074)
        self.assertEqual(sum(row.count for row in report.rows if row.group == "ORT 节点"), 34074)
        self.assertEqual((report.audio_ns, report.service_ns, report.ignored), (0, 0, 0))
        self.assertIsNone(report.rtf)

    def test_mixed_raw_trace_keeps_stage_wall_cpu_and_independent_layers(self):
        # Twenty known wall spans distinguish nearest-rank p95 from maximum.
        decode = [
            f"ASR_PROFILE stage=decode start_ns={n * 1000} end_ns={n * 1010} cpu_ns={n} samples=160"
            for n in range(1, 21)
        ]
        raw = "\n".join([
            *decode,
            "ASR_PROFILE stage=read_stdin start_ns=10 end_ns=110 cpu_ns=3 samples=320",
            "MIC_PROFILE seq=0 read_start_ns=100 frontend_start_ns=200 pipe_start_ns=280 pipe_done_ns=320",
            "MIC_PROFILE seq=1 read_start_ns=0 frontend_start_ns=60 pipe_start_ns=100 pipe_done_ns=180",
            "ASR_HYBRID_OP_PROFILE chunk=1 invocation=2 total_ns=2000 pack_ns=400 backend_ns=1100",
            "ASR_HYBRID_HAL_PROFILE job_id=7 projection=1 total_ns=1000 pack_ns=35 ioctl_ns=850",
            "[  49.752] ASR_HYBRID PROFILE job_id=7 projection=OUT works=96 start_ns=200 "
            "end_ns=1000 snapshot_ns=30 work_loop_ns=730 wait_status_ns=490 "
            "cycle_boundary=START_to_output_handshakes",
        ])
        report = self.profile(raw)
        self.check_metric(report, "M4", "decode", 20, 2100, 190, 200, 210)
        self.check_metric(report, "M4", "read_stdin", 1, 100, 100, 100, 3)
        self.check_metric(report, "MIC", "read", 2, 160, 100, 100)
        self.check_metric(report, "MIC", "frontend", 2, 120, 80, 80)
        self.check_metric(report, "MIC", "pipe_write", 2, 120, 80, 80)
        self.check_metric(report, "Custom Op", "total", 1, 2000, 2000, 2000)
        self.check_metric(report, "Custom Op", "pack", 1, 400, 400, 400)
        self.check_metric(report, "HAL", "total", 1, 1000, 1000, 1000)
        self.check_metric(report, "HAL", "pack", 1, 35, 35, 35)
        self.check_metric(report, "M5", "wall", 1, 800, 800, 800)
        self.check_metric(report, "M5", "wait_status", 1, 490, 490, 490)
        self.assertEqual(report.ignored, 0)
        self.assertIsNone(report.rtf)

    def test_raw_malformed_and_reversed_intervals_are_counted_without_polluting_totals(self):
        raw = "\n".join([
            "stderr banner",
            "",
            "ASR_PROFILE stage=decode start_ns=100 end_ns=104 cpu_ns=0 samples=0",
            "ASR_PROFILE stage=decode start_ns=9 end_ns=1 cpu_ns=2 samples=32",
            "ASR_PROFILE stage=decode start_ns=1 end_ns=bad cpu_ns=1 samples=32",
            "MIC_PROFILE seq=5 read_start_ns=200 frontend_start_ns=180 pipe_start_ns=250 pipe_done_ns=320",
            '{"type":"chunk","phase":"input","begin_ns":101,"end_ns":100}',
        ])
        report = self.profile(raw)
        self.assertEqual(report.ignored, 5)
        self.assertEqual(len(report.rows), 1)
        self.check_metric(report, "M4", "decode", 1, 4, 4, 4, 0)

    def test_kernel_timestamp_prefix_does_not_select_ort_json_format(self):
        report = self.profile(
            "[  49.752] ASR_HYBRID PROFILE job_id=7 projection=OUT works=96 start_ns=200 "
            "end_ns=1000 wait_status_ns=490 cycle_boundary=START_to_output_handshakes\n",
            "kernel.log",
        )
        self.assertEqual(report.ignored, 0)
        self.check_metric(report, "M5", "wall", 1, 800, 800, 800)
        self.check_metric(report, "M5", "wait_status", 1, 490, 490, 490)

    def test_ort_provider_categories_and_fractional_units(self):
        def event(name, duration, *, provider="CPUExecutionProvider", category="Node", phase="X"):
            return {"name": name, "dur": duration, "cat": category, "ph": phase,
                    "args": {"op_name": "Conv", "provider": provider}}

        trace = [
            event("alpha_kernel_time", 1.25),
            event("beta_kernel_time", 2),
            event("alpha_kernel_time", 3, provider="VendorExecutionProvider"),
            event("session_total", 99, category="Session"),
            event("ignored_begin_kernel_time", 500, phase="B"),
            event("broken_kernel_time", -1),
            event("bad\nname_kernel_time", 777),
        ]
        report = self.profile(json.dumps({"traceEvents": trace}), "profile.json")
        self.assertEqual(report.ignored, 2)
        self.check_metric(report, "ORT 算子", "CPUExecutionProvider / Conv", 2, 3250, 2000, 2000)
        self.check_metric(report, "ORT 算子", "VendorExecutionProvider / Conv", 1, 3000, 3000, 3000)
        self.check_metric(report, "ORT 节点", "CPUExecutionProvider / alpha_kernel_time",
                          1, 1250, 1250, 1250)
        self.check_metric(report, "ORT 节点", "CPUExecutionProvider / beta_kernel_time",
                          1, 2000, 2000, 2000)
        self.check_metric(report, "ORT 节点", "VendorExecutionProvider / alpha_kernel_time",
                          1, 3000, 3000, 3000)

    def test_no_profile_rows_is_an_error(self):
        for payload in ("", "serial console only\n", '{"type":"unrelated","duration":8}',
                        "ASR_PROFILE stage=decode start_ns=9 end_ns=1 cpu_ns=0 samples=0"):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                self.profile(payload)


if __name__ == "__main__":
    unittest.main()
