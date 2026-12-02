import unittest

from check_p6_003_mic_close import EvidenceError, check_stop_trace


def deferred_trace():
    events = [
        ("provider_terminate", "begin"), ("provider_terminate", "end"),
        ("provider_drain", "begin"), ("provider_drain", "end"),
        ("halt_readback", "begin"), ("halt_readback", "end"),
        ("irq_sync", "begin"), ("irq_sync", "end"),
        ("callback_drain", "begin"), ("callback_drain", "end"),
    ]
    return [dict(stage=stage, edge=edge, rc="0", t_ns=str(ns))
            for ns, (stage, edge) in enumerate(events, start=10)]


class MicCloseStopTraceTests(unittest.TestCase):
    def test_accepts_ordered_deferred_stop(self):
        check_stop_trace(deferred_trace(), 9, 20)

    def test_rejects_blocked_provider_or_repeated_stage(self):
        rows = deferred_trace()
        for trace in (rows[:1], rows[:2] + rows[1:]):
            with self.subTest(trace=trace):
                with self.assertRaisesRegex(EvidenceError, "stage sequence"):
                    check_stop_trace(trace, 9, 20)

    def test_rejects_failed_halt_readback(self):
        rows = deferred_trace()
        rows[5]["rc"] = "-110"
        with self.assertRaisesRegex(EvidenceError, "halt_readback did not succeed"):
            check_stop_trace(rows, 9, 20)

    def test_rejects_callback_drain_after_stop_proof(self):
        with self.assertRaisesRegex(EvidenceError, "timestamps are out of order"):
            check_stop_trace(deferred_trace(), 9, 18)
