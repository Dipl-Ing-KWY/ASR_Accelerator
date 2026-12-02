import hashlib
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
import sys
sys.path.insert(0, str(ROOT / "scripts/model_preparation"))
from generate_hal_projection_tables import block_weight_sha256


class U2WeightIdentityTests(unittest.TestCase):
    def test_hash_is_reconstructed_from_fixed_packet_segments(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "out").mkdir()
            # PARAM, then A(2 B), then the complete row-major B matrix.
            packet = bytes([7, 0, 0, 0, 0, 0, 0, 0, 11, 12, 21, 22, 1, 2, 3, 4])
            (root / "out" / "input_packets.bin").write_bytes(packet)
            schedule = {
                "gemm": {"m": 2, "k": 2, "n": 2},
                "works": [{
                    "tx_slot_offset": 0,
                    "n0": 0,
                    "n_valid": 2,
                    "segments": [{
                        "role": "B", "k0": 0, "byte_offset": 12,
                        "valid_dims": [2, 2],
                    }],
                }],
            }
            self.assertEqual(block_weight_sha256(root, "out", schedule),
                             hashlib.sha256(bytes([1, 2, 3, 4])).hexdigest())
            schedule["works"][0]["segments"][0]["valid_dims"] = [1, 2]
            with self.assertRaisesRegex(ValueError, "do not cover"):
                block_weight_sha256(root, "out", schedule)


if __name__ == "__main__":
    unittest.main()
