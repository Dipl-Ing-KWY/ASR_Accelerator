"""Independent checks for the pinned, offline W0 pre-PID1 evidence audit."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "scripts" / "verification"))

import w0_pre_pid1_audit as audit  # noqa: E402


EVIDENCE = REPO.parent / "target-linux-evidence" / "kernel-080da30-attempt1" / "evidence.tar.gz"


class PrePid1AuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.result = audit.audit_archive(EVIDENCE)

    def test_exact_pinned_evidence_and_resolved_config(self) -> None:
        identity = self.result["archive_identity"]
        self.assertTrue(identity["verified"])
        self.assertEqual(identity["bytes"], audit.EXPECTED_ARCHIVE_SIZE)
        self.assertEqual(identity["sha256"], audit.EXPECTED_ARCHIVE_SHA256)
        self.assertEqual(self.result["pinned_revision"], audit.PINNED_REVISION)
        config = self.result["resolved_config_facts"]
        self.assertEqual(config["INITRAMFS_SOURCE"], '""')
        self.assertEqual(config["CMDLINE"], '""')
        self.assertEqual(config["BLK_DEV_INITRD"], "y")
        # An absent config line is not proof of the Kconfig default or runtime semantics.
        self.assertIsNone(config["INITRAMFS_FORCE"])

    def test_exact_source_gap_keeps_arbitration_unproven(self) -> None:
        review = self.result["source_review"]
        self.assertEqual(review["identity"], "verified-subset")
        self.assertEqual(set(self.result["source_gaps"]), {"init/initramfs.c", "init/main.c"})
        for key in (
            "external_initramfs_overwrite_or_force_arbitration",
            "rdinit_vs_init_cmdline_arbitration",
            "missing_early_init_root_mount_fallback",
            "conventional_init_fallback_after_exec_failure",
        ):
            self.assertIn("unproven", self.result["source_semantics"][key])
        self.assertEqual(self.result["runtime_status"], "blocked_unproven")

    def test_linked_elf_failure_paths_are_reported_without_runtime_claim(self) -> None:
        elf = self.result["startup_elf"]
        rootfs_calls = [
            call for call in elf["do_populate_rootfs"]["direct_branches"]
            if "unpack_to_rootfs" in call["targets"]
        ]
        self.assertEqual(len(rootfs_calls), 2)

        freeable = elf["kernel_init_freeable"]["direct_branches"]
        self.assertTrue(any("prepare_namespace" in call["targets"] for call in freeable))

        init = elf["kernel_init"]
        calls = init["direct_branches"]
        self.assertTrue(any("run_init_process" in call["targets"] for call in calls))
        self.assertTrue(any("try_to_run_init_process" in call["targets"] for call in calls))
        literals = {item.get("string") for item in init["ldr_pc_literals"]}
        self.assertTrue({"/sbin/init", "/etc/init", "/bin/init", "/bin/sh"}.issubset(literals))
        self.assertTrue(any("No working init found." in (value or "") for value in literals))
        # Linkage/linked instruction evidence does not establish a successful boot path.
        self.assertIn("no boot", self.result["runtime_claim"])

    def test_linked_platform_facts_are_not_mistaken_for_runtime_population(self) -> None:
        symbols = self.result["system_map_facts"]
        for name in (
            "zynq_early_efuse_init", "zynq_early_slcr_init", "zynq_pm_late_init",
            "zynq_cpuidle_probe", "zynq_irq_init", "zynq_timer_init",
            "of_platform_default_populate_init", "pl330_driver_init", "cdns_wdt_probe",
        ):
            self.assertTrue(symbols[name]["present"], name)
        self.assertIn("not proof", self.result["initcall_symbols"]["meaning"])

    def test_ddrc_pm_path_and_cpuidle_are_checked_as_linked_code(self) -> None:
        elf = self.result["startup_elf"]
        pm = elf["zynq_pm_late_init"]
        targets = {target for call in pm["direct_branches"] for target in call["targets"]}
        self.assertIn("of_find_compatible_node", targets)
        self.assertIn("of_iomap", targets)
        words = pm["reviewed_a32_words"]
        self.assertEqual(words["0xc0c0a0b4"], "e5944020")
        self.assertEqual(words["0xc0c0a0bc"], "e3844502")
        self.assertEqual(words["0xc0c0a0cc"], "e5834020")
        population = self.result["of_population_fact"]
        self.assertTrue(population["availability_check_token_present"])
        self.assertNotIn("of_device_is_available", targets)

        # zynq_enter_idle calls through cpu_vtable (`blx r3`), not a direct A32 branch.
        idle = elf["zynq_enter_idle"]
        self.assertEqual(idle["direct_branches"], [])
        self.assertIn(
            "cpu_vtable",
            {symbol for item in idle["ldr_pc_literals"] for symbol in item.get("symbols", [])},
        )
        self.assertEqual(idle["reviewed_a32_words"]["0xc06611d0"], "e12fff33")

    def test_same_size_archive_mutation_fails_closed(self) -> None:
        data = bytearray(EVIDENCE.read_bytes())
        data[-1] ^= 1
        self.assertEqual(len(data), audit.EXPECTED_ARCHIVE_SIZE)
        with tempfile.TemporaryDirectory(dir=REPO / "build") as directory:
            mutated = Path(directory) / "same-size-mutated-evidence.tar.gz"
            mutated.write_bytes(data)
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                audit.audit_archive(mutated)

    def test_absent_selectors_are_unknown_not_false(self) -> None:
        parsed = audit.parse_config(
            'CONFIG_INITRAMFS_SOURCE=""\n# CONFIG_BLK_DEV_INITRD is not set\n'
        )
        self.assertEqual(parsed["INITRAMFS_SOURCE"], '""')
        self.assertEqual(parsed["BLK_DEV_INITRD"], "n")
        self.assertIsNone(parsed["INITRAMFS_FORCE"])
        self.assertIsNone(parsed["CMDLINE_FORCE"])


if __name__ == "__main__":
    unittest.main()
