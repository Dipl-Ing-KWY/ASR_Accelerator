"""Generate the Navigator joint-probe BD, DT and kernel constants."""

import argparse
import hashlib
import json
from pathlib import Path
from string import Template


ROOT = Path(__file__).resolve().parents[2]
PROFILE = ROOT / "configs/verification/navigator_m6_joint_probe.json"
OVERLAY = ROOT / "ps/driver/dts/navigator-m6-joint-test.dtso.in"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--projection-replay", action="store_true")
    mode.add_argument("--projection-replay-16x16", action="store_true")
    mode.add_argument("--projection-pointwise-conv1", action="store_true")
    mode.add_argument("--projection-t5-panel", action="store_true")
    parser.add_argument("--t5-fclk100", action="store_true",
                        help="assign 100 MHz to FCLK0 when Linux binds the T5 DMA")
    args = parser.parse_args()
    if args.t5_fclk100 and not args.projection_t5_panel:
        parser.error("--t5-fclk100 requires --projection-t5-panel")
    source = PROFILE.read_bytes()
    profile = json.loads(source)
    if profile["deployable"] is not False:
        raise ValueError("expected a test-only joint profile")
    replay = args.projection_replay or args.projection_replay_16x16 or args.projection_pointwise_conv1 or args.projection_t5_panel
    btt_bits = 17 if args.projection_replay_16x16 or args.projection_pointwise_conv1 or args.projection_t5_panel else 16
    if args.projection_t5_panel:
        profile["fixture_id"] = "0xf6051000"
    elif args.projection_pointwise_conv1:
        profile["fixture_id"] = "0xf7001000"
    elif args.projection_replay_16x16:
        profile["fixture_id"] = "0xf6001000"
    elif replay:
        profile["fixture_id"] = "0xf6000500"

    bases = {f"{name.upper()}_BASE": int(value, 0) for name, value in profile["register_base"].items()}
    window = int(profile["window_bytes"], 0)
    if window != 0x10000 or any(base % window for base in bases.values()) or len(set(bases.values())) != 3:
        raise ValueError("expected separate aligned 64 KiB windows")
    fields = dict(bases, WINDOW_BYTES=window, FIXTURE_ID=int(profile["fixture_id"], 0))
    fields.update({f"{name.upper()}_SPI": irq for name, irq in profile["interrupt_spi"].items()})
    fields.update({name.upper(): profile[name] for name in ("fclk_index", "gpio_reset", "gpio_status", "reset_bit")})
    if fields["RESET_BIT"] != 1 or fields["FIXTURE_ID"] & fields["RESET_BIT"]:
        raise ValueError("fixture identity must leave bit 0 for reset feedback")

    args.output_dir.mkdir(parents=True)
    banner = f"Generated from {PROFILE.name}, SHA-256 {hashlib.sha256(source).hexdigest()}."
    tcl = [f"# {banner}", f"set part {{{profile['part']}}}",
           f"set projection_replay {int(replay)}", f"set projection_btt_bits {btt_bits}"]
    header = [f"/* {banner} */", "#ifndef ASR_M6_JOINT_BOARD_GENERATED_H", "#define ASR_M6_JOINT_BOARD_GENERATED_H"]
    for name, value in fields.items():
        if type(value) is not int or not 0 <= value <= 0xFFFFFFFF:
            raise ValueError(f"invalid 32-bit fixture constant {name}")
        tcl.append(f"set {name.lower()} 0x{value:08x}")
        header.append(f"#define ASR_M6_JOINT_{name} 0x{value:08x}u")
    header.extend((f"#define ASR_M6_JOINT_BTT_BITS {btt_bits}u", "#endif"))
    dts_values = {name: hex(value) for name, value in fields.items()}
    dts_values.update(DMA_UNIT=f"{bases['DMA_BASE']:x}", M6_UNIT=f"{bases['M6_BASE']:x}",
                      BTT_BITS=btt_bits,
                      CONSUMER="asr-projection-replay" if replay else "asr-m6-joint",
                      COMPATIBLE=("asr,navigator-projection-replay-v1" if replay
                                  else "asr,navigator-m6-joint-v1"))
    overlay_filename = ('navigator-projection-replay.dtso' if replay
                        else 'navigator-m6-joint-test.dtso')
    if args.t5_fclk100:
        dts_values["FCLK_ASSIGNMENT"] = (
            f"\n                assigned-clocks = <&clkc {dts_values['FCLK_INDEX']}>;"
            "\n                assigned-clock-rates = <100000000>;"
        )
    else:
        dts_values["FCLK_ASSIGNMENT"] = ""
    overlay = Template(OVERLAY.read_text(encoding="ascii")).substitute(dts_values)
    for filename, content in (
        ("m6_joint_board.tcl", "\n".join(tcl)),
        ("asr_m6_joint_board_generated.h", "\n".join(header)),
        (overlay_filename, f"/* {banner} */\n{overlay.rstrip()}"),
    ):
        (args.output_dir / filename).write_text(content + "\n", encoding="ascii", newline="\n")


if __name__ == "__main__":
    main()
