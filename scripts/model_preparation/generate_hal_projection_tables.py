"""Generate HAL tables only after validating the immutable P1-006 bundle."""
import argparse
import hashlib
import json
from pathlib import Path

from compile_work_schedule import ROOT
from validate_bundle import validate_bundle


def render(root, manifest, aliases=None):
    lines = ["// Generated from a validated P1-006 bundle; do not edit."]
    for block in manifest["blocks"]:
        source = block["name"]
        name = aliases[source] if aliases else source
        schedule_name = source + "/schedule.json"
        schedule = json.loads((root / schedule_name).read_text(encoding="utf-8"))
        dims, tile, staging = schedule["gemm"], schedule["tile"], schedule["staging"]
        first = schedule["works"][0]
        # Phase positions and K tails are identical across all work entries; M/N
        # validity belongs to each Work and is applied at packing time.
        phases = first["segments"][1:]
        for work in schedule["works"]:
            other = work["segments"][1:]
            keys = ("role", "k0", "byte_offset", "payload_bytes", "storage_bytes", "physical_dims")
            if len(other) != len(phases) or any(
                any(a[k] != b[k] for k in keys) or a["valid_dims"][1 if a["role"] == "A" else 0] != b["valid_dims"][1 if b["role"] == "A" else 0]
                for a, b in zip(phases, other)
            ):
                raise ValueError("work phase layouts differ")
        lines.append("static const Phase %s_phases[] = {" % name)
        for seg in phases:
            kv = seg["valid_dims"][1 if seg["role"] == "A" else 0]
            lines.append("    {%s, %d, %d, %d, %d}," % (
                "true" if seg["role"] == "A" else "false", seg["k0"], kv,
                seg["byte_offset"], seg["payload_bytes"]))
        lines.append("};")
        lines.append("static const Work %s_works[] = {" % name)
        for w in schedule["works"]:
            lines.append("    {%d, %d, %d, %d, %d, %d, %d}," % tuple(
                w[k] for k in ("tx_slot_offset", "input_bytes", "output_bytes", "m0", "n0", "m_valid", "n_valid")))
        lines.append("};")
        lines.append('static const Profile %s_profile = {%d, %d, %d, %d, %d, %d, %d, %d, %d, %d, %d, %s_works, sizeof(%s_works)/sizeof(%s_works[0]), %s_phases, sizeof(%s_phases)/sizeof(%s_phases[0]), "%s"};' % (
            name, dims["m"], dims["k"], dims["n"], dims["m"] * dims["k"], dims["k"] * dims["n"],
            tile["k"], tile["n"], first["segments"][0]["fields"][0]["byte_offset"],
            staging["tx_bytes"], staging["rx_bytes"], staging["logical_output_bytes"],
            name, name, name, name, name, name, manifest["files"][schedule_name]["sha256"]))
    return "\n".join(lines) + "\n"


def render_kernel(root, manifest):
    lines = ["/* Generated from the validated P1-006 schedules. */"]
    projections = []
    param_bytes = None
    fields = ("tx_slot_offset", "input_bytes", "output_bytes",
              "m0", "n0", "m_valid", "n_valid")
    for block in manifest["blocks"]:
        name = block["name"]
        relative = name + "/schedule.json"
        schedule = json.loads((root / relative).read_text(encoding="utf-8"))
        sizing = schedule["staging"]
        identity = bytes.fromhex(manifest["files"][relative]["sha256"])
        if param_bytes is None:
            param_bytes = schedule["works"][0]["segments"][0]["storage_bytes"]
        lines.append(f"static const struct asr_fixed_work asr_{name}_works[] = {{")
        for work in schedule["works"]:
            param = work["segments"][0]
            if param["byte_offset"] != 0 or param["storage_bytes"] != param_bytes:
                raise ValueError("inconsistent kernel PARAM layout")
            fields_text = ", ".join(f"{work[field]}U" for field in fields)
            lines.append(f"\t{{ {fields_text} }},")
        lines.append("};")
        projections.extend((
            "\t{",
            f"\t\t.projection_id = ASR_STAGING_PROJECTION_{name.upper()},",
            f"\t\t.tx_bytes = {sizing['tx_bytes']}U,",
            f"\t\t.rx_bytes = {sizing['rx_bytes']}U,",
            f"\t\t.aggregate_bytes = {sizing['logical_output_bytes']}U,",
            "\t\t.sha256 = { " + ", ".join(f"0x{byte:02x}" for byte in identity) + " },",
            f"\t\t.works = asr_{name}_works,",
            f"\t\t.work_count = {len(schedule['works'])}U,",
            "\t},",
        ))
    lines.insert(1, f"#define ASR_FIXED_PARAM_BYTES {param_bytes}U")
    lines.extend(("static const struct asr_fixed_projection asr_fixed_projections[] = {",
                  *projections, "};"))
    return "\n".join(lines) + "\n"


