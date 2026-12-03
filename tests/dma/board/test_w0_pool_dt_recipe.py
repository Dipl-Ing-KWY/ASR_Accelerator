#!/usr/bin/env python3
"""Independent host fixtures for the inert W0 pool DT review recipe."""

import hashlib
import importlib.util
import io
import json
import struct
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
VALIDATOR = ROOT / "scripts/verification/validate_w0_pool_dt.py"
CONFIG_HELPER = ROOT / "scripts/build/prepare_w0_pool_config.py"
DTB = ROOT / "build/host/w0-target-arm-of-review/effective-maintenance.dtb"
ARCHIVE = ROOT / "reports/P7-001/20261202-v05-03-kbuild/raw/navigator-kernel.config.gz"


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


validator = load_module("validate_w0_pool_dt", VALIDATOR)
config_recipe = load_module("prepare_w0_pool_config_for_dt_test", CONFIG_HELPER)


def prop(name, value):
    return (3, name, value)


def node(name, *items):
    return (1, name, items)


def fdt_fixture(*, memreserve=(), chosen=(), reserved_children=()):
    """Build a small v17 FDT with the properties needed by inspect_dt()."""
    root = node("", prop("#address-cells", struct.pack(">I", 1)),
                prop("#size-cells", struct.pack(">I", 1)),
                node("memory@0", prop("device_type", b"memory\0"),
                     prop("reg", struct.pack(">II", 0, 0x40000000))),
                node("chosen", *chosen),
                node("options", node("u-boot", prop("bootscr-address", struct.pack(">I", 0x03000000)))),
                node("matrix@43c40000", prop("status", b"disabled\0"),
                     prop("reg", struct.pack(">II", 0x43C40000, 0x10000))))
    children = list(root[2])
    if reserved_children:
        children += [node("reserved-memory",
                          prop("#address-cells", struct.pack(">I", 1)),
                          prop("#size-cells", struct.pack(">I", 1)),
                          prop("ranges", b""), *reserved_children)]
    root = node("", *children)

    strings = bytearray()
    offsets = {}
    structure = bytearray()

    def string_offset(value):
        if value not in offsets:
            offsets[value] = len(strings)
            strings.extend(value.encode("ascii") + b"\0")
        return offsets[value]

    def emit(items):
        for item in items:
            if item[0] == 1:
                _, name, contents = item
                encoded = name.encode("ascii") + b"\0"
                structure.extend(struct.pack(">I", 1))
                structure.extend(encoded)
                structure.extend(b"\0" * ((-len(encoded)) & 3))
                emit(contents)
                structure.extend(struct.pack(">I", 2))
            else:
                _, name, value = item
                structure.extend(struct.pack(">III", 3, len(value), string_offset(name)))
                structure.extend(value)
                structure.extend(b"\0" * ((-len(value)) & 3))

    emit((root,))
    structure.extend(struct.pack(">I", 9))
    reserve = bytearray()
    for start, end in memreserve:
        reserve.extend(struct.pack(">QQ", start, end - start))
    reserve.extend(b"\0" * 16)
    off_reserve = 40
    off_struct = off_reserve + len(reserve)
    off_strings = off_struct + len(structure)
    total = off_strings + len(strings)
    header = struct.pack(">10I", 0xD00DFEED, total, off_struct, off_strings,
                         off_reserve, 17, 16, 0, len(strings), len(structure))
    return header + reserve + structure + strings


