"""Independent host fixtures for the W0 ARM ELF evidence extractor."""
from __future__ import annotations

import hashlib
import importlib.util
import io
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import tarfile
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[3]
TOOL = ROOT / "scripts" / "verification" / "elf_load_evidence.py"
SPEC = importlib.util.spec_from_file_location("elf_load_evidence", TOOL)
ELF = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(ELF)


def make_arm_elf(*, machine: int = 40, truncate_load: bool = False) -> bytes:
    """Build a minimal ELF32/LE image with one PT_LOAD and two named symbols."""
    blob = bytearray(384)
    ident = b"\x7fELF" + bytes((1, 1, 1, 0, 0)) + bytes(7)
    ehdr = struct.pack("<HHIIIIIHHHHHH", 2, machine, 1, 0xC0008000,
                       52, 224, 0, 52, 32, 1, 40, 4, 0)
    blob[:16] = ident
    blob[16:52] = ehdr
    payload = b"KERN"
    blob[128:132] = payload
    blob[52:84] = struct.pack("<IIIIIIII", 1, 128, 0xC0008000,
                              0x00008000, 4 if not truncate_load else 999,
                              12, 5, 4096)
    # Section 1: symtab; section 2: linked string table; sections 0 and 3
    # are null. The parser needs no section-name string table.
    strings = b"\0_text\0__bss_start\0"
    symtab = bytes(16) + struct.pack("<IIIBBH", 1, 0xC0008000, 4, 0x12, 0, 1)
    symtab += struct.pack("<IIIBBH", 7, 0xC0008004, 8, 0x11, 0, 2)
    blob[136:136 + len(symtab)] = symtab
    str_off = 136 + len(symtab)
    blob[str_off:str_off + len(strings)] = strings
    shoff = 224
    sections = [bytes(40)]
    sections.append(struct.pack("<IIIIIIIIII", 0, 2, 0, 0, 136, len(symtab),
                                2, 0, 4, 16))
    sections.append(struct.pack("<IIIIIIIIII", 0, 3, 0, 0, str_off, len(strings),
                                0, 0, 1, 0))
    sections.append(bytes(40))
    for i, sec in enumerate(sections):
        blob[shoff + i * 40:shoff + (i + 1) * 40] = sec
    return bytes(blob[:shoff + 4 * 40])


def make_archive(path: Path, elf_data: bytes, config: bytes) -> tuple[str, int, str]:
    with tarfile.open(path, "w:gz") as tf:
        for name, data in (("build/vmlinux", elf_data), ("build/.config", config)):
            ti = tarfile.TarInfo(name)
            ti.size = len(data)
            tf.addfile(ti, io.BytesIO(data))
    raw = path.read_bytes()
    return hashlib.sha256(raw).hexdigest(), len(raw), hashlib.sha256(config).hexdigest()