def render_codec(root, manifest):
    # Reuse the HAL generator's cross-work phase validation first.
    render(root, manifest)
    lines = metadata_header(root, manifest)
    lines.append("// Host codec metadata; do not edit.")
    for block in manifest["blocks"]:
        name = block["name"]
        schedule = json.loads((root / name / "schedule.json").read_text(encoding="utf-8"))
        tile, dims, works = schedule["tile"], schedule["gemm"], schedule["works"]
        segments = works[0]["segments"]
        phases = segments[1:]
        if len(phases) % 2 or any(w["input_bytes"] != works[0]["input_bytes"] for w in works):
            raise ValueError("inconsistent codec packet layout")
        lines.append("static const CodecSlice %s_codec_slices[] = {" % name)
        k_next = 0
        for i in range(0, len(phases), 2):
            a, b = phases[i:i+2]
            k_valid = a["valid_dims"][1]
            if (a["role"] != "A" or b["role"] != "B" or a["k0"] != k_next or
                    b["k0"] != k_next or b["valid_dims"][0] != k_valid or
                    a["physical_dims"] != [tile["m"], tile["k"]] or
                    b["physical_dims"] != [tile["k"], tile["n"]] or
                    a["byte_offset"] + a["payload_bytes"] > works[0]["input_bytes"] or
                    b["byte_offset"] + b["payload_bytes"] > works[0]["input_bytes"]):
                raise ValueError("invalid codec slice")
            lines.append("    {%d, %d, %d}," % (a["byte_offset"], b["byte_offset"], k_valid))
            k_next += k_valid
        if k_next != dims["k"]:
            raise ValueError("incomplete K reduction")
        lines.append("};")
        lines.append('static const CodecProfile %s_codec = {%d, %d, %d, %d, %d, %s_codec_slices, sizeof(%s_codec_slices)/sizeof(%s_codec_slices[0]), "%s"};' % (
            name, tile["m"], tile["k"], tile["n"],
            segments[0]["fields"][0]["byte_offset"], works[0]["input_bytes"],
            name, name, name, manifest["files"][name + "/schedule.json"]["sha256"]))
    return "\n".join(lines) + "\n"


def metadata_header(root, manifest):
    digest = hashlib.sha256((root / "manifest.json").read_bytes()).hexdigest()
    lines = ["// Validated P1-006 manifest SHA-256: " + digest,
             "// Profile SHA-256: " + manifest["profile"]["sha256"],
             "// Shape config SHA-256: " + manifest["reference_config"]["sha256"]]
    for block in manifest["blocks"]:
        path = block["name"] + "/schedule.json"
        lines.append("// Schedule %s SHA-256: %s" % (block["name"], manifest["files"][path]["sha256"]))
    return lines


def render_adapter(root, manifest):
    render(root, manifest)
    config_path = ROOT / manifest["reference_config"]["path"]
    config = json.loads(config_path.read_text(encoding="utf-8"))
    by_node = {block["node"]: block for block in config["blocks"]}
    if len(by_node) != len(config["blocks"]) or len(by_node) != len(manifest["blocks"]):
        raise ValueError("projection config node mapping is not unique")
    lines = metadata_header(root, manifest)
    lines.append("static const OpShape kOpShapes[] = {")
    for block in manifest["blocks"]:
        name = block["name"]
        if name not in ("out", "ffn3") or block["node"] not in by_node:
            raise ValueError("unsupported projection mapping")
        shape = by_node[block["node"]]
        schedule = json.loads((root / name / "schedule.json").read_text(encoding="utf-8"))
        a, b, y = shape["a_shape"], shape["b_shape"], shape["y_shape"]
        dims = schedule["gemm"]
        if (len(a) != 3 or len(b) != 2 or len(y) != 3 or
                any(type(v) is not int or v <= 0 for v in a + b + y) or
                a[0] * a[1] != dims["m"] or a[2] != dims["k"] or
                b != [dims["k"], dims["n"]] or y != [a[0], a[1], dims["n"]]):
            raise ValueError("shape config and validated schedule disagree")
        lines.append("    {hal::Projection::%s, {%s}, {%s}, {%s}}," % (
            name, ", ".join(map(str, a)), ", ".join(map(str, b)), ", ".join(map(str, y))))
    lines.extend(("};", ""))
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle", type=Path, default=ROOT / "model/prepared/20261123-navigator-8x8-reference")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--kernel", action="store_true", help="Generate C tables for the kernel adapter")
    parser.add_argument("--codec", action="store_true", help="Generate validated host packet codec metadata")
    parser.add_argument("--adapter", action="store_true", help="Generate shape-to-projection mapping")
    parser.add_argument("--navigator-16x16", action="store_true",
                        help="Generate legacy dual-projection dispatch tables for the locked 16x16 candidate")
    args = parser.parse_args()
    if args.navigator_16x16:
        if any((args.kernel, args.codec, args.adapter)):
            parser.error("--navigator-16x16 emits only dual-projection HAL tables")
        reference = (args.bundle / "manifest.json").read_bytes()
        digest = hashlib.sha256(reference).hexdigest()
        if digest != "d4afa7c038084c2c2b71b955e566345b5a9cbb35e16668cfb4b65be5bdc4dbde":
            raise ValueError("unexpected Navigator 16x16 candidate manifest")
        manifest = json.loads(reference)
        manifest["files"] = manifest["generated_files"]
        for source in ("p1", "p2"):
            name = source + "/schedule.json"
            schedule = (args.bundle / name).read_bytes()
            entry = manifest["files"][name]
            if len(schedule) != entry["bytes"] or hashlib.sha256(schedule).hexdigest() != entry["sha256"]:
                raise ValueError(f"{name} does not match the locked candidate")
        with args.output.open("x", encoding="ascii", newline="\n") as stream:
            stream.write(render(args.bundle, manifest, {"p1": "out", "p2": "ffn3"}))
        return
    manifest = validate_bundle(args.bundle)
    if sum((args.kernel, args.codec, args.adapter)) > 1:
        parser.error("--kernel, --codec and --adapter are mutually exclusive")
    output = (render_kernel if args.kernel else render_codec if args.codec else
              render_adapter if args.adapter else render)(args.bundle, manifest)
    with args.output.open("x", encoding="ascii", newline="\n") as stream:
        stream.write(output)


if __name__ == "__main__":
    main()
