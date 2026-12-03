#!/usr/bin/env python3
"""Independent host fixtures for the maintenance-only W0 config recipe."""

import gzip
import hashlib
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
HELPER = ROOT / "scripts/build/prepare_w0_pool_config.py"
ARCHIVE = ROOT / "reports/P7-001/20261202-v05-03-kbuild/raw/navigator-kernel.config.gz"

spec = importlib.util.spec_from_file_location("prepare_w0_pool_config", HELPER)
config_recipe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(config_recipe)


def resolved_shape(seed: bytes) -> str:
    text = seed.decode("utf-8")
    return "\n".join(line for line in text.splitlines() if line != config_recipe.SEED_MARKER) + "\n"


def config_with(text: str, name: str, value: str) -> str:
    lines = [line for line in text.splitlines()
             if not line.startswith(f"CONFIG_{name}=")
             and line != f"# CONFIG_{name} is not set"]
    lines.append(f"CONFIG_{name}={value}" if value != "n" else f"# CONFIG_{name} is not set")
    return "\n".join(lines) + "\n"


class W0PoolConfigRecipeTests(unittest.TestCase):
    def setUp(self):
        self.seed = config_recipe.seed_config(ARCHIVE)
        self.resolved = resolved_shape(self.seed)

    def test_seed_matches_pinned_archive_and_is_explicitly_unresolved(self):
        self.assertEqual(hashlib.sha256(gzip.decompress(ARCHIVE.read_bytes())).hexdigest(),
                         config_recipe.PRODUCTION_CONFIG_SHA256)
        self.assertTrue(self.seed.startswith((config_recipe.SEED_MARKER + "\n").encode()))
        self.assertIn("CONFIG_CMA_SIZE_MBYTES=0", self.seed.decode())
        self.assertIn("# CONFIG_MODULES is not set", self.seed.decode())
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "seed.config"
            path.write_bytes(self.seed)
            result = subprocess.run([sys.executable, str(HELPER), "check", str(path)],
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("not a resolved config", result.stderr)

    def test_valid_resolved_shape_is_accepted_by_independent_policy(self):
        config_recipe.check_policy(config_recipe.parse_config(self.resolved))

    def test_required_4k_and_noncoherent_direct_path_are_locked(self):
        for key, value in (("PAGE_SHIFT", "13"), ("ARM_DMA_USE_IOMMU", "y"),
                           ("IOMMU_SUPPORT", "y"), ("SWIOTLB", "y"),
                           ("DMA_GLOBAL_POOL", "y"), ("DMA_RESTRICTED_POOL", "y")):
            with self.subTest(key=key):
                candidate = config_with(self.resolved, key, value)
                with self.assertRaises(ValueError):
                    config_recipe.check_policy(config_recipe.parse_config(candidate))

    def test_cma_and_debug_mutations_fail_closed(self):
        for mutation in (
            'CONFIG_CMA_SIZE_MBYTES=1',
            'CONFIG_CMA_SIZE_SEL_PERCENTAGE=y',
            'CONFIG_DEBUG_TEST_DRIVER_REMOVE=y',
            'CONFIG_DEBUG_SHIRQ=y',
            'CONFIG_FPGA_MGR_ZYNQ_AFI_FPGA=y',
            'CONFIG_OF_OVERLAY=y',
        ):
            with self.subTest(mutation=mutation):
                lhs, value = mutation.split("=", 1)
                candidate = config_with(self.resolved, lhs.removeprefix("CONFIG_"), value)
                with self.assertRaises(ValueError):
                    config_recipe.check_policy(config_recipe.parse_config(candidate))

    def test_kernel_command_line_cannot_override_cma(self):
        for value in ('"console=ttyPS0,115200 cma=16M"', '"cma=16M"', '"console=ttyPS0 cma=16M quiet"'):
            with self.subTest(value=value):
                candidate = config_with(self.resolved, "CMDLINE", value)
                with self.assertRaisesRegex(ValueError, "CMDLINE"):
                    config_recipe.check_policy(config_recipe.parse_config(candidate))

    def test_duplicate_or_malformed_assignments_are_rejected(self):
        for extra in ("CONFIG_PAGE_SHIFT=12", "CONFIG_ARM=y", "CONFIG_CMA_SIZE_MBYTES=0"):
            with self.subTest(extra=extra):
                with self.assertRaisesRegex(ValueError, "duplicate"):
                    config_recipe.parse_config(self.resolved + "\n" + extra + "\n")
        with self.assertRaisesRegex(ValueError, "invalid Kconfig line"):
            config_recipe.parse_config(self.resolved + "\nCONFIG_PAGE_SHIFT\n")

    def test_seed_output_is_create_only_and_archive_hash_is_checked(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "seed.config"
            output.write_bytes(b"sentinel")
            result = subprocess.run([sys.executable, str(HELPER), "seed", str(ARCHIVE), str(output)],
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(output.read_bytes(), b"sentinel")
            first = Path(temporary) / "first.config"
            second = Path(temporary) / "second.config"
            for destination in (first, second):
                result = subprocess.run([sys.executable, str(HELPER), "seed", str(ARCHIVE), str(destination)],
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.strip(), hashlib.sha256(destination.read_bytes()).hexdigest())
            self.assertEqual(first.read_bytes(), second.read_bytes())
            corrupt = Path(temporary) / "wrong.config.gz"
            corrupt.write_bytes(gzip.compress(b"CONFIG_ARM=y\n"))
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                config_recipe.seed_config(corrupt)


if __name__ == "__main__":
    unittest.main(verbosity=2)