class W0ElfEvidenceTests(unittest.TestCase):
    def test_synthetic_arm_load_and_symbols_are_linked_ranges(self):
        actual = ELF.parse_elf(make_arm_elf(), "fixture/vmlinux")
        self.assertEqual(actual["machine"], 40)
        self.assertEqual(actual["entry_linked"], 0xC0008000)
        seg, = actual["load_segments"]
        self.assertEqual(seg["file_offset"], 128)
        self.assertEqual(seg["file_size"], 4)
        self.assertEqual(seg["memory_size"], 12)
        self.assertEqual(seg["linked_virtual_half_open"], [0xC0008000, 0xC000800C])
        self.assertEqual(seg["elf_physical_field_half_open_linked_only"], [0x8000, 0x800C])
        self.assertEqual(seg["bss_or_zero_fill_bytes"], 8)
        symbols = {s["name"]: s["linked_value"] for s in actual["selected_symbols"]}
        self.assertEqual(symbols, {"_text": 0xC0008000, "__bss_start": 0xC0008004})
        self.assertIn("no runtime physical placement", actual["address_semantics"])

    def test_rejects_non_arm_and_truncated_load_bytes(self):
        with self.assertRaisesRegex(ValueError, "unexpected ELF machine"):
            ELF.parse_elf(make_arm_elf(machine=3), "fixture/not-arm")
        with self.assertRaisesRegex(ValueError, "truncated or invalid PT_LOAD bytes"):
            ELF.parse_elf(make_arm_elf(truncate_load=True), "fixture/truncated")

    def test_cli_verifies_exact_archive_and_config_and_emits_report(self):
        with tempfile.TemporaryDirectory() as td:
            archive = Path(td) / "evidence.tar.gz"
            output = Path(td) / "evidence.json"
            archive_hash, archive_size, config_hash = make_archive(
                archive, make_arm_elf(), b"CONFIG_ARM=y\n")
            cmd = [sys.executable, str(TOOL), str(archive),
                   "--archive-sha256", archive_hash,
                   "--archive-size", str(archive_size),
                   "--config-sha256", config_hash,
                   "--config-member", "build/.config", "--output", str(output)]
            result = subprocess.run(cmd, cwd=ROOT, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(output.read_text(encoding="utf-8"))
            self.assertTrue(report["resolved_config"]["verified"])
            self.assertEqual(report["elf_artifacts"][0]["member"], "build/vmlinux")
            self.assertTrue(report["limitations"])

    def test_cli_fails_closed_on_archive_or_config_identity_mismatch(self):
        with tempfile.TemporaryDirectory() as td:
            archive = Path(td) / "evidence.tar.gz"
            archive_hash, archive_size, config_hash = make_archive(
                archive, make_arm_elf(), b"CONFIG_ARM=y\n")
            common = [sys.executable, str(TOOL), str(archive),
                      "--archive-sha256", archive_hash,
                      "--archive-size", str(archive_size),
                      "--config-sha256", config_hash,
                      "--config-member", "build/.config"]
            bad_archive_cmd = common.copy()
            bad_archive_cmd[bad_archive_cmd.index("--archive-sha256") + 1] = "0" * 64
            bad_archive = subprocess.run(bad_archive_cmd, cwd=ROOT, text=True, capture_output=True)
            self.assertEqual(bad_archive.returncode, 2)
            self.assertIn("archive identity mismatch", bad_archive.stderr)
            bad_config_cmd = common.copy()
            bad_config_cmd[bad_config_cmd.index("--config-sha256") + 1] = "0" * 64
            bad_config = subprocess.run(bad_config_cmd, cwd=ROOT, text=True, capture_output=True)
            self.assertEqual(bad_config.returncode, 2)
            self.assertIn("resolved config SHA256 mismatch", bad_config.stderr)

    def test_available_target_vmlinux_matches_hashed_readelf_capture(self):
        evidence = ROOT / "build" / "host" / "w0-kernel-080da30" / "evidence"
        binary = evidence / "vmlinux"
        capture = evidence / "vmlinux.readelf.txt"
        manifest = evidence / "SHA256SUMS"
        if not (binary.is_file() and capture.is_file() and manifest.is_file()):
            self.skipTest("the supplied local target evidence is not present")
        expected = {}
        for line in manifest.read_text(encoding="utf-8").splitlines():
            digest, name = line.split(maxsplit=1)
            expected[Path(name.strip().lstrip("*./")).name] = digest
        for artifact in (binary, capture):
            self.assertEqual(hashlib.sha256(artifact.read_bytes()).hexdigest(),
                             expected[artifact.name], artifact.name)

        parsed = ELF.parse_elf(binary.read_bytes(), "vmlinux")
        text = capture.read_text(encoding="utf-8")
        self.assertRegex(text, r"Machine:\s+ARM\b")
        entry = re.search(r"Entry point address:\s+(0x[0-9a-fA-F]+)", text)
        self.assertIsNotNone(entry)
        self.assertEqual(parsed["entry_linked"], int(entry.group(1), 16))
        readelf_loads = []
        for line in text.splitlines():
            match = re.match(
                r"\s*LOAD\s+(0x[0-9a-fA-F]+)\s+(0x[0-9a-fA-F]+)\s+"
                r"(0x[0-9a-fA-F]+)\s+(0x[0-9a-fA-F]+)\s+(0x[0-9a-fA-F]+)\s+[RWE ]+\s+0x[0-9a-fA-F]+\s*$",
                line)
            if match:
                off, vaddr, paddr, filesz, memsz = (int(x, 16) for x in match.groups())
                readelf_loads.append((off, vaddr, paddr, filesz, memsz))
        observed = [(seg["file_offset"], seg["linked_virtual_half_open"][0],
                     seg["elf_physical_field_half_open_linked_only"][0],
                     seg["file_size"], seg["memory_size"])
                    for seg in parsed["load_segments"]]
        self.assertEqual(observed, readelf_loads)
        self.assertEqual(len(observed), 10)

    def test_available_wrapper_footprint_and_scratch_symbols_match_capture(self):
        evidence = ROOT / "build" / "host" / "w0-kernel-080da30" / "evidence"
        binary = evidence / "zImage-wrapper.elf"
        capture = evidence / "zImage-wrapper.elf.readelf.txt"
        manifest = evidence / "SHA256SUMS"
        if not (binary.is_file() and capture.is_file() and manifest.is_file()):
            self.skipTest("the supplied local target evidence is not present")
        expected = {}
        for line in manifest.read_text(encoding="utf-8").splitlines():
            digest, name = line.split(maxsplit=1)
            expected[Path(name.strip().lstrip("*./")).name] = digest
        for artifact in (binary, capture):
            self.assertEqual(hashlib.sha256(artifact.read_bytes()).hexdigest(),
                             expected[artifact.name], artifact.name)
        parsed = ELF.parse_elf(binary.read_bytes(), "zImage-wrapper.elf")
        text = capture.read_text(encoding="utf-8")
        load_lines = [line for line in text.splitlines() if re.match(r"\s*LOAD\s", line)]
        self.assertEqual(len(load_lines), 1)
        match = re.match(
            r"\s*LOAD\s+(0x[0-9a-fA-F]+)\s+(0x[0-9a-fA-F]+)\s+"
            r"(0x[0-9a-fA-F]+)\s+(0x[0-9a-fA-F]+)\s+(0x[0-9a-fA-F]+)",
            load_lines[0])
        self.assertIsNotNone(match)
        off, vaddr, paddr, filesz, memsz = (int(x, 16) for x in match.groups())
        seg, = parsed["load_segments"]
        self.assertEqual((seg["file_offset"], seg["linked_virtual_half_open"][0],
                          seg["elf_physical_field_half_open_linked_only"][0],
                          seg["file_size"], seg["memory_size"]),
                         (off, vaddr, paddr, filesz, memsz))
        self.assertEqual((filesz, memsz), (0x517CD0, 0x518CE8))
        symbols = {item["name"]: item["linked_value"] for item in parsed["selected_symbols"]}
        self.assertEqual(symbols["input_data"], 0x66D6)
        self.assertEqual(symbols["input_data_end"], 0x517C97)
        self.assertEqual(symbols["free_mem_end_ptr"], 0x517CD0)
        self.assertEqual(symbols["free_mem_ptr"], 0x517CD4)
        self.assertEqual(symbols["output_data"], 0x517CD8)
        self.assertEqual(symbols["__bss_start"], 0x517CD0)


if __name__ == "__main__":
    unittest.main()
