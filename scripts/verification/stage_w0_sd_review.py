#!/usr/bin/env python3
"""Assemble an offline SD review package and exact stock rollback files."""

import argparse
import json
import os
from pathlib import Path
import struct
import subprocess
import xml.etree.ElementTree as ET
import zipfile
import zlib

from validate_w0_pool_dt import parse_fdt, sha256
from w0_boot_worksheet import child, verified_bytes
from w0_ram_maintenance_policy import _inventory


ROOT = Path(__file__).resolve().parents[2]
STOCK = Path("D:/Github_Project/ASR_Accelerator/artifacts/board")
ARCHIVE = Path("C:/Users/weiyi/AppData/Local/Temp/asr-w0-clock-p0")
BOOTGEN = Path("D:/vivado/2025.2/Vivado/bin/bootgen.bat")
BOARD = ROOT / "build/w0-ram-board-preflight"
DCP = ROOT / "build/w0-playback-reset-pipe/route/w0_routed.dcp"
STOCK_FILES = {
    "BOOT.BIN": (STOCK / "navigator_petalinux_20261122/BOOT.BIN", "66a5b1a993a6c138682ce93e871423aa726a7fe3056d63f5ac31681896d02671"),
    "boot.scr": (STOCK / "navigator_petalinux_20261122/boot.scr", "4c7ed60cad10872084bf727b2c9ab0eca9eab992635cf3abf67dfe7ed9cc7807"),
    "image.ub": (STOCK / "20261124-navigator-serial-autologin/image.ub", "caa9ec2d14f9372b3d67331c0115d7c031a51faacb3c74016f44610c729d09d9"),
}
BOOT_INPUTS = {
    "fsbl.elf": (BOARD / "identity/clock-only-fsbl.elf", "a507af4e2ee974594cac4dfa940ce522c18c2180867d4eadfe02cfc3dced1e1f"),
    "w0.bit": (BOARD / "pl/w0-run26-review.bit", "7445626b2862c291bc3069688743cd9f1011f3e0c569e70b2c7aa1f8389b09e4"),
    "u-boot.elf": (ARCHIVE / "u-boot.elf", "9c71e5fd1a76cd7955932090a3b349007991f01edf47f6cc0aad6e7701a2e279"),
    "system.dtb": (ARCHIVE / "system.dtb", "a8bd2ea0d8544926b361704385583845ec97adb1243b934918005d3cb1fe6c40"),
}
XSA = BOARD / "identity/historical-clock-handoff.xsa"
HWH = BOARD / "identity/run26-navigator_ps.hwh"
STOCK_AUDIT = ARCHIVE / "sd-post-jtag-20261203T144227258Z-uart.log"
OTHER = {
    XSA: "dffd3a9d382a19a38050f6553e7fb47186f64d4fde031571d8d53556d15504a1",
    HWH: "a4561bcb410613bf541ebf95cb0f6693535b87a8a120b9d02e01150fc2d8a090",
    DCP: "5929382086df8322d6c5294fb9b16421b330da0022f2945b5fd512b4933f56e6",
    STOCK_AUDIT: "b39287b67e0ee2839e058cad455446c7f5e99d0d6e2133ca722552df7a073dc8",
    ARCHIVE / "BOOT-W0-100MHZ-AUDIT.BIN": "ab78849597abb01938b8bddb86942952fc3b02cbe70a89b92560313e014a56cf",
}
CLOCK_PATH = "/axi/slcr@f8000000/clkc@100"
EXPECTED_PS = {"PCW_FCLK0_PERIPHERAL_CLKSRC": "IO PLL", "PCW_FCLK0_PERIPHERAL_DIVISOR0": "6",
               "PCW_FCLK0_PERIPHERAL_DIVISOR1": "3", "PCW_FPGA0_PERIPHERAL_FREQMHZ": "100",
               "PCW_SD0_GRP_CD_ENABLE": "1", "PCW_SD0_GRP_CD_IO": "MIO 10",
               "PCW_SD0_PERIPHERAL_ENABLE": "1", "PCW_SD0_SD0_IO": "MIO 40 .. 45",
               "PCW_UART0_UART0_IO": "MIO 14 .. 15", "PCW_UART0_BAUD_RATE": "115200"}


def ps_match(blob):
    params = {node.attrib["NAME"]: node.attrib["VALUE"] for node in ET.fromstring(blob).iter("PARAMETER")
              if node.get("NAME") in EXPECTED_PS}
    if params != EXPECTED_PS:
        raise ValueError("SD/UART/100 MHz PS handoff differs")


