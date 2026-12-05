"""HOST checks of the offline job receipt and independent pinned Golden arithmetic."""

from pathlib import Path
import json
import subprocess
import tempfile
import time
from unittest.mock import patch
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts/verification"))
import check_w0_one_job as checker
import stage_w0_one_job as stage
import review_w0_one_job_owner as owner
import run_w0_one_job_target as target


class OneJobEvidenceTest(unittest.TestCase):
    def setUp(self):
        # Deliberately different fixture CPU and DMA bases, never board evidence.
        self.fdt = "a" * 64
        self.phys, self.dma = 0x0FFC0000, 0x0FBC0000
        self.text = ("Booting Linux on physical CPU 0x0\n"
                     "Linux version 6.12.40-xilinx-g31626ef92ff1 fixture\n"
                     "CPU1: thread -1, cpu 1, socket 0, mpidr 80000001\n"
                     "smp: Brought up 1 node, 2 CPUs\n"
                     "cma: Reserved 16 MiB at 0x0ec00000 on node -1\n"
                     "OF: reserved mem: initialized node ffn3@ffc0000, compatible id shared-dma-pool\n"
                     "OF: reserved mem: 0x0ffc0000..0x0fffffff (256 KiB) nomap non-reusable ffn3@ffc0000\n"
                     f"{checker.CLOCK}\n"
                     f"{checker.READY}fdt={self.fdt} virq=47 hwirq=63 pool_phys=ffc0000 "
                     "alloc=262144 dma_a=fbc0000 dma_b=fbc5000 dma_c=fbe3000\n"
                     "Run /init as init process\nASR_SMP_DIAG_BEGIN v=1\n"
                     "CMDLINE=console=ttyPS0,115200 earlycon rdinit=/init ip=off\nCPU_ONLINE=0-1\n"
                     "CPU_AFFINITY cpu=0 observed=0 iterations=4096\n"
                     "CPU_AFFINITY cpu=1 observed=1 iterations=4096\nASR_SMP_DIAG_DONE online=0-1\n"
                     f"{checker.PROMPT}\n{checker.RETIRED}gen=1 node=2 status=2 error=0 rd=143360 wr=24576 "
                     f"rd_pending=0 wr_pending=0 irq_quiesced=1 cpu_acquired=1\n{checker.GOLDEN}\n{checker.EXIT}\n")

    def test_exact_staged_golden_and_last_word_mismatch(self):
        a, b, golden = (stage.review.verified_bytes(*stage.PAYLOADS[name][:2])
                        for name in ("p2.a.bin", "p2.b.bin", "p2.c.i32le"))
        stage.verify_oracle(a, b, golden)
        with self.assertRaisesRegex(ValueError, "Golden comparison differs"):
            stage.verify_oracle(a, b, golden[:-1] + bytes([golden[-1] ^ 1]))

    def test_receipt_requires_same_generation_addresses_and_retirement(self):
        checker.verify(self.text, self.fdt, self.phys, self.dma)
        for field, altered in (("dma_c=fbe3000", "dma_c=fbe3004"), ("gen=1", "gen=2"),
                               ("irq_quiesced=1", "irq_quiesced=0"), ("cpu_acquired=1", "cpu_acquired=0"),
                               ("rd=143360", "rd=143359"), ("hwirq=63", "hwirq=62"),
                               (checker.EXIT, checker.EXIT + "\n" + checker.EXIT)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                checker.verify(self.text.replace(field, altered), self.fdt, self.phys, self.dma)
        with self.assertRaises(ValueError):
            checker.verify(self.text, "b" * 64, self.phys, self.dma)


    def test_preconfirmation_guards_and_one_atomic_permit(self):
        raw = self.text.split(checker.RETIRED)[0].encode("ascii")
        expected = (self.fdt, self.phys, self.dma)
        self.assertEqual(target.verify_pending(raw, expected), 47)
        for old, new in ((b"f6060002", b"f6060001"), (b"ccf_hz=99999999", b"ccf_hz=50000000"),
                         (b"0x0ec00000", b"0x0ff00000"), (b"nomap", b"reusable"),
                         (b"observed=1", b"observed=0"), (b"hwirq=63", b"hwirq=62")):
            with self.subTest(field=old), self.assertRaises(ValueError):
                target.verify_pending(raw.replace(old, new), expected)
        with tempfile.TemporaryDirectory(dir=ROOT / "build") as directory:
            run = Path(directory)
            (run / "request.json").write_text(json.dumps({"stage": "owner-one-job"}), encoding="ascii")
            lock = run / "active"
            lock.write_text(run.name, encoding="ascii")
            (run / "uart.raw.log").write_bytes(raw)
            snapshot = run / "owner-ready.uart"
            snapshot.write_bytes(raw)
            report = run / "owner-ready.json"
            record = {"run": run.name, "confirm_before_epoch": 0, "snapshot_sha256": target.retry.sha(snapshot),
                      "fdt": self.fdt, "pool_phys": self.phys, "dma_base": self.dma, "virq": 47}
            report.write_text(json.dumps(record), encoding="ascii")
            with patch.object(target.retry, "LOCK", lock):
                with self.assertRaisesRegex(ValueError, "late"):
                    target.confirm(run, target.retry.sha(report))
                record["confirm_before_epoch"] = int(time.time()) + 30
                report.write_text(json.dumps(record), encoding="ascii")
                with self.assertRaisesRegex(ValueError, "unapproved"):
                    target.confirm(run, "0" * 64)
                self.assertFalse((run / "owner-send-once").exists())
                target.confirm(run, target.retry.sha(report))
                self.assertEqual((run / "owner-send-once").read_bytes(), f"{run.name} {record['confirm_before_epoch']}\n".encode())
                with self.assertRaises(FileExistsError):
                    target.confirm(run, target.retry.sha(report))

    def test_real_reference_layout_and_mismatched_images(self):
        files = owner.userspace("tar.exe")
        original = {name: (owner.REFERENCE / name).read_bytes() for name in
                    ("vmlinux", "System.map", "zImage-wrapper.elf", "zImage-wrapper.symbols", "zImage", "Image")}
        owner.elf_pair(original)
        arguments = [original[name] for name in ("zImage", "Image", "zImage-wrapper.symbols", "System.map")]
        suffix = [len(files[target.FDT]), len(files["initrd.cpio.gz"]), original["zImage"]]
        self.assertEqual(owner.geometry(*arguments, *suffix)["occupied_3"], owner.REGION)
        with self.assertRaisesRegex(ValueError, "PT_LOAD|load bytes"):
            owner.elf_pair({**original, "zImage": original["zImage"] + b"\0"})
        with self.assertRaisesRegex(ValueError, "does not reproduce"):
            owner.geometry(arguments[0], b"\x00" + arguments[1][1:], *arguments[2:], *suffix)
        with self.assertRaisesRegex(ValueError, "linked Image length"):
            owner.geometry(arguments[0], arguments[1][4:], *arguments[2:], *suffix)

    def test_owner_tcl_accepts_only_fixed_exact_transfer_rows(self):
        sha = "a" * 64
        rows = f"zImage 0a100000 5070032 {sha}\nreference-one-job.dtb 0b000000 14826 {sha}\ninitrd.cpio.gz 0b010000 767632 {sha}"
        script = f"""
            set w0_owner_launch_fixture 1
            source {{{target.TCL.as_posix()}}}
            set good {{{rows}}}
            if {{[llength [owner_payloads $good]] != 12}} {{exit 1}}
            foreach bad [list "$good\n$good" [string map {{0b010000 08000000}} $good] {{[exec forbidden]}}] {{
                if {{![catch {{owner_payloads $bad}}]}} {{exit 2}}
            }}
            exit 0
        """
        subprocess.run(["tclsh"], input=script, text=True, check=True)


if __name__ == "__main__":
    unittest.main()
