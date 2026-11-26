import unittest

from check_p6_002_hybrid_profile import verify_profile_rows


def fixture(vector_chunk=8):
    jobs, hal_profiles, hal_timing, m5_profiles, vectors, op_profiles = [], [], [], [], [], []
    for index, (job_id, chunk, invocation, projection, base) in enumerate(
            ((101, 1, 1, 1, 100_000), (102, 1, 2, 2, 200_000))):
        jobs.append({"job_id": str(job_id), "projection": str(projection), "chunk": str(chunk),
                     "invocation": str(invocation), "works": "96"})
        hal_profiles.append({"job_id": str(job_id), "projection": str(projection), "total_ns": "2200",
                             "pack_ns": "100", "ioctl_ns": "2000", "assemble_ns": "100"})
        hal_timing.append({"job_id": str(job_id), "submit_ns": str(base),
                           "complete_ns": str(base + 2100), "elapsed_ns": "2100"})
        op_profiles.append({"chunk": str(chunk), "invocation": str(invocation), "total_ns": "2400",
                            "pack_ns": "100", "backend_ns": "2200", "validate_ns": "50",
                            "output_ns": "50"})
        m5_profiles.append({
            "job_id": str(job_id), "start_ns": str(base + 10), "end_ns": str(base + 2010),
            "snapshot_ns": "10", "work_loop_ns": "1800", "copy_and_aggregate_ns": "10",
            "dma_prepare_ns": "10", "m6_start_tx_submit_ns": "10", "wait_status_ns": "1700",
            "full_buffer_verify_ns": "10", "work_ack_sync_ns": "10",
            "stop_reset_reacquire_ns": "10", "copyout_ns": "10",
        })
        for metric, value in (("m6_elapsed_cycles_raw", 1),
                              ("tx_callback_delta_ns_from_start", 1000),
                              ("rx_callback_delta_ns_from_start", 1000),
                              ("pl_irq_delta_ns_from_start", 1000)):
            for first in range(0, 96, vector_chunk):
                vectors.append({"job_id": str(job_id), "metric": metric, "first": str(first),
                                "values": ",".join([str(value)] * vector_chunk)})
    return op_profiles, hal_profiles, jobs, hal_timing, m5_profiles, vectors


class HybridProfileTest(unittest.TestCase):
    def test_correlates_exclusive_phases_and_overlapping_m6_activity(self):
        result = verify_profile_rows(*fixture())
        self.assertEqual(result["hal_jobs"], 2)
        self.assertEqual(result["m5_job_wall_sum_ns"], 4000)
        self.assertEqual(result["m6_cycles_sum"], 192)
        self.assertEqual(result["m6_active_cycle_equivalent_ns_overlapping"], 1920)

    def test_rejects_m5_time_outside_hal_bounds(self):
        args = fixture()
        args[4][0]["end_ns"] = "103000"
        with self.assertRaisesRegex(ValueError, "escapes HAL ioctl wall"):
            verify_profile_rows(*args)

    def test_rejects_overlapping_m5_jobs(self):
        args = fixture()
        args[3][1]["submit_ns"] = "101000"
        args[3][1]["complete_ns"] = "103100"
        args[4][1]["start_ns"] = "101000"
        args[4][1]["end_ns"] = "103000"
        with self.assertRaisesRegex(ValueError, "overlap"):
            verify_profile_rows(*args)

    def test_accepts_different_log_fragment_sizes(self):
        self.assertEqual(verify_profile_rows(*fixture(8)), verify_profile_rows(*fixture(24)))

    def test_rejects_missing_middle_of_vector(self):
        args = fixture(24)
        del args[5][1]
        with self.assertRaisesRegex(ValueError, "gap or overlap"):
            verify_profile_rows(*args)


if __name__ == "__main__":
    unittest.main()