def partitions(blob, count):
    if len(blob) < 160 or blob[0x20:0x28] != bytes.fromhex("665599aa584e4c58"):
        raise ValueError("expected a plain Zynq Bootgen image")
    iht, table = struct.unpack_from("<II", blob, 0x98)
    if not 0 < iht < table or table + 64 * count > len(blob) or struct.unpack_from("<I", blob, iht + 4)[0] != count:
        raise ValueError("invalid Zynq partition table")
    result = []
    prev = table + 64 * count
    for i in range(count):
        row = struct.unpack_from("<16I", blob, table + 64*i)
        words, plain, total, load, entry, offset, attrs, sections = row[:8]
        start, end = 4*offset, 4*(offset + total)
        if (sum(row) & 0xffffffff != 0xffffffff or not 0 < words == plain == total or
                not prev <= start < end <= len(blob) or sections != 1 or any(row[j] for j in (8, 10))):
            raise ValueError("malformed or unsupported partition")
        data = blob[start:end]
        result.append((attrs, load, entry, data))
        prev = end
    fsbl_start = 4 * struct.unpack_from("<I", blob, table + 20)[0]
    if struct.unpack_from("<II", blob, 0x30) != (fsbl_start, len(result[0][3])):
        raise ValueError("BootROM FSBL range differs from first partition")
    return result


def verify_boot(stock, audit, new, bit):
    original, old100, candidate = partitions(stock, 3), partitions(audit, 3), partitions(new, 4)
    if [part[:3] for part in candidate] != [(0x10, 0, 0), (0x20, 0, 0),
                                           (0x10, 0x04000000, 0x04000000), (0x13, 0x00100000, 0)]:
        raise ValueError("candidate partition order, kind or load/entry differs")
    clock = lambda rate: struct.pack("<4I", 0x33, 0xf8000170, 0x03f03f30, rate)
    if (original[0][3].count(clock(0x600600)) != 3 or old100[0][3].count(clock(0x300600)) != 3 or
            old100[0][3].count(clock(0x600600)) or candidate[0] != old100[0]):
        raise ValueError("stock or candidate FSBL clock table differs")
    if candidate[2:] != original[1:] or old100[1:] != original[1:]:
        raise ValueError("stock U-Boot or its control DT partition changed")
    # The exact routed .bit stores the big-endian payload length after tag 'e'.
    raw = bit[135:]
    if (bit[130:135] != b"e" + struct.pack(">I", len(raw)) or len(raw) % 4 or
            candidate[1][3] != b"".join(raw[i:i+4][::-1] for i in range(0, len(raw), 4)) + bytes.fromhex("00000020")):
        raise ValueError("PL partition differs from the exact word-swapped routed bitstream")
    return [{"attrs": attrs, "load": load, "entry": entry, "bytes": len(data), "sha256": sha256(data)}
            for attrs, load, entry, data in candidate]


def fit_payloads(blob):
    root, reserved = parse_fdt(blob)
    configs = child(root, "configurations")
    names = {"kernel": "kernel-1", "fdt": "fdt-system-top.dtb", "ramdisk": "ramdisk-1"}
    cfg = child(configs, "conf-system-top.dtb")
    images = child(root, "images")
    if (reserved or len(root.children) != 2 or len(configs.children) != 1 or cfg.children or
            configs.props.get("default") != b"conf-system-top.dtb\0" or
            {node.name for node in images.children} != set(names.values())):
        raise ValueError("unexpected stock FIT structure or signature")
    result = {}
    types = {"kernel": b"kernel\0", "fdt": b"flat_dt\0", "ramdisk": b"ramdisk\0"}
    for role, name in names.items():
        image = child(images, name)
        value = image.props["data"]
        digest = bytes.fromhex(sha256(value))
        if (cfg.props.get(role) != name.encode("ascii") + b"\0" or image.props.get("type") != types[role] or
                image.props.get("arch") != b"arm\0" or image.props.get("compression") != b"none\0" or
                len(image.children) != 1 or image.children[0].props != {"algo": b"sha256\0", "value": digest}):
            raise ValueError(f"unexpected image role or hash: {role}")
        if role == "kernel" and any(image.props.get(key) != b"\x00\x20\x00\x00" for key in ("load", "entry")):
            raise ValueError("stock kernel load or entry differs")
        result[role] = value
    return result


def replace_once(blob, before, after):
    if len(before) != len(after) or blob.count(before) != 1:
        raise ValueError("replacement would change FIT size or is ambiguous")
    return blob.replace(before, after, 1)


def clock_fit(stock):
    parts = fit_payloads(stock)
    fdt = parts["fdt"]
    root, reserved = parse_fdt(fdt)
    nodes = _inventory(root)
    clock = nodes[CLOCK_PATH]
    if clock.get("fclk-enable") != b"\0\0\0\0" or any(
            b"asr,matrix-job-v1\0" in props.get("compatible", b"") for props in nodes.values()):
        raise ValueError("unexpected baseline clock or W0 node")
    header = struct.unpack_from(">10I", fdt)
    structure, strings = header[2], header[3]
    strings_data = fdt[strings:strings+header[8]]
    key = b"fclk-enable\0"
    if strings_data.count(key) != 1:
        raise ValueError("ambiguous clock property name")
    prop = struct.pack(">IIII", 3, 4, strings_data.index(key), 0)
    section = fdt[structure:structure+header[9]]
    modified = fdt[:structure] + replace_once(section, prop, prop[:-1] + b"\x01") + fdt[structure+header[9]:]
    parsed, new_reserved = parse_fdt(modified)
    clock["fclk-enable"] = b"\0\0\0\x01"
    if new_reserved != reserved or _inventory(parsed) != nodes:
        raise ValueError("FDT changed outside FCLK0 adoption")
    result = replace_once(stock, fdt, modified)
    result = replace_once(result, bytes.fromhex(sha256(fdt)), bytes.fromhex(sha256(modified)))
    if fit_payloads(result) != {**parts, "fdt": modified}:
        raise ValueError("new FIT changed the kernel or ramdisk")
    return result


