#!/usr/bin/env python3
"""Generate the non-deployable MIC finite PS-only control header."""
import argparse
import hashlib
import json
from pathlib import Path

REGISTERS = "ID ABI BUILD CONFIG_ID COMMAND STATUS ERROR HOST_FLAGS MODE EPOCH_LO EPOCH_HI PERIOD_SAMPLES LIMIT_LO LIMIT_HI I2C_ACK_COUNT I2C_LAST_WRITE REF_HZ REF_WINDOW_CYCLES MCLK_EDGES BCLK_EDGES LRCK_EDGES SOURCE_COUNT_LO SOURCE_COUNT_HI FIFO_PUSH_COUNT_LO FIFO_PUSH_COUNT_HI DROP_COUNT_LO DROP_COUNT_HI FIRST_GAP_LO FIRST_GAP_HI SOURCE_CRC32 AXIS_COUNT_LO AXIS_COUNT_HI AXIS_PACKETS AXIS_CRC32 FIRST_SAMPLE_REF_LO FIRST_SAMPLE_REF_HI LAST_SAMPLE_REF_LO LAST_SAMPLE_REF_HI REF_SAMPLE_COUNT_LO REF_SAMPLE_COUNT_HI FIRST_LRCK_COUNT_LO FIRST_LRCK_COUNT_HI LAST_LRCK_COUNT_LO LAST_LRCK_COUNT_HI FIFO_HIGH_WATER ACTIVE_EPOCH_LO ACTIVE_EPOCH_HI I2C_BYTE_ACK_COUNT".split()
OTHER = "CAPTURE_BASE DMA_BASE WINDOW_BYTES AUDIO_SPI CMD_MASK HOST_FLAGS_MASK MODE_SHORT MODE_LONG IP_ID ABI_ID BUILD_ID CONFIG_ID PERIOD_SAMPLES SHORT_PERIODS LONG_PERIODS VALID_BITS SAMPLE_RATE_HZ REF_HZ REF_WINDOW_CYCLES I2C_WRITES I2C_BYTE_ACKS I2C_LAST_WRITE FIFO_DEPTH CMD_CONFIG CMD_START CMD_ABORT CMD_CAPTURE_RESET STATUS_CODEC_READY STATUS_RESET_READY STATUS_CONFIGURED STATUS_RUNNING STATUS_SOURCE_CLOSED STATUS_DRAINED STATUS_FAULT STATUS_SOURCE_VALID STATUS_CLOCK_VALID STATUS_MASK ERROR_MASK ERROR_I2C ERROR_CLOCK ERROR_FRAME ERROR_OVERFLOW ERROR_INDEX ERROR_AXIS ERROR_COUNTER ERROR_COMMAND HOST_DMA_ARMED HOST_DMA_STOPPED HOST_CONSUMER_READY DMA_CR_RUN DMA_CR_RESET DMA_SR_HALTED DMA_SR_IDLE DMA_SR_SG DMA_SR_ERRORS DMA_SR_IRQS CLOCK_MCLK_BCLK_TOLERANCE CLOCK_BCLK_LRCK_TOLERANCE CLOCK_MIN_HZ CLOCK_MAX_HZ".split()
OTHER += "CONFIG_BUDGET_NS ARM_BUDGET_NS CLEANUP_BUDGET_NS CAPTURE_SLACK_NS NS_PER_SECOND".split()
OTHER += "DMA_CR_COALESCE_SHIFT DMA_CR_COALESCE_MASK".split()


def unique_pairs(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate key " + key)
        out[key] = value
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    raw = args.profile.read_bytes()
    cfg = json.loads(raw, object_pairs_hook=unique_pairs)
    if set(cfg) != {"schema", "profile_id", "deployable", "constants"} or cfg["schema"] != "mic-finite-ps-control-v1" or cfg["profile_id"] != "m1-m5-mic-finite-test-v1" or cfg["deployable"] is not False:
        raise ValueError("invalid non-deployable MIC PS profile")
    c = cfg["constants"]
    if type(c) is not dict or set(c) != {"REG_" + n for n in REGISTERS} | set(OTHER):
        raise ValueError("incorrect constants set")
    if any(type(v) is not int or not 0 <= v <= 0xffffffff for v in c.values()):
        raise ValueError("constants must be u32 integers")
    offsets = [c["REG_" + n] for n in REGISTERS]
    if offsets != list(range(0, 48 * 4, 4)):
        raise ValueError("invalid CSR offsets")
    if c["MODE_SHORT"] == c["MODE_LONG"] or not c["PERIOD_SAMPLES"] or not c["SHORT_PERIODS"] or not c["LONG_PERIODS"] or not c["REF_HZ"] or not c["CLOCK_MIN_HZ"] or c["CLOCK_MIN_HZ"] > c["CLOCK_MAX_HZ"]:
        raise ValueError("invalid timing geometry")
    if any(not c[name] for name in ("CONFIG_BUDGET_NS", "ARM_BUDGET_NS", "CLEANUP_BUDGET_NS", "CAPTURE_SLACK_NS", "NS_PER_SECOND")):
        raise ValueError("invalid budget")
    digest = hashlib.sha256(raw).hexdigest()
    lines = ["/* Generated from %s; SHA-256 %s; deployable=false. */" % (args.profile.name, digest),
             "#ifndef ASR_MIC_FINITE_BOARD_GENERATED_H", "#define ASR_MIC_FINITE_BOARD_GENERATED_H",
             "#define ASR_MIC_PS_DEPLOYABLE 0", '#define ASR_MIC_PS_PROFILE_SHA256 "%s"' % digest,
             '#define ASR_MIC_PS_PROFILE_ID "%s"' % cfg["profile_id"]]
    for key in sorted(c):
        lines.append("#define ASR_MIC_PS_%s 0x%08xu" % (key, c[key]))
    for mode in ("SHORT", "LONG"):
        samples = c["PERIOD_SAMPLES"] * c[mode + "_PERIODS"]
        num = (samples - 1) * c["REF_HZ"]
        if samples < 2 or num > 0xffffffffffffffff:
            raise ValueError("sample span overflow")
        minimum = (num + c["CLOCK_MAX_HZ"] - 1) // c["CLOCK_MAX_HZ"]
        maximum = num // c["CLOCK_MIN_HZ"]
        capture_num = samples * c["NS_PER_SECOND"]
        capture_budget = (capture_num + c["CLOCK_MIN_HZ"] - 1) // c["CLOCK_MIN_HZ"] + c["CAPTURE_SLACK_NS"]
        if capture_num > 0xffffffffffffffff or capture_budget > 0xffffffffffffffff:
            raise ValueError("capture budget overflow")
        lines.extend(("#define ASR_MIC_PS_%s_SAMPLES %dULL" % (mode, samples),
                      "#define ASR_MIC_PS_%s_SPAN_MIN %dULL" % (mode, minimum),
                      "#define ASR_MIC_PS_%s_SPAN_MAX %dULL" % (mode, maximum),
                      "#define ASR_MIC_PS_%s_CAPTURE_BUDGET_NS %dULL" % (mode, capture_budget)))
    lines.extend(("#endif", ""))
    args.output_dir.mkdir(parents=True, exist_ok=False)
    (args.output_dir / "asr_mic_finite_board_generated.h").write_text("\n".join(lines), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
