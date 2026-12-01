#!/usr/bin/env python3
"""Create hash-bound 50/100 MHz assigned-clock variants of the frozen T5 panel16 overlay."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

BASE_SHA256 = "9845402913d659962934ddd46b1f5dcb0c88288997f048c6d540e42c17b50c3e"
DMA_NODE = "/fragment@0/__overlay__/dma@40400000"
CLK_NAMES = '\t\t\t\tclock-names = "m_axi_mm2s_aclk\\0m_axi_s2mm_aclk\\0s_axi_lite_aclk";\n'
ASSIGNMENT = "\t\t\t\tassigned-clocks = <0xffffffff 0x0f>;\n\t\t\t\tassigned-clock-rates = <{rate}>;\n"
BASE_FIXUPS = f'clkc = "{DMA_NODE}:clocks:0\\0{DMA_NODE}:clocks:8\\0{DMA_NODE}:clocks:16";'


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def run(argv):
    p = subprocess.run(argv, capture_output=True, text=True)
    if p.returncode:
        raise SystemExit(f"command failed ({p.returncode}): {' '.join(map(str, argv))}\n{p.stdout}{p.stderr}")
    return p.stdout + p.stderr


def main():
    root = Path(__file__).resolve().parents[2]
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base-dtbo", type=Path, required=True)
    ap.add_argument("--dtc", default="dtc")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    base = args.base_dtbo.read_bytes()
    if sha(base) != BASE_SHA256:
        raise SystemExit("T5 panel16 base DTBO SHA256 mismatch")
    args.out.mkdir(parents=True, exist_ok=False)
    base_copy = args.out / "panel16-base.dtbo"
    base_copy.write_bytes(base)
    original_dts = args.out / "panel16-base.dts"
    decompile_log = run([args.dtc, "-I", "dtb", "-O", "dts", str(base_copy), "-o", str(original_dts)])
    (args.out / "decompile.log").write_text(decompile_log, encoding="utf-8")
    source = original_dts.read_text(encoding="ascii")
    if source.count(CLK_NAMES) != 1 or source.count(BASE_FIXUPS) != 1:
        raise SystemExit("base DTBO tree does not match expected panel16 clock/fixup structure")
    if "xlnx,sg-length-width = <0x11>;" not in source or "interrupts = <0x00 0x1d 0x04>;" not in source or "interrupts = <0x00 0x1e 0x04>;" not in source:
        raise SystemExit("base DTBO lost expected BTT17 or DMA IRQ topology")
    manifest = {
        "deployable": False,
        "base_name": "T5 panel16 exact source overlay",
        "base_sha256": sha(base),
        "decompiled_tree_sha256": sha(original_dts.read_bytes()),
        "assigned_clock_provider_index": 15,
        "variants": {},
    }
    for rate in (50_000_000, 100_000_000):
        variant_text = source.replace(CLK_NAMES, CLK_NAMES + ASSIGNMENT.format(rate=rate))
        fixups = BASE_FIXUPS[:-2] + f"\\0{DMA_NODE}:assigned-clocks:0\";"
        variant_text = variant_text.replace(BASE_FIXUPS, fixups)
        # Removing only the two new properties and their fixup entry must recover the exact decoded source tree.
        normalized = variant_text.replace(ASSIGNMENT.format(rate=rate), "").replace(f"\\0{DMA_NODE}:assigned-clocks:0", "")
        if normalized != source:
            raise SystemExit(f"unexpected T5 tree change while creating {rate} Hz overlay")
        name = f"panel16-fclk{rate // 1_000_000}.dtbo"
        dts = args.out / f"panel16-fclk{rate // 1_000_000}.dts"
        dtbo = args.out / name
        dts.write_text(variant_text, encoding="ascii", newline="\n")
        compile_log = run([args.dtc, "-@", "-I", "dts", "-O", "dtb", "-o", str(dtbo), str(dts)])
        (args.out / f"panel16-fclk{rate // 1_000_000}.dtc.log").write_text(compile_log, encoding="utf-8")
        manifest["variants"][str(rate)] = {
            "dts": dts.name,
            "dts_sha256": sha(dts.read_bytes()),
            "dtbo": dtbo.name,
            "dtbo_sha256": sha(dtbo.read_bytes()),
            "normalized_tree_matches_base": normalized == source,
        }
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
