import random
import unittest

from check_p6_002_guard_ranges import (
    BUFFER_SIZE, GUARD, MAX_LEN, SENTINEL, reference_byte_loop, verify_guard_ranges,
)


def build_case(tx_len, rx_len, seed):
    rng = random.Random(seed)
    tx_payload = bytes(rng.randrange(256) for _ in range(tx_len))
    tx = bytearray([SENTINEL] * BUFFER_SIZE)
    tx[GUARD:GUARD + tx_len] = tx_payload
    rx = bytearray([SENTINEL] * BUFFER_SIZE)
    rx[GUARD:GUARD + rx_len] = bytes(rng.randrange(256) for _ in range(rx_len))
    return tx_payload, tx, rx


class GuardRangeTest(unittest.TestCase):
    def test_optimized_range_oracle_matches_original_byte_loop(self):
        cases = [(0, 0), (1, 1), (MAX_LEN, MAX_LEN), (13, 4096)]
        rng = random.Random(0x6002)
        cases.extend((rng.randrange(MAX_LEN + 1), rng.randrange(MAX_LEN + 1)) for _ in range(40))
        for seed, (tx_len, rx_len) in enumerate(cases):
            with self.subTest(tx_len=tx_len, rx_len=rx_len):
                payload, tx, rx = build_case(tx_len, rx_len, seed)
                self.assertEqual(verify_guard_ranges(bytes(tx), bytes(rx), payload, rx_len),
                                 reference_byte_loop(bytes(tx), bytes(rx), payload, rx_len))
                self.assertTrue(verify_guard_ranges(bytes(tx), bytes(rx), payload, rx_len))

    def test_tx_payload_and_both_guard_complements_are_checked(self):
        payload, tx, rx = build_case(19, 23, 4)
        self.assertTrue(verify_guard_ranges(bytes(tx), bytes(rx), payload, 23))
        tx[GUARD + 2] ^= 1
        self.assertFalse(verify_guard_ranges(bytes(tx), bytes(rx), payload, 23))
        tx[GUARD + 2] ^= 1
        tx[0] = 0
        self.assertFalse(verify_guard_ranges(bytes(tx), bytes(rx), payload, 23))
        tx[0] = SENTINEL
        rx[BUFFER_SIZE - 1] = 0
        self.assertFalse(verify_guard_ranges(bytes(tx), bytes(rx), payload, 23))

    def test_rx_payload_is_intentionally_unconstrained(self):
        payload, tx, rx = build_case(19, 23, 5)
        rx[GUARD + 5] ^= 0xff
        self.assertTrue(verify_guard_ranges(bytes(tx), bytes(rx), payload, 23))

    def test_rejects_invalid_lengths_and_buffer_sizes(self):
        payload, tx, rx = build_case(0, 0, 6)
        self.assertFalse(verify_guard_ranges(bytes(tx), bytes(rx), payload, MAX_LEN + 1))
        self.assertFalse(verify_guard_ranges(bytes(tx[:-1]), bytes(rx), payload, 0))


if __name__ == "__main__":
    unittest.main()
