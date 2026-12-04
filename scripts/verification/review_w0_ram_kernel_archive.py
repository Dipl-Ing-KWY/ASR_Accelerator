#!/usr/bin/env python3
"""Verify actual W0 RAM kernel build artifacts and report linked extents."""

import argparse
import json
from pathlib import Path
import re
import tarfile
import zlib

from elf_load_evidence import parse_elf
from w0_boot_worksheet import digest


REV = "31626ef92ff11f9d3dee01926720572666fcc65a"
STOCK_SHA = "486ed2baa718eca6aa3ed18e50c7ec1fbe84956615f3b6592d55ad5429bd9486"
REMOVED = {f"CONFIG_{symbol}=y" for symbol in (
    "OF_CONFIGFS", "OF_DYNAMIC", "OF_OVERLAY", "OF_RESOLVE", "SPI_DYNAMIC",
)}


def review(archive_path, expected_sha):
    if digest(archive_path.read_bytes()) != expected_sha:
        raise ValueError("unexpected ARM export archive hash")
    with tarfile.open(archive_path, "r:gz") as archive:
        names = archive.getnames()
        if len(set(names)) != len(names):
            raise ValueError("duplicate member in ARM evidence archive")

        def member(name):
            item = archive.getmember("evidence/" + name)
            if not item.isfile():
                raise ValueError(f"not a regular member: {name}")
            return archive.extractfile(item).read()

        def props(name):
            return dict(row.split("=", 1) for row in member(name).decode().splitlines())

        def semantic(data):
            return {line for line in data.decode().splitlines() if re.fullmatch(
                r"CONFIG_\w+=.*|# CONFIG_\w+ is not set", line)}

        build = props("manifest.txt")
        ram = props("ram-review-artifacts.txt")
        stock = member("board.config")
        config = member("config.resolved")
        if (build["source_revision"] != REV or build["build_target"] != "vmlinux+zImage" or
                build["ASR_W0_ATTEST_DIR"] or ram["owner_attestation"] != "absent" or
                ram["owner_admission"] != "disabled" or digest(stock) != STOCK_SHA or
                config != member("embedded.config")):
            raise ValueError("unexpected build source, config or admission state")
        before, after = semantic(stock), semantic(config)
        if before - after != REMOVED or after - before != {"# CONFIG_OF_OVERLAY is not set"}:
            raise ValueError("unexpected resolved stock config delta")
        hashes = {}
        for name, expected in (
            ("config.resolved", build["resolved_config_sha256"]),
            ("vmlinux", build["vmlinux_sha256"]), ("System.map", build["System.map_sha256"]),
            ("zImage", ram["zImage_sha256"]), ("zImage-wrapper.elf", ram["zImage_wrapper_sha256"]),
            ("disabled-review.dtb", ram["disabled_dtb_sha256"]),
        ):
            hashes[name] = digest(member(name))
            if hashes[name] != expected:
                raise ValueError(f"manifest hash mismatch: {name}")
        wrapper = parse_elf(member("zImage-wrapper.elf"), "zImage-wrapper.elf")
        symbols = {symbol["name"]: symbol["linked_value"] for symbol in wrapper["selected_symbols"]}
        start, end = symbols["input_data"], symbols["input_data_end"]
        zimage = member("zImage")
        if wrapper["entry_linked"] != 0 or not 0 <= start < end <= len(zimage):
            raise ValueError("unexpected linked compressed payload offsets")
        image = member("Image")
        inflater = zlib.decompressobj(wbits=31)
        inflated = inflater.decompress(zimage[start:end], len(image) + 1)
        if not inflater.eof or inflated != image:
            raise ValueError("zImage payload does not inflate to exported Image")
        return {"archive_sha256": expected_sha, "member_sha256": hashes,
                "resolved_removed": sorted(REMOVED), "kernel": parse_elf(member("vmlinux"), "vmlinux"),
                "wrapper": wrapper, "gzip_offsets": [start, end], "inflated_image_bytes": len(image),
                "owner_symbol_evidence": member("owner.symbols").decode().splitlines(),
                "physical_addresses": None, "ready_for_loading": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("sha256")
    args = parser.parse_args()
    print(json.dumps(review(args.archive, args.sha256), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