def verify_script(blob):
    if len(blob) < 72:
        raise ValueError("truncated SD boot script")
    magic, hcrc, _, size, _, _, dcrc, _, arch, image_type, comp = struct.unpack_from(">7I4B", blob)
    data = blob[64:]
    if ((magic, arch, image_type, comp) != (0x27051956, 2, 6, 0) or size != len(data) or
            zlib.crc32(blob[:4] + bytes(4) + blob[8:64]) != hcrc or zlib.crc32(data) != dcrc or
            struct.unpack_from(">2I", data) != (len(data) - 8, 0)):
        raise ValueError("invalid stock U-Boot script header or CRC")
    for token in (b"fitimage_name=image.ub", b'"${boot_target}" = "mmc0"',
                  b"0x10000000 ${fitimage_name}", b"bootm 0x10000000;"):
        if token not in data[8:]:
            raise ValueError("stock SD script does not use the expected FIT path")


def stage(out):
    files = {name: verified_bytes(path, digest) for name, (path, digest) in STOCK_FILES.items()}
    inputs = {name: verified_bytes(path, digest) for name, (path, digest) in BOOT_INPUTS.items()}
    other = {path: verified_bytes(path, digest) for path, digest in OTHER.items()}
    text = other[STOCK_AUDIT].decode("utf-8", errors="replace")
    for name, (_, digest) in STOCK_FILES.items():
        if f"{digest}  /run/media/mmcblk0p1/{name}" not in text:
            raise ValueError(f"stock rollback not matched to SD readback: {name}")
    with zipfile.ZipFile(XSA) as archive:
        ps_match(archive.read("navigator_ps.hwh"))
    ps_match(other[HWH])
    verify_script(files["boot.scr"])
    updated = clock_fit(files["image.ub"])
    out.mkdir()
    for dirname, data in (("rollback-stock", files), ("boot-inputs", inputs)):
        (out / dirname).mkdir()
        for name, blob in data.items():
            (out / dirname / name).write_bytes(blob)
    (out / "boot.bif").write_bytes(b"the_ROM_image: { [bootloader] boot-inputs/fsbl.elf boot-inputs/w0.bit boot-inputs/u-boot.elf [load=0x100000] boot-inputs/system.dtb }\n")

    def bootgen(log, args):
        # All args and executable are fixed, independent of the output path.
        command = f'"{os.environ["ComSpec"]}" /d /s /c ""{BOOTGEN}" -arch zynq {args}"'
        with (out / log).open("wb") as stream:
            subprocess.run(command, cwd=out, check=True, stdout=stream, stderr=subprocess.STDOUT, timeout=30)

    bootgen("bootgen.build.log", "-image boot.bif -o BOOT.BIN")
    bootgen("bootgen.review.log", "-read BOOT.BIN")
    bootgen("bootgen.stock.log", "-read rollback-stock/BOOT.BIN")
    new = (out / "BOOT.BIN").read_bytes()
    partition_log = verify_boot(files["BOOT.BIN"], other[ARCHIVE / "BOOT-W0-100MHZ-AUDIT.BIN"], new, inputs["w0.bit"])
    (out / "BOOT.BIN").rename(out / "BOOT.review.bin")
    (out / "image.review.ub").write_bytes(updated)
    review_files = {"BOOT.review.bin": new, "image.review.ub": updated, "rollback-stock/boot.scr": files["boot.scr"]}
    for name, data in (("ROLLBACK.SHA256SUMS", files), ("REVIEW.SHA256SUMS", review_files)):
        (out / name).write_bytes("".join(f"{sha256(blob)}  {key}\n" for key, blob in data.items()).encode("ascii"))
    result = {"status": "OFFLINE_REVIEW_ONLY_DO_NOT_INSTALL", "cold_sd_boot": "unverified", "ffn3_enabled": False,
              "backup_bytes": sum(map(len, files.values())), "review_bytes": sum(map(len, review_files.values())),
              "boot_partitions": partition_log, "fit_payloads_sha256": {name: sha256(value) for name, value in fit_payloads(updated).items()},
              "input_sha256": {path.name: digest for path, digest in (*STOCK_FILES.values(), *BOOT_INPUTS.values(), *OTHER.items())}}
    (out / "manifest.json").write_bytes((json.dumps(result, indent=2) + "\n").encode("ascii"))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        out = args.output.resolve()
        if not out.is_relative_to(ROOT / "build"):
            raise ValueError("output must be a fresh directory within build")
        print(json.dumps(stage(out), indent=2))
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        parser.exit(2, f"BLOCKED: {error}\n")


if __name__ == "__main__":
    main()
