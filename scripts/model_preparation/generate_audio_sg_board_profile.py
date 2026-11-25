#!/usr/bin/env python3
"""Generate the non-deployable audio SG fixture constants from one profile."""
import argparse
import hashlib
import json
from pathlib import Path
from string import Template

ROOT = Path(__file__).resolve().parents[2]
EXPECTED = {
    "DMA_BASE": 0x40410000, "BUILD_ID": 0xF5000501, "GPIO_BASE": 0x43C20000, "WINDOW_BYTES": 0x10000,
    "AUDIO_SPI": 32, "FCLK_INDEX": 15, "FIXTURE_ID": 0xF5500000,
    "FIXTURE_MASK": 0xFFF00000, "PERIOD_SAMPLES": 64, "SLOT_COUNT": 4,
    "MIN_READY": 2, "VALID_BITS": 24, "SAMPLE_RATE_HZ": 48000,
    "CLOCK_HZ": 100000000, "CTRL_RESET": 1, "CTRL_STOP": 2, "CTRL_GO": 4,
    "CTRL_PACKET_SHIFT": 3, "CTRL_PACKET_MASK": 56,
    "CTRL_FIRST_SEQUENCE_SHIFT": 6, "CTRL_FIRST_SEQUENCE_MASK": 16320,
    "CTRL_EPOCH_SEED_SHIFT": 14, "CTRL_EPOCH_SEED_MASK": 4177920,
    "CTRL_RESERVED_MASK": 4290772992,
    "STATUS_RESET": 1, "STATUS_BUSY": 2, "STATUS_DONE": 4, "STATUS_FAULT": 8,
    "STATUS_QUIESCENT": 16, "STATUS_TVALID": 32, "STATUS_TREADY": 64,
    "STATUS_ACCEPTED_GO": 128, "STATUS_BEATS_SHIFT": 8, "STATUS_BEATS_MASK": 130816,
    "STATUS_PACKETS_SHIFT": 17, "STATUS_PACKETS_MASK": 917504,
    "PERIOD_BYTES": 256, "GUARD_BYTES": 32, "ALLOCATION_BYTES": 320,
    "CTRL_EPOCH1_GO4": 16420, "CTRL_EPOCH2_GO2": 32788,
    "STATUS_DONE4_NO_READY": 4116250772, "STATUS_DONE2_NO_READY": 4115955860,
    "GPIO_CTRL": 0, "GPIO_STATUS": 8,
}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    raw = args.profile.read_bytes()
    cfg = json.loads(raw)
    if (cfg.get("schema_version") != 1 or cfg.get("profile_id") != "m5-audio-sg-board-synthetic-v1"
            or cfg.get("deployable") is not False or cfg.get("part") != "xc7z020clg400-2"
            or cfg.get("firmware_name") != "navigator_audio_sg_probe.bin"
            or cfg.get("constants") != EXPECTED):
        raise ValueError("profile does not match the frozen non-deployable audio SG fixture")
    digest = hashlib.sha256(raw).hexdigest()
    marker = f"Generated from {args.profile.name}; SHA-256 {digest}; deployable=false."
    package = [f"// {marker}", "package audio_sg_board_params_pkg;"]
    header = [f"/* {marker} */", "#ifndef ASR_AUDIO_SG_BOARD_GENERATED_H", "#define ASR_AUDIO_SG_BOARD_GENERATED_H", "#define ASR_AUDIO_SG_DEPLOYABLE 0", f'#define ASR_AUDIO_SG_PROFILE_SHA256 "{digest}"', f'#define ASR_AUDIO_SG_PROFILE_ID "{cfg["profile_id"]}"', f'#define ASR_AUDIO_SG_FIRMWARE_NAME "{cfg["firmware_name"]}"']
    tcl = [f"# {marker}", f"set part {cfg['part']}", f"set audio_profile_sha256 {digest}"]
    for name, value in EXPECTED.items():
        package.append(f"  localparam logic [31:0] {name} = 32'h{value:08x};")
        header.append(f"#define ASR_AUDIO_SG_{name} 0x{value:08x}u")
        tcl.append(f"set audio_{name.lower()} 0x{value:08x}")
    package.append("endpackage")
    header.append("#endif")
    template = Template((ROOT / "ps/driver/dts/navigator-audio-sg-test.dtso.in").read_text(encoding="utf-8"))
    dt = template.substitute(DMA_UNIT=f"{EXPECTED['DMA_BASE']:x}", GPIO_UNIT=f"{EXPECTED['GPIO_BASE']:x}",
        DMA_BASE=f"0x{EXPECTED['DMA_BASE']:x}", GPIO_BASE=f"0x{EXPECTED['GPIO_BASE']:x}",
        WINDOW_BYTES=f"0x{EXPECTED['WINDOW_BYTES']:x}", FCLK_INDEX=EXPECTED["FCLK_INDEX"], AUDIO_SPI=EXPECTED["AUDIO_SPI"],
        FIRMWARE_NAME=cfg["firmware_name"], BUILD_ID=f"0x{EXPECTED['BUILD_ID']:x}",
        PROFILE_ID=cfg["profile_id"], PROFILE_SHA256=digest)
    args.output_dir.mkdir(parents=True, exist_ok=False)
    for name, content in {
        "audio_sg_board_params_pkg.sv": "\n".join(package) + "\n",
        "asr_audio_sg_board_generated.h": "\n".join(header) + "\n",
        "audio_sg_board.tcl": "\n".join(tcl) + "\n",
        "navigator-audio-sg-test.dtso": f"/* {marker} */\n" + dt,
    }.items():
        (args.output_dir / name).write_text(content, encoding="utf-8", newline="\n")
    (args.output_dir / "manifest.json").write_text(json.dumps({"profile_sha256": digest, "deployable": False,
        "outputs": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(args.output_dir.iterdir())}}, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
