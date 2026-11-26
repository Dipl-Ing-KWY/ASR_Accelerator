import json
import tempfile
import unittest
from pathlib import Path

from check_p6_003_restart import (EvidenceError, check_coherent_mappings,
                                  check_lifecycle, check_memory, verify)


class P6003RestartCheckerTests(unittest.TestCase):
    def test_requires_ordered_six_cycle_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "manifest.json").write_text(json.dumps({"run_ids": ["cycle01"]}))
            with self.assertRaisesRegex(EvidenceError, "exactly 6"):
                verify(root)

    def test_lifecycle_requires_unloaded_modules(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "lifecycle.json"
            path.write_text(json.dumps({
                "boot_id": "boot", "uptime_ms": 10,
                "mic_module_loaded": True, "projection_module_loaded": False,
                "mic_device_present": True, "projection_device_present": True,
            }))
            with self.assertRaisesRegex(EvidenceError, "mic_module_loaded"):
                check_lifecycle(path, "test")

    def test_lifecycle_requires_device_nodes_removed_after_unload(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "lifecycle.json"
            path.write_text(json.dumps({
                "boot_id": "boot", "uptime_ms": 10,
                "mic_module_loaded": False, "projection_module_loaded": False,
                "mic_device_present": True, "projection_device_present": False,
            }))
            with self.assertRaisesRegex(EvidenceError, "mic_device_present"):
                check_lifecycle(path, "test")

    def test_memory_snapshot_requires_all_fields_as_unsigned_integers(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "memory.json"
            path.write_text(json.dumps({"mem_available_kib": 100, "slab_kib": 20,
                                       "s_unreclaim_kib": -1, "cma_free_kib": 30}))
            with self.assertRaisesRegex(EvidenceError, "s_unreclaim_kib"):
                check_memory(path, "test")

    def test_coherent_mappings_pass_when_same_unique_entries_are_reordered(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            before = [
                "0x1000-0x2000 4096 dma_alloc_coherent+0x10/0x20 dma-coherent\n",
                "0x3000-0x4000 4096 dma_alloc_coherent+0x10/0x20 dma-coherent\n",
            ]
            after = list(reversed(before))
            (run / "coherent-before.txt").write_text("".join(before))
            (run / "coherent-after.txt").write_text("".join(after))

            check_coherent_mappings(run, "cycle01")

    def test_coherent_mappings_reject_missing_or_changed_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            before = "0x1000-0x2000 4096 dma_alloc_coherent+0x10/0x20 dma-coherent\n"
            (run / "coherent-before.txt").write_text(before)

            with self.subTest("missing after snapshot"):
                with self.assertRaisesRegex(EvidenceError, "coherent-after"):
                    check_coherent_mappings(run, "cycle01")

            with self.subTest("different mapping set"):
                (run / "coherent-after.txt").write_text(
                    "0x5000-0x6000 4096 dma_alloc_coherent+0x10/0x20 dma-coherent\n")
                with self.assertRaisesRegex(EvidenceError, "coherent"):
                    check_coherent_mappings(run, "cycle01")


if __name__ == "__main__":
    unittest.main()
