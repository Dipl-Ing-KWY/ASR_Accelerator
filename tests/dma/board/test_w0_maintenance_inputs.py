"""Independent fixtures for prospective maintenance boot provenance."""

import importlib.util
from pathlib import Path
import shutil
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[3]
MODULE_PATH = ROOT / "scripts" / "verification" / "w0_maintenance_inputs.py"
sys.path.insert(0, str(MODULE_PATH.parent))
SPEC = importlib.util.spec_from_file_location("w0_maintenance_inputs", MODULE_PATH)
REVIEW = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(REVIEW)

RAM_EVIDENCE = Path("C:/Users/weiyi/AppData/Local/Temp/asr-w0-clock100-ram-final")
P0_EVIDENCE = Path("C:/Users/weiyi/AppData/Local/Temp/asr-w0-clock-p0")
FIT = RAM_EVIDENCE / "W0-CLOCK100-NO-MEDIA-AUDIT.ub"
STANDALONE_DTB = Path(
    "C:/Users/weiyi/ASR-v06-w0-continuation/target-linux-evidence/effective-maintenance.dtb"
)
LINUX_ARCHIVE = ROOT.parent / "target-linux-evidence" / "kernel-080da30-attempt1" / "evidence.tar.gz"
HANDOFF_MODULE = ROOT / "scripts" / "verification" / "w0_maintenance_handoff.py"
HANDOFF_SPEC = importlib.util.spec_from_file_location("w0_maintenance_handoff", HANDOFF_MODULE)
HANDOFF = importlib.util.module_from_spec(HANDOFF_SPEC)
HANDOFF_SPEC.loader.exec_module(HANDOFF)


class MaintenanceInputProvenanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        required = (FIT, STANDALONE_DTB, P0_EVIDENCE / "fsbl" / "executable.elf",
                    P0_EVIDENCE / "navigator-w0-100mhz.xsa", LINUX_ARCHIVE)
        if not all(path.is_file() for path in required):
            raise unittest.SkipTest("pinned local inputs are unavailable")
        cls.payloads = REVIEW.historical_payloads(FIT, STANDALONE_DTB)

    def test_historical_fit_payloads_are_hash_bound_but_unselected(self):
        payloads = self.payloads
        self.assertIn("historical_kernel", payloads)
        self.assertIn("initrd", payloads)
        self.assertIn("input_linux_dtb", payloads)
        self.assertEqual(payloads["initrd"]["sha256"],
                         "fad2178aaf1ea7540d273c76bb0888ba765f1753fbcb19b7a8f2ac5075333bcd")
        self.assertEqual(payloads["initrd"]["bytes"], 15545620)
        self.assertEqual(payloads["input_linux_dtb"]["sha256"],
                         "95509c013d5af06c7eb60ebec5a783a7eb55aea05c08127da1ac4acf3139dbf1")
        self.assertEqual(payloads["input_linux_dtb"]["bytes"], 14256)
        for name in ("initrd", "input_linux_dtb"):
            self.assertFalse(payloads[name]["selected"])
            self.assertFalse(payloads[name]["inert_proven"])
            self.assertFalse(payloads[name]["reusable_as_is"])
        self.assertEqual(payloads["initrd"]["gzip_member_inflated_bytes"], [29632000, 1536])
        startup = payloads["initrd"]["startup_entries"]
        self.assertEqual(startup["init"]["symlink"], "/sbin/init")
        self.assertIn("id:5:initdefault:", startup["etc/inittab"]["init_entries"])
        self.assertTrue(any("--autologin root" in line
                            for line in startup["etc/inittab"]["init_entries"]))
        self.assertEqual(startup["etc/rcS.d/S04udev"]["symlink"], "../init.d/udev")
        self.assertEqual(startup["etc/rcS.d/S03mountall.sh"]["symlink"],
                         "../init.d/mountall.sh")
        self.assertEqual(startup["etc/rcS.d/S06modutils.sh"]["symlink"],
                         "../init.d/modutils.sh")

    def test_historical_kernel_is_not_the_pinned_replacement_kernel(self):
        replacement = "88616c07df080da9d1e742945b6c1142302480687a98b9e3b9142207880363e8"
        self.assertNotEqual(self.payloads["historical_kernel"]["sha256"], replacement)
        self.assertFalse(self.payloads["historical_kernel"]["selected"])

    def test_mutated_historical_fit_is_rejected(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "build") as directory:
            copied = Path(directory) / "historical.fit"
            shutil.copyfile(FIT, copied)
            data = bytearray(copied.read_bytes())
            data[-1] ^= 1
            copied.write_bytes(data)
            with self.assertRaises((ValueError, RuntimeError)):
                REVIEW.historical_payloads(copied, STANDALONE_DTB)

    def test_mutated_standalone_dt_is_rejected(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "build") as directory:
            copied = Path(directory) / "maintenance.dtb"
            shutil.copyfile(STANDALONE_DTB, copied)
            data = bytearray(copied.read_bytes())
            data[-1] ^= 1
            copied.write_bytes(data)
            with self.assertRaises((ValueError, RuntimeError)):
                REVIEW.historical_payloads(FIT, copied)

    def test_manifest_keeps_every_prospective_selection_and_address_unset(self):
        result = REVIEW.build_manifest(RAM_EVIDENCE, P0_EVIDENCE, LINUX_ARCHIVE, STANDALONE_DTB)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertFalse(result["boot_qualified"])
        self.assertEqual(
            set(result["final_selection"].values()),
            {None},
        )
        self.assertTrue(result["prospective_addresses"])
        self.assertTrue(all(value is None for value in result["prospective_addresses"].values()))
        self.assertIn("handoff", result["verified_inputs"])
        self.assertIn("replacement_linux", result["verified_inputs"])
        self.assertIn("prior_uboot_review", result["verified_inputs"])
        self.assertIn("historical_payloads", result["verified_inputs"])
        self.assertEqual(
            result["verified_inputs"]["historical_payloads"]["initrd"]["sha256"],
            self.payloads["initrd"]["sha256"],
        )

    def test_recovered_historical_files_are_not_silently_admitted_as_final_choices(self):
        result = REVIEW.build_manifest(RAM_EVIDENCE, P0_EVIDENCE, LINUX_ARCHIVE, STANDALONE_DTB)
        self.assertIn("initrd", result["final_selection"])
        self.assertIn("effective_linux_fdt", result["final_selection"])
        self.assertIsNone(result["final_selection"]["initrd"])
        self.assertIsNone(result["final_selection"]["effective_linux_fdt"])

    def test_exact_fsbl_xsa_and_ps_initialization_are_only_reuse_proposals(self):
        result = HANDOFF.review_handoff(
            P0_EVIDENCE / "fsbl" / "executable.elf",
            P0_EVIDENCE / "navigator-w0-100mhz.xsa",
            P0_EVIDENCE / "fsbl" / "ps7_init.c",
        )
        self.assertEqual(result["selection_status"], "REUSE_PROPOSAL_ONLY")
        self.assertFalse(result["boot_qualified"])
        self.assertEqual(result["selection"], {
            "fsbl": None, "handoff_xsa": None, "ps_initialization": None
        })
        proposed = result["reuse_proposals"]
        self.assertEqual(proposed["fsbl"]["sha256"],
                         "a507af4e2ee974594cac4dfa940ce522c18c2180867d4eadfe02cfc3dced1e1f")
        self.assertEqual(proposed["routed_xsa"]["w0_mover_routes"][0]["SLAVEBUSINTERFACE"],
                         "S_AXI_HP0")
        self.assertEqual(proposed["routed_xsa"]["ps_parameters"]["PCW_USE_HIGH_OCM"], "0")
        self.assertFalse(proposed["routed_xsa"]["runtime_mapping_witnessed"])
        self.assertTrue(proposed["ps_initialization_source"]["matches_embedded_routed_xsa"])
        self.assertFalse(
            proposed["ps_initialization_source"]["elf_link_review"]["exact_source_to_elf_link_proven"]
        )

    def test_fsbl_hash_mutation_fails_closed(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "build") as directory:
            copied = Path(directory) / "fsbl.elf"
            shutil.copyfile(P0_EVIDENCE / "fsbl" / "executable.elf", copied)
            data = bytearray(copied.read_bytes())
            data[-1] ^= 1
            copied.write_bytes(data)
            with self.assertRaisesRegex(ValueError, "FSBL SHA-256"):
                HANDOFF.review_handoff(copied, P0_EVIDENCE / "navigator-w0-100mhz.xsa",
                                       P0_EVIDENCE / "fsbl" / "ps7_init.c")

    def test_xsa_or_ps_initialization_mismatch_fails_closed(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "build") as directory:
            copied_xsa = Path(directory) / "routed.xsa"
            shutil.copyfile(P0_EVIDENCE / "navigator-w0-100mhz.xsa", copied_xsa)
            data = bytearray(copied_xsa.read_bytes())
            data[-1] ^= 1
            copied_xsa.write_bytes(data)
            with self.assertRaisesRegex(ValueError, "XSA SHA-256"):
                HANDOFF.review_handoff(P0_EVIDENCE / "fsbl" / "executable.elf", copied_xsa,
                                       P0_EVIDENCE / "fsbl" / "ps7_init.c")

            copied_init = Path(directory) / "ps7_init.c"
            shutil.copyfile(P0_EVIDENCE / "fsbl" / "ps7_init.c", copied_init)
            init_data = bytearray(copied_init.read_bytes())
            init_data[-1] ^= 1
            copied_init.write_bytes(init_data)
            with self.assertRaisesRegex(ValueError, "PS initialization source SHA-256"):
                HANDOFF.review_handoff(P0_EVIDENCE / "fsbl" / "executable.elf",
                                       P0_EVIDENCE / "navigator-w0-100mhz.xsa", copied_init)


if __name__ == "__main__":
    unittest.main()
