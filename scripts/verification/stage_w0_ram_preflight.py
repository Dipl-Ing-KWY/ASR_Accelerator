#!/usr/bin/env python3
"""Stage disabled Linux DT and private config inputs for an offline review."""

import argparse
import gzip
import json
from pathlib import Path
import re
import subprocess

from validate_w0_pool_dt import parse_fdt, sha256
from w0_boot_worksheet import verified_bytes
from w0_ram_maintenance_policy import CHOSEN, ESSENTIAL, REFERENCE_SHA256, review_policy


STOCK_CONFIG_SHA256 = "486ed2baa718eca6aa3ed18e50c7ec1fbe84956615f3b6592d55ad5429bd9486"
OLD_OVERLAY = b"CONFIG_OF_OVERLAY=y\n"
NEW_OVERLAY = b"# CONFIG_OF_OVERLAY is not set\n"
EXPECTED_RESERVATION = [(0x2F12C000, 0x2FFFF514)]


def config_seed(stock):
    if sha256(stock) != STOCK_CONFIG_SHA256 or stock.count(OLD_OVERLAY) != 1:
        raise ValueError("unexpected stock config or overlay setting")
    return stock.replace(OLD_OVERLAY, NEW_OVERLAY, 1)


def dts_lines(node, depth=0, *, apply_policy=True):
    name = node.name if depth else "/"
    if not re.fullmatch(r"[/a-zA-Z0-9,._+@#?*-]+", name):
        raise ValueError(f"unsupported DTS node name: {name}")
    indent = "\t" * depth
    yield f"{indent}{name} {{"
    props = dict(node.props)
    if apply_policy:
        if node.path == "/chosen":
            props = CHOSEN
        elif node.path not in ESSENTIAL and "compatible" in props:
            props["status"] = b"disabled\0"
    for key, value in props.items():
        if not re.fullmatch(r"[a-zA-Z0-9,._+#?*-]+", key):
            raise ValueError(f"unsupported DTS property name: {key}")
        encoded = " = [" + value.hex(" ") + "]" if value else ""
        yield f"{indent}\t{key}{encoded};"
    for child in node.children:
        yield from dts_lines(child, depth + 1, apply_policy=apply_policy)
    yield f"{indent}}};"


def stage(reference_path, stock_config_path, dtc, out):
    reference, reservations = parse_fdt(verified_bytes(reference_path, REFERENCE_SHA256))
    if reservations != EXPECTED_RESERVATION:
        raise ValueError("unexpected original FDT reservation")
    seed = config_seed(gzip.decompress(stock_config_path.read_bytes()))
    dts = "/dts-v1/;\n" + "\n".join(dts_lines(reference)) + "\n"
    out.mkdir()
    source = out / "disabled-review.dts"
    binary = out / "disabled-review.dtb"
    source.write_bytes(dts.encode("ascii"))
    with (out / "dtc.log").open("wb") as log:
        subprocess.run([dtc, "-I", "dts", "-O", "dtb", "-o", str(binary), str(source)],
                       stdout=log, stderr=subprocess.STDOUT, check=True)
    dtb = binary.read_bytes()
    candidate, reserved = parse_fdt(dtb)
    review_policy(reference, candidate, reserved)
    (out / "private-overlay-off.config.seed").write_bytes(seed)
    manifest = {
        "status": "REVIEW_ONLY_NON_ADMITTING",
        "stock_config_sha256": STOCK_CONFIG_SHA256,
        "private_config_seed_sha256": sha256(seed),
        "resolved_config_sha256": None,
        "reference_dtb_sha256": REFERENCE_SHA256,
        "offline_disabled_dtb_sha256": sha256(dtb),
        "effective_boot_fdt_sha256": None,
        "pool_address": None,
        "linux_virq": None,
        "selected_fit": None,
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="ascii")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference_dtb", type=Path)
    parser.add_argument("stock_config_gz", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--dtc", default="dtc")
    args = parser.parse_args()
    try:
        print(json.dumps(stage(args.reference_dtb, args.stock_config_gz, args.dtc, args.output), indent=2))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(2, f"BLOCKED: {error}\n")


if __name__ == "__main__":
    main()
