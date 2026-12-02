#!/usr/bin/env python3
"""Render the U3 BTT17 test overlay from its frozen deployable=false profile."""
import argparse
import hashlib
import json
from pathlib import Path
from string import Template

def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def value(text: str) -> int:
    return int(text, 0)

def main():
    root = Path(__file__).resolve().parents[2]
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--profile", type=Path, default=root / "configs/verification/navigator_u3_btt17_board.json")
    ap.add_argument("--template", type=Path, default=root / "ps/driver/dts/navigator-u3-btt17-test.dtso.in")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--assigned-fclk-hz", type=int,
                    help="runtime-only override for FCLK15; currently only the reviewed 100 MHz value is allowed")
    args = ap.parse_args()
    pbytes, tbytes = args.profile.read_bytes(), args.template.read_bytes()
    profile = json.loads(pbytes)
    dma, m6 = profile["dma"], profile["m6"]
    if profile.get("deployable") is not False or profile.get("profile_id") != "navigator-u3-btt17-diagnostic-v1":
        raise SystemExit("unexpected U3 diagnostic profile identity")
    if (profile["part"] != "xc7z020clg400-2" or profile["clocks"] != {"fclk_index": 15, "compute_hz": 100000000} or
            dma["mode"] != "Simple" or dma["address_bits"] != 32 or dma["stream_bytes"] != 8 or
            dma["btt_bits"] != 17 or dma["dre"] is not False or dma["mm2s_descriptors_per_channel"] != 1 or
            dma["s2mm_descriptors_per_channel"] != 1 or dma["hp_port"] != 0):
        raise SystemExit("profile does not match the reviewed Simple BTT17 topology")
    if (value(dma["register_base"]) != 0x40400000 or value(dma["window_bytes"]) != 0x10000 or
            value(m6["register_base"]) != 0x43c00000 or value(m6["gpio_base"]) != 0x43c10000 or
            value(m6["window_bytes"]) != 0x10000 or m6["interrupt_spi"] != 31 or
            value(m6["gpio_reset_data_offset"]) != 0x00 or value(m6["gpio_status_data_offset"]) != 0x08 or
            value(m6["gpio_fixture_status_id"]) != 0xf6060300 or
            value(m6["gpio_fixture_status_id"]) != (value(m6["config_id"]) & ~1)):
        raise SystemExit("U3 M6/GPIO reset identity or resource map changed")
    if profile["dma_interrupt_spi"] != {"mm2s": 29, "s2mm": 30}:
        raise SystemExit("U3 DMA interrupt map changed")
    if args.assigned_fclk_hz is not None and args.assigned_fclk_hz != profile["clocks"]["compute_hz"]:
        raise SystemExit("runtime overlay FCLK rate must match the frozen 100 MHz compute profile")
    vals = {
        "DMA_UNIT": f"{value(dma['register_base']):x}",
        "DMA_BASE": f"0x{value(dma['register_base']):08x}",
        "WINDOW_BYTES": f"0x{value(dma['window_bytes']):08x}",
        "FCLK_INDEX": str(profile["clocks"]["fclk_index"]),
    }
    try:
        text = Template(tbytes.decode("ascii")).substitute(vals)
    except (UnicodeDecodeError, KeyError, ValueError) as exc:
        raise SystemExit(f"invalid U3 overlay template: {exc}")
    if args.assigned_fclk_hz is not None:
        clock_names = '                clock-names = "m_axi_mm2s_aclk", "m_axi_s2mm_aclk", "s_axi_lite_aclk";\n'
        if text.count(clock_names) != 1:
            raise SystemExit("cannot bind runtime FCLK override to the unique DMA clock-names property")
        text = text.replace(clock_names, clock_names +
                            f"                assigned-clocks = <&clkc {profile['clocks']['fclk_index']}>;\n"
                            f"                assigned-clock-rates = <{args.assigned_fclk_hz}>;\n")
    args.out.mkdir(parents=True, exist_ok=False)
    dts = args.out / "navigator_u3_btt17_test.dts"
    dts.write_text(text, encoding="ascii", newline="\n")
    manifest = {
        "profile_id": profile["profile_id"], "deployable": False,
        "profile_sha256": sha(pbytes), "template_sha256": sha(tbytes),
        "generator_sha256": sha(Path(__file__).read_bytes()),
        "rendered_dts_sha256": sha(dts.read_bytes()),
        "dma_mode": dma["mode"], "btt_bits": dma["btt_bits"],
        "dma_register_base": dma["register_base"], "fclk_index": profile["clocks"]["fclk_index"],
        "assigned_fclk_hz": args.assigned_fclk_hz,
        "m6_register_base": m6["register_base"], "gpio_base": m6["gpio_base"],
        "gpio_reset_data_offset": m6["gpio_reset_data_offset"],
        "gpio_status_data_offset": m6["gpio_status_data_offset"],
        "gpio_fixture_status_id": m6["gpio_fixture_status_id"],
        "dma_interrupt_spi": profile["dma_interrupt_spi"], "m6_interrupt_spi": m6["interrupt_spi"],
    }
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2))

if __name__ == "__main__":
    main()
