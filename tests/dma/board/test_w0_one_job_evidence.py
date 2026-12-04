"""HOST checks of the offline job receipt and independent pinned Golden arithmetic."""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts/verification"))
import check_w0_one_job as checker
import stage_w0_one_job as stage


class OneJobEvidenceTest(unittest.TestCase):
    def setUp(self):
        # Deliberately different fixture CPU and DMA bases, never board evidence.
        self.fdt = "a" * 64
        self.phys, self.dma = 0xA00000, 0xB00000
        self.text = ("Booting Linux on physical CPU 0x0\n"
                     "Linux version 6.12.40-xilinx-g31626ef92ff1 fixture\n"
                     "CPU1: thread -1, cpu 1, socket 0, mpidr 80000001\n"
                     "smp: Brought up 1 node, 2 CPUs\n"
                     f"{checker.READY}fdt={self.fdt} virq=47 hwirq=63 pool_phys=a00000 "
                     "alloc=262144 dma_a=b00000 dma_b=b05000 dma_c=b23000\n"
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
        for field, altered in (("dma_c=b23000", "dma_c=b23004"), ("gen=1", "gen=2"),
                               ("irq_quiesced=1", "irq_quiesced=0"), ("cpu_acquired=1", "cpu_acquired=0"),
                               ("rd=143360", "rd=143359"), ("hwirq=63", "hwirq=62"),
                               (checker.EXIT, checker.EXIT + "\n" + checker.EXIT)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                checker.verify(self.text.replace(field, altered), self.fdt, self.phys, self.dma)
        with self.assertRaises(ValueError):
            checker.verify(self.text, "b" * 64, self.phys, self.dma)


if __name__ == "__main__":
    unittest.main()
