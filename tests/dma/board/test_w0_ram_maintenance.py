"""Static and synthetic review tests for the inert maintenance proposal."""

import copy
import hashlib
import importlib.util
from pathlib import Path
import re
import struct
import tarfile
import unittest
import sys


ROOT = Path(__file__).resolve().parents[3]
POLICY_PATH = ROOT / "scripts" / "verification" / "w0_ram_maintenance_policy.py"
sys.path.insert(0, str(POLICY_PATH.parent))
INIT_SOURCE = ROOT / "tests" / "dma" / "board" / "w0_ram_maintenance" / "init.S"
DTB = ROOT.parent / "target-linux-evidence" / "effective-maintenance.dtb"
KERNEL_ARCHIVE = (
    ROOT.parent / "target-linux-evidence" / "kernel-080da30-attempt1" / "evidence.tar.gz"
)
KERNEL_ARCHIVE_SHA256 = "26aaf2a8f37ff27d57b6f60dddf9368b21cf7778236777239cd3e415e74df8b0"
DTB_SHA256 = "95509c013d5af06c7eb60ebec5a783a7eb55aea05c08127da1ac4acf3139dbf1"
KERNEL_CONFIG_SHA256 = "6fe50c79f6ec5d64d30f89e0c7990d3e176bfdf62f9d9ba2bb3dac0053ff7fcb"

ESSENTIAL_PATHS = {
    "/",
    "/axi",
    "/cpus/cpu@0",
    "/cpus/cpu@1",
    "/fixedregulator",
    "/axi/interrupt-controller@f8f01000",
    "/axi/cache-controller@f8f02000",
    "/axi/serial@e0000000",
    "/axi/slcr@f8000000",
    "/axi/slcr@f8000000/clkc@100",
    "/axi/slcr@f8000000/rstc@200",
    "/axi/slcr@f8000000/pinctrl@700",
    "/axi/timer@f8f00200",
    "/axi/timer@f8001000",
    "/axi/timer@f8002000",
    "/axi/timer@f8f00600",
}
DISABLED_PATHS = {
    "/matrix@43c40000",
    "/axi/mmc@e0100000",
    "/axi/mmc@e0101000",
    "/axi/dma-controller@f8003000",
    "/axi/ethernet@e000b000",
    "/axi/ethernet@e000c000",
}
REQUIRED_BOOTARGS = b"console=ttyPS0,115200 earlycon rdinit=/init ip=off\0"
REQUIRED_STDOUT = b"serial0:115200n8\0"


