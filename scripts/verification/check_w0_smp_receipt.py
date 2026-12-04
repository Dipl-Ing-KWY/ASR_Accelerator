#!/usr/bin/env python3
"""Check internal consistency of an offline W0 SMP boot evidence bundle.

The checker validates files and captured text. It cannot authenticate who
collected a receipt or turn a host fixture into a board attestation.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
SCHEMA = "ASR_W0_SMP_BOOT_RECEIPT_V1"
RUN28_KERNEL_SHA256 = "8c32ac1a8d4fea42bcff0e81152853803222ee8bb3a04e9918d480b1eb3bec59"
RUN28_INITRD_SHA256 = "ab42831ba0f4c736b220cb507e00dcd1471deb6402be1eb67293e5bd9d2e6f7f"
SMP_FDT_SHA256 = "e30f65bd7be9aa44139cdcb882465e390bab9b2653e8bfcc60d50ce7f8d75d88"
RUN28_CONFIG_SHA256 = "a2cdfe0daec6e61832838f328c70ea1e4ece276c0bf61347b98e50b98f804bd8"
EXPECTED_KERNEL_RELEASE = "6.12.40-xilinx-g31626ef92ff1"
EXPECTED_BOOTARGS = "console=ttyPS0,115200 earlycon rdinit=/init ip=off"
MIN_FCLK_HZ = 99_000_000
MAX_FCLK_HZ = 101_000_000


class ReceiptError(ValueError):
    pass


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _file(base: Path, record: Any, label: str) -> tuple[Path, bytes]:
    if not isinstance(record, dict) or set(record) != {"path", "sha256"}:
        raise ReceiptError(f"{label} must contain path and sha256")
    path = (base / record["path"]).resolve(strict=True)
    if not path.is_file():
        raise ReceiptError(f"{label} is not a file")
    content = path.read_bytes()
    if sha256(content) != str(record["sha256"]).lower():
        raise ReceiptError(f"{label} hash mismatch")
    return path, content


def _fdt_children(node):
    return {child.name: child for child in node.children}


def _check_smp_tree(blob: bytes) -> None:
    sys.path.insert(0, str(ROOT / "scripts/verification"))
    from validate_w0_pool_dt import parse_fdt

    root, _ = parse_fdt(blob)
    nodes = _fdt_children(root)
    cpus = nodes.get("cpus")
    chosen = nodes.get("chosen")
    if cpus is None or chosen is None:
        raise ReceiptError("SMP FDT is missing /cpus or /chosen")
    cpu_nodes = _fdt_children(cpus)
    for index in (0, 1):
        cpu = cpu_nodes.get(f"cpu@{index}")
        if cpu is None or cpu.props.get("device_type") != b"cpu\0":
            raise ReceiptError(f"SMP FDT has no cpu@{index}")
        status = cpu.props.get("status", b"okay\0").rstrip(b"\0").lower()
        if status not in (b"okay", b"ok"):
            raise ReceiptError(f"SMP FDT disables cpu@{index}")
    bootargs = chosen.props.get("bootargs", b"").rstrip(b"\0").decode("ascii", "strict")
    if bootargs != EXPECTED_BOOTARGS:
        raise ReceiptError("SMP FDT bootargs differ from the reviewed RAM boot command line")
    forbidden = re.compile(r"(?:^|\s)(?:nosmp|nr_cpus=1|maxcpus=1)(?:$|\s)")
    if forbidden.search(bootargs):
        raise ReceiptError("SMP FDT bootargs suppress a CPU")


def _check_artifacts(base: Path, receipt: dict[str, Any], config_sha256: str) -> dict[str, bytes]:
    artifacts = receipt.get("artifacts")
    if not isinstance(artifacts, dict):
        raise ReceiptError("artifacts object is required")
    contents: dict[str, bytes] = {}
    for name in ("zimage", "initrd", "fdt", "config"):
        _, contents[name] = _file(base, artifacts.get(name), f"artifact {name}")
    if sha256(contents["zimage"]) != RUN28_KERNEL_SHA256:
        raise ReceiptError("zImage is not the pinned run-28 kernel")
    if sha256(contents["initrd"]) != RUN28_INITRD_SHA256:
        raise ReceiptError("initrd is not the pinned run-28 initrd")
    if sha256(contents["fdt"]) != SMP_FDT_SHA256:
        raise ReceiptError("FDT is not the staged SMP tree")
    if sha256(contents["config"]) != config_sha256:
        raise ReceiptError("resolved config hash differs from the pinned build")
    config = contents["config"].decode("ascii", "strict")
    config_lines = set(config.splitlines())
    if "CONFIG_SMP=y" not in config_lines:
        raise ReceiptError("resolved config does not enable CONFIG_SMP")
    if "# CONFIG_SMP is not set" in config_lines:
        raise ReceiptError("resolved config disables CONFIG_SMP")
    _check_smp_tree(contents["fdt"])
    return contents


def _capture_text(base: Path, records: dict[str, Any], key: str) -> str:
    _, raw = _file(base, records.get(key), f"capture {key}")
    return raw.decode("utf-8", "strict")


def _check_fsbl(text: str) -> None:
    match = re.search(r"FSBL_STATE\s+([^\r\n]+)", text)
    if not match:
        raise ReceiptError("FSBL clock receipt is missing")
    fields = dict(re.findall(r"(\w+)=([0-9a-fA-F]+)", match.group(1)))
    required = {"mode", "pc", "opcode", "ctrl", "pll", "lock", "gate"}
    if not required.issubset(fields):
        raise ReceiptError("FSBL clock receipt is incomplete")
    values = {key: int(fields[key], 16) for key in required}
    if (values["mode"], values["pc"], values["opcode"], values["ctrl"], values["pll"], values["gate"]) != (
        0, 0xE3C8, 0xEE070F15, 0x00300600, 0x00036008, 0
    ) or (values["lock"] & 0x3F) != 0x3F:
        raise ReceiptError("FSBL receipt does not match the nominal 100 MHz witness")


def _check_linux_log(text: str) -> None:
    if EXPECTED_KERNEL_RELEASE not in text:
        raise ReceiptError("Linux log does not identify the pinned kernel release")
    if not re.search(r"CPU1:.*cpu\s+1,\s*socket\s+0,\s*mpidr\s+80000001", text, re.IGNORECASE):
        raise ReceiptError("Linux log lacks the CPU1 secondary-start execution line")
    if not re.search(r"smp:.*Brought up 1 node, 2 CPUs", text, re.IGNORECASE):
        raise ReceiptError("Linux log lacks the two-CPU SMP bring-up line")


def _check_cpu_captures(records: dict[str, Any], base: Path) -> None:
    online = _capture_text(base, records, "cpu_online").strip()
    if online != "0-1":
        raise ReceiptError(f"online CPU set is {online!r}, expected '0-1'")
    cpuinfo = _capture_text(base, records, "cpuinfo")
    processors = {int(value) for value in re.findall(r"^processor\s*:\s*(\d+)\s*$", cpuinfo, re.MULTILINE)}
    if processors != {0, 1}:
        raise ReceiptError(f"/proc/cpuinfo processor set is {sorted(processors)}")
    cmdline = _capture_text(base, records, "cmdline").strip()
    if re.search(r"(?:^|\s)(?:nosmp|nr_cpus=1|maxcpus=1)(?:$|\s)", cmdline):
        raise ReceiptError("live kernel command line suppresses SMP")
    if cmdline != EXPECTED_BOOTARGS:
        raise ReceiptError("live kernel command line differs from the reviewed SMP bootargs")
    affinity = _capture_text(base, records, "affinity")
    observed: dict[int, int] = {}
    for cpu, actual, iterations in re.findall(
        r"^CPU_AFFINITY cpu=(\d+) observed=(\d+) iterations=(\d+)\s*$",
        affinity,
        re.MULTILINE,
    ):
        cpu_id, actual_cpu, count = int(cpu), int(actual), int(iterations)
        if cpu_id in observed or count <= 0:
            raise ReceiptError("per-CPU execution witness has duplicate or empty samples")
        observed[cpu_id] = actual_cpu
    if observed != {0: 0, 1: 1}:
        raise ReceiptError("pinned execution witness must run on CPU0 and CPU1")


def _check_ccf(records: dict[str, Any], base: Path, config: bytes) -> int:
    config_text = config.decode("ascii", "strict")
    capture = records.get("ccf")
    if not isinstance(capture, dict) or set(capture) != {"path", "sha256", "source"}:
        raise ReceiptError("CCF capture must contain path, sha256 and source")
    _, raw = _file(base, {"path": capture["path"], "sha256": capture["sha256"]}, "CCF clock capture")
    path = str(capture["source"])
    if path != "/sys/kernel/debug/clk/clk_summary":
        raise ReceiptError("CCF capture source is not clk_summary")
    if "CONFIG_DEBUG_FS=y" not in set(config_text.splitlines()):
        raise ReceiptError("pinned config disables DEBUG_FS, so clk_summary is unavailable")
    text = raw.decode("utf-8", "strict")
    values = []
    for line in text.splitlines():
        if re.search(r"\bfclk(?:_clk)?0\b", line, re.IGNORECASE):
            values.extend(int(value) for value in re.findall(r"\b\d{7,9}\b", line))
    rates = [value for value in values if MIN_FCLK_HZ <= value <= MAX_FCLK_HZ]
    if not rates:
        raise ReceiptError("CCF capture has no nominal FCLK0 rate in 99-101 MHz")
    return rates[-1]


def check_receipt(base: Path, receipt: dict[str, Any], *,
                  pinned_config_sha256: str = RUN28_CONFIG_SHA256) -> dict[str, Any]:
    if receipt.get("schema") != SCHEMA:
        raise ReceiptError(f"schema must be {SCHEMA}")
    if receipt.get("positive_attestation") is not False:
        raise ReceiptError("receipt cannot assert a positive attestation")
    identity = receipt.get("identity", {})
    if identity.get("board_id") != "210512180081" or identity.get("part_id") != "23727093":
        raise ReceiptError("board identity does not match the observed target")
    if identity.get("boot_mode") != "jtag" or identity.get("sd_removed") is not True:
        raise ReceiptError("SMP RAM receipt requires JTAG mode and removed SD")
    contents = _check_artifacts(base, receipt, pinned_config_sha256)
    captures = receipt.get("captures")
    if not isinstance(captures, dict):
        raise ReceiptError("captures object is required")
    fsbl = _capture_text(base, captures, "fsbl")
    linux = _capture_text(base, captures, "linux")
    _check_fsbl(fsbl)
    _check_linux_log(linux)
    _check_cpu_captures(captures, base)
    rate = _check_ccf(captures, base, contents["config"])
    return {
        "status": "CAPTURE_CONSISTENCY_ONLY_REQUIRES_INDEPENDENT_REVIEW",
        "board_id": identity["board_id"],
        "online_cpus": "0-1",
        "ccf_fclk0_hz": rate,
        "positive_attestation": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path, help="JSON file describing artifacts and raw captures")
    args = parser.parse_args()
    try:
        receipt_path = args.receipt.resolve(strict=True)
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        result = check_receipt(receipt_path.parent, receipt)
    except (OSError, UnicodeError, json.JSONDecodeError, ReceiptError, KeyError, TypeError, ValueError) as error:
        print(f"BLOCKED: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
