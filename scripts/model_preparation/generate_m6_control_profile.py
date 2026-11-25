"""Generate the non-deployable M6 P3-003 SV package and C register header."""

import argparse
import hashlib
import json
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[2]
PROFILE = ROOT / "configs/verification/m6_control_synthetic.json"
WORK_FIELDS = ("block_id", "shape_id", "work_id", "expect_in_bytes", "expect_out_bytes")
IDENTIFIER = re.compile(r"[A-Z][A-Z0-9_]*\Z")


def collect_values(profile):
    values = {}

    def add(name, value):
        if not IDENTIFIER.fullmatch(name) or name in values:
            raise ValueError(f"invalid or duplicate symbol {name}")
        if type(value) is not int or not 0 <= value <= 0xFFFFFFFF:
            raise ValueError(f"{name} must be an unsigned 32-bit integer")
        values[name] = value

    for name, value in profile["constants"].items():
        add(name, value)
    offsets = set()
    for name, reg in profile["registers"].items():
        for prefix, field in (("REG", "offset"), ("MASK", "mask"), ("RESET", "reset")):
            add(f"{prefix}_{name}", reg[field])
        offset = reg["offset"]
        if offset % 4 or offset in offsets or reg["reset"] & ~reg["mask"]:
            raise ValueError(f"invalid register layout for {name}")
        offsets.add(offset)

    rows = []
    selectors = set()
    for work in profile["works"]:
        names = tuple(f"WORK_{work['name']}_{field.upper()}" for field in WORK_FIELDS)
        for name, field in zip(names, WORK_FIELDS):
            add(name, work[field])
        selector = tuple(work[field] for field in WORK_FIELDS[:3])
        if selector in selectors or not all(work[field] for field in WORK_FIELDS[3:]):
            raise ValueError(f"invalid work row {work['name']}")
        rows.append(names)
        selectors.add(selector)
    if not rows:
        raise ValueError("work table is empty")
    return values, rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", type=Path, default=PROFILE)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()

    source = args.profile.read_bytes()
    profile = json.loads(source)
    if profile["deployable"] is not False:
        raise ValueError("P3-003 requires a non-deployable profile")
    values, rows = collect_values(profile)
    digest = hashlib.sha256(source).hexdigest()
    banner = f"// Generated from {args.profile.name}, SHA-256 {digest}.\n"

    sv = [banner.rstrip(), "package m6_control_params_pkg;"]
    sv.extend(f"    localparam logic [31:0] {name} = 32'h{value:08x};" for name, value in values.items())
    sv += [
        "",
        "    function automatic logic [64:0] lookup_work(",
        "        input logic [31:0] block_id, shape_id, work_id",
        "    );",
        "        case ({block_id, shape_id, work_id})",
    ]
    for block, shape, work, in_bytes, out_bytes in rows:
        sv += [
            f"            {{{block}, {shape}, {work}}}:",
            f"                lookup_work = {{1'b1, {in_bytes}, {out_bytes}}};",
        ]
    sv += ["            default: lookup_work = '0;", "        endcase", "    endfunction"]
    if "projection_bundle_sha256" in profile:
        sv += ["", "    function automatic logic [111:0] lookup_projection(",
               "        input logic [31:0] block_id, shape_id, work_id",
               "    );", "        case ({block_id, shape_id, work_id})"]
        for work, (block, shape, row, _, _) in zip(profile["works"], rows):
            values_for_row = ", ".join(f"{width}'d{work[field]}" for width, field in
                                       ((32, "m0"), (32, "n0"), (16, "m_valid"),
                                        (16, "n_valid"), (16, "k_total")))
            sv += [f"            {{{block}, {shape}, {row}}}:",
                   f"                lookup_projection = {{{values_for_row}}};"]
        sv += ["            default: lookup_projection = '0;", "        endcase", "    endfunction"]
    sv += ["endpackage", ""]

    header = [banner.rstrip(), "#ifndef ASR_M6_CONTROL_GENERATED_H", "#define ASR_M6_CONTROL_GENERATED_H", "",
              f'#define ASR_M6_PROFILE_SHA256 "{digest}"', "#define ASR_M6_DEPLOYABLE 0"]
    header.extend(f"#define ASR_M6_{name} 0x{value:08x}u" for name, value in values.items())
    header += ["", "#endif", ""]

    args.output_dir.mkdir(parents=True)
    (args.output_dir / "m6_control_params_pkg.sv").write_text("\n".join(sv), encoding="ascii", newline="\n")
    (args.output_dir / "asr_m6_control_generated.h").write_text("\n".join(header), encoding="ascii", newline="\n")


if __name__ == "__main__":
    main()