def load_policy():
    if not POLICY_PATH.is_file():
        raise unittest.SkipTest("maintenance DT policy checker is not staged")
    spec = importlib.util.spec_from_file_location("w0_ram_maintenance_policy", POLICY_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def walk(node):
    yield node
    for child in node.children:
        yield from walk(child)


def node_map(root):
    return {node.path: node for node in walk(root)}


def synthetic_candidate(reference, policy):
    candidate = copy.deepcopy(reference)
    nodes = node_map(candidate)
    for node in nodes.values():
        if node.path not in ESSENTIAL_PATHS and node.props.get("compatible"):
            node.props["status"] = b"disabled\0"
    chosen = nodes["/chosen"]
    chosen.props = {
        "bootargs": REQUIRED_BOOTARGS,
        "stdout-path": REQUIRED_STDOUT,
    }
    return candidate


def make_tree(policy, candidate):
    reference_blob = DTB.read_bytes()
    if hashlib.sha256(reference_blob).hexdigest() != DTB_SHA256:
        raise AssertionError("historical DT input digest changed")
    reference, reference_reservations = policy.parse_fdt(reference_blob)
    candidate_tree = synthetic_candidate(reference, policy) if candidate else copy.deepcopy(reference)
    return reference, candidate_tree, reference_reservations


class W0RamMaintenancePolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.policy = load_policy()
        if not DTB.is_file() or not KERNEL_ARCHIVE.is_file():
            raise unittest.SkipTest("pinned local inputs unavailable")

    def _review(self, candidate, memreserve=None):
        return self.policy.review_policy(
            self.reference,
            candidate,
            [] if memreserve is None else memreserve,
        )

    def setUp(self):
        self.reference, self.candidate, self.reference_reserves = make_tree(
            self.policy, candidate=True
        )

    def test_synthetic_minimal_policy_candidate_passes(self):
        result = self._review(self.candidate, [])
        self.assertIn(result, (None, True))
        nodes = node_map(self.candidate)
        self.assertTrue(ESSENTIAL_PATHS <= nodes.keys())
        self.assertEqual(nodes["/chosen"].props["bootargs"], REQUIRED_BOOTARGS)
        self.assertEqual(nodes["/chosen"].props["stdout-path"], REQUIRED_STDOUT)
        for path in DISABLED_PATHS:
            self.assertEqual(nodes[path].props.get("status"), b"disabled\0")

    def test_reference_dt_is_rejected_as_it_keeps_boot_devices_active(self):
        with self.assertRaises((ValueError, AssertionError)):
            self.policy.review_policy(self.reference, self.reference, self.reference_reserves)

    def test_unknown_compatible_device_fails_closed(self):
        candidate = copy.deepcopy(self.candidate)
        from validate_w0_pool_dt import Node

        node = Node("mystery@12340000", node_map(candidate)["/axi"])
        node.props["compatible"] = b"vendor,unknown-device\0"
        node.props["status"] = b"okay\0"
        node.parent.children.append(node)
        with self.assertRaises(ValueError):
            self._review(candidate)

    def test_missing_essential_uart_or_clock_fails_closed(self):
        for path in ("/axi/serial@e0000000", "/axi/slcr@f8000000/clkc@100"):
            with self.subTest(path=path):
                candidate = copy.deepcopy(self.candidate)
                nodes = node_map(candidate)
                node = nodes[path]
                node.parent.children.remove(node)
                with self.assertRaises(ValueError):
                    self._review(candidate)

    def test_essential_interrupt_and_clock_masks_must_match(self):
        for path, prop in (
            ("/axi/serial@e0000000", "interrupts"),
            ("/axi/slcr@f8000000/clkc@100", "fclk-enable"),
        ):
            with self.subTest(path=path, prop=prop):
                candidate = copy.deepcopy(self.candidate)
                node = node_map(candidate)[path]
                original = node.props[prop]
                node.props[prop] = bytes([original[0] ^ 1]) + original[1:]
                with self.assertRaises(ValueError):
                    self._review(candidate)

    def test_enabling_mmc_or_dma_fails_closed(self):
        for path in sorted(DISABLED_PATHS):
            with self.subTest(path=path):
                candidate = copy.deepcopy(self.candidate)
                node_map(candidate)[path].props["status"] = b"okay\0"
                with self.assertRaises(ValueError):
                    self._review(candidate)

    def test_stale_initrd_bootargs_and_reservation_fail_closed(self):
        candidate = copy.deepcopy(self.candidate)
        node_map(candidate)["/chosen"].props["bootargs"] = (
            b"console=ttyPS0,115200 earlycon root=/dev/ram0 rw\0"
        )
        with self.assertRaises(ValueError):
            self._review(candidate)
        candidate = copy.deepcopy(self.candidate)
        node_map(candidate)["/chosen"].props["linux,initrd-start"] = struct.pack(">I", 0x1F12C000)
        node_map(candidate)["/chosen"].props["linux,initrd-end"] = struct.pack(">I", 0x1FFFF514)
        with self.assertRaises(ValueError):
            self._review(candidate)
        with self.assertRaises(ValueError):
            self._review(copy.deepcopy(self.candidate), [(0x2F12C000, 0x2FFFF514)])

    def test_extra_properties_and_reserved_memory_fail_closed(self):
        candidate = copy.deepcopy(self.candidate)
        node_map(candidate)["/chosen"].props["linux,initrd-start"] = struct.pack(">I", 0x100000)
        with self.assertRaises(ValueError):
            self._review(candidate)
        candidate = copy.deepcopy(self.candidate)
        node_map(candidate)["/axi/serial@e0000000"].props["unreviewed-policy"] = b"yes\0"
        with self.assertRaises(ValueError):
            self._review(candidate)
        candidate = copy.deepcopy(self.candidate)
        from validate_w0_pool_dt import Node

        reserved = Node("reserved-memory", candidate)
        candidate.children.append(reserved)
        with self.assertRaises(ValueError):
            self._review(candidate)


class W0RamMaintenanceSourceTests(unittest.TestCase):
    def test_pid1_is_armv7_eabi_single_attempt_then_pause(self):
        source = INIT_SOURCE.read_text(encoding="utf-8")
        self.assertIn(".arch armv7-a", source)
        self.assertIn(".arm", source)
        self.assertIn(".global _start", source)
        self.assertIn(r'.ascii "ASR PID1 ready\n"', source)
        instructions = "\n".join(
            line.split("@", 1)[0].strip()
            for line in source.splitlines()
            if line.strip() and not line.lstrip().startswith(("/*", "*", "*/", "@"))
        )
        syscalls = re.findall(r"^\s*mov\s+r7,\s*#(\d+)\s*$", instructions, re.M)
        self.assertEqual(syscalls, ["55", "55", "4", "29"])
        self.assertEqual(len(re.findall(r"^\s*svc\s+#0", instructions, re.M)), 4)
        self.assertEqual(len(re.findall(r"^\s*write\s+", instructions, re.M)), 0)
        self.assertIn("b\tidle", instructions)
        self.assertNotRegex(
            source.lower(),
            r"\b(open|openat|mount|ioctl|socket|connect|execve|fork|reboot|"
            r"opendir|scandir|access|stat|read|unlink|rename)\b",
        )

    def test_pinned_kernel_config_matches_initrd_and_abi_assumptions(self):
        if not KERNEL_ARCHIVE.is_file():
            self.skipTest("pinned kernel evidence unavailable")
        self.assertEqual(hashlib.sha256(KERNEL_ARCHIVE.read_bytes()).hexdigest(),
                         KERNEL_ARCHIVE_SHA256)
        with tarfile.open(KERNEL_ARCHIVE, "r:gz") as archive:
            config = archive.extractfile("evidence/maintenance.config.resolved").read()
        self.assertEqual(hashlib.sha256(config).hexdigest(), KERNEL_CONFIG_SHA256)
        text = config.decode("utf-8")
        for setting in (
            "CONFIG_ARM=y",
            "CONFIG_CPU_V7=y",
            "CONFIG_AEABI=y",
            "CONFIG_OF=y",
            "CONFIG_SERIAL_XILINX_PS_UART=y",
            "CONFIG_SERIAL_XILINX_PS_UART_CONSOLE=y",
            "CONFIG_BLK_DEV_INITRD=y",
            'CONFIG_INITRAMFS_SOURCE=""',
            "CONFIG_RD_GZIP=y",
            "CONFIG_PL330_DMA=y",
            "CONFIG_IP_PNP=y",
            "CONFIG_IP_PNP_DHCP=y",
        ):
            self.assertIn(setting, text)
        self.assertIn("# CONFIG_MMC is not set", text)


if __name__ == "__main__":
    unittest.main()
