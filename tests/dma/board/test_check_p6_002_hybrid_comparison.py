import unittest

from check_p6_002_hybrid_comparison import verify_jobs


def projected_jobs():
    user = []
    kernel = []
    for index in range(4):
        identity = {"job_id": str(index + 12), "projection": str(index % 2 + 1), "works": "96"}
        user.append(dict(identity, chunk=str(index // 2 + 1), invocation=str(index + 1)))
        kernel.append(dict(identity, tx="96", rx="96", m6="96", irq_done="96", irq_error="0"))
    return user, kernel


class HybridProofTest(unittest.TestCase):
    def test_matches_two_projections_per_decode(self):
        self.assertEqual(verify_jobs(*projected_jobs(), decode_calls=2), 4)

    def test_rejects_missing_or_replaced_kernel_job(self):
        user, kernel = projected_jobs()
        with self.assertRaisesRegex(ValueError, "identities or ordering"):
            verify_jobs(user, kernel[:-1], decode_calls=2)
        kernel[-1]["job_id"] = "19"
        with self.assertRaisesRegex(ValueError, "identities or ordering"):
            verify_jobs(user, kernel, decode_calls=2)

    def test_rejects_incomplete_physical_completion(self):
        user, kernel = projected_jobs()
        kernel[-1]["rx"] = "95"
        with self.assertRaisesRegex(ValueError, "incomplete PL execution"):
            verify_jobs(user, kernel, decode_calls=2)

    def test_rejects_repeating_the_same_projection_in_a_chunk(self):
        user, kernel = projected_jobs()
        user[1]["projection"] = kernel[1]["projection"] = "1"
        with self.assertRaisesRegex(ValueError, "wrong projection pair"):
            verify_jobs(user, kernel, decode_calls=2)

    def test_rejects_hardware_error_even_with_all_work_completed(self):
        user, kernel = projected_jobs()
        kernel[0]["irq_error"] = "1"
        with self.assertRaisesRegex(ValueError, "incomplete PL execution"):
            verify_jobs(user, kernel, decode_calls=2)