class W0PoolDtRecipeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=ROOT / "build/host")
        self.work = Path(self.temp.name)
        self.dtb = self.work / "maintenance.dtb"
        self.dtb.write_bytes(fdt_fixture(
            memreserve=((0x2F12C000, 0x30000000),),
            chosen=(prop("linux,initrd-start", struct.pack(">I", 0x2F12C000)),
                    prop("linux,initrd-end", struct.pack(">I", 0x30000000))),
            reserved_children=(node("reserved@32000000",
                                    prop("reg", struct.pack(">II", 0x32000000, 0x100000))),)))
        self.old_expected_dtb_sha256 = validator.EXPECTED_DTB_SHA256
        validator.EXPECTED_DTB_SHA256 = hashlib.sha256(self.dtb.read_bytes()).hexdigest()
        self.seed = self.work / "maintenance.config.seed"
        self.seed.write_bytes(config_recipe.seed_config(ARCHIVE))
        self.evidence = self.work / "synthetic-map-assertion.txt"
        self.evidence.write_text("Synthetic test fixture only; not a physical map witness.\n", encoding="utf-8")
        self.plan_path = self.work / "plan.json"
        self.out = self.work / "output"

    def tearDown(self):
        validator.EXPECTED_DTB_SHA256 = self.old_expected_dtb_sha256
        self.temp.cleanup()

    def evidence_ref(self):
        return {"path": self.evidence.relative_to(ROOT).as_posix(),
                "sha256": hashlib.sha256(self.evidence.read_bytes()).hexdigest(),
                "statement": "synthetic fixture assertion; physical placement unverified"}

    def plan(self, *, pool=(0x31000000, 0x31029000), allow=(0x2F000000, 0x40000000),
             boots=(("bootloader-image", 0x03000000, 0x04000000),
                    ("kernel-image", 0x08000000, 0x09000000))):
        ref = self.evidence_ref()
        data = {
            "schema_version": 1,
            "config_seed_sha256": hashlib.sha256(self.seed.read_bytes()).hexdigest(),
            "hp0_ddr_allowlist": [{"start": allow[0], "end": allow[1], "evidence": ref}],
            "pool": {"start": pool[0], "end": pool[1]},
            "pool_placement_evidence": ref,
            "bootloader_exclusions": [
                {"role": role, "start": start, "end": end, "evidence": ref}
                for role, start, end in boots
            ],
        }
        self.plan_path.write_text(json.dumps(data), encoding="utf-8")
        return data

    def run_cli(self):
        captured = io.StringIO()
        with redirect_stderr(captured):
            code = validator.main(["--dtb", str(self.dtb), "--config-seed", str(self.seed),
                                   "--plan", str(self.plan_path), "--out", str(self.out)])
        self.last_error = captured.getvalue()
        return code

    def assert_blocked(self, expected_error):
        self.assertEqual(self.run_cli(), 2)
        self.assertIn(expected_error, self.last_error)
        self.assertFalse(self.out.exists())

    def test_synthetic_positive_is_only_diagnostic_and_non_deployable(self):
        self.plan()
        self.assertEqual(self.run_cli(), 0)
        report = json.loads((self.out / "pool-review.json").read_text(encoding="utf-8"))
        snippet = (self.out / "candidate.dtsi").read_text(encoding="utf-8")
        self.assertFalse(report["deployable"])
        self.assertFalse(report["activation_allowed"])
        self.assertEqual(report["physical_placement_status"], "UNVERIFIED_ASSERTION_ONLY")
        self.assertEqual(report["candidate_status"], "INERT_DIAGNOSTIC_ONLY")
        self.assertEqual(report["asserted_pool"]["bytes"], 41 * 4096)
        self.assertIn("chosen {", snippet)
        self.assertIn("asr,ffn3-pool-review-deployable = <0>", snippet)
        for active_binding in ("reserved-memory", "shared-dma-pool", "memory-region", "no-map", "reusable"):
            self.assertNotIn(active_binding, snippet)

    def test_missing_mapping_and_pool_placement_witness_fails_without_outputs(self):
        plan = self.plan()
        plan.pop("pool_placement_evidence")
        self.plan_path.write_text(json.dumps(plan), encoding="utf-8")
        self.assert_blocked("pool placement evidence record")

    def test_memreserve_initrd_and_bootloader_overlap_are_rejected(self):
        cases = (
            ((0x2F130000, 0x2F159000), (("bootloader-image", 0x03000000, 0x04000000),
                                         ("kernel-image", 0x08000000, 0x09000000)), "overlaps fdt-memreserve"),
            ((0x3F000000, 0x3F029000), (("bootloader-image", 0x03000000, 0x04000000),
                                         ("bootloader-image", 0x3F000000, 0x3F010000),
                                         ("kernel-image", 0x08000000, 0x09000000)), "overlaps bootloader-exclusion"),
            ((0x32000000, 0x32029000), (("bootloader-image", 0x03000000, 0x04000000),
                                         ("kernel-image", 0x08000000, 0x09000000)), "overlaps reserved-memory"),
        )
        for pool, boots, error in cases:
            with self.subTest(pool=pool):
                self.plan(pool=pool, boots=boots)
                self.assert_blocked(error)

    def test_allowlist_and_page_geometry_are_checked(self):
        self.plan(allow=(0x32000000, 0x40000000))
        self.assert_blocked("not fully contained")
        self.plan(pool=(0x31000001, 0x31029001))
        self.assert_blocked("aligned to the 4 KiB")

    def test_wrong_seed_hash_and_out_of_checkout_evidence_fail_closed(self):
        plan = self.plan()
        plan["config_seed_sha256"] = "0" * 64
        self.plan_path.write_text(json.dumps(plan), encoding="utf-8")
        self.assert_blocked("config seed hash does not match the plan")
        plan = self.plan()
        plan["hp0_ddr_allowlist"][0]["evidence"]["path"] = sys.executable
        self.plan_path.write_text(json.dumps(plan), encoding="utf-8")
        self.assert_blocked("must be inside this checkout")

    def test_parser_records_initrd_and_rejects_dynamic_reserved_pool_and_cma(self):
        initrd_blob = fdt_fixture(chosen=(
            prop("linux,initrd-start", struct.pack(">I", 0x10000000)),
            prop("linux,initrd-end", struct.pack(">I", 0x10020000)),
        ))
        facts = validator.inspect_dt(initrd_blob)
        self.assertIn({"kind": "initrd", "start": 0x10000000, "end": 0x10020000}, facts["exclusions"])

        dynamic = fdt_fixture(reserved_children=(node("pool", prop("size", struct.pack(">I", 0x10000))),))
        with self.assertRaisesRegex(validator.ReviewError, "dynamic reserved-memory"):
            validator.inspect_dt(dynamic)

        cma = fdt_fixture(chosen=(prop("bootargs", b"console=ttyPS0 cma=32M\0"),))
        with self.assertRaisesRegex(validator.ReviewError, "cma="):
            validator.inspect_dt(cma)

    def test_strict_input_hash_and_bootloader_witness_coverage_fail_closed(self):
        self.plan()
        validator.EXPECTED_DTB_SHA256 = self.old_expected_dtb_sha256
        self.assert_blocked("effective maintenance DTB hash mismatch")
        validator.EXPECTED_DTB_SHA256 = hashlib.sha256(self.dtb.read_bytes()).hexdigest()
        self.plan(boots=(("bootloader-image", 0x04000000, 0x05000000),
                         ("kernel-image", 0x08000000, 0x09000000)))
        self.assert_blocked("bootscr-address")


if __name__ == "__main__":
    unittest.main(verbosity=2)
